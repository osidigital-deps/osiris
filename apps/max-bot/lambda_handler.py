"""AWS Lambda entrypoint for Max (Microsoft Teams Bot + Token-Authenticated Agent API).

Routes (via Lambda Function URL or API Gateway HTTP API v2):
  - GET  /health    -> Health check
  - POST /agent     -> Token-authenticated direct LLM + Plane MCP invocation (Authorization: Bearer <MAX_LAMBDA_AUTH_TOKEN>)
  - POST /teams/bot -> Microsoft Teams Bot Framework webhook (validates Bot Framework JWT, buffers group chat context,
                       and dispatches async self-invocation so Claude + Plane MCP never hits Teams' 15s timeout)
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import os
import re
from typing import Any

from context_store import (
    disable_digest_subscription,
    disable_weekly_digest_subscription,
    get_recent_messages,
    merge_chat_context,
    record_message,
    save_digest_subscription,
    save_weekly_digest_subscription,
)
from daily_digest import (
    fetch_due_work_items,
    format_digest_adaptive_card,
    format_digest_markdown,
    format_digest_summary,
    run_scheduled_digests,
)
from m365_connector import is_m365_configured, is_m365_owner
from mcp_agent import run_max_agent
from presales_digest import generate_presales_weekly_digest, run_scheduled_weekly_digests
from teams_auth import (
    TeamsAuthError,
    extract_quoted_context,
    fetch_recent_graph_messages,
    get_teams_member_email,
    send_teams_card_reply,
    send_teams_reply,
    send_typing_indicator,
    strip_html,
    verify_bot_framework_jwt,
)

logger = logging.getLogger("max_bot")
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def _json_response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def _header(headers: dict[str, Any], name: str) -> str:
    target = name.lower()
    for k, v in (headers or {}).items():
        if str(k).lower() == target:
            return str(v or "")
    return ""


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded") and isinstance(raw, str):
        raw = base64.b64decode(raw).decode("utf-8", errors="replace")
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _strip_bot_mention(text: str, activity: dict[str, Any]) -> str:
    """Remove <at>Max</at> mentions from incoming Teams message text."""
    cleaned = text or ""
    recipient_id = str((activity.get("recipient") or {}).get("id") or "")
    for entity in activity.get("entities") or []:
        if not isinstance(entity, dict) or entity.get("type") != "mention":
            continue
        mentioned_id = str((entity.get("mentioned") or {}).get("id") or "")
        mention_text = str(entity.get("text") or "")
        if mention_text and (not recipient_id or mentioned_id == recipient_id):
            cleaned = cleaned.replace(mention_text, "")
    cleaned = re.sub(r"<at>.*?</at>", "", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip()


def _bot_was_mentioned(activity: dict[str, Any]) -> bool:
    recipient = activity.get("recipient") or {}
    recipient_id = str(recipient.get("id") or "").lower()
    recipient_name = str(recipient.get("name") or "max").lower()

    for entity in activity.get("entities") or []:
        if not isinstance(entity, dict) or entity.get("type") != "mention":
            continue
        mentioned = entity.get("mentioned") or {}
        if recipient_id and str(mentioned.get("id") or "").lower() == recipient_id:
            return True
        m_name = str(mentioned.get("name") or "").lower()
        if m_name and m_name == recipient_name:
            return True

    raw_text = str(activity.get("text") or "").lower()
    if f"<at>{recipient_name}</at>" in raw_text:
        return True
    return False


def _handle_agent_endpoint(headers: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Token-authenticated direct invocation of Max (Anthropic Claude + Plane MCP)."""
    expected_token = (os.environ.get("MAX_LAMBDA_AUTH_TOKEN") or "").strip()
    if not expected_token:
        return _json_response(503, {"error": "MAX_LAMBDA_AUTH_TOKEN is not configured"})

    auth_header = _header(headers, "authorization")
    provided = ""
    if auth_header.lower().startswith("bearer "):
        provided = auth_header.split(" ", 1)[1].strip()
    elif _header(headers, "x-max-token"):
        provided = _header(headers, "x-max-token").strip()

    if not provided or not hmac.compare_digest(provided, expected_token):
        return _json_response(401, {"error": "Unauthorized"})

    message = str(body.get("message") or body.get("prompt") or "").strip()
    if not message:
        return _json_response(400, {"error": "message is required"})

    chat_history = body.get("chat_history") if isinstance(body.get("chat_history"), list) else []
    try:
        result = run_max_agent(
            user_message=message,
            chat_history=chat_history,
            sender_name=str(body.get("sender_name") or ""),
            sender_email=str(body.get("sender_email") or ""),
            conversation_type=str(body.get("conversation_type") or "api"),
            workspace_slug=str(body.get("workspace_slug") or ""),
        )
    except PermissionError as exc:
        return _json_response(403, {"error": str(exc)})
    return _json_response(200, result)


def _maybe_handle_digest_command(
    activity: dict[str, Any],
    user_message: str,
    sender_email: str,
    app_id: str,
    app_password: str,
    tenant_id: str,
) -> bool:
    """Handle fast deterministic daily-digest management commands in Teams chats."""
    lower = re.sub(r"\s+", " ", (user_message or "").strip().lower())
    conv = activity.get("conversation") or {}
    conv_id = str(conv.get("id") or "")
    conv_name = str(conv.get("name") or "")
    service_url = str(activity.get("serviceUrl") or "")
    recipient = activity.get("recipient") or {}
    bot_id = str(recipient.get("id") or f"28:{app_id}")
    bot_name = str(recipient.get("name") or "Max")

    # 0a. Enable Presales Weekly Digest (strictly restricted to Srikanth)
    if re.search(
        r"\b(enable|turn on|start|subscribe)\b.*\b(presales\s+weekly\s+(?:digest|update)|weekly\s+presales\s+(?:digest|update)|presales\s+digest)\b",
        lower,
    ):
        if not is_m365_owner(sender_email):
            send_teams_reply(
                activity,
                "Only Srikanth can enable or disable scheduled Presales Weekly Digests for a chat.",
                app_id,
                app_password,
                tenant_id,
            )
            return True
        greet_match = re.search(r"\bfor\s+([A-Za-z][A-Za-z\s]{1,40})$", user_message.strip(), flags=re.I)
        greeting = f"Hi {greet_match.group(1).strip()}," if greet_match else ""
        save_weekly_digest_subscription(
            conversation_id=conv_id,
            service_url=service_url,
            tenant_id=tenant_id,
            bot_id=bot_id,
            bot_name=bot_name,
            conversation_name=conv_name,
            owner_email=sender_email,
            greeting=greeting,
            days=7,
            enabled=True,
        )
        greet_note = f"\n- **Greeting:** `{greeting}`" if greeting else ""
        send_teams_reply(
            activity,
            "Presales Weekly Digest is now **enabled** for this chat.\n\n"
            "- **Schedule:** Every **Thursday at 6:00 PM IST**\n"
            "- **Sources:** Osiris (Plane) + Read-only Outlook, Teams, Calendar, and OneCRM (executive summary only)"
            f"{greet_note}\n"
            "- Say `@Max presales weekly digest` anytime for an instant update, or `@Max disable presales weekly digest` to turn it off.",
            app_id,
            app_password,
            tenant_id,
        )
        return True

    # 0b. Disable Presales Weekly Digest (strictly restricted to Srikanth)
    if re.search(
        r"\b(disable|turn off|stop|unsubscribe)\b.*\b(presales\s+weekly\s+(?:digest|update)|weekly\s+presales\s+(?:digest|update)|presales\s+digest)\b",
        lower,
    ):
        if not is_m365_owner(sender_email):
            send_teams_reply(
                activity,
                "Only Srikanth can enable or disable scheduled Presales Weekly Digests for a chat.",
                app_id,
                app_password,
                tenant_id,
            )
            return True
        disable_weekly_digest_subscription(conv_id)
        send_teams_reply(
            activity,
            "Scheduled Presales Weekly Digests have been **disabled** for this chat. "
            "Say `@Max enable presales weekly digest` anytime to turn them back on.",
            app_id,
            app_password,
            tenant_id,
        )
        return True

    # 0c. On-demand Presales Weekly Digest ("@Max presales weekly digest", "@Max presales update", etc.)
    if re.search(
        r"\b(presales\s+weekly\s+(?:digest|update)|weekly\s+presales\s+(?:digest|update)|presales\s+(?:digest|update))\b",
        lower,
    ):
        days_match = re.search(r"\b(?:last|past)\s+(\d{1,2})\s+days?\b", lower)
        days = max(1, min(int(days_match.group(1)), 21)) if days_match else 7
        greet_match = re.search(r"\bfor\s+([A-Za-z][A-Za-z\s]{1,35})(?:\s+last\s+\d+\s+days?)?$", user_message.strip(), flags=re.I)
        greeting = ""
        if greet_match:
            cand = greet_match.group(1).strip()
            if cand.lower() not in ("this week", "last week", "presales", "the week"):
                greeting = f"Hi {cand},"
        conv_type = str(conv.get("conversationType") or "personal").strip().lower()
        is_public_forum = conv_type in ("groupchat", "channel")
        try:
            digest = generate_presales_weekly_digest(
                days=days,
                greeting=greeting,
                redact_financials=is_public_forum,
            )
            reply = digest["markdown"]
        except Exception as exc:
            logger.exception("Presales weekly digest generation failed")
            reply = f"Sorry, I couldn't build the Presales Weekly Digest right now: `{exc}`"
        send_teams_reply(activity, reply, app_id, app_password, tenant_id)
        return True

    # 1. Enable daily digest (e.g. "@Max enable daily digest" or "@Max enable daily digest for DEPRE, DE27")
    if re.search(r"\b(enable|turn on|start|subscribe)\b.*\b(daily\s+digest|digest|daily\s+reminders?)\b", lower):
        proj_match = re.search(r"\b(?:for|projects?)\s+([A-Za-z0-9_,\s-]+)$", user_message.strip(), flags=re.I)
        proj_idents: list[str] = []
        if proj_match:
            proj_idents = [
                tok.strip().upper()
                for tok in re.split(r"[,\s]+", proj_match.group(1))
                if tok.strip() and tok.strip().lower() not in ("and", "project", "projects")
            ]
        save_digest_subscription(
            conversation_id=conv_id,
            service_url=service_url,
            tenant_id=tenant_id,
            bot_id=bot_id,
            bot_name=bot_name,
            conversation_name=conv_name,
            owner_email=sender_email,
            project_identifiers=proj_idents,
            enabled=True,
        )
        scope_note = f" (projects: {', '.join(proj_idents)})" if proj_idents else " (all accessible projects)"
        send_teams_reply(
            activity,
            f"Daily Osiris deadline digests are now **enabled** for this chat{scope_note}.\n\n"
            "- **Schedule:** Every day at **9:00 AM IST** and **4:00 PM IST**\n"
            "- **Includes:** Overdue, Due Today, and Due Tomorrow open tickets\n"
            "- Type `@Max digest now` anytime for an instant check-in, or `@Max disable daily digest` to turn it off.",
            app_id,
            app_password,
            tenant_id,
        )
        return True

    # 2. Disable daily digest
    if re.search(r"\b(disable|turn off|stop|unsubscribe)\b.*\b(daily\s+digest|digest|daily\s+reminders?)\b", lower):
        disable_digest_subscription(conv_id)
        send_teams_reply(
            activity,
            "Daily Osiris deadline digests have been **disabled** for this chat. "
            "Say `@Max enable daily digest` anytime to turn them back on.",
            app_id,
            app_password,
            tenant_id,
        )
        return True

    # 3. Immediate on-demand digest ("@Max digest now" / "@Max run daily digest")
    if re.search(r"\b(digest\s+now|run\s+(?:daily\s+)?digest|send\s+(?:daily\s+)?digest)\b", lower):
        try:
            digest = fetch_due_work_items(owner_email=sender_email)
            card = format_digest_adaptive_card(digest, slot="manual")
            if len(json.dumps(card).encode("utf-8")) <= 26000:
                send_teams_card_reply(
                    activity,
                    card,
                    format_digest_summary(digest, slot="manual"),
                    app_id,
                    app_password,
                    tenant_id,
                )
                return True
            reply = format_digest_markdown(digest, slot="manual")
        except Exception as exc:
            reply = f"Sorry, I couldn't build the deadline digest right now: `{exc}`"
        send_teams_reply(activity, reply, app_id, app_password, tenant_id)
        return True

    return False


def _handle_digest_endpoint(headers: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Token-authenticated endpoint to trigger or preview scheduled digests (`POST /digest/run`)."""
    expected_token = (os.environ.get("MAX_LAMBDA_AUTH_TOKEN") or "").strip()
    if not expected_token:
        return _json_response(503, {"error": "MAX_LAMBDA_AUTH_TOKEN is not configured"})

    auth_header = _header(headers, "authorization")
    provided = auth_header.split(" ", 1)[1].strip() if auth_header.lower().startswith("bearer ") else ""
    if not provided or not hmac.compare_digest(provided, expected_token):
        return _json_response(401, {"error": "Unauthorized"})

    slot = str(body.get("slot") or "manual").strip().lower()
    dry_run = bool(body.get("dry_run", False))
    target_conv = str(body.get("conversation_id") or "").strip()
    result = run_scheduled_digests(slot=slot, dry_run=dry_run, target_conversation_id=target_conv)
    return _json_response(200, result)


def _handle_weekly_digest_endpoint(headers: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Token-authenticated endpoint to trigger or preview the Presales Weekly Digest (`POST /digest/weekly`)."""
    expected_token = (os.environ.get("MAX_LAMBDA_AUTH_TOKEN") or "").strip()
    if not expected_token:
        return _json_response(503, {"error": "MAX_LAMBDA_AUTH_TOKEN is not configured"})

    auth_header = _header(headers, "authorization")
    provided = auth_header.split(" ", 1)[1].strip() if auth_header.lower().startswith("bearer ") else ""
    if not provided or not hmac.compare_digest(provided, expected_token):
        return _json_response(401, {"error": "Unauthorized"})

    dry_run = bool(body.get("dry_run", False))
    days = int(body.get("days") or 7)
    target_conv = str(body.get("conversation_id") or "").strip()
    greeting = str(body.get("greeting") or "").strip()
    result = run_scheduled_weekly_digests(
        dry_run=dry_run,
        days=days,
        target_conversation_id=target_conv,
        greeting=greeting,
    )
    return _json_response(200, result)


def _process_teams_activity_async(activity: dict[str, Any]) -> dict[str, Any]:
    """Run inside the async Lambda self-invocation so Teams never times out."""
    app_id = (os.environ.get("TEAMS_BOT_APP_ID") or "").strip()
    app_password = (os.environ.get("TEAMS_BOT_APP_PASSWORD") or "").strip()
    tenant_id = (os.environ.get("TEAMS_BOT_TENANT_ID") or "").strip()

    conv = activity.get("conversation") or {}
    conv_id = str(conv.get("id") or "")
    conv_type = str(conv.get("conversationType") or "personal")
    sender_obj = activity.get("from") or {}
    sender_name = str(sender_obj.get("name") or "Team Member")
    raw_html_text = str(activity.get("text") or "")
    user_message = strip_html(_strip_bot_mention(raw_html_text, activity)) or strip_html(raw_html_text)

    if not user_message:
        send_teams_reply(
            activity,
            "Hi! Ask me anything about Osiris or say **create a ticket for this** after a group discussion and I will capture the full context into a Plane ticket.",
            app_id,
            app_password,
            tenant_id,
        )
        return {"status": "empty_help_sent"}

    send_typing_indicator(activity, app_id, app_password, tenant_id)

    # Resolve the requester's verified corporate email from Teams Bot Framework
    sender_email = get_teams_member_email(activity, app_id, app_password, tenant_id)

    # Fast deterministic commands for enabling/disabling/running scheduled 9AM & 4PM digests
    if _maybe_handle_digest_command(activity, user_message, sender_email, app_id, app_password, tenant_id):
        return {"status": "digest_command_handled"}

    # Gather full discussion context: Microsoft Graph (RSC) + rolling DynamoDB buffer + quoted reply
    graph_history = fetch_recent_graph_messages(activity, app_id, app_password, tenant_id, limit=25)
    buffered_history = get_recent_messages(conv_id, limit=25)
    quoted_text = extract_quoted_context(activity)
    merged_history = merge_chat_context(graph_history, buffered_history, quoted_text=quoted_text, limit=28)

    # Record current user message in rolling buffer for future follow-ups
    record_message(conv_id, sender_name, user_message, message_id=str(activity.get("id") or ""))

    try:
        result = run_max_agent(
            user_message=user_message,
            chat_history=merged_history,
            sender_name=sender_name,
            sender_email=sender_email,
            conversation_type=conv_type,
            conversation_id=conv_id,
        )
        reply_text = result["reply"]
    except PermissionError as exc:
        reply_text = str(exc)
    except Exception as exc:
        logger.exception("Max agent execution failed")
        reply_text = f"Sorry, I hit an error while working on that in Osiris: `{exc}`"

    record_message(conv_id, "Max", reply_text[:1500])
    send_teams_reply(activity, reply_text, app_id, app_password, tenant_id)
    return {"status": "replied"}


def _dispatch_async_teams_worker(activity: dict[str, Any], context: Any) -> bool:
    """Invoke this same Lambda asynchronously (Event) so Teams webhook responds in <300ms."""
    fn_name = getattr(context, "function_name", None) or (os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or "").strip()
    if not fn_name or os.environ.get("MAX_SYNC_TEAMS") == "1":
        return False
    try:
        import boto3

        region = (os.environ.get("AWS_REGION") or "ap-south-1").strip()
        lam = boto3.client("lambda", region_name=region)
        lam.invoke(
            FunctionName=fn_name,
            InvocationType="Event",
            Payload=json.dumps({"_max_async_activity": activity}).encode("utf-8"),
        )
        return True
    except Exception as exc:
        logger.warning("Async Lambda self-invoke failed, running synchronously: %s", exc)
        return False


def _handle_teams_webhook(headers: dict[str, Any], activity: dict[str, Any], context: Any) -> dict[str, Any]:
    app_id = (os.environ.get("TEAMS_BOT_APP_ID") or "").strip()
    app_password = (os.environ.get("TEAMS_BOT_APP_PASSWORD") or "").strip()
    tenant_id = (os.environ.get("TEAMS_BOT_TENANT_ID") or "").strip()

    if not app_id or not app_password:
        return _json_response(503, {"error": "Teams bot credentials are not configured"})

    activity_tenant = str(((activity.get("channelData") or {}).get("tenant") or {}).get("id") or "")
    try:
        verify_bot_framework_jwt(
            auth_header=_header(headers, "authorization"),
            app_id=app_id,
            expected_tenant_id=tenant_id,
            activity_tenant_id=activity_tenant,
        )
    except TeamsAuthError as exc:
        return _json_response(401, {"error": str(exc)})

    act_type = str(activity.get("type") or "").lower()

    if act_type == "conversationupdate":
        recipient_id = str((activity.get("recipient") or {}).get("id") or "")
        added = activity.get("membersAdded") or []
        bot_added = any(str(m.get("id") or "") == recipient_id for m in added if isinstance(m, dict))
        if bot_added:
            try:
                send_teams_reply(
                    activity,
                    "Hi! I'm **Max**, your AI assistant for **Osiris** (Plane). "
                    "In 1:1 chat, message me directly. In group chats or Team channels, mention **@Max** "
                    "(for example: `@Max create a ticket for this and assign it to Srikanth`) and I'll read the discussion context and handle it in Osiris!",
                    app_id,
                    app_password,
                    tenant_id,
                )
            except Exception as exc:
                logger.warning("Welcome message skipped: %s", exc)
        return _json_response(200, {"status": "ok"})

    if act_type != "message":
        return _json_response(200, {"status": "ignored", "type": act_type})

    conv = activity.get("conversation") or {}
    conv_id = str(conv.get("id") or "")
    conv_type = str(conv.get("conversationType") or "personal").lower()
    sender_name = str((activity.get("from") or {}).get("name") or "Team Member")
    raw_text = strip_html(str(activity.get("text") or ""))

    # In group chats / channels: if RSC delivers non-mentioned messages, passively record them into context without replying!
    if conv_type in ("groupchat", "channel") and not _bot_was_mentioned(activity):
        if raw_text:
            record_message(conv_id, sender_name, raw_text, message_id=str(activity.get("id") or ""))
        return _json_response(200, {"status": "context_buffered"})

    # Active request for Max: dispatch async Lambda worker so Teams gets immediate 200 OK
    if _dispatch_async_teams_worker(activity, context):
        return _json_response(200, {"status": "accepted"})

    _process_teams_activity_async(activity)
    return _json_response(200, {"status": "ok"})


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for Function URL, EventBridge schedules, and async self-invocation."""
    # 1. Async self-invocation payload
    if isinstance(event, dict) and "_max_async_activity" in event:
        return _process_teams_activity_async(event["_max_async_activity"])

    # 2a. Scheduled EventBridge Presales Weekly Digest trigger (Thursday 6:00 PM IST)
    if isinstance(event, dict) and event.get("_max_weekly_digest"):
        days = int(event.get("days") or 7)
        return run_scheduled_weekly_digests(dry_run=False, days=days)

    # 2b. Scheduled EventBridge daily digest trigger (9:00 AM IST & 4:00 PM IST)
    if isinstance(event, dict) and ("_max_digest_slot" in event or event.get("source") == "aws.events"):
        slot = str(event.get("_max_digest_slot") or "morning").strip().lower()
        return run_scheduled_digests(slot=slot, dry_run=False)

    http = (event.get("requestContext") or {}).get("http") or {}
    method = str(http.get("method") or event.get("httpMethod") or "GET").upper()
    path = str(http.get("path") or event.get("rawPath") or event.get("path") or "/").rstrip("/") or "/"
    headers = event.get("headers") or {}

    if method == "GET" and path in ("/", "/health"):
        return _json_response(
            200,
            {
                "status": "ok",
                "bot": "Max",
                "mcp_mode": "http" if (os.environ.get("PLANE_MCP_URL") or "").strip() else "in-process",
                "workspace": os.environ.get("PLANE_WORKSPACE_SLUG", "de-presales"),
                "m365_connector_configured": is_m365_configured(),
            },
        )

    if method == "POST" and path == "/agent":
        return _handle_agent_endpoint(headers, _parse_body(event))

    if method == "POST" and path == "/digest/run":
        return _handle_digest_endpoint(headers, _parse_body(event))

    if method == "POST" and path == "/digest/weekly":
        return _handle_weekly_digest_endpoint(headers, _parse_body(event))

    if method == "POST" and path in ("/", "/teams/bot", "/api/teams/bot"):
        return _handle_teams_webhook(headers, _parse_body(event), context)

    return _json_response(404, {"error": f"Not found: {method} {path}"})
