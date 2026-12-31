# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests for the review date of a work item (fork feature)."""

import pytest
from rest_framework import status

from plane.db.models import Issue, Project, ProjectMember, State


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Reviews", identifier="REV", workspace=workspace)
    ProjectMember.objects.create(workspace=workspace, project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def issue(project, workspace):
    state = State.objects.create(name="Todo", project=project, workspace=workspace, group="unstarted")
    return Issue.objects.create(name="item", project=project, workspace=workspace, state=state)


def _url(slug, project_id, issue_id=None):
    base = f"/api/workspaces/{slug}/projects/{project_id}/issues/"
    return f"{base}{issue_id}/" if issue_id else base


def _rows(response):
    body = response.json()
    return body["results"] if isinstance(body, dict) else body


@pytest.mark.contract
class TestReviewDate:
    @pytest.mark.django_db
    def test_can_be_set_cleared_and_is_returned(self, session_client, workspace, project, issue):
        url = _url(workspace.slug, project.id, issue.id)
        response = session_client.patch(url, {"review_date": "2027-01-15"}, format="json")
        assert response.status_code == status.HTTP_204_NO_CONTENT

        assert session_client.get(url).json()["review_date"] == "2027-01-15"
        rows = _rows(session_client.get(_url(workspace.slug, project.id)))
        assert [r["review_date"] for r in rows if r["id"] == str(issue.id)] == ["2027-01-15"]

        assert session_client.patch(url, {"review_date": None}, format="json").status_code == 204
        issue.refresh_from_db()
        assert issue.review_date is None

    @pytest.mark.django_db
    def test_list_can_be_ordered_and_queried_by_it(self, session_client, workspace, project, issue):
        later = Issue.objects.create(
            name="later", project=project, workspace=workspace, state=issue.state, review_date="2027-02-01"
        )
        Issue.objects.filter(pk=issue.pk).update(review_date="2027-01-01")
        url = _url(workspace.slug, project.id)

        ordered = _rows(session_client.get(url + "?order_by=-review_date"))
        assert [r["id"] for r in ordered] == [str(later.id), str(issue.id)]

        found = session_client.get(url, {"oql": "reviewDate > 2027-01-15"})
        assert found.status_code == status.HTTP_200_OK
        assert [r["id"] for r in _rows(found)] == [str(later.id)]

    @pytest.mark.django_db
    def test_editing_is_recorded_in_activity(self, project, issue, create_user):
        from plane.bgtasks.issue_activities_task import track_review_date

        activities = []
        track_review_date(
            {"review_date": "2027-01-20"},
            {"review_date": None},
            issue.id,
            project.id,
            project.workspace_id,
            create_user.id,
            activities,
            0,
        )
        assert [(a.field, a.old_value, a.new_value) for a in activities] == [("review_date", "", "2027-01-20")]

    @pytest.mark.django_db
    def test_export_has_the_column(self, issue):
        from plane.utils.exporters.schemas.issue import IssueExportSchema

        issue.review_date = "2027-01-15"
        issue.save()
        issue.refresh_from_db()
        row = IssueExportSchema().serialize(issue, fields=["review_date"])
        assert IssueExportSchema._declared_fields["review_date"].label == "Review Date"
        assert row["review_date"] == "Fri, 15 Jan 2027"

    @pytest.mark.django_db
    def test_set_on_creation(self, session_client, workspace, project, issue):
        response = session_client.post(
            _url(workspace.slug, project.id), {"name": "new", "review_date": "2027-03-01"}, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["review_date"] == "2027-03-01"

    @pytest.mark.django_db
    def test_a_draft_keeps_it_through_to_the_work_item(self, session_client, workspace, project, issue):
        drafts = f"/api/workspaces/{workspace.slug}/draft-issues/"
        payload = {"name": "draft", "project_id": str(project.id), "review_date": "2027-03-02"}
        created = session_client.post(drafts, payload, format="json")
        assert created.status_code == status.HTTP_201_CREATED
        assert created.json()["review_date"] == "2027-03-02"
        draft_id = created.json()["id"]
        assert session_client.get(f"{drafts}{draft_id}/").json()["review_date"] == "2027-03-02"
        assert [r["review_date"] for r in _rows(session_client.get(drafts))] == ["2027-03-02"]

        moved = session_client.post(
            f"/api/workspaces/{workspace.slug}/draft-to-issue/{draft_id}/", payload, format="json"
        )
        assert moved.status_code == status.HTTP_201_CREATED
        assert Issue.objects.get(pk=moved.json()["id"]).review_date.isoformat() == "2027-03-02"
