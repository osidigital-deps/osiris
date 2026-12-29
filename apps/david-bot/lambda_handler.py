"""AWS Lambda entrypoint for David, the DE Growth Roadmap bot.

- POST /teams/bot : Teams webhook. Checks the Bot Framework token, then answers in a second, asynchronous run.
- POST /run       : token-protected preview or manual run of the scheduled job ({"dry_run": true}).
- GET  /health
- GET  /file/<link>: a PDF, Word or Excel file David made.
- GET  /sheet/<link>, /sheet/<link>/download and POST /sheet/<link>: the roadmap in Excel, and back again.
- {"_david_daily": true} from EventBridge, weekdays 9:30 AM IST: Monday status and reminders.
- {"_david_tick": true} from EventBridge, every five minutes: starts the schedules that are due, each in its own run.
"""

from __future__ import annotations

import base64
import datetime as dt
import hmac
import json
import logging
import os
import re
import secrets
import time
from typing import Any
from urllib.parse import quote

import httpx

import david_store
import files
import schedules
import sheet
import sheet_page
from card_parts import count_of, literal
from context_store import get_recent_messages, record_message
from david_agent import Answer, RoadmapTools, run_david, save_plan_by_button
from executives import Person, chat_member, find_executive, load_executives, owner
from plane_client import PlaneError
from reminders import pick_reminders, reminder_text
from roadmap import Roadmap, status_facts, today_ist
from status_card import SAVE_PLAN, status_card
from teams_auth import (
    TeamsAuthError,
    acquire_oauth_token,
    get_teams_member_email,
    is_trusted_service_url,
    send_typing_indicator,
    strip_html,
    verify_bot_framework_jwt,
)
from teams_messages import send_message, teams_credentials

logger = logging.getLogger("david_bot")
logging.getLogger().setLevel(os.environ.get("LOG_LEVEL", "INFO"))

GROUP_TYPES = ("groupchat", "channel")
SETUP = re.compile(r"^(set ?up|use|start in) this chat$")
STOP = re.compile(r"^(leave|stop in) this chat$")
# "@David" typed as plain text, without picking him from the list Teams offers.
TYPED_TAG = re.compile(r"(?<!\S)@david\b(?!\.\w)", re.I)
FOLLOW_UP_MINUTES = 60
FOLLOW_UP_MESSAGES = 4  # how far back his last message may be
REMEMBERED = 6000  # characters of his own replies, so the question at the end of a long one is kept
QUOTE = re.compile(r"<blockquote.*?</blockquote>", re.I | re.S)
STATUS = re.compile(r"^(roadmap )?status( report| update)?$")


def _json(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def _conversation(activity: dict[str, Any]) -> tuple[str, str]:
    conversation = activity.get("conversation") or {}
    return str(conversation.get("id") or ""), str(conversation.get("conversationType") or "personal").lower()


def _tapped_plan(activity: dict[str, Any]) -> str:
    """The plan whose Save button was tapped, if this message is that tap."""
    value = activity.get("value")
    return str(value.get("plan_id") or "") if isinstance(value, dict) and value.get("david") == SAVE_PLAN else ""


def _reply(activity: dict[str, Any], answer: Answer) -> None:
    send_message(
        service_url=str(activity.get("serviceUrl") or ""),
        conversation_id=_conversation(activity)[0],
        bot=activity.get("recipient") or {},
        text=answer.text,
        cards=answer.cards,
        reply_to_id=str(activity.get("id") or ""),
    )


def _is_for_david(activity: dict[str, Any]) -> bool:
    """Tagged, also in plain text, a button on his card, or a Teams reply that quotes one of his messages."""
    if _tapped_plan(activity):
        return True
    bot_id = str((activity.get("recipient") or {}).get("id") or "").lower()
    if not bot_id:
        return False
    for entity in activity.get("entities") or []:
        if entity.get("type") == "mention" and str((entity.get("mentioned") or {}).get("id") or "").lower() == bot_id:
            return True
    if TYPED_TAG.search(_own_words(activity)):
        return True
    return any(
        f'itemid="{bot_id}"' in str(attachment.get("content") or "").lower()
        for attachment in activity.get("attachments") or []
        if attachment.get("contentType") == "text/html"
    )


def _may_be_follow_up(activity: dict[str, Any]) -> bool:
    """An untagged message soon after one of David's, such as "sure". Claude then decides whether it is for him."""
    conversation_id, _ = _conversation(activity)
    if _quoted(activity) or not _message_text(activity) or not david_store.is_registered(conversation_id):
        return False
    text = str(activity.get("text") or "").strip()
    if any(e.get("type") == "mention" and text.startswith(str(e.get("text") or "\0")) for e in activity.get("entities") or []):
        return False  # it opens by tagging someone else
    since = (time.time() - FOLLOW_UP_MINUTES * 60) * 1000
    recent = get_recent_messages(conversation_id, limit=FOLLOW_UP_MESSAGES)
    times = [str(m.get("timestamp") or "0").split("#")[0] for m in recent if m.get("sender") == "David"]
    return any(sent.isdigit() and int(sent) > since for sent in times)


def _html(activity: dict[str, Any]) -> str:
    return "\n".join(str(a.get("content")) for a in activity.get("attachments") or [] if a.get("contentType") == "text/html")


def _own_words(activity: dict[str, Any]) -> str:
    """What the sender wrote, without the message they replied to."""
    html = _html(activity)
    return strip_html(QUOTE.sub(" ", html) if QUOTE.search(html) else str(activity.get("text") or ""))


def _quoted(activity: dict[str, Any]) -> str:
    """The message this one replies to, with its sender's name. Teams sends it as HTML or as a message reference."""
    quotes = [_one_line(quote) for quote in QUOTE.findall(_html(activity))]
    for attachment in activity.get("attachments") or []:
        if attachment.get("contentType") != "messageReference":
            continue
        content = attachment.get("content")
        try:
            content = json.loads(content) if isinstance(content, str) else content or {}
        except ValueError:
            continue
        sender = ((content.get("messageSender") or {}).get("user") or {}).get("displayName") or "Someone"
        if preview := _one_line(str(content.get("messagePreview") or "")):
            quotes.append(f"{sender}: {preview}")
    return "\n".join(quote for quote in quotes if quote)


def _with_tables(activity: dict[str, Any]) -> str:
    """A message holding a table, one line per row with empty cells kept. Teams' plain text runs the cells together."""
    html = next(
        (
            str(a.get("content"))
            for a in activity.get("attachments") or []
            if a.get("contentType") == "text/html" and "<table" in str(a.get("content")).lower()
        ),
        "",
    )
    html = QUOTE.sub(" ", html)
    if "<table" not in html.lower():
        return ""
    bot_name = re.escape(str((activity.get("recipient") or {}).get("name") or "David"))
    html = re.sub(rf"<span[^>]*schema\.skype\.com/Mention[^>]*>{bot_name}</span>", " ", html, flags=re.I)

    def lines(table: str) -> str:
        rows = re.findall(r"<tr.*?</tr>", table, flags=re.I | re.S)
        cells = [re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, flags=re.I | re.S) for row in rows]
        return "".join("\n" + " | ".join(_one_line(cell) or "(empty)" for cell in row) for row in cells) + "\n"

    parts = re.split(r"(<table.*?</table>)", html, flags=re.I | re.S)
    out = [lines(p) if p.lower().startswith("<table") else _one_line(p) for p in parts]
    return "".join(out).strip()


def _one_line(html: str) -> str:
    return re.sub(r"\s+", " ", strip_html(html)).strip()


def _message_text(activity: dict[str, Any]) -> str:
    """The message without David's own mention. Other people's names stay: 'give it to Asha' needs them."""
    if table := _with_tables(activity):
        return table
    text = str(activity.get("text") or "")
    bot_id = (activity.get("recipient") or {}).get("id")
    for entity in activity.get("entities") or []:
        if entity.get("type") == "mention" and (entity.get("mentioned") or {}).get("id") == bot_id:
            text = text.replace(str(entity.get("text") or ""), "")
    return _one_line(TYPED_TAG.sub(" ", text))


def _answer(activity: dict[str, Any]) -> str:
    """Handle one message that is meant for David."""
    credentials = teams_credentials()
    conversation_id, conversation_type = _conversation(activity)

    def reply(text: str) -> None:
        _reply(activity, Answer(text))

    in_group = conversation_type in GROUP_TYPES
    is_follow_up = bool(activity.get("_follow_up"))
    email = get_teams_member_email(activity, *credentials)
    person = find_executive(email)
    if person is None and in_group and david_store.is_registered(conversation_id):
        person = chat_member(str((activity.get("from") or {}).get("name") or ""), email)
    if person is None and is_follow_up:
        return "noted"
    if person is None:
        reply("I only answer the DE Growth Roadmap executive team, and people in their roadmap chat.")
        return "not_allowed"

    message = _message_text(activity)
    command = re.sub(r"[^a-z ]", "", message.lower()).strip()
    is_owner = person == owner()

    if in_group and is_owner and not is_follow_up and SETUP.match(command):
        recipient = activity.get("recipient") or {}
        david_store.register_chat(
            {
                "conversation_id": conversation_id,
                "service_url": str(activity.get("serviceUrl") or ""),
                "bot": {"id": recipient.get("id"), "name": recipient.get("name") or "David"},
            }
        )
        reply(
            "I'll use this chat for the DE Growth Roadmap. You'll get a status every Monday at 9:30 AM IST, "
            "and I'll tag owners on weekdays when something is due or late."
        )
        return "chat_registered"
    if in_group and not david_store.is_registered(conversation_id):
        name = getattr(owner(), "name", "My owner")
        reply(f"This isn't the roadmap chat. {name} can say **set up this chat** to use me here.")
        return "chat_not_registered"
    if in_group and is_owner and not is_follow_up and STOP.match(command):
        david_store.unregister_chat(conversation_id)
        for schedule in david_store.list_schedules(conversation_id):
            david_store.remove_schedule(schedule["id"])
        reply("I've stopped using this chat. No more status posts or reminders here.")
        return "chat_unregistered"
    plan_id = _tapped_plan(activity)
    quoted = _quoted(activity)
    history = get_recent_messages(conversation_id, limit=25)
    # A bare tag means "answer that": the message replied to, or else the latest ones here.
    if not message and not plan_id and not quoted and not (in_group and history):
        reply("Ask me where the roadmap stands, give me an update, or tell me what to move.")
        return "help"

    if not is_follow_up:
        send_typing_indicator(activity, *credentials)
    try:
        record_message(conversation_id, person.name, message, message_id=str(activity.get("id") or ""))
        if plan_id:
            answer = save_plan_by_button(person, conversation_id, plan_id)
        elif STATUS.match(command):
            answer = Answer("", [status_card(status_facts(Roadmap.load_for(person), today_ist()))])
        else:
            answer = run_david(person, message, history, conversation_id, quoted=quoted, is_tagged=not is_follow_up, chat=_sheet_chat(activity))
            if answer is None:
                return "noted"
    except PlaneError as exc:
        reply(str(exc))
        return "plane_error"
    # What the cards say is part of the reply, so David remembers it for the next question.
    record_message(conversation_id, "David", answer.in_words, max_length=REMEMBERED)
    _reply(activity, answer)
    return "answered"


def _process_activity(activity: dict[str, Any]) -> dict[str, Any]:
    if not david_store.claim(f"message:{_conversation(activity)[0]}:{activity.get('id')}"):
        return {"status": "duplicate"}
    try:
        return {"status": _answer(activity)}
    except Exception:
        # Raising would make Lambda run the whole message again, and its changes may already be saved.
        logger.exception("Message failed")
        _reply(activity, Answer("Something went wrong on my side. Check the roadmap before you ask again."))
        return {"status": "error"}


def _handle_webhook(headers: dict[str, str], activity: dict[str, Any], context: Any) -> dict[str, Any]:
    app_id, app_password, tenant_id = teams_credentials()
    if not (app_id and app_password and tenant_id):
        return _json(503, {"error": "Teams credentials are not configured"})
    try:
        verify_bot_framework_jwt(
            auth_header=headers.get("authorization", ""),
            app_id=app_id,
            expected_tenant_id=tenant_id,
            activity_tenant_id=str(((activity.get("channelData") or {}).get("tenant") or {}).get("id") or ""),
        )
    except TeamsAuthError as exc:
        return _json(401, {"error": str(exc)})

    if str(activity.get("type") or "").lower() != "message":
        return _json(200, {"status": "ignored"})

    conversation_id, conversation_type = _conversation(activity)
    is_tagged = conversation_type not in GROUP_TYPES or _is_for_david(activity)
    activity["_follow_up"] = not is_tagged and _may_be_follow_up(activity)
    if not is_tagged and not activity["_follow_up"]:
        # Keep the discussion for context, but only in the roadmap chat.
        text = _message_text(activity)
        if text and david_store.is_registered(conversation_id):
            sender = str((activity.get("from") or {}).get("name") or "Someone")
            record_message(conversation_id, sender, text, message_id=str(activity.get("id") or ""))
        return _json(200, {"status": "noted"})

    # Teams gives up after 15 seconds, so answer from a second run of this function.
    function_name = getattr(context, "function_name", "")
    if function_name:
        _run_again(function_name, {"_david_activity": activity})
        return _json(200, {"status": "accepted"})
    return _json(200, _process_activity(activity))


def _run_again(function_name: str, event: dict[str, Any]) -> None:
    import boto3

    boto3.client("lambda", region_name=os.environ.get("AWS_REGION") or "ap-south-1").invoke(
        FunctionName=function_name, InvocationType="Event", Payload=json.dumps(event).encode()
    )


def run_due_schedules(context: Any, now: dt.datetime | None = None) -> dict[str, Any]:
    """Start every schedule that is due. One that breaks must not hold up the others."""
    now = now or schedules.now_ist()
    function_name = getattr(context, "function_name", "")
    started = []
    for schedule in david_store.list_schedules():
        try:
            run = schedules.due_run(schedule, now)
            key = f"schedule:{schedule['id']}:{run}"
            if run is None or not david_store.claim(key):
                continue
            event = {"id": schedule["id"], "run": run.isoformat()}
            try:
                if function_name:
                    _run_again(function_name, {"_david_schedule": event})
                else:
                    _run_schedule(event)
            except Exception:
                david_store.release(key)  # the next tick tries again, for up to an hour
                raise
            started.append(schedule["id"])
        except Exception:
            logger.exception("Could not start schedule %s", schedule.get("id"))
    return {"started": started}


TAG = re.compile(r"<at>(.*?)</at>", re.S)


def _run_schedule(event: dict[str, Any]) -> dict[str, Any]:
    """Do one schedule's task and post it. Lambda runs a failed one twice more; after that the chat is told."""
    schedule = next((s for s in david_store.list_schedules() if s["id"] == event["id"]), None)
    key = f"schedule-run:{event['id']}:{event['run']}"
    if schedule is None or not david_store.claim(key):
        return {"status": "skipped"}
    attempt = next((n for n in (1, 2, 3) if david_store.claim(f"{key}:try{n}")), 3)
    chat = {**schedule["chat"], "conversation_id": schedule["conversation_id"]}
    try:
        try:
            members = {m["name"]: m for m in _chat_members(chat).values()}
        except Exception:
            logger.exception("Could not read the chat's members, so nobody is tagged")
            members = {}
        history = get_recent_messages(chat["conversation_id"], limit=25)
        answer = run_david(
            Person(**schedule["person"]), "", history, chat["conversation_id"], chat=schedule["chat"], job=schedule, people=list(members)
        )
        if answer is not None:
            # A tag Teams can't match makes it refuse the message, so only members keep theirs.
            words = TAG.sub(lambda found: found[0] if found[1] in members else found[1], answer.text)
            tagged = [members[name] for name in dict.fromkeys(TAG.findall(words))]
            tags = [{"type": "mention", "text": f"<at>{member['name']}</at>", "mentioned": member} for member in tagged]
            _post(chat, text=words, cards=answer.cards, entities=tags or None)
            record_message(chat["conversation_id"], "David", TAG.sub(r"\1", answer.in_words), max_length=REMEMBERED)
    except Exception:
        logger.exception("Schedule %s failed, attempt %s", schedule["id"], attempt)
        if attempt < 3:
            david_store.release(key)
            raise
        _post(chat, text=f"I couldn't do **{literal(schedule['title'])}** this time. Ask me for it, and I'll try again at the next set time.")
        return {"status": "failed"}
    if schedules.next_run(schedule, dt.datetime.fromisoformat(event["run"])) is None:
        david_store.remove_schedule(schedule["id"])
    return {"status": "posted" if answer else "nothing_to_report"}


def _chat_members(chat: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Teams people in the chat by plane_email, so reminders can tag them."""
    if not is_trusted_service_url(chat["service_url"]):
        raise TeamsAuthError("Untrusted serviceUrl")
    token = acquire_oauth_token(*teams_credentials())
    url = f"{chat['service_url'].rstrip('/')}/v3/conversations/{quote(chat['conversation_id'], safe='')}/members"
    resp = httpx.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=15.0)
    resp.raise_for_status()
    members = {}
    for member in resp.json():
        email = member.get("email") or member.get("userPrincipalName") or ""
        person = find_executive(email) or chat_member(member.get("name") or "", email)
        if person.plane_email:
            members[person.plane_email] = {"id": member["id"], "name": member.get("name") or person.name}
    return members


def _post(chat: dict[str, Any], **message: Any) -> None:
    send_message(service_url=chat["service_url"], conversation_id=chat["conversation_id"], bot=chat["bot"], **message)


def _post_status(chat: dict[str, Any], built: dict[str, Any]) -> None:
    _post(chat, cards=[built])
    record_message(chat["conversation_id"], "David", built["text"])


def _post_reminder(chat: dict, members: dict, person: Person, tickets: list, today: dt.date) -> None:
    # Plain text, not a card: a tag in the message itself is what notifies people.
    member = members.get(person.plane_email)
    greeting = f"<at>{member['name']}</at>" if member else person.name
    text = reminder_text(greeting, tickets, today)
    _post(chat, text=text, entities=[{"type": "mention", "text": greeting, "mentioned": member}] if member else None)
    record_message(chat["conversation_id"], "David", text.replace(greeting, person.name))


def run_daily(*, dry_run: bool = False, today: dt.date | None = None) -> dict[str, Any]:
    """Post the Monday status and today's reminders. A dry run returns the text and posts nothing."""
    today = today or today_ist()
    reader = owner()
    if reader is None:
        raise RuntimeError("DAVID_OWNER_EMAIL must be one of DAVID_EXECUTIVES")
    if today.weekday() > 4 and not dry_run:
        return {"date": today.isoformat(), "posted": [], "failed": []}
    roadmap = Roadmap.load(reader.plane_email)
    built = status_card(status_facts(roadmap, today))
    if dry_run:
        reminders = pick_reminders(roadmap, load_executives(), today)
        return {
            "date": today.isoformat(),
            "status_day": today.weekday() == 0,
            "status": built["text"],
            "status_card": built["content"],
            "reminders": [reminder_text(person.name, tickets, today) for person, tickets in reminders],
            "chats": len(david_store.registered_chats()),
        }

    posted: list[str] = []
    failed: list[str] = []

    def once(label: str, chat: dict[str, Any], send: Any) -> None:
        key = f"daily:{today.isoformat()}:{chat['conversation_id']}:{label}"
        if not david_store.claim(key):
            return
        try:
            send()
            posted.append(label)
        except Exception:
            logger.exception("Could not post %s", label)
            david_store.release(key)
            failed.append(label)

    for chat in david_store.registered_chats():
        off = chat.get("off") or []
        if today.weekday() == 0 and "monday-status" not in off:
            once("status", chat, lambda: _post_status(chat, built))
        if "due-reminders" in off:
            continue
        try:
            members = _chat_members(chat)
        except Exception:
            logger.exception("Could not read the chat's members, so reminders go out without tags")
            members = {}
        people = load_executives()
        listed = {person.plane_email for person in people}
        people += [Person(m["name"], "", email) for email, m in members.items() if email not in listed]
        for person, tickets in pick_reminders(roadmap, people, today):
            once(f"reminder:{person.name}", chat, lambda: _post_reminder(chat, members, person, tickets, today))
    return {"date": today.isoformat(), "posted": posted, "failed": failed}


def _sheet_chat(activity: dict[str, Any]) -> dict[str, Any] | None:
    site = str(activity.get("_site") or "")
    recipient = activity.get("recipient") or {}
    bot = {"id": recipient.get("id"), "name": recipient.get("name") or "David"}
    return {"service_url": str(activity.get("serviceUrl") or ""), "bot": bot, "site": site} if site else None


def _page(status: int, body: str, content_type: str, **headers: str) -> dict[str, Any]:
    # The address is the key to the sheet, so keep it out of caches, search engines and other sites' logs.
    private = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}
    return {
        "statusCode": status,
        "headers": {"Content-Type": content_type, "X-Content-Type-Options": "nosniff", **private, **headers},
        "body": body,
    }


def _handle_sheet(method: str, path: str, event: dict[str, Any]) -> dict[str, Any]:
    _, _, link_id, *rest = path.split("/")
    link = david_store.find_link(link_id) if link_id else None
    if link is None or "file" in link or rest not in ([], ["download"]) or (rest and method != "GET"):
        return _page(404, sheet_page.GONE, "text/html; charset=utf-8")
    if method == "GET" and not rest:
        nonce = secrets.token_urlsafe(16)
        rules = f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'"
        return _page(200, sheet_page.page(path, nonce), "text/html; charset=utf-8", **{"Content-Security-Policy": rules})
    try:
        tools = RoadmapTools(Person(**link["person"]), link["conversation_id"], "", link["chat"])
        if method == "GET":
            made = sheet.build(tools.roadmap, tools.sheet_tickets(**link["filters"]))
            name = f"DE roadmap {today_ist().isoformat()}.xlsx"
            kind = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            headers = {"Content-Disposition": f'attachment; filename="{name}"'}
            return {**_page(200, base64.b64encode(made).decode(), kind, **headers), "isBase64Encoded": True}
        if method != "POST":
            return _json(405, {"error": "Not allowed"})
        raw = event.get("body") or ""
        ops, left_out = sheet.read(tools.roadmap, base64.b64decode(raw) if event.get("isBase64Encoded") else raw.encode())
        return _post_sheet_plan(link, tools, ops, left_out)
    except PlaneError as exc:
        return _json(422, {"error": str(exc)})
    except Exception:
        logger.exception("Sheet request failed")
        return _json(500, {"error": "Something went wrong on my side. Check the chat before trying again."})


def _handle_file(method: str, path: str) -> dict[str, Any]:
    link = david_store.find_link(path.removeprefix("/file/"))
    if method != "GET" or link is None or "file" not in link:
        return _page(404, sheet_page.GONE, "text/html; charset=utf-8")
    made = link["file"]
    headers = {"Content-Disposition": f'attachment; filename="{files.file_name(made)}"'}
    body = base64.b64encode(files.build(made)).decode()
    return {**_page(200, body, files.KINDS[made["format"]][1], **headers), "isBase64Encoded": True}


def _post_sheet_plan(link: dict[str, Any], tools: RoadmapTools, ops: list, left_out: list[str]) -> dict[str, Any]:
    notes = "".join(f"\n- {literal(line)}" for line in left_out[:10])
    if len(left_out) > 10:
        notes += f"\n- and {len(left_out) - 10} more"
    if not ops:
        return _json(422, {"error": "I found nothing to change in that sheet." + notes.replace("\\", "")})
    tools.draft_from_sheet(ops)
    words = f"The Excel sheet {literal(link['person']['name'])} asked for came back with {count_of(len(ops), 'change')}. Shall I save them?"
    answer = tools.answer(words + (f"\n\n**Left out**{notes}" if notes else ""))
    chat = {**link["chat"], "conversation_id": link["conversation_id"]}
    _post(chat, text=answer.text, cards=answer.cards)
    record_message(link["conversation_id"], "David", answer.in_words, max_length=REMEMBERED)
    message = f"Done. I posted {count_of(len(ops), 'change')} in the chat. Say yes there to save them."
    return _json(200, {"message": message + (f"\nLeft out:{notes}".replace("\\", "") if notes else "")})


def _handle_run(headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    expected = (os.environ.get("DAVID_LAMBDA_AUTH_TOKEN") or "").strip()
    provided = headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not expected or not hmac.compare_digest(provided.encode(), expected.encode()):
        return _json(401, {"error": "Unauthorized"})
    try:
        # Posting has to be asked for: a bare call only previews.
        return _json(200, run_daily(dry_run=body.get("dry_run") is not False))
    except PlaneError as exc:
        return _json(502, {"error": str(exc)})


def _body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or "{}"
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw)
        parsed = json.loads(raw)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    if "_david_activity" in event:
        return _process_activity(event["_david_activity"])
    if event.get("_david_tick"):
        return run_due_schedules(context)
    if "_david_schedule" in event:
        return _run_schedule(event["_david_schedule"])
    if event.get("_david_daily"):
        result = run_daily()
        if result["failed"]:
            # Lambda retries a failed run; what was already posted is not posted again.
            raise RuntimeError(f"Could not post: {', '.join(result['failed'])}")
        return result

    http = (event.get("requestContext") or {}).get("http") or {}
    route = (str(http.get("method") or "GET").upper(), str(http.get("path") or "/").rstrip("/") or "/")
    headers = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}
    if route in (("GET", "/"), ("GET", "/health")):
        return _json(200, {"status": "ok", "bot": "David", "executives": len(load_executives())})
    if route == ("POST", "/teams/bot"):
        activity = _body(event)
        # Set here, never taken from the message: links to David's own pages start with it.
        activity["_site"] = f"https://{(event.get('requestContext') or {}).get('domainName') or headers.get('host', '')}"
        return _handle_webhook(headers, activity, context)
    if route == ("POST", "/run"):
        return _handle_run(headers, _body(event))
    if route[1].startswith("/file/"):
        return _handle_file(*route)
    if route[1].startswith("/sheet/"):
        return _handle_sheet(*route, event)
    return _json(404, {"error": "Not found"})
