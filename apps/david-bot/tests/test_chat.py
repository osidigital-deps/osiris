import datetime as dt
import json
from types import SimpleNamespace as NS

import httpx
import pytest

import david_agent
import david_store
import lambda_handler as lh
import plane_client
import teams_messages
from executives import find_executive

BOT = {"id": "28:david", "name": "David"}
CHAT = "19:roadmap@thread.v2"
SAM, ASHA = "sam@corp.example", "asha@example.com"


def text(words):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=words)])


def call(name, **args):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", id=f"id-{name}", name=name, input=args)])


@pytest.fixture
def claude(monkeypatch):
    """Queue what Claude answers; `claude.asked` keeps the messages it was sent."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    state = NS(answers=[], asked=[])

    def fake(**kwargs):
        state.asked.append(list(kwargs["messages"]))
        return state.answers.pop(0), "model"

    monkeypatch.setattr(david_agent, "_call_anthropic_with_fallback", fake)
    return state


@pytest.fixture
def teams(monkeypatch):
    sent = []
    monkeypatch.setattr(teams_messages, "send_teams_activity", lambda url, conv, payload, *a, **k: sent.append(payload))
    monkeypatch.setattr(lh, "send_typing_indicator", lambda *a, **k: None)
    monkeypatch.setattr(lh, "get_teams_member_email", lambda activity, *a: activity["from"]["email"])
    monkeypatch.setattr(lh, "verify_bot_framework_jwt", lambda **k: {})
    for name in ("APP_ID", "APP_PASSWORD", "TENANT_ID"):
        monkeypatch.setenv(f"TEAMS_BOT_{name}", "test")
    return sent


@pytest.fixture
def goals(plane):
    plane.goal("g1", "3.1 ABM", lead="u2")
    for number in range(1, 6):
        plane.ticket(number, "g1", name=f"ABM: company {number}", target_date="2027-06-30", lead="u2")
    return plane


_ids = iter(range(1000))


def message(words, sender=SAM, group=True, mention=True, **extra):
    return {
        "type": "message", "id": f"m{next(_ids)}", "serviceUrl": "https://smba.trafficmanager.net/in/",
        "from": {"id": f"29:{sender}", "name": sender.split("@")[0], "email": sender}, "recipient": BOT,
        "conversation": {"id": CHAT, "conversationType": "groupChat" if group else "personal"},
        "text": f"<at>David</at> {words}" if mention else words,
        "entities": [{"type": "mention", "text": "<at>David</at>", "mentioned": BOT}] if mention else [], **extra,
    }  # fmt: skip


def post(activity):
    event = {"requestContext": {"http": {"method": "POST", "path": "/teams/bot"}}, "body": json.dumps(activity)}
    return json.loads(lh.handler(event)["body"])["status"]


def ask(words, person=SAM):
    return david_agent.run_david(find_executive(person), words, [], CHAT)


def card_text(answer):
    return answer.cards[-1]["text"]


# ── The conversation ──


def test_plan_needs_a_yes_in_a_later_message(goals, claude):
    draft = call("draft_schedule", goal="ABM", first_month="2027-07", per_month=2)
    claude.answers = [draft, call("apply_plan"), text("Here is a split.")]
    answer = ask("yes, plan them two a month")
    assert goals.writes == []
    assert "Proposed plan" in card_text(answer) and "Nothing is saved yet" in card_text(answer)
    assert answer.cards[-1]["content"]["actions"][0]["title"] == "Save this plan"

    claude.answers = [call("apply_plan"), text("Not yet.")]
    ask("yes but make it three")
    assert goals.writes == []

    claude.answers = [call("apply_plan"), text("Done.")]
    answer = ask("yes", ASHA)
    assert len(goals.writes) == 5 and answer.cards[-1]["content"]["fallbackText"] == "Saved"

    claude.answers = [call("apply_plan"), text("Nothing is waiting.")]
    ask("yes")
    assert len(goals.writes) == 5


def test_half_failed_plan_keeps_the_rest(goals, claude):
    claude.answers = [call("draft_plan", cancel_tickets=["1", "2"]), text("Drafted.")]
    ask("drop two")
    goals.fail_on = lambda m, p: lh.PlaneError("down") if m == "PATCH" and "/t2/" in p else None
    claude.answers = [call("apply_plan"), text("One is left.")]
    answer = ask("go ahead")
    assert "**Saved**\n- [DE27-1" in answer.text and "**Not saved**\n- [DE27-2" in answer.text
    goals.fail_on = None
    claude.answers = [call("apply_plan"), text("Done.")]
    ask("yes")
    assert goals.tickets["t2"]["state"] == "s-canc"


def test_at_most_three_changes_without_asking(goals, claude):
    claude.answers = [call("change_date", ticket=str(n), shift_days=7) for n in range(1, 5)] + [text("Moved.")]
    answer = ask("push them a week")
    assert len(goals.writes) == 3
    assert "30 Jun 2027 → 7 Jul 2027" in answer.in_words


def test_update_and_done(goals, claude):
    claude.answers = [call("add_update", ticket="1", update="Signed", done=True), text("Noted.")]
    answer = ask("the first ABM is signed")
    assert goals.tickets["t1"]["state"] == "s-done" and "Update saved" in answer.text


def test_figures_go_on_a_card_and_must_be_real(goals, claude):
    table = "| Goal | Open |\n|---|---|\n| ABM | 5 |"
    bars = {"type": "bars", "heading": "Open tickets", "items": [{"label": "ABM", "value": 77}]}
    good = {**bars, "items": [{"label": "ABM", "value": 5}]}
    claude.answers = [
        call("get_status"),
        text(table),
        call("show_visual", title="Open work", blocks=[bars]),
        call("show_visual", title="Open work", blocks=[good]),
        text("Five are open."),
    ]
    answer = ask("how much is open?")
    assert answer.text == "Five are open." and len(answer.cards) == 1
    assert "77" in claude.asked[-2][-1]["content"][0]["content"]
    assert "ABM 5" in answer.cards[0]["text"] or "ABM · 5" in answer.cards[0]["text"]


def test_preferences_belong_to_one_person(goals, claude):
    claude.answers = [call("my_preferences", action="save", about="status", preference="Two lines only"), text("Ok.")]
    ask("from now on two lines only")
    claude.answers = [text("Fine."), text("Fine.")]
    ask("status?")
    ask("status?", ASHA)
    assert "Two lines only" in claude.asked[-2][0]["content"]
    assert "Two lines only" not in claude.asked[-1][0]["content"]


def test_a_crash_still_reports_what_was_saved(goals, claude):
    claude.answers = [call("set_owner", ticket="1", person="Sam")]  # then the queue is empty and it raises
    answer = ask("give the first to Sam")
    assert "Something went wrong" in answer.text and "owner Asha K → Sam D" in answer.text


# ── Teams ──


def test_outsiders_and_other_chats_are_refused(goals, claude, teams):
    assert post(message("status", sender="other@example.com")) == "not_allowed"
    assert post(message("status", sender="other@example.com", group=False)) == "not_allowed"
    assert "executive team" in teams[-1]["text"]
    assert post(message("status")) == "chat_not_registered"
    post(message("private talk", mention=False))
    assert lh.get_recent_messages(CHAT) == []


def test_only_the_owner_sets_up_the_chat(goals, teams):
    assert post(message("set up this chat", sender=ASHA)) == "chat_not_registered"
    assert post(message("set up this chat")) == "chat_registered"
    assert post(message("status", sender=ASHA)) == "answered"
    assert teams[-1]["attachments"][0]["content"]["type"] == "AdaptiveCard"
    side_talk = message("I think ABM is slow", sender=ASHA, mention=False, attachments=_reply_html("I think ABM is slow"))
    assert post(side_talk) == "noted"
    assert "Where we stand" not in teams[-1].get("text", "")


def _reply_html(words):
    quote = '<blockquote itemtype="http://schema.skype.com/Reply" itemid="1"><strong>Asha K.</strong><p>@David set North to $2M</p></blockquote>'
    return [{"contentType": "text/html", "content": f"{quote}<p>{words}</p>"}]


def test_a_tag_on_a_reply_answers_the_quoted_message(goals, claude, teams):
    post(message("set up this chat"))
    reference = {"messagePreview": "set North to $2M", "messageSender": {"user": {"displayName": "Asha K."}}}
    for attachments in (_reply_html("David"), [{"contentType": "messageReference", "content": json.dumps(reference)}]):
        claude.answers = [text("Done.")]
        assert post(message("", attachments=attachments)) == "answered"
        prompt = claude.asked[-1][0]["content"]
        assert "replying to this message" in prompt and "Asha K." in prompt and "set North to $2M" in prompt
        assert david_agent.BARE_TAG in prompt


def test_a_bare_tag_answers_the_latest_message(goals, claude, teams):
    post(message("set up this chat"))
    assert post(message("", group=False)) == "help"
    post(message("North should be $2M", sender=ASHA, mention=False))
    claude.answers = [text("Done.")]
    assert post(message("")) == "answered"
    assert "North should be $2M" in claude.asked[-1][0]["content"]


def test_david_answers_when_his_tag_is_typed_as_plain_text(goals, claude, teams):
    post(message("set up this chat"))
    claude.answers = [text("Done.")]
    assert post(message("@David set North to $2M", sender=ASHA, mention=False)) == "answered"
    assert claude.asked[-1][0]["content"].endswith("\nset North to $2M")
    claude.answers = [text("NOT_FOR_ME")]
    assert post(message("mail me@david.com", mention=False)) == "noted"
    # A reply between two people that quotes "@David ..." is not for him.
    assert post(message("@David set North to $2M I agree", mention=False, attachments=_reply_html("I agree"))) == "noted"


@pytest.fixture
def only_owner_in_plane(monkeypatch):
    """Plane knows only Sam. CloudFront shows its refusals as the web app's page, with status 200."""
    answer = plane_client.httpx.request

    def request(method, url, *, headers, **kwargs):
        if headers["X-Api-Key"] != "sam@example.com":
            return httpx.Response(200, html="<!doctype html>")
        return answer(method, url, **kwargs)

    monkeypatch.setattr(plane_client, "resolve_plane_api_credential", lambda email: email)
    monkeypatch.setattr(plane_client.httpx, "request", request)


TABLE = """<p><span itemscope itemtype="http://schema.skype.com/Mention" itemid="0">David</span> save these</p>
<table><tbody><tr><td>&nbsp;</td><td><p>North</p></td><td>South</td></tr>
<tr><td>Field</td><td></td><td>$&nbsp;500</td></tr></tbody></table>"""


def test_a_table_keeps_its_rows_and_empty_cells(goals, claude, teams):
    claude.answers = [text("Kept.")]
    post(message("save these North South Field $ 500", attachments=[{"contentType": "text/html", "content": TABLE}]))
    assert claude.asked == []  # not the roadmap chat yet
    post(message("set up this chat"))
    post(message("save these North South Field $ 500", attachments=[{"contentType": "text/html", "content": TABLE}]))
    assert "save these\n(empty) | North | South\nField | (empty) | $ 500" in claude.asked[0][0]["content"]


def test_anyone_in_the_roadmap_chat_can_change_kept_facts(goals, claude, teams, only_owner_in_plane):
    post(message("set up this chat"))
    claude.answers = [call("keep_fact", title="Targets", text="North: 7"), text("Kept.")]
    post(message("remember this", sender="other@example.com"))
    [fact] = david_store.list_facts()
    claude.answers = [call("keep_fact", title="Targets", text="North: 8", id=fact["id"]), text("Updated.")]
    post(message("it is 8 now", sender="other@example.com"))
    assert [f["text"] for f in david_store.list_facts()] == ["North: 8"]
    claude.answers = [call("forget_fact", id=fact["id"]), text("Done.")]
    post(message("forget it", sender="other@example.com"))
    assert david_store.list_facts() == []


def test_sales_come_from_prism_only_with_a_key(goals, claude, teams, monkeypatch):
    asked = []

    def prism_answers(url, *, headers, json, **_):
        asked.append((headers["Authorization"], json["params"]))
        sales = '{"by_region": [{"name": "North", "won": {"deals": 1, "value": 70000}}]}'
        return httpx.Response(200, json={"result": {"content": [{"text": sales}]}}, request=httpx.Request("POST", url))

    monkeypatch.setattr("prism.httpx.post", prism_answers)
    claude.answers = [call("get_sales"), text("I can't see that.")]
    post(message("how are we against target?", group=False))
    assert asked == []

    monkeypatch.setenv("PRISM_API_KEY", "key")
    monkeypatch.setenv("PRISM_MCP_URL", "https://prism.test/mcp")
    claude.answers = [call("get_sales", year=2027), text("One deal is won in North.")]
    post(message("how are we against target?", group=False))
    assert asked == [("Bearer key", {"name": "get_practice_pipeline", "arguments": {"practice": "DE", "compare": False, "year": 2027}})]
    assert "70000" in claude.asked[-1][-1]["content"][0]["content"]


def test_kept_facts_reach_claude_and_its_cards(goals, claude, teams):
    david_store.save_fact("targets", "Targets", "North: $70,000, South: $50,000")
    claude.answers = [
        call("show_visual", title="Targets", blocks=[{"type": "bars", "format": "usd", "items": [{"label": "North", "value": 70000}, {"label": "South", "value": 50000}]}]),
        text("North is the target."),
    ]
    post(message("what is the target?", group=False))
    assert "North: $70,000" in claude.asked[0][0]["content"]
    assert teams[-1]["attachments"]


@pytest.mark.parametrize("sender", ["other@example.com", ""])
def test_anyone_in_the_roadmap_chat_can_ask_and_change(goals, claude, teams, only_owner_in_plane, sender):
    post(message("set up this chat"))
    assert post(message("status", sender=sender)) == "answered"
    assert teams[-1]["attachments"]
    claude.answers = [call("change_date", ticket="1", shift_days=7), text("Moved.")]
    post(message("push the first a week", sender=sender))
    assert len(goals.writes) == 1

    claude.answers = [call("draft_plan", cancel_tickets=["1"]), text("Drafted.")]
    post(message("drop the first", sender=sender))
    save = teams[-1]["attachments"][-1]["content"]["actions"][0]["data"]
    post(message("Yes, save this plan", mention=False, value=save, sender=sender))
    assert len(goals.writes) == 2


def test_saved_tickets_show_at_once_on_a_card_that_opens(goals, claude):
    tickets = [{"goal": "Fresh", "name": f"Fresh task {n}", "due_date": "2027-03-01"} for n in range(12)]
    claude.answers = [call("draft_plan", new_goals=[{"name": "Fresh"}], new_tickets=tickets), text("Drafted.")]
    ask("plan it")
    claude.answers = [call("get_status"), call("apply_plan"), call("show_tickets"), text("Here they are.")]
    answer = ask("yes")
    shown = next(c["content"] for c in answer.cards if "Roadmap tickets" in c["text"])
    words = json.dumps(shown)
    assert all(f"Fresh task {n}" in words for n in range(12)) and "1 Mar 2027" in words
    groups = [b["id"] for b in shown["body"] if str(b.get("id", "")).startswith("goal_")]
    expand = next(a for a in shown["actions"] if a["title"] == "Expand all")
    opened = {t["elementId"] for t in expand["targetElements"] if t["isVisible"]}
    assert groups and set(groups) <= opened


def test_tickets_can_be_grouped_by_region_owner_or_month(goals, claude):
    goals.ticket(6, "g1", name="ABM: South India 1", target_date="2027-03-01", lead="u1", assignees=["u1"])
    goals.ticket(7, "g1", name="ABM: India 2")
    goals.ticket(8, "g1", name="ABM: Indiana 3")

    def shown(**how):
        claude.answers = [call("show_tickets", **how), text("Here.")]
        return ask("breakdown").cards[0]

    card = shown(group_by="words", words=["India", "South India"], words_are="Region")
    assert card["text"].splitlines()[1:] == ["- India: 1 ticket", "- South India: 1 ticket", "- Everything else: 6 tickets"]
    assert "tickets by region" in card["text"] and "1 Mar 2027" in json.dumps(card["content"]) and "No dates yet" in json.dumps(card["content"])
    assert [line.split(":")[0] for line in shown(group_by="month")["text"].splitlines()[1:]] == ["- March 2027", "- June 2027", "- No date yet"]
    assert "- No owner yet: " in shown(group_by="owner")["text"]


def test_two_people_can_plan_at_once(goals, claude):
    def plan(person, ticket):
        claude.answers = [call("draft_plan", ticket_changes=[{"ticket": ticket, "due_date": "2027-09-09"}]), text("Drafted.")]
        return ask("move it", person).cards[-1]["content"]["actions"][0]["data"]["plan_id"]

    def yes(person, **which):
        claude.answers = [call("apply_plan", **which), text("Done.")]
        ask("yes", person)
        return {key for key, t in goals.tickets.items() if t["target_date"] == "2027-09-09"}

    plan(SAM, "DE27-1")
    plan(ASHA, "DE27-2")
    assert yes(SAM) == {"t1"}  # his own, though hers is newer
    assert yes(SAM) == {"t1", "t2"}  # only hers is left, so a yes means that one

    # Their own plan is from yesterday: a bare yes could mean either, so nothing is saved.
    plan(SAM, "DE27-3")
    hers = plan(ASHA, "DE27-4")
    for (pk, _), item in david_store._memory.items():
        if pk == david_store.PLANS_PK and "DE27-3" in item["value"]:
            item["value"] = json.dumps({**json.loads(item["value"]), "drafted": json.loads(item["value"])["drafted"] - 86400})
    assert yes(SAM) == {"t1", "t2"}
    assert "Several plans" in claude.asked[-1][-1]["content"][0]["content"]
    assert yes(SAM, plan_id=hers) == {"t1", "t2", "t4"}


def test_an_explanation_with_figures_is_sent_as_written(goals, claude):
    words = "**What it is for**\nAgree who to approach.\n**By region**\n- North: 14\n- South: 4\n- East: 2\n- West: 2\n- Mid: 2"
    claude.answers = [text(words)]
    assert ask("elaborate on the first ticket").text == words


def test_an_untagged_answer_to_david_counts_and_side_talk_does_not(goals, claude, teams):
    post(message("set up this chat"))
    claude.answers = [call("draft_plan", cancel_tickets=["1"]), text("x" * 2500 + " Shall I save it?")]
    post(message("drop the first"))
    sent = len(teams)
    claude.answers = [text("NOT_FOR_ME")]
    assert post(message("lunch at one?", sender=ASHA, mention=False)) == "noted" and len(teams) == sent
    # After a few messages between people, Claude isn't even asked.
    claude.answers = [text("NOT_FOR_ME")] * 3
    for words in ("one is fine", "where?", "downstairs", "sure"):
        assert post(message(words, mention=False)) == "noted" and len(teams) == sent and goals.writes == []
    assert claude.answers == []

    claude.answers = [text("Still waiting for your yes.")]
    post(message("what is waiting?"))
    claude.answers = [call("apply_plan"), text("Saved.")]
    assert post(message("sure, go ahead", sender=ASHA, mention=False)) == "answered"
    assert len(goals.writes) == 1 and "Shall I save it?" in claude.asked[-1][0]["content"]
    tagged = {"type": "mention", "text": "<at>Asha</at>", "mentioned": {"id": "29:asha"}}
    assert post(message("<at>Asha</at> can you check?", mention=False, entities=[tagged])) == "noted"
    # Buttons aside, leaving the chat always needs a tag.
    claude.answers = [text("NOT_FOR_ME")]
    post(message("status"))
    assert post(message("leave this chat", mention=False)) == "noted" and david_store.is_registered(CHAT)


def test_status_of_an_empty_roadmap(goals, teams):
    goals.goals.clear(), goals.tickets.clear(), goals.links.clear()
    post(message("status", group=False, mention=False))
    assert "No goals yet" in json.dumps(teams[-1]["attachments"][0]["content"])


def test_same_message_twice_is_answered_once(goals, teams):
    activity = message("status", group=False, mention=False)
    assert post(activity) == "answered"
    assert post(activity) == "duplicate"
    assert len(teams) == 1


def test_save_button_saves_only_its_own_plan(goals, claude, teams):
    post(message("set up this chat"))

    def drafted(ticket):
        claude.answers = [call("draft_plan", cancel_tickets=[ticket]), text("Drafted.")]
        post(message(f"drop {ticket}"))
        return teams[-1]["attachments"][-1]["content"]["actions"][0]["data"]

    old, new = drafted("1"), drafted("2")
    post(message("Yes, save this plan", mention=False, value=old))
    assert goals.writes == [] and "no longer waiting" in teams[-1]["text"]
    post(message("Yes, save this plan", mention=False, value=new, sender=ASHA))
    assert len(goals.writes) == 1 and "saved for Asha" in teams[-1]["text"]


def test_refused_card_is_sent_as_text(goals, teams, monkeypatch):
    sent = []

    def send(url, conv, payload, *a, **k):
        if payload.get("attachments"):
            raise httpx.HTTPStatusError("no", request=httpx.Request("POST", url), response=httpx.Response(400))
        sent.append(payload)

    monkeypatch.setattr(teams_messages, "send_teams_activity", send)
    post(message("status", group=False, mention=False))
    assert "DE Growth Roadmap: 1 on track" in sent[0]["text"]


# ── The schedule ──

MONDAY = dt.date(2027, 1, 4)


@pytest.fixture
def chat(teams, monkeypatch):
    david_store.register_chat({"conversation_id": CHAT, "service_url": "https://smba.trafficmanager.net/in/", "bot": BOT})
    monkeypatch.setattr(lh, "_chat_members", lambda chat: {ASHA: {"id": "29:b", "name": "Asha K"}})


def test_monday_posts_status_and_tags_owners_once(goals, chat, teams):
    goals.tickets["t1"]["target_date"] = "2027-01-01"
    assert lh.run_daily(today=MONDAY)["posted"] == ["status", "reminder:Asha"]
    assert teams[1]["entities"][0]["mentioned"]["id"] == "29:b" and "<at>Asha K</at>" in teams[1]["text"]
    assert lh.run_daily(today=MONDAY)["posted"] == []
    assert len(teams) == 2


def test_owners_in_the_chat_are_reminded_without_being_listed(goals, chat, teams, monkeypatch):
    goals.tickets["t1"]["target_date"] = "2027-01-01"
    monkeypatch.setenv("DAVID_EXECUTIVES", json.dumps([{"name": "Sam", "teams_email": SAM, "plane_email": "sam@example.com"}]))
    assert lh.run_daily(today=MONDAY)["posted"] == ["status", "reminder:Asha K"]


def test_failed_post_is_released_for_the_retry(goals, chat, teams, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("Teams is down")

    with monkeypatch.context() as patch:
        patch.setattr(teams_messages, "send_teams_activity", broken)
        assert lh.run_daily(today=MONDAY)["failed"] == ["status"]
    assert lh.run_daily(today=MONDAY)["posted"] == ["status"]


def test_run_route_needs_the_token_and_previews_by_default(goals, chat, teams, monkeypatch):
    monkeypatch.setenv("DAVID_LAMBDA_AUTH_TOKEN", "secret")
    event = {"requestContext": {"http": {"method": "POST", "path": "/run"}}, "body": "{}"}
    assert lh.handler(event)["statusCode"] == 401
    result = lh.handler({**event, "headers": {"Authorization": "Bearer secret"}})
    assert "DE Growth Roadmap" in json.loads(result["body"])["status"] and teams == []
