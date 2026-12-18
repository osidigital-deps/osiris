"""Unit tests for Max AWS Lambda (Teams webhook, bearer-token /agent, passive context, per-user RBAC)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

MAX_BOT_DIR = Path(__file__).resolve().parent.parent
if str(MAX_BOT_DIR) not in sys.path:
    sys.path.insert(0, str(MAX_BOT_DIR))

import context_store  # noqa: E402
import lambda_handler  # noqa: E402
import mcp_agent  # noqa: E402


def _http_event(method: str, path: str, headers: dict | None = None, body: dict | None = None) -> dict:
    return {
        "requestContext": {"http": {"method": method, "path": path}},
        "headers": headers or {},
        "body": json.dumps(body or {}),
        "isBase64Encoded": False,
    }


def test_health_endpoint():
    res = lambda_handler.handler(_http_event("GET", "/health"))
    assert res["statusCode"] == 200
    data = json.loads(res["body"])
    assert data["status"] == "ok"
    assert data["bot"] == "Max"


def test_agent_endpoint_requires_bearer_token_and_email_rbac(monkeypatch):
    monkeypatch.setenv("MAX_LAMBDA_AUTH_TOKEN", "max-test-secret-123")
    monkeypatch.setenv("MAX_BOT_SERVICE_TOKEN", "svc-secret-456")

    # Missing token -> 401
    res = lambda_handler.handler(_http_event("POST", "/agent", body={"message": "hi"}))
    assert res["statusCode"] == 401

    # Wrong token -> 401
    res_bad = lambda_handler.handler(
        _http_event("POST", "/agent", headers={"Authorization": "Bearer wrong"}, body={"message": "hi"})
    )
    assert res_bad["statusCode"] == 401

    # Valid token, missing sender_email -> 403 PermissionError (strict per-user RBAC)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake")
    res_no_email = lambda_handler.handler(
        _http_event(
            "POST",
            "/agent",
            headers={"Authorization": "Bearer max-test-secret-123"},
            body={"message": "list projects"},
        )
    )
    assert res_no_email["statusCode"] == 403

    # Valid token + email -> calls run_max_agent with verified email
    captured = {}

    def fake_agent(**kwargs):
        captured.update(kwargs)
        return {"reply": "Created DEPRE-540", "model": "claude-sonnet-4-5-20250929", "tool_calls": []}

    monkeypatch.setattr(lambda_handler, "run_max_agent", fake_agent)
    res_ok = lambda_handler.handler(
        _http_event(
            "POST",
            "/agent",
            headers={"Authorization": "Bearer max-test-secret-123"},
            body={
                "message": "create a ticket for the Westrock coffee architecture review",
                "sender_name": "Srikanth",
                "sender_email": "sdoddi@osius.com",
            },
        )
    )
    assert res_ok["statusCode"] == 200
    assert captured["sender_email"] == "sdoddi@osius.com"
    assert json.loads(res_ok["body"])["reply"] == "Created DEPRE-540"


def test_per_user_acting_token_minting(monkeypatch):
    tok = mcp_agent.mint_user_acting_token("SDODDI@OSIUS.COM", "my-svc-secret", ttl_seconds=300)
    assert tok.startswith("max_act.")
    assert len(tok.split(".")) == 3
    assert mcp_agent.normalize_osiris_email("sdeshi@osius.com") == "sdeshi@osidigital.com"
    monkeypatch.setenv("MAX_BOT_EMAIL_MAP", "sdoddi@osius.com=srikanth.cloudarch@gmail.com")
    assert mcp_agent.normalize_osiris_email("SDODDI@OSIUS.COM") == "srikanth.cloudarch@gmail.com"


def test_teams_passive_group_chat_buffering_and_mention_context(monkeypatch):
    context_store._MEM_STORE.clear()
    monkeypatch.setenv("TEAMS_BOT_APP_ID", "ea6f6e20-c3b2-44c7-babc-7a58549d36c2")
    monkeypatch.setenv("TEAMS_BOT_APP_PASSWORD", "bot-pass")
    monkeypatch.setenv("TEAMS_BOT_TENANT_ID", "4d6dcb98-9bc7-417d-a5bc-6e16ec2eded8")
    monkeypatch.setenv("MAX_SYNC_TEAMS", "1")
    monkeypatch.setattr(lambda_handler, "verify_bot_framework_jwt", lambda **kwargs: {"aud": "ea6f6e20"})
    monkeypatch.setattr(lambda_handler, "send_typing_indicator", lambda *a, **k: None)
    monkeypatch.setattr(lambda_handler, "fetch_recent_graph_messages", lambda *a, **k: [])
    monkeypatch.setattr(lambda_handler, "get_teams_member_email", lambda *a, **k: "sdeshi@osius.com")

    sent_replies = []
    monkeypatch.setattr(lambda_handler, "send_teams_reply", lambda act, text, *a: sent_replies.append(text))

    captured = {}

    def fake_agent(**kwargs):
        captured.update(kwargs)
        return {"reply": "Created DEPRE-541 assigned to Shivudu!", "model": "claude", "tool_calls": []}

    monkeypatch.setattr(lambda_handler, "run_max_agent", fake_agent)

    conv_id = "19:group-chat-123@thread.v2"

    # 1. Teammates discuss a task in group chat WITHOUT mentioning Max -> silently buffered
    msg1 = {
        "type": "message",
        "id": "m1",
        "serviceUrl": "https://smba.trafficmanager.net/in/",
        "conversation": {"id": conv_id, "conversationType": "groupChat"},
        "from": {"id": "u1", "name": "Srikanth"},
        "recipient": {"id": "bot-max", "name": "Max"},
        "text": "Shivudu, please build the Snowflake CDC connector by Friday with high priority.",
    }
    res1 = lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=msg1))
    assert res1["statusCode"] == 200
    assert json.loads(res1["body"])["status"] == "context_buffered"
    assert sent_replies == []

    # 2. Teammate mentions @Max asking to create a ticket for the discussion
    msg2 = {
        "type": "message",
        "id": "m2",
        "serviceUrl": "https://smba.trafficmanager.net/in/",
        "conversation": {"id": conv_id, "conversationType": "groupChat"},
        "from": {"id": "u2", "name": "Shivudu"},
        "recipient": {"id": "bot-max", "name": "Max"},
        "entities": [{"type": "mention", "text": "<at>Max</at>", "mentioned": {"id": "bot-max", "name": "Max"}}],
        "text": "<at>Max</at> create a ticket for this",
    }
    res2 = lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=msg2))
    assert res2["statusCode"] == 200
    assert captured["sender_email"] == "sdeshi@osius.com"
    assert captured["user_message"] == "create a ticket for this"
    assert any("Snowflake CDC connector" in m["text"] for m in captured["chat_history"])
    assert sent_replies == ["Created DEPRE-541 assigned to Shivudu!"]


def test_daily_digest_enable_disable_and_scheduled_event(monkeypatch):
    import datetime as dt
    import daily_digest

    context_store._MEM_SUBS.clear()
    monkeypatch.setenv("TEAMS_BOT_APP_ID", "ea6f6e20-c3b2-44c7-babc-7a58549d36c2")
    monkeypatch.setenv("TEAMS_BOT_APP_PASSWORD", "bot-pass")
    monkeypatch.setenv("TEAMS_BOT_TENANT_ID", "4d6dcb98-9bc7-417d-a5bc-6e16ec2eded8")
    monkeypatch.setenv("MAX_SYNC_TEAMS", "1")
    monkeypatch.setattr(lambda_handler, "verify_bot_framework_jwt", lambda **kwargs: {"aud": "ea6f6e20"})
    monkeypatch.setattr(lambda_handler, "send_typing_indicator", lambda *a, **k: None)
    monkeypatch.setattr(lambda_handler, "get_teams_member_email", lambda *a, **k: "sdoddi@osius.com")

    replies = []
    monkeypatch.setattr(lambda_handler, "send_teams_reply", lambda act, text, *a: replies.append(text))

    conv_id = "19:deps-int-india@thread.v2"
    enable_msg = {
        "type": "message",
        "id": "m-en",
        "serviceUrl": "https://smba.trafficmanager.net/in/",
        "conversation": {"id": conv_id, "conversationType": "groupChat", "name": "DEPS-INT India"},
        "from": {"id": "u1", "name": "Srikanth"},
        "recipient": {"id": "28:ea6f6e20", "name": "Max"},
        "entities": [{"type": "mention", "text": "<at>Max</at>", "mentioned": {"id": "28:ea6f6e20", "name": "Max"}}],
        "text": "<at>Max</at> enable daily digest for DEPRE, DE27",
    }
    res = lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=enable_msg))
    assert res["statusCode"] == 200
    assert any("9:00 AM IST" in r and "4:00 PM IST" in r for r in replies)
    subs = context_store.list_digest_subscriptions()
    assert len(subs) == 1
    assert subs[0]["project_identifiers"] == ["DEPRE", "DE27"]

    # Simulate 9:00 AM IST EventBridge scheduled trigger
    proactive_posts = []
    monkeypatch.setattr(
        daily_digest,
        "fetch_due_work_items",
        lambda **kwargs: {
            "today": dt.date(2026, 12, 18),
            "tomorrow": dt.date(2026, 12, 19),
            "overdue": [
                {
                    "key": "DEPRE-295",
                    "name": "Keystone Discovery",
                    "priority": "medium",
                    "owner": "Srikanth Doddi",
                    "due_date": dt.date(2026, 12, 16),
                    "days_overdue": 2,
                    "url": "https://d3go7t1io89c7p.cloudfront.net/de-presales/browse/DEPRE-295/",
                }
            ],
            "due_today": [
                {
                    "key": "DEPRE-532",
                    "name": "Ship Max Bot",
                    "priority": "high",
                    "owner": "Srikanth Doddi",
                    "due_date": dt.date(2026, 12, 18),
                    "days_overdue": 0,
                    "url": "https://d3go7t1io89c7p.cloudfront.net/de-presales/browse/DEPRE-532/",
                }
            ],
            "due_tomorrow": [],
            "workspace_slug": "de-presales",
            "base_url": "https://d3go7t1io89c7p.cloudfront.net",
        },
    )
    monkeypatch.setattr(
        daily_digest,
        "send_teams_activity",
        lambda **kwargs: proactive_posts.append(kwargs["payload"]["text"]),
    )

    ev_res = lambda_handler.handler({"_max_digest_slot": "morning"})
    assert ev_res["subscriptions_processed"] == 1
    assert ev_res["results"][0]["posted"] is True
    assert len(proactive_posts) == 1
    assert "9:00 AM Deadline Check-in" in proactive_posts[0]
    assert "DEPRE-532" in proactive_posts[0]
    assert "DEPRE-295" in proactive_posts[0]
    assert "2d overdue" in proactive_posts[0]

    # Disable daily digest
    disable_msg = {**enable_msg, "id": "m-dis", "text": "<at>Max</at> disable daily digest"}
    lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=disable_msg))
    assert context_store.list_digest_subscriptions() == []
