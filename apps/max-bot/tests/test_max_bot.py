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
                    "assignees": ["Srikanth Doddi"],
                    "lead": "",
                    "owner": "Srikanth Doddi",
                    "due_date": dt.date(2026, 12, 16),
                    "days_overdue": 2,
                    "url": "https://d3go7t1io89c7p.cloudfront.net/de-presales/browse/DEPRE-295/",
                },
                {
                    "key": "DEPRE-525",
                    "name": "Dashboard runs fix",
                    "priority": "none",
                    "assignees": [],
                    "lead": "Ravichandra Ramana",
                    "owner": "Ravichandra Ramana (Lead)",
                    "due_date": dt.date(2026, 12, 17),
                    "days_overdue": 1,
                    "url": "https://d3go7t1io89c7p.cloudfront.net/de-presales/browse/DEPRE-525/",
                },
            ],
            "due_today": [
                {
                    "key": "DEPRE-532",
                    "name": "Ship Max Bot",
                    "priority": "high",
                    "assignees": ["Srikanth Doddi"],
                    "lead": "",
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
        lambda **kwargs: proactive_posts.append(kwargs["payload"]),
    )

    ev_res = lambda_handler.handler({"_max_digest_slot": "morning"})
    assert ev_res["subscriptions_processed"] == 1
    assert ev_res["results"][0]["posted"] is True
    assert len(proactive_posts) == 1
    payload = proactive_posts[0]
    assert "9:00 AM Deadline Check-in" in payload["summary"]
    att = payload["attachments"][0]
    assert att["contentType"] == "application/vnd.microsoft.card.adaptive"
    card_json = json.dumps(att["content"])
    assert '"width": "Full"' in card_json
    assert "Srikanth Doddi (2)" in card_json
    assert "Unassigned (1)" in card_json
    assert card_json.index("Srikanth Doddi (2)") < card_json.index("Unassigned (1)")
    assert card_json.index("DEPRE-532") < card_json.index("DEPRE-295")
    assert '"color": "Attention"' in card_json
    assert '"color": "Warning"' in card_json
    assert '"color": "Accent"' in card_json
    assert "Lead: Ravichandra Ramana" in card_json
    assert "2d overdue" in card_json
    assert "\u2014" not in card_json

    # Disable daily digest
    disable_msg = {**enable_msg, "id": "m-dis", "text": "<at>Max</at> disable daily digest"}
    lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=disable_msg))
    assert context_store.list_digest_subscriptions() == []


def test_m365_privacy_gate_and_readonly_allowlist(monkeypatch):
    import m365_connector

    monkeypatch.setenv("M365_MCP_URL", "https://osione-mcp.oneenginehq.com/mcp")
    monkeypatch.setenv("M365_MCP_API_KEY", "ro-secret-key")
    monkeypatch.delenv("MAX_M365_OWNER_EMAILS", raising=False)

    # 1. Srikanth in private 1:1 chat -> FULL owner_private (Outlook + Teams + unredacted OneCRM)
    assert m365_connector.resolve_m365_access_tier(
        sender_email="sdoddi@osius.com", conversation_type="personal", mode="chat"
    ) == "owner_private"
    assert m365_connector.is_m365_access_allowed(
        sender_email="SDODDI@OSIDIGITAL.COM", conversation_type="personal", mode="chat"
    )

    # 2. Group chat OR any non-owner teammate -> crm_public_redacted (NO Outlook/Teams, NO financials/estimates)
    assert m365_connector.resolve_m365_access_tier(
        sender_email="sdoddi@osius.com", conversation_type="groupChat", mode="chat"
    ) == "crm_public_redacted"
    assert not m365_connector.is_m365_access_allowed(
        sender_email="sdoddi@osius.com", conversation_type="groupChat", mode="chat"
    )
    assert m365_connector.resolve_m365_access_tier(
        sender_email="sdeshi@osius.com", conversation_type="personal", mode="chat"
    ) == "crm_public_redacted"
    assert not m365_connector.is_m365_access_allowed(
        sender_email="sdeshi@osidigital.com", conversation_type="groupChat", mode="chat"
    )

    # 3. Dedicated Presales Weekly Digest mode -> presales_weekly_digest
    assert m365_connector.is_m365_access_allowed(mode="presales_weekly_digest")

    # 4. In public/group chat: Outlook, Teams, Calendar, and OneCRM estimates are strictly BLOCKED
    group_client = m365_connector.M365ConnectorClient(
        sender_email="sdoddi@osius.com", conversation_type="groupChat", mode="chat"
    )
    assert group_client.redact_financials is True
    for forbidden_in_public in (
        "get_outlook_emails",
        "search_outlook_emails",
        "get_teams_messages",
        "get_calendar_events",
        "onecrm_get_estimates",
        "send_teams_message",
    ):
        with pytest.raises(PermissionError):
            group_client.call_tool_sync(forbidden_in_public, {})

    # 5. Financial redaction keeps customer/work/handler fields while stripping ALL costs/values/currency strings
    sample_crm = {
        "accountName": "SM Curex",
        "opportunityName": "SM Curex ERP Modernization",
        "opportunityOwnerName": "Manoj Devireddy",
        "primaryPresalesSupport": "Srikanth Doddi",
        "practiceName": "Digital Engineering",
        "stageName": "Closed Won",
        "dealValue": 450000,
        "estimatedValue": 500000,
        "grossMargin": 38.5,
        "billRate": 95,
        "currencyCode": "USD",
        "description": "Implemented Oracle ERP integration for $450K with USD 120,000 phase 2 budget.",
    }
    redacted = m365_connector.redact_crm_financials(sample_crm)
    assert redacted["accountName"] == "SM Curex"
    assert redacted["opportunityOwnerName"] == "Manoj Devireddy"
    assert redacted["primaryPresalesSupport"] == "Srikanth Doddi"
    assert redacted["practiceName"] == "Digital Engineering"
    assert redacted["stageName"] == "Closed Won"
    for secret_key in ("dealValue", "estimatedValue", "grossMargin", "billRate", "currencyCode"):
        assert secret_key not in redacted
    assert "$450K" not in redacted["description"]
    assert "120,000" not in redacted["description"]
    assert "[financial figure redacted]" in redacted["description"]

    # 6. Owner private client still blocks ALL write tools
    owner_client = m365_connector.M365ConnectorClient(
        sender_email="sdoddi@osius.com", conversation_type="personal", mode="chat"
    )
    assert owner_client.redact_financials is False
    for forbidden_write_tool in ("send_teams_message", "send_outlook_email", "m365_update_tokens"):
        with pytest.raises(PermissionError):
            owner_client.call_tool_sync(forbidden_write_tool, {})

    # URL normalization strips trailing /mcp
    base_url, api_key = m365_connector.get_m365_config()
    assert base_url == "https://osione-mcp.oneenginehq.com"
    assert api_key == "ro-secret-key"


def test_presales_weekly_digest_commands_and_schedule(monkeypatch):
    import presales_digest

    context_store._MEM_WEEKLY_SUBS.clear()
    monkeypatch.setenv("TEAMS_BOT_APP_ID", "ea6f6e20-c3b2-44c7-babc-7a58549d36c2")
    monkeypatch.setenv("TEAMS_BOT_APP_PASSWORD", "bot-pass")
    monkeypatch.setenv("TEAMS_BOT_TENANT_ID", "4d6dcb98-9bc7-417d-a5bc-6e16ec2eded8")
    monkeypatch.setenv("MAX_LAMBDA_AUTH_TOKEN", "max-weekly-secret")
    monkeypatch.setenv("MAX_SYNC_TEAMS", "1")
    monkeypatch.setattr(lambda_handler, "verify_bot_framework_jwt", lambda **kwargs: {"aud": "ea6f6e20"})
    monkeypatch.setattr(lambda_handler, "send_typing_indicator", lambda *a, **k: None)

    replies = []
    monkeypatch.setattr(lambda_handler, "send_teams_reply", lambda act, text, *a: replies.append(text))

    conv_id = "19:deps-weekly-chat@thread.v2"
    base_msg = {
        "type": "message",
        "id": "m-wk-1",
        "serviceUrl": "https://smba.trafficmanager.net/amer/",
        "conversation": {"id": conv_id, "conversationType": "groupChat", "name": "DE Leadership"},
        "from": {"id": "u2", "name": "Shivudu"},
        "recipient": {"id": "28:ea6f6e20", "name": "Max"},
        "entities": [{"type": "mention", "text": "<at>Max</at>", "mentioned": {"id": "28:ea6f6e20", "name": "Max"}}],
        "text": "<at>Max</at> enable presales weekly digest",
    }

    # 1. Non-owner cannot enable scheduled weekly digests
    monkeypatch.setattr(lambda_handler, "get_teams_member_email", lambda *a, **k: "sdeshi@osius.com")
    lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=base_msg))
    assert any("Only Srikanth" in r for r in replies)
    assert context_store.list_weekly_digest_subscriptions() == []

    # 2. Srikanth enables weekly digest with greeting
    replies.clear()
    monkeypatch.setattr(lambda_handler, "get_teams_member_email", lambda *a, **k: "sdoddi@osius.com")
    en_msg = {**base_msg, "id": "m-wk-2", "text": "<at>Max</at> enable presales weekly digest for Basava"}
    lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=en_msg))
    assert any("Thursday at 6:00 PM IST" in r for r in replies)
    subs = context_store.list_weekly_digest_subscriptions()
    assert len(subs) == 1
    assert subs[0]["greeting"] == "Hi Basava,"

    # 3. On-demand Presales Weekly Digest command
    sample_digest = {
        "markdown": (
            "Hi Basava,\n"
            "Here is our presales update for Fri 11 Dec to Fri 18 Dec (IST).\n"
            "**Section 1: Executive Snapshot**\n"
            "**Section 2: Presales Updates**\n"
            "**Section 3: Initiatives**\n"
            "**Section 4: Delivery**\n"
            "**Section 5: Key Dates Next Week**"
        ),
        "model": "claude-sonnet-5-5",
        "window": {"start_date": "2026-12-11", "end_date": "2026-12-18", "days": 10},
        "sources_summary": {"plane_ok": True, "m365_healthy": True, "onecrm_healthy": True},
    }
    captured_days = {}

    def fake_gen(**kwargs):
        captured_days.update(kwargs)
        return sample_digest

    monkeypatch.setattr(lambda_handler, "generate_presales_weekly_digest", fake_gen)
    replies.clear()
    run_msg = {**base_msg, "id": "m-wk-3", "text": "<at>Max</at> presales weekly digest last 10 days"}
    lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=run_msg))
    assert captured_days["days"] == 10
    assert len(replies) == 1
    assert "Section 1: Executive Snapshot" in replies[0]
    assert "\u2014" not in replies[0]

    # 4. EventBridge Thursday trigger posts proactively to subscribed chat
    posted_weekly = []
    monkeypatch.setattr(presales_digest, "collect_presales_digest_sources", lambda **kwargs: {"start_date": "2026-12-11", "end_date": "2026-12-18", "days": 7})
    monkeypatch.setattr(presales_digest, "generate_presales_weekly_digest", lambda **kwargs: sample_digest)
    monkeypatch.setattr(presales_digest, "send_teams_activity", lambda **kwargs: posted_weekly.append(kwargs["payload"]["text"]))

    ev_res = lambda_handler.handler({"_max_weekly_digest": True, "days": 7})
    assert ev_res["subscriptions_processed"] == 1
    assert ev_res["results"][0]["posted"] is True
    assert len(posted_weekly) == 1
    assert "Section 5: Key Dates Next Week" in posted_weekly[0]

    # 5. POST /digest/weekly requires Bearer auth
    unauth = lambda_handler.handler(_http_event("POST", "/digest/weekly", body={"dry_run": True}))
    assert unauth["statusCode"] == 401
    authed = lambda_handler.handler(
        _http_event(
            "POST",
            "/digest/weekly",
            headers={"Authorization": "Bearer max-weekly-secret"},
            body={"dry_run": True, "days": 7},
        )
    )
    assert authed["statusCode"] == 200
    assert json.loads(authed["body"])["dry_run"] is True

    # 6. Srikanth disables weekly digest
    dis_msg = {**base_msg, "id": "m-wk-4", "text": "<at>Max</at> disable presales weekly digest"}
    lambda_handler.handler(_http_event("POST", "/teams/bot", headers={"Authorization": "Bearer ok"}, body=dis_msg))
    assert context_store.list_weekly_digest_subscriptions() == []
