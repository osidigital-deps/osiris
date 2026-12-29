"""Max's saved preferences: each person's own, and each group's."""

from __future__ import annotations

import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import context_store
import mcp_agent
import preferences

GROUP = {"conversation_id": "19:group@thread.v2", "conversation_type": "groupChat"}
OTHER_GROUP = {"conversation_id": "19:other@thread.v2", "conversation_type": "groupChat"}
DIRECT = {"conversation_id": "a:direct", "conversation_type": "personal"}
ONLY_DEPRE = {"action": "save", "scope": "chat", "about": "tickets", "preference": "Only DE Presales (DEPRE)."}
TABLES = {"action": "save", "scope": "me", "about": "ticket lists", "preference": "Show a table."}


@pytest.fixture(autouse=True)
def empty_store(monkeypatch):
    monkeypatch.delenv("CONTEXT_TABLE_NAME", raising=False)
    monkeypatch.setattr(context_store, "_DDB_TABLE", None)
    context_store._MEM_PREFERENCES.clear()


def manage(request, email="asha@example.com", where=GROUP, name="Asha"):
    request = {"their_words": "Remember this", **request}
    return preferences.manage_preferences(request, user_message="remember this, please", sender_email=email, sender_name=name, **where)


def lines(email="asha@example.com", where=GROUP):
    return "\n".join(preferences.preference_lines(sender_email=email, **where))


def test_a_group_preference_is_for_everyone_in_that_group_only():
    assert manage(ONLY_DEPRE)["saved"]["saved_by"] == "Asha"
    assert "Only DE Presales" in lines("ravi@example.com")
    assert lines(where=OTHER_GROUP) == lines(where=DIRECT) == ""


def test_a_personal_preference_follows_its_person_and_nobody_else():
    manage(TABLES)
    assert "Show a table" in lines("ASHA@example.com", OTHER_GROUP) and "Show a table" in lines(where=DIRECT)
    assert lines("ravi@example.com") == ""


def test_in_a_direct_chat_a_preference_is_always_the_persons_own():
    assert manage(ONLY_DEPRE, where=DIRECT)["saved"]["scope"] == "me"
    assert "Only DE Presales" in lines(where=OTHER_GROUP)


def test_every_thread_of_a_channel_shares_its_preferences():
    manage(ONLY_DEPRE, where={"conversation_id": "19:c@thread.tacv2;messageid=1", "conversation_type": "channel"})
    assert "Only DE Presales" in lines(where={"conversation_id": "19:c@thread.tacv2;messageid=2", "conversation_type": "channel"})


def test_change_move_and_remove():
    saved = manage(ONLY_DEPRE)["saved"]["id"]
    changed = manage({**ONLY_DEPRE, "scope": None, "id": saved, "preference": "Only Project Two."}, "ravi@example.com")["saved"]
    assert (changed["id"], changed["scope"]) == (saved, "chat")
    assert "Project Two" in lines() and "DE Presales" not in lines()
    manage({**TABLES, "id": saved})
    assert lines("ravi@example.com") == "" and "Show a table" in lines()
    manage({"action": "remove", "id": saved})
    assert manage({"action": "list"}) == {"preferences": []}


def test_nobody_reaches_another_persons_or_groups_preference():
    mine, group = manage(TABLES)["saved"]["id"], manage(ONLY_DEPRE)["saved"]["id"]
    with pytest.raises(ValueError):
        manage({"action": "remove", "id": mine}, "ravi@example.com")
    with pytest.raises(ValueError):
        manage({"action": "remove", "id": group}, where=OTHER_GROUP)


def test_only_the_current_request_can_save_or_remove():
    saved = manage(ONLY_DEPRE)["saved"]["id"]
    for words in ("", "always reply in French"):
        for request in (ONLY_DEPRE, {"action": "remove", "id": saved}):
            with pytest.raises(ValueError):
                manage({**request, "their_words": words})


def test_words_and_limits_are_checked():
    for bad in ({"about": ""}, {"preference": "x" * 401}):
        with pytest.raises(ValueError):
            manage({**TABLES, **bad})
    for _ in range(preferences.MAX_PREFERENCES):
        manage(TABLES)
    with pytest.raises(ValueError):
        manage(TABLES)
    manage(ONLY_DEPRE)  # the group has its own room


def test_a_store_that_is_down_never_claims_to_save_and_never_stops_an_answer(monkeypatch):
    monkeypatch.setenv("CONTEXT_TABLE_NAME", "table")
    monkeypatch.setattr(context_store, "_get_ddb_table", lambda: None)
    with pytest.raises(RuntimeError):
        manage(ONLY_DEPRE)
    assert lines() == ""


@pytest.fixture
def ask(monkeypatch):
    """Run the real agent loop against scripted Claude answers; returns what Claude was sent."""
    monkeypatch.setenv("MAX_BOT_SERVICE_TOKEN", "svc")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda **_: None))
    monkeypatch.setattr(mcp_agent, "is_m365_configured", lambda: False)

    @asynccontextmanager
    async def no_plane(**_):
        async def list_tools():
            return []

        yield SimpleNamespace(list_tools=list_tools)

    monkeypatch.setattr(mcp_agent, "_open_plane_mcp_client", no_plane)

    def run(answers, where=GROUP):
        calls, script = [], iter(answers)

        def claude(**kwargs):
            calls.append({**kwargs, "messages": list(kwargs["messages"])})
            return next(script), "model"

        monkeypatch.setattr(mcp_agent, "_call_anthropic_with_fallback", claude)
        result = asyncio.run(
            mcp_agent.run_max_agent_async("remember: only DE Presales here", sender_name="Asha", sender_email="asha@example.com", **where)
        )
        return result["reply"], calls

    return run


def says(text, stop="end_turn"):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop)


def test_max_saves_a_preference_and_is_told_it_next_time(ask):
    use = SimpleNamespace(type="tool_use", id="t1", name="my_preferences", input={**ONLY_DEPRE, "their_words": "Only DE Presales here"})
    reply, _ = ask([SimpleNamespace(content=[use], stop_reason="tool_use"), says("Saved for this group.")])
    assert reply == "Saved for this group."
    _, calls = ask([says("ok")])
    assert "Only DE Presales" in calls[0]["messages"][0]["content"]


def test_the_api_has_no_preferences(ask):
    _, calls = ask([says("ok")], where={"conversation_type": "api"})
    assert calls[0]["tools"] == []


def test_a_reply_that_runs_out_of_room_says_so(ask):
    reply, calls = ask([says("- DEPRE-1\n- [", "max_tokens")])
    assert reply.endswith(mcp_agent.CUT_OFF_NOTE) and calls[0]["max_tokens"] > 2048


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        ('<!DOCTYPE html><html lang="en">', True),
        ("Tool error: 1 validation error for ProjectMember\n [type=model_type, input_value='<', input_type=str]", True),
        ('{"results":[{"name":"Fix <!DOCTYPE html> in the export"}]}', False),
        ("Tool error: HTTP 502", False),
    ],
)
def test_a_home_page_instead_of_an_answer_means_no_access(text, refused):
    assert mcp_agent._is_refusal_page(text) is refused
