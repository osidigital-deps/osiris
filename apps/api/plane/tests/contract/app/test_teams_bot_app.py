# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests for the Microsoft Teams Bot webhook endpoint."""

import datetime as dt
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework import status

from plane.db.models import (
    CustomProperty,
    Issue,
    IssueAssignee,
    IssueWorkLog,
    Project,
    ProjectMember,
    State,
    TimesheetActivity,
    TimesheetWeek,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.utils.teams_bot import TeamsBotAuthError
from plane.utils.timesheets import week_start

BOT_URL = "/api/integrations/teams/bot/"
BOT_URL_NO_SLASH = "/api/integrations/teams/bot"
SERVICE_URL = "https://smba.trafficmanager.net/amer/"


def _activity(activity_type="message", text="", name=None, value=None, tenant_id="tenant-1", service_url=SERVICE_URL):
    payload = {
        "type": activity_type,
        "id": "act-1",
        "serviceUrl": service_url,
        "channelData": {"tenant": {"id": tenant_id}},
        "conversation": {"id": "conv-1"},
        "from": {"id": "29:teams-member-1", "aadObjectId": "aad-1", "name": "Test User"},
        "text": text,
    }
    if name:
        payload["name"] = name
    if value is not None:
        payload["value"] = value
    return payload


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def teams_project(db, workspace, create_user):
    project = Project.objects.create(name="Osiris Core", identifier="OSI", workspace=workspace)
    ProjectMember.objects.create(workspace=workspace, project=project, member=create_user, role=20, is_active=True)
    todo = State.objects.create(name="Todo", project=project, workspace=workspace, group="unstarted", default=True)
    in_progress = State.objects.create(name="In Progress", project=project, workspace=workspace, group="started")
    done = State.objects.create(name="Done", project=project, workspace=workspace, group="completed")
    return project, {"todo": todo, "in_progress": in_progress, "done": done}


@pytest.mark.contract
class TestTeamsBotWebhook:
    @pytest.mark.django_db
    def test_unconfigured_returns_503(self, api_client, settings):
        settings.TEAMS_BOT_APP_ID = ""
        settings.TEAMS_BOT_APP_PASSWORD = ""
        res = api_client.post(BOT_URL, _activity(text="OSI-1"), format="json")
        assert res.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

        settings.TEAMS_BOT_APP_ID = "bot-app-id"
        settings.TEAMS_BOT_APP_PASSWORD = ""
        res_no_pw = api_client.post(BOT_URL, _activity(text="OSI-1"), format="json")
        assert res_no_pw.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    @pytest.mark.django_db
    def test_invalid_jwt_and_invalid_service_url_return_401(self, api_client, settings):
        settings.TEAMS_BOT_APP_ID = "bot-app-id"
        settings.TEAMS_BOT_APP_PASSWORD = "bot-password"
        with patch("plane.app.views.teams_bot.verify_bot_framework_jwt", side_effect=TeamsBotAuthError("bad token")):
            res = api_client.post(BOT_URL, _activity(text="OSI-1"), format="json")
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        with patch("plane.app.views.teams_bot.verify_bot_framework_jwt", return_value={"aud": "bot-app-id"}):
            res_bad_url = api_client.post(
                BOT_URL,
                _activity(text="help", service_url="https://evil.example.com"),
                format="json",
            )
        assert res_bad_url.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.django_db
    def test_tenant_id_enforced_and_no_trailing_slash_supported(self, api_client, settings):
        settings.TEAMS_BOT_APP_ID = "bot-app-id"
        settings.TEAMS_BOT_APP_PASSWORD = "bot-password"
        settings.TEAMS_BOT_TENANT_ID = "expected-tenant"

        res_wrong = api_client.post(
            BOT_URL_NO_SLASH,
            _activity(activity_type="conversationUpdate", tenant_id="wrong-tenant"),
            format="json",
        )
        assert res_wrong.status_code == status.HTTP_401_UNAUTHORIZED

        with patch("plane.app.views.teams_bot.verify_bot_framework_jwt", return_value={"aud": "bot-app-id"}):
            res_ok = api_client.post(
                BOT_URL_NO_SLASH,
                _activity(activity_type="conversationUpdate", tenant_id="expected-tenant"),
                format="json",
            )
        assert res_ok.status_code == status.HTTP_200_OK

    @pytest.mark.django_db
    def test_link_unfurling_permissions_peek_archived_and_soft_deleted_assignees(
        self, api_client, settings, workspace, create_user, teams_project
    ):
        settings.TEAMS_BOT_APP_ID = "bot-app-id"
        settings.TEAMS_BOT_APP_PASSWORD = "bot-password"
        settings.APP_BASE_URL = "https://d3go7t1io89c7p.cloudfront.net"
        settings.WEB_URL = "https://d3go7t1io89c7p.cloudfront.net"
        project, states = teams_project

        outsider = User.objects.create(email="outsider@example.com", username="outsider")
        WorkspaceMember.objects.create(workspace=workspace, member=outsider, role=15)

        unassigned_user = User.objects.create(
            email="former@example.com", username="former", first_name="Former", last_name="Dev"
        )
        ProjectMember.objects.create(workspace=workspace, project=project, member=unassigned_user, role=15, is_active=True)

        issue = Issue.objects.create(
            name="Unfurl target",
            priority="urgent",
            project=project,
            workspace=workspace,
            state=states["in_progress"],
            lead=create_user,
            target_date=dt.date(2026, 12, 31),
        )
        IssueAssignee.objects.create(issue=issue, assignee=create_user, project=project, workspace=workspace)
        stale_assignment = IssueAssignee.objects.create(
            issue=issue, assignee=unassigned_user, project=project, workspace=workspace
        )
        stale_assignment.delete()  # soft-deleted unassignment

        archived_issue = Issue.objects.create(
            name="Archived item",
            priority="low",
            project=project,
            workspace=workspace,
            state=states["done"],
            archived_at=timezone.now().date(),
        )

        archived_proj = Project.objects.create(
            name="Old Project", identifier="OLD", workspace=workspace, archived_at=timezone.now()
        )
        ProjectMember.objects.create(workspace=workspace, project=archived_proj, member=create_user, role=20, is_active=True)
        archived_proj_issue = Issue.objects.create(
            name="Inside archived project", project=archived_proj, workspace=workspace
        )

        browse_url = f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/browse/OSI-{issue.sequence_id}"
        peek_url = f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/projects/{project.id}/issues/?peekId={issue.id}"
        archived_url = (
            f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/projects/{project.id}/archives/issues/{archived_issue.id}/"
        )
        archived_proj_url = (
            f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/browse/OLD-{archived_proj_issue.sequence_id}"
        )

        with patch("plane.app.views.teams_bot.verify_bot_framework_jwt", return_value={"aud": "bot-app-id"}):
            with patch("plane.app.views.teams_bot.TeamsBotClient.get_member_email", return_value=create_user.email):
                res_ok = api_client.post(
                    BOT_URL,
                    _activity(activity_type="invoke", name="composeExtension/queryLink", value={"url": browse_url}),
                    format="json",
                )
                assert res_ok.status_code == status.HTTP_200_OK
                attachments = res_ok.json()["composeExtension"]["attachments"]
                assert len(attachments) == 1
                card = attachments[0]["content"]
                facts = {f["title"]: f["value"] for f in card["body"][2]["facts"]}
                assert facts["State"] == "In Progress"
                assert facts["Priority"] == "Urgent"
                assert "Former Dev" not in facts["Assignees"]

                res_peek = api_client.post(
                    BOT_URL,
                    _activity(activity_type="invoke", name="composeExtension/queryLink", value={"url": peek_url}),
                    format="json",
                )
                assert len(res_peek.json()["composeExtension"]["attachments"]) == 1

                res_arch = api_client.post(
                    BOT_URL,
                    _activity(activity_type="invoke", name="composeExtension/queryLink", value={"url": archived_url}),
                    format="json",
                )
                assert len(res_arch.json()["composeExtension"]["attachments"]) == 1

                res_arch_proj = api_client.post(
                    BOT_URL,
                    _activity(
                        activity_type="invoke", name="composeExtension/queryLink", value={"url": archived_proj_url}
                    ),
                    format="json",
                )
                assert res_arch_proj.json()["composeExtension"]["attachments"] == []

            with patch("plane.app.views.teams_bot.TeamsBotClient.get_member_email", return_value=outsider.email):
                res_denied = api_client.post(
                    BOT_URL,
                    _activity(activity_type="invoke", name="composeExtension/queryLink", value={"url": browse_url}),
                    format="json",
                )
                assert res_denied.json()["composeExtension"]["attachments"] == []

    @pytest.mark.django_db
    def test_restricted_guest_visibility_and_private_cf_isolation(
        self, api_client, settings, workspace, create_user, teams_project
    ):
        settings.TEAMS_BOT_APP_ID = "bot-app-id"
        settings.TEAMS_BOT_APP_PASSWORD = "bot-password"
        settings.TEAMS_BOT_DEFAULT_WORKSPACE = workspace.slug
        settings.APP_BASE_URL = "https://d3go7t1io89c7p.cloudfront.net"
        project, states = teams_project

        guest = User.objects.create(email="guest@example.com", username="guest_user")
        WorkspaceMember.objects.create(workspace=workspace, member=guest, role=5)
        ProjectMember.objects.create(workspace=workspace, project=project, member=guest, role=5, is_active=True)

        # Private project with a custom property guest must not probe
        private_proj = Project.objects.create(name="Secret", identifier="SEC", workspace=workspace)
        ProjectMember.objects.create(workspace=workspace, project=private_proj, member=create_user, role=20, is_active=True)
        CustomProperty.objects.create(name="SecretBudget", property_type="text", project=private_proj, workspace=workspace)

        other_issue = Issue.objects.create(
            name="Admin secret issue", project=project, workspace=workspace, state=states["todo"]
        )
        Issue.objects.filter(pk=other_issue.pk).update(created_by=create_user)
        own_issue = Issue.objects.create(
            name="Guest own issue", project=project, workspace=workspace, state=states["todo"]
        )
        Issue.objects.filter(pk=own_issue.pk).update(created_by=guest)

        sent_replies = []

        def fake_send_reply(_self, service_url, conv_id, act_id, reply, tenant_id=None):
            sent_replies.append(reply)

        with (
            patch("plane.app.views.teams_bot.verify_bot_framework_jwt", return_value={"aud": "bot-app-id"}),
            patch("plane.app.views.teams_bot.TeamsBotClient.get_member_email", return_value=guest.email),
            patch("plane.app.views.teams_bot.TeamsBotClient.send_reply", new=fake_send_reply),
        ):
            # Cannot unfurl other's issue
            other_url = f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/browse/OSI-{other_issue.sequence_id}"
            own_url = f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/browse/OSI-{own_issue.sequence_id}"
            r_other_unfurl = api_client.post(
                BOT_URL,
                _activity(activity_type="invoke", name="composeExtension/queryLink", value={"url": other_url}),
                format="json",
            )
            assert r_other_unfurl.json()["composeExtension"]["attachments"] == []

            r_own_unfurl = api_client.post(
                BOT_URL,
                _activity(activity_type="invoke", name="composeExtension/queryLink", value={"url": own_url}),
                format="json",
            )
            assert len(r_own_unfurl.json()["composeExtension"]["attachments"]) == 1

            # Cannot fetch other's issue via key command
            api_client.post(BOT_URL, _activity(text=f"OSI-{other_issue.sequence_id}"), format="json")
            assert sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"] == "Work item not found"

            # Search only returns own issue and cannot probe private project's custom property
            api_client.post(BOT_URL, _activity(text="search cf[SecretBudget] = 100"), format="json")
            assert sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"] == "OQL syntax error"

            # Guest cannot log time
            api_client.post(BOT_URL, _activity(text=f"log 1h on OSI-{own_issue.sequence_id}"), format="json")
            assert sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"] == "Permission denied"

    @pytest.mark.django_db
    def test_message_commands_search_multi_workspace_and_timesheet_activities(
        self, api_client, settings, workspace, create_user, teams_project
    ):
        settings.TEAMS_BOT_APP_ID = "bot-app-id"
        settings.TEAMS_BOT_APP_PASSWORD = "bot-password"
        settings.TEAMS_BOT_DEFAULT_WORKSPACE = workspace.slug
        settings.APP_BASE_URL = "https://d3go7t1io89c7p.cloudfront.net"
        project, states = teams_project

        # Second workspace for multi-workspace fallback check
        ws2 = Workspace.objects.create(name="Client Two", owner=create_user, slug="client-two")
        WorkspaceMember.objects.create(workspace=ws2, member=create_user, role=20)
        proj2 = Project.objects.create(name="Alpha", identifier="ALP", workspace=ws2)
        ProjectMember.objects.create(workspace=ws2, project=proj2, member=create_user, role=20, is_active=True)
        ws2_state = State.objects.create(name="Todo", project=proj2, workspace=ws2, group="unstarted", default=True)
        ws2_issue = Issue.objects.create(name="Cross-workspace item", project=proj2, workspace=ws2, state=ws2_state)

        act_disc = TimesheetActivity.objects.create(name="Discovery", project=project, workspace=workspace, sort_order=1)
        act_poc = TimesheetActivity.objects.create(name="POC / demo", project=project, workspace=workspace, sort_order=2)

        i_high = Issue.objects.create(
            name="Critical bug",
            priority="high",
            project=project,
            workspace=workspace,
            state=states["in_progress"],
            lead=create_user,
        )
        IssueAssignee.objects.create(issue=i_high, assignee=create_user, project=project, workspace=workspace)

        sent_replies = []

        def fake_send_reply(_self, service_url, conv_id, act_id, reply, tenant_id=None):
            sent_replies.append(reply)

        with (
            patch("plane.app.views.teams_bot.verify_bot_framework_jwt", return_value={"aud": "bot-app-id"}),
            patch("plane.app.views.teams_bot.TeamsBotClient.get_member_email", return_value=create_user.email),
            patch("plane.app.views.teams_bot.TeamsBotClient.send_reply", new=fake_send_reply),
        ):
            # HTML-encoded Teams channel message
            api_client.post(
                BOT_URL,
                _activity(
                    text='<p><at id="0">Osiris</at>&nbsp;search priority = &ldquo;high&rdquo; AND status != &quot;Done&quot;</p>'
                ),
                format="json",
            )
            search_card = sent_replies[-1]["attachments"][0]["content"]
            assert search_card["body"][0]["text"] == "OQL Search Results"
            assert "Critical bug" in search_card["body"][2]["text"]

            # Multi-workspace key lookup falls back to ws2
            api_client.post(BOT_URL, _activity(text=f"ALP-{ws2_issue.sequence_id}"), format="json")
            assert (
                sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"]
                == f"[ALP-{ws2_issue.sequence_id}] Cross-workspace item"
            )

            # Logging without [Activity] on project with >1 activities prompts user
            api_client.post(BOT_URL, _activity(text=f"log 2h on OSI-{i_high.sequence_id}"), format="json")
            assert sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"] == "Activity required"
            assert IssueWorkLog.objects.filter(issue=i_high).count() == 0

            # Logging with [Activity] succeeds and accumulates
            api_client.post(
                BOT_URL,
                _activity(text=f"log 2h on OSI-{i_high.sequence_id} [POC / demo] Workshop"),
                format="json",
            )
            assert f"Logged 2h on OSI-{i_high.sequence_id}" in sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"]

            api_client.post(
                BOT_URL,
                _activity(text=f"log 30m on OSI-{i_high.sequence_id} [POC / demo] Follow-up"),
                format="json",
            )
            day = i_high._project_today()
            work_log = IssueWorkLog.objects.get(issue=i_high, member=create_user, day=day, activity=act_poc)
            assert work_log.minutes == 150
            assert work_log.note == "Workshop; Follow-up"

            # Single active activity auto-selects on proj2
            TimesheetActivity.objects.create(name="Delivery", project=proj2, workspace=ws2, sort_order=1)
            api_client.post(BOT_URL, _activity(text=f"log 1h on ALP-{ws2_issue.sequence_id}"), format="json")
            assert f"Logged 1h on ALP-{ws2_issue.sequence_id}" in sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"]

            # Locked week rejects logging
            TimesheetWeek.objects.create(
                workspace=workspace,
                member=create_user,
                week_start=week_start(day),
                status=TimesheetWeek.Status.SUBMITTED,
                submitted_at=timezone.now(),
            )
            api_client.post(
                BOT_URL,
                _activity(text=f"log 1h on OSI-{i_high.sequence_id} [{act_disc.name}]"),
                format="json",
            )
            assert sent_replies[-1]["attachments"][0]["content"]["body"][0]["text"] == "Timesheet locked"

    @pytest.mark.django_db
    def test_celery_import_async_dispatch_and_archived_url_message(
        self, api_client, settings, workspace, create_user, teams_project
    ):
        from plane.bgtasks.teams_bot_task import process_teams_bot_message

        assert "plane.bgtasks.teams_bot_task" in settings.CELERY_IMPORTS

        settings.TEAMS_BOT_APP_ID = "bot-app-id"
        settings.TEAMS_BOT_APP_PASSWORD = "bot-password"
        settings.TEAMS_BOT_DEFAULT_WORKSPACE = workspace.slug
        settings.APP_BASE_URL = "https://d3go7t1io89c7p.cloudfront.net"
        settings.TEAMS_BOT_ASYNC_MESSAGES = True

        project, states = teams_project
        archived_issue = Issue.objects.create(
            name="Archived chat lookup",
            priority="medium",
            project=project,
            workspace=workspace,
            state=states["done"],
            archived_at=timezone.now().date(),
        )
        archived_url = (
            f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/projects/{project.id}/archives/issues/{archived_issue.id}/"
        )

        with (
            patch("plane.app.views.teams_bot.verify_bot_framework_jwt", return_value={"aud": "bot-app-id"}),
            patch("plane.app.views.teams_bot.process_teams_bot_message.delay") as mock_delay,
        ):
            res = api_client.post(BOT_URL, _activity(text=archived_url), format="json")
            assert res.status_code == status.HTTP_200_OK
            assert mock_delay.call_count == 1
            call_kwargs = mock_delay.call_args.kwargs

        sent_replies = []

        def fake_send_reply(_self, service_url, conv_id, act_id, reply, tenant_id=None):
            sent_replies.append(reply)

        with (
            patch("plane.utils.teams_bot.TeamsBotClient.get_member_email", return_value=create_user.email),
            patch("plane.utils.teams_bot.TeamsBotClient.send_reply", new=fake_send_reply),
        ):
            process_teams_bot_message(**call_kwargs)

        assert len(sent_replies) == 1
        card = sent_replies[0]["attachments"][0]["content"]
        assert card["body"][0]["text"] == f"[OSI-{archived_issue.sequence_id}] Archived chat lookup"
        assert card["actions"][0]["url"] == (
            f"https://d3go7t1io89c7p.cloudfront.net/{workspace.slug}/projects/{project.id}/archives/issues/{archived_issue.id}"
        )
