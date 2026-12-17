# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import datetime as dt
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache

from plane.utils.teams_bot import (
    TeamsBotAuthError,
    build_empty_unfurl_response,
    build_help_card,
    build_issue_card,
    build_issue_list_card,
    build_link_unfurl_response,
    build_work_log_card,
    is_valid_service_url,
    parse_bot_command,
    parse_osiris_issue_url,
    verify_bot_framework_jwt,
)


@pytest.mark.unit
class TestTeamsBotParsers:
    def test_parse_bot_command_variants(self):
        assert parse_bot_command("").kind == "help"
        assert parse_bot_command("<at>Osiris</at>   ").kind == "help"
        assert parse_bot_command("<at>Osiris</at> help").kind == "help"
        assert parse_bot_command("<at>Osiris</at> ?").kind == "help"

        cmd_issue = parse_bot_command("<at>Osiris</at> OSI-142")
        assert cmd_issue.kind == "issue"
        assert cmd_issue.project_identifier == "OSI"
        assert cmd_issue.sequence_id == 142

        cmd_show = parse_bot_command("show eng_1-9")
        assert cmd_show.kind == "issue"
        assert cmd_show.project_identifier == "eng_1"
        assert cmd_show.sequence_id == 9

        cmd_work = parse_bot_command("<at>Osiris</at> my work")
        assert cmd_work.kind == "my_work"
        assert cmd_work.overdue_only is False

        cmd_work_plain = parse_bot_command("@osiris my work")
        assert cmd_work_plain.kind == "my_work"
        assert cmd_work_plain.overdue_only is False

        cmd_work_plain_cap = parse_bot_command("@Osiris my work")
        assert cmd_work_plain_cap.kind == "my_work"

        cmd_issue_plain = parse_bot_command("@Osiris Test OSI-142")
        assert cmd_issue_plain.kind == "issue"
        assert cmd_issue_plain.project_identifier == "OSI"
        assert cmd_issue_plain.sequence_id == 142

        cmd_overdue = parse_bot_command("<at>Osiris</at> my work overdue")
        assert cmd_overdue.kind == "my_work"
        assert cmd_overdue.overdue_only is True

        cmd_search = parse_bot_command("<at>Osiris</at> search priority = urgent ORDER BY updated DESC")
        assert cmd_search.kind == "search"
        assert cmd_search.query == "priority = urgent ORDER BY updated DESC"

        # Teams channel HTML + &nbsp; + HTML entities + smart quotes
        html_search = (
            '<p><at id="0">Osiris</at>&nbsp;search due &lt;= +7d '
            "AND status != &ldquo;Done&rdquo; AND label = \u2018bug\u2019</p>"
        )
        cmd_html_search = parse_bot_command(html_search)
        assert cmd_html_search.kind == "search"
        assert cmd_html_search.query == 'due <= +7d AND status != "Done" AND label = \'bug\''

        # Plain-text 1:1 chat OQL with literal < and > comparisons must not be stripped as HTML
        cmd_plain_cmp1 = parse_bot_command("@Osiris search due <= +7d AND created >= -7d")
        assert cmd_plain_cmp1.kind == "search"
        assert cmd_plain_cmp1.query == "due <= +7d AND created >= -7d"

        cmd_plain_cmp2 = parse_bot_command("search due < 2026-12-31 AND estimate > 3")
        assert cmd_plain_cmp2.kind == "search"
        assert cmd_plain_cmp2.query == "due < 2026-12-31 AND estimate > 3"

        cmd_log_1 = parse_bot_command("<at>Osiris</at> log 2h on OSI-142")
        assert cmd_log_1.kind == "log"
        assert cmd_log_1.minutes == 120
        assert cmd_log_1.project_identifier == "OSI"
        assert cmd_log_1.sequence_id == 142
        assert cmd_log_1.activity_name == ""
        assert cmd_log_1.note == ""

        cmd_log_2 = parse_bot_command("log 1.5h on OSI-142 Client discovery call")
        assert cmd_log_2.kind == "log"
        assert cmd_log_2.minutes == 90
        assert cmd_log_2.activity_name == ""
        assert cmd_log_2.note == "Client discovery call"

        cmd_log_3 = parse_bot_command("log 1h 30m on OSI-142 [POC / demo] workshop")
        assert cmd_log_3.kind == "log"
        assert cmd_log_3.minutes == 90
        assert cmd_log_3.activity_name == "POC / demo"
        assert cmd_log_3.note == "workshop"

        cmd_log_4 = parse_bot_command("log OSI-142 30m [Discovery]")
        assert cmd_log_4.kind == "log"
        assert cmd_log_4.minutes == 30
        assert cmd_log_4.project_identifier == "OSI"
        assert cmd_log_4.sequence_id == 142
        assert cmd_log_4.activity_name == "Discovery"
        assert cmd_log_4.note == ""

        cmd_bad_dur = parse_bot_command("log banana on OSI-142")
        assert cmd_bad_dur.kind == "error"

        # Int32 sequence_id overflow protection
        assert parse_bot_command("OSI-9876543210").kind == "error"
        assert parse_bot_command("log 1h on OSI-9876543210").kind == "error"

        cmd_bare_url = parse_bot_command(
            "https://d3go7t1io89c7p.cloudfront.net/test-workspace/browse/TESTW-7",
            allowed_hosts={"d3go7t1io89c7p.cloudfront.net"},
        )
        assert cmd_bare_url.kind == "issue"
        assert cmd_bare_url.workspace_slug == "test-workspace"
        assert cmd_bare_url.project_identifier == "TESTW"
        assert cmd_bare_url.sequence_id == 7

        cmd_md_url = parse_bot_command(
            "[OSIris | Every hour, seen.](https://d3go7t1io89c7p.cloudfront.net/test-workspace/browse/TESTW-7)",
            allowed_hosts={"d3go7t1io89c7p.cloudfront.net"},
        )
        assert cmd_md_url.kind == "issue"
        assert cmd_md_url.workspace_slug == "test-workspace"
        assert cmd_md_url.project_identifier == "TESTW"
        assert cmd_md_url.sequence_id == 7

        cmd_anchor_url = parse_bot_command(
            '<p><a href="https://d3go7t1io89c7p.cloudfront.net/test-workspace/browse/TESTW-7">OSIris</a></p>',
            allowed_hosts={"d3go7t1io89c7p.cloudfront.net"},
        )
        assert cmd_anchor_url.kind == "issue"
        assert cmd_anchor_url.sequence_id == 7

        # Archived issue URL preserves is_archived=True in bot command
        arch_pid, arch_iid = uuid4(), uuid4()
        cmd_arch_url = parse_bot_command(
            f"https://d3go7t1io89c7p.cloudfront.net/test-workspace/projects/{arch_pid}/archives/issues/{arch_iid}/",
            allowed_hosts={"d3go7t1io89c7p.cloudfront.net"},
        )
        assert cmd_arch_url.kind == "issue"
        assert cmd_arch_url.is_archived is True
        assert cmd_arch_url.project_id == arch_pid
        assert cmd_arch_url.issue_id == arch_iid

        # External URL outside allowed_hosts must not be treated as Osiris URL
        cmd_ext = parse_bot_command(
            "https://other.example.com/org/browse/ABC-1",
            allowed_hosts={"d3go7t1io89c7p.cloudfront.net"},
        )
        assert cmd_ext.kind == "unknown"

        cmd_unknown = parse_bot_command("<at>Osiris</at> do something random")
        assert cmd_unknown.kind == "unknown"

    def test_parse_osiris_issue_url(self):
        allowed = {"d3go7t1io89c7p.cloudfront.net"}
        parsed_browse = parse_osiris_issue_url(
            "https://d3go7t1io89c7p.cloudfront.net/de-presales/browse/OSI-142?tab=comments",
            allowed_hosts=allowed,
        )
        assert parsed_browse is not None
        assert parsed_browse.workspace_slug == "de-presales"
        assert parsed_browse.project_identifier == "OSI"
        assert parsed_browse.sequence_id == 142
        assert parsed_browse.is_archived is False

        pid = uuid4()
        iid = uuid4()
        parsed_uuid = parse_osiris_issue_url(
            f"https://d3go7t1io89c7p.cloudfront.net/de-presales/projects/{pid}/issues/{iid}/",
            allowed_hosts=allowed,
        )
        assert parsed_uuid is not None
        assert parsed_uuid.workspace_slug == "de-presales"
        assert parsed_uuid.project_id == pid
        assert parsed_uuid.issue_id == iid

        parsed_archived = parse_osiris_issue_url(
            f"https://d3go7t1io89c7p.cloudfront.net/de-presales/projects/{pid}/archives/issues/{iid}/",
            allowed_hosts=allowed,
        )
        assert parsed_archived is not None
        assert parsed_archived.project_id == pid
        assert parsed_archived.issue_id == iid
        assert parsed_archived.is_archived is True

        parsed_peek_proj = parse_osiris_issue_url(
            f"https://d3go7t1io89c7p.cloudfront.net/de-presales/projects/{pid}/issues/?peekId={iid}",
            allowed_hosts=allowed,
        )
        assert parsed_peek_proj is not None
        assert parsed_peek_proj.project_id == pid
        assert parsed_peek_proj.issue_id == iid

        parsed_peek_ws = parse_osiris_issue_url(
            f"https://d3go7t1io89c7p.cloudfront.net/de-presales/workspace-views/all/?peekId={iid}",
            allowed_hosts=allowed,
        )
        assert parsed_peek_ws is not None
        assert parsed_peek_ws.project_id is None
        assert parsed_peek_ws.issue_id == iid

        # Overflow & untrusted host & non-issue pages
        assert parse_osiris_issue_url("https://d3go7t1io89c7p.cloudfront.net/de-presales/browse/OSI-9876543210") is None
        assert (
            parse_osiris_issue_url("https://evil.example.com/de-presales/browse/OSI-1", allowed_hosts=allowed) is None
        )
        assert parse_osiris_issue_url("https://d3go7t1io89c7p.cloudfront.net/de-presales/workload") is None
        assert parse_osiris_issue_url("https://d3go7t1io89c7p.cloudfront.net/de-presales/timesheets") is None
        assert parse_osiris_issue_url("not a url") is None


@pytest.mark.unit
class TestTeamsBotSecurity:
    def test_is_valid_service_url(self):
        assert is_valid_service_url("https://smba.trafficmanager.net/amer/") is True
        assert is_valid_service_url("https://smba.trafficmanager.net/in/v3/") is True
        assert is_valid_service_url("https://api.botframework.com") is True
        assert is_valid_service_url("https://token.botframework.com") is True
        assert is_valid_service_url("https://teams.microsoft.com") is True

        assert is_valid_service_url("http://smba.trafficmanager.net/amer/") is False
        assert is_valid_service_url("https://evil.example.com/bot") is False
        assert is_valid_service_url("https://trafficmanager.net") is False
        assert is_valid_service_url("https://user:pass@smba.trafficmanager.net/amer/") is False
        assert is_valid_service_url("") is False

    def test_verify_bot_framework_jwt(self):
        cache.clear()
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk_dict = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
        jwk_dict["kid"] = "test-kid-1"
        jwk_dict["use"] = "sig"

        app_id = "11111111-2222-3333-4444-555555555555"
        tenant_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        service_url = "https://smba.trafficmanager.net/amer/"
        now = dt.datetime.now(dt.timezone.utc)

        def make_token(claims_override=None, kid="test-kid-1"):
            payload = {
                "iss": "https://api.botframework.com",
                "aud": app_id,
                "tid": tenant_id,
                "iat": int(now.timestamp()),
                "nbf": int(now.timestamp()) - 10,
                "exp": int(now.timestamp()) + 300,
                "serviceurl": service_url,
            }
            if claims_override:
                payload.update(claims_override)
            return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": kid})

        call_count = {"n": 0}

        def fake_get(url, timeout=10):
            call_count["n"] += 1
            resp = Mock()
            resp.raise_for_status = Mock()
            if "openid" in url:
                resp.json.return_value = {"jwks_uri": "https://login.botframework.com/v1/.well-known/keys"}
            else:
                resp.json.return_value = {"keys": [jwk_dict]}
            return resp

        with patch("plane.utils.teams_bot._HTTP_SESSION.get", side_effect=fake_get):
            claims = verify_bot_framework_jwt(
                f"Bearer {make_token()}",
                app_id=app_id,
                service_url=service_url,
                expected_tenant_id=tenant_id,
                activity_tenant_id=tenant_id,
            )
            assert claims["aud"] == app_id

            # Tenant-scoped serviceUrl path should match base serviceurl claim prefix
            claims_tenant = verify_bot_framework_jwt(
                f"Bearer {make_token()}",
                app_id=app_id,
                service_url="https://smba.trafficmanager.net/amer/tenant-123/",
                expected_tenant_id=tenant_id,
                activity_tenant_id=tenant_id,
            )
            assert claims_tenant["aud"] == app_id

            # JWKS refresh cooldown prevents repeated outbound fetches on unknown kids
            before = call_count["n"]
            with pytest.raises(TeamsBotAuthError):
                verify_bot_framework_jwt(
                    f"Bearer {make_token(kid='unknown-kid-1')}",
                    app_id=app_id,
                    service_url=service_url,
                )
            after_first = call_count["n"]
            assert after_first > before

            with pytest.raises(TeamsBotAuthError):
                verify_bot_framework_jwt(
                    f"Bearer {make_token(kid='unknown-kid-2')}",
                    app_id=app_id,
                    service_url=service_url,
                )
            assert call_count["n"] == after_first

        with pytest.raises(TeamsBotAuthError):
            verify_bot_framework_jwt(
                f"Bearer {make_token({'exp': int(now.timestamp()) - 600})}",
                app_id=app_id,
                service_url=service_url,
            )

        with pytest.raises(TeamsBotAuthError):
            verify_bot_framework_jwt(
                f"Bearer {make_token({'aud': 'wrong-app-id'})}",
                app_id=app_id,
                service_url=service_url,
            )

        with pytest.raises(TeamsBotAuthError):
            verify_bot_framework_jwt(
                f"Bearer {make_token({'serviceurl': 'https://evil.example.com'})}",
                app_id=app_id,
                service_url=service_url,
            )

        # Missing serviceUrl when token has serviceurl claim must fail
        with pytest.raises(TeamsBotAuthError):
            verify_bot_framework_jwt(
                f"Bearer {make_token()}",
                app_id=app_id,
                service_url=None,
            )

        # Tenant mismatch fails
        with pytest.raises(TeamsBotAuthError):
            verify_bot_framework_jwt(
                f"Bearer {make_token()}",
                app_id=app_id,
                service_url=service_url,
                expected_tenant_id=tenant_id,
                activity_tenant_id="other-tenant",
            )

        with pytest.raises(TeamsBotAuthError):
            verify_bot_framework_jwt(
                f"Bearer {make_token({'iss': 'https://evil-issuer.example.com'})}",
                app_id=app_id,
                service_url=service_url,
            )

    def test_untrusted_jwks_uri_rejected(self):
        cache.clear()

        def bad_openid(url, timeout=10):
            resp = Mock()
            resp.raise_for_status = Mock()
            resp.json.return_value = {"jwks_uri": "https://evil.example.com/keys"}
            return resp

        with patch("plane.utils.teams_bot._HTTP_SESSION.get", side_effect=bad_openid):
            with pytest.raises(TeamsBotAuthError):
                verify_bot_framework_jwt(
                    "Bearer "
                    + jwt.encode(
                        {"aud": "x", "exp": 9999999999},
                        "secret",
                        algorithm="HS256",
                        headers={"kid": "any"},
                    ),
                    app_id="x",
                )


@pytest.mark.unit
class TestTeamsBotCards:
    def _fake_issue(self):
        project = SimpleNamespace(identifier="OSI", name="Osiris Core")
        state = SimpleNamespace(name="In Progress", group="started")
        issue_type = SimpleNamespace(name="Feature")
        lead = SimpleNamespace(first_name="Sri", last_name="Vadlamudi", display_name="Sri", email="sri@example.com")
        reviewer = SimpleNamespace(first_name="Alex", last_name="Lee", display_name="Alex", email="alex@example.com")
        assignee = SimpleNamespace(first_name="Dev", last_name="One", display_name="Dev", email="dev@example.com")
        return SimpleNamespace(
            project=project,
            sequence_id=142,
            name="Build Teams integration",
            state=state,
            type=issue_type,
            priority="high",
            lead=lead,
            reviewer=reviewer,
            active_issue_assignees=[SimpleNamespace(assignee=assignee)],
            target_date=dt.date(2026, 12, 20),
            held_for_id=None,
            held_for=None,
            _project_today=lambda: dt.date(2026, 12, 16),
        )

    def test_cards_structure(self):
        issue = self._fake_issue()
        card = build_issue_card(issue, "de-presales", "https://d3go7t1io89c7p.cloudfront.net")
        assert card["type"] == "AdaptiveCard"
        assert card["version"] == "1.4"
        assert card["body"][0]["text"] == "[OSI-142] Build Teams integration"
        facts = {f["title"]: f["value"] for f in card["body"][2]["facts"]}
        assert facts["State"] == "In Progress"
        assert facts["Priority"] == "High"
        assert facts["Lead"] == "Sri Vadlamudi"
        assert facts["Reviewer"] == "Alex Lee"
        assert facts["Assignees"] == "Dev One"
        assert facts["Due date"] == "2026-12-20"
        assert card["actions"][0]["url"] == "https://d3go7t1io89c7p.cloudfront.net/de-presales/browse/OSI-142"

        unfurl = build_link_unfurl_response(issue, "de-presales", "https://d3go7t1io89c7p.cloudfront.net")
        assert len(unfurl["composeExtension"]["attachments"]) == 1
        assert build_empty_unfurl_response()["composeExtension"]["attachments"] == []

        list_card = build_issue_list_card(
            "My Open Work", [issue], 1, "de-presales", "https://d3go7t1io89c7p.cloudfront.net"
        )
        assert list_card["type"] == "AdaptiveCard"
        assert "Showing 1 of 1" in list_card["body"][-1]["text"]

        log_card = build_work_log_card(
            issue,
            added_minutes=120,
            total_on_item_minutes=180,
            total_day_minutes=300,
            day=dt.date(2026, 12, 16),
            note="Workshop",
            workspace_slug="de-presales",
            base_url="https://d3go7t1io89c7p.cloudfront.net",
            activity_name="POC / demo",
        )
        assert log_card["body"][0]["text"] == "Logged 2h on OSI-142"
        log_facts = {f["title"]: f["value"] for f in log_card["body"][1]["facts"]}
        assert log_facts["Activity"] == "POC / demo"
        assert "3h" in log_facts["On this item today"]
        assert log_facts["Day total"] == "5h"
        assert build_help_card()["type"] == "AdaptiveCard"

        # Archived issue card builds /projects/{pid}/archives/issues/{iid} URL
        archived_issue = self._fake_issue()
        archived_issue.id = uuid4()
        archived_issue.project_id = uuid4()
        archived_issue.archived_at = dt.date(2026, 12, 10)
        archived_card = build_issue_card(archived_issue, "de-presales", "https://d3go7t1io89c7p.cloudfront.net")
        assert archived_card["actions"][0]["url"] == (
            f"https://d3go7t1io89c7p.cloudfront.net/de-presales/projects/{archived_issue.project_id}"
            f"/archives/issues/{archived_issue.id}"
        )

    def test_parse_teams_allowed_hosts_helper(self):
        from plane.settings.common import _parse_teams_allowed_hosts

        assert _parse_teams_allowed_hosts('"https://d3go7t1io89c7p.cloudfront.net/de-presales/, http://localhost:3000"') == [
            "d3go7t1io89c7p.cloudfront.net",
            "localhost",
        ]
