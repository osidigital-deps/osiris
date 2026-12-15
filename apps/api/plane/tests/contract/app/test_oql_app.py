# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests for OQL validation endpoint and work-item OQL filtering/sorting."""

import datetime as dt
import json

import pytest
from django.utils import timezone
from rest_framework import status

from plane.db.models import (
    CustomProperty,
    CustomPropertyOption,
    CustomPropertyValue,
    Cycle,
    CycleIssue,
    Issue,
    IssueAssignee,
    IssueComment,
    IssueWorkLog,
    Project,
    ProjectMember,
    State,
    User,
)


@pytest.fixture
def oql_project(db, workspace, create_user):
    project = Project.objects.create(name="OQL Core", identifier="OQL", workspace=workspace)
    ProjectMember.objects.create(workspace=workspace, project=project, member=create_user, role=20, is_active=True)
    return project


def _issues_url(slug, project_id):
    return f"/api/workspaces/{slug}/projects/{project_id}/issues/"


def _validate_url(slug):
    return f"/api/workspaces/{slug}/oql/validate/"


@pytest.mark.contract
class TestOqlEndpoints:
    @pytest.mark.django_db
    def test_validate_endpoint_valid_and_invalid(self, session_client, workspace, oql_project):
        ok = session_client.get(
            _validate_url(workspace.slug),
            {"oql": 'priority = high AND status != "Done" ORDER BY updated DESC', "project_id": str(oql_project.id)},
        )
        assert ok.status_code == status.HTTP_200_OK
        assert ok.json()["valid"] is True
        assert ok.json()["order_by"] == "-updated_at"

        bad = session_client.get(_validate_url(workspace.slug), {"oql": "nonexistentField = 1"})
        assert bad.status_code == status.HTTP_200_OK
        assert bad.json()["valid"] is False
        assert isinstance(bad.json()["position"], int)

    @pytest.mark.django_db
    def test_query_param_and_filters_oql_and_no_duplicate_rows(
        self, session_client, workspace, oql_project, create_user
    ):
        another_user = User.objects.create(username="oql_bob_1", email="oql_bob_1@example.com")
        todo = State.objects.create(name="Todo", project=oql_project, workspace=workspace, group="unstarted")
        done = State.objects.create(name="Done", project=oql_project, workspace=workspace, group="completed")

        i1 = Issue.objects.create(
            name="Login SSO fix",
            description_stripped="Handle SAML error",
            priority="high",
            project=oql_project,
            workspace=workspace,
            state=todo,
            target_date=dt.date(2026, 4, 10),
            actual_end_date=dt.date(2026, 4, 12),
        )
        IssueAssignee.objects.create(issue=i1, assignee=create_user, project=oql_project, workspace=workspace)
        # Second assignee verifies M2M filter produces no duplicate rows
        IssueAssignee.objects.create(issue=i1, assignee=another_user, project=oql_project, workspace=workspace)
        IssueComment.objects.create(
            issue=i1,
            actor=create_user,
            comment_html="<p>Reproduced in staging</p>",
            project=oql_project,
            workspace=workspace,
        )

        i2 = Issue.objects.create(
            name="Completed cleanup",
            priority="low",
            project=oql_project,
            workspace=workspace,
            state=done,
            target_date=dt.date(2026, 4, 10),
            actual_end_date=dt.date(2026, 4, 9),
        )

        # Direct ?oql= query with M2M assignee + NOT IN
        res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": 'assignee = currentUser() AND status NOT IN ("Done", "Cancelled")'},
        )
        assert res.status_code == status.HTTP_200_OK
        results = res.json()["results"]
        assert [r["id"] for r in results] == [str(i1.id)]

        # Embedded {"oql": ...} inside ?filters=
        res_filters = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"filters": json.dumps({"oql": 'text ~ "staging" AND actualEndDate > due'})},
        )
        assert res_filters.status_code == status.HTTP_200_OK
        assert [r["id"] for r in res_filters.json()["results"]] == [str(i1.id)]

        # assignee IS EMPTY should match only i2
        res_empty = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "assignee IS EMPTY"},
        )
        assert res_empty.status_code == status.HTTP_200_OK
        assert [r["id"] for r in res_empty.json()["results"]] == [str(i2.id)]

    @pytest.mark.django_db
    def test_timespent_sprint_and_custom_property_oql(
        self, session_client, workspace, oql_project, create_user
    ):
        another_user = User.objects.create(username="oql_bob_2", email="oql_bob_2@example.com")
        todo = State.objects.create(name="Todo", project=oql_project, workspace=workspace, group="unstarted")
        now = timezone.now()
        active_sprint = Cycle.objects.create(
            name="Sprint 1",
            project=oql_project,
            workspace=workspace,
            owned_by=create_user,
            start_date=now - dt.timedelta(days=2),
            end_date=now + dt.timedelta(days=5),
        )
        prop = CustomProperty.objects.create(
            name="Severity",
            property_type="select",
            project=oql_project,
            workspace=workspace,
        )
        opt_high = CustomPropertyOption.objects.create(custom_property=prop, name="Sev1")

        i1 = Issue.objects.create(
            name="Outage",
            priority="urgent",
            project=oql_project,
            workspace=workspace,
            state=todo,
        )
        IssueAssignee.objects.create(issue=i1, assignee=create_user, project=oql_project, workspace=workspace)
        CycleIssue.objects.create(cycle=active_sprint, issue=i1, project=oql_project, workspace=workspace)
        IssueWorkLog.objects.create(
            issue=i1, member=create_user, minutes=150, day=now.date(), project=oql_project, workspace=workspace
        )
        CustomPropertyValue.objects.create(
            issue=i1, custom_property=prop, value_option=opt_high, project=oql_project, workspace=workspace
        )

        i2 = Issue.objects.create(
            name="Minor tweak",
            priority="low",
            project=oql_project,
            workspace=workspace,
            state=todo,
        )
        IssueAssignee.objects.create(issue=i2, assignee=another_user, project=oql_project, workspace=workspace)

        res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {
                "oql": (
                    "sprint IN openSprints() AND timeSpent >= 2h "
                    'AND cf[Severity] = "Sev1" AND assignee = currentUser()'
                )
            },
        )
        assert res.status_code == status.HTTP_200_OK
        assert [r["id"] for r in res.json()["results"]] == [str(i1.id)]

        # timeSpent < 1h should include i2 (zero worklogs) and exclude i1
        res_lt = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "timeSpent < 1h ORDER BY priority ASC"},
        )
        assert res_lt.status_code == status.HTTP_200_OK
        assert [r["id"] for r in res_lt.json()["results"]] == [str(i2.id)]

    @pytest.mark.django_db
    def test_invalid_oql_returns_400(self, session_client, workspace, oql_project):
        res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "bogusField = 1"},
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert res.json()["code"] == "invalid_oql"

        bad_pid = session_client.get(
            _validate_url(workspace.slug),
            {"oql": "priority = high", "project_id": "not-a-uuid"},
        )
        assert bad_pid.status_code == status.HTTP_400_BAD_REQUEST
        assert bad_pid.json()["valid"] is False

    @pytest.mark.django_db
    def test_held_for_null_safe_negation_empty_cf_and_sorting(
        self, session_client, workspace, oql_project, create_user
    ):
        another_user = User.objects.create(username="oql_null_bob", email="oql_null_bob@example.com")
        backlog = State.objects.create(name="Backlog", project=oql_project, workspace=workspace, group="backlog")
        started = State.objects.create(name="In Progress", project=oql_project, workspace=workspace, group="started")
        completed = State.objects.create(name="Done", project=oql_project, workspace=workspace, group="completed")

        prop = CustomProperty.objects.create(
            name="Notes",
            property_type="text",
            project=oql_project,
            workspace=workspace,
        )

        # Blocker item with NULL lead/due/description/held_for
        blocker = Issue.objects.create(
            name="Core API fix",
            description_html="",
            priority="low",
            project=oql_project,
            workspace=workspace,
            state=completed,
        )
        blocker_key = f"{oql_project.identifier}-{blocker.sequence_id}"

        # Held item with lead=create_user, due=2026-05-01, and non-empty CF
        held_item = Issue.objects.create(
            name="Blocked feature",
            description_html="<p>Waiting on upstream</p>",
            priority="urgent",
            project=oql_project,
            workspace=workspace,
            state=backlog,
            lead=create_user,
            held_for=blocker,
            target_date=dt.date(2026, 5, 1),
        )
        CustomPropertyValue.objects.create(
            issue=held_item,
            custom_property=prop,
            value_text="Needs schema",
            project=oql_project,
            workspace=workspace,
        )

        # Third item with lead=another_user, cleared blank CF row, no held_for, no due
        free_item = Issue.objects.create(
            name="Independent task",
            description_html="",
            priority="medium",
            project=oql_project,
            workspace=workspace,
            state=started,
            lead=another_user,
        )
        CustomPropertyValue.objects.create(
            issue=free_item,
            custom_property=prop,
            value_text="",
            project=oql_project,
            workspace=workspace,
        )

        # heldFor works against target Issue key/title (never 500 User FieldError)
        held_res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": f'heldFor = "{blocker_key}"'},
        )
        assert held_res.status_code == status.HTTP_200_OK
        assert [r["id"] for r in held_res.json()["results"]] == [str(held_item.id)]

        # !=, !~, NOT IN must preserve NULL rows on nullable columns/FKs
        not_held_res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": f'heldFor != "{blocker_key}"'},
        )
        assert not_held_res.status_code == status.HTTP_200_OK
        assert {r["id"] for r in not_held_res.json()["results"]} == {str(blocker.id), str(free_item.id)}

        not_lead_res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "lead != currentUser()"},
        )
        assert not_lead_res.status_code == status.HTTP_200_OK
        assert {r["id"] for r in not_lead_res.json()["results"]} == {str(blocker.id), str(free_item.id)}

        not_text_res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": 'text !~ "upstream"'},
        )
        assert not_text_res.status_code == status.HTTP_200_OK
        assert {r["id"] for r in not_text_res.json()["results"]} == {str(blocker.id), str(free_item.id)}

        # cf[Notes] IS EMPTY matches both missing rows and blank cleared rows
        cf_empty_res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "cf[Notes] IS EMPTY"},
        )
        assert cf_empty_res.status_code == status.HTTP_200_OK
        assert {r["id"] for r in cf_empty_res.json()["results"]} == {str(blocker.id), str(free_item.id)}

        # Multi-project comma-separated ?project= does not crash UUID filters
        multi_proj_res = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"project": f"{oql_project.id},{oql_project.id}", "oql": "cf[Notes] IS NOT EMPTY"},
        )
        assert multi_proj_res.status_code == status.HTTP_200_OK
        assert [r["id"] for r in multi_proj_res.json()["results"]] == [str(held_item.id)]

        # ORDER BY stateGroup ASC vs DESC return opposite orderings
        state_asc = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "ORDER BY stateGroup ASC"},
        )
        state_desc = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "ORDER BY stateGroup DESC"},
        )
        assert state_asc.status_code == status.HTTP_200_OK
        assert state_desc.status_code == status.HTTP_200_OK
        assert [r["id"] for r in state_asc.json()["results"]] == [str(held_item.id), str(free_item.id), str(blocker.id)]
        assert [r["id"] for r in state_desc.json()["results"]] == [
            str(blocker.id),
            str(free_item.id),
            str(held_item.id),
        ]

        # ORDER BY priority ASC vs DESC return opposite orderings on both IssueViewSet and IssueListEndpoint
        prio_desc = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "ORDER BY priority DESC"},
        )
        prio_asc = session_client.get(
            _issues_url(workspace.slug, oql_project.id),
            {"oql": "ORDER BY priority ASC"},
        )
        assert prio_desc.status_code == status.HTTP_200_OK
        assert prio_asc.status_code == status.HTTP_200_OK
        assert [r["id"] for r in prio_desc.json()["results"]] == [str(held_item.id), str(free_item.id), str(blocker.id)]
        assert [r["id"] for r in prio_asc.json()["results"]] == [str(blocker.id), str(free_item.id), str(held_item.id)]

        list_url = f"/api/workspaces/{workspace.slug}/projects/{oql_project.id}/issues/list/"
        issue_ids_param = f"{blocker.id},{held_item.id},{free_item.id}"
        list_prio_desc = session_client.get(list_url, {"issues": issue_ids_param, "oql": "ORDER BY priority DESC"})
        list_prio_asc = session_client.get(list_url, {"issues": issue_ids_param, "oql": "ORDER BY priority ASC"})
        assert list_prio_desc.status_code == status.HTTP_200_OK
        assert list_prio_asc.status_code == status.HTTP_200_OK
        assert [r["id"] for r in list_prio_desc.json()] == [str(held_item.id), str(free_item.id), str(blocker.id)]
        assert [r["id"] for r in list_prio_asc.json()] == [str(blocker.id), str(free_item.id), str(held_item.id)]

    @pytest.mark.django_db
    def test_int32_overflow_and_validate_project_permission(self, session_client, workspace, oql_project):
        # 10+ digit numbers must not raise PostgreSQL DataError (HTTP 500)
        for query in [
            'text ~ "9876543210"',
            "key = 9876543210",
            'parent = "OQL-9876543210"',
            'heldFor = "OQL-9876543210"',
        ]:
            res = session_client.get(_issues_url(workspace.slug, oql_project.id), {"oql": query})
            assert res.status_code == status.HTTP_200_OK

        est_overflow = session_client.get(_issues_url(workspace.slug, oql_project.id), {"oql": "estimate = 9876543210"})
        assert est_overflow.status_code == status.HTTP_400_BAD_REQUEST

        # Non-member cannot probe custom property names on a project they do not belong to
        private_project = Project.objects.create(name="Secret Proj", identifier="SEC", workspace=workspace)
        CustomProperty.objects.create(
            name="SecretTier",
            property_type="text",
            project=private_project,
            workspace=workspace,
        )
        forbidden = session_client.get(
            _validate_url(workspace.slug),
            {"project_id": str(private_project.id), "oql": 'cf[SecretTier] = "Top"'},
        )
        assert forbidden.status_code == status.HTTP_403_FORBIDDEN

