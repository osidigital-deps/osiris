# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests for team leave (fork feature)."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import MemberLeave, User, WorkspaceMember


def _user(workspace, name, role):
    user = User.objects.create_user(email=f"{name}@example.com", username=name)
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    return user


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _url(workspace, pk=None):
    return f"/api/workspaces/{workspace.slug}/leaves/" + (f"{pk}/" if pk else "")


def _body(member, start="2026-12-16", end="2026-12-17", **extra):
    return {"member_id": str(member.id), "start_date": start, "end_date": end, **extra}


@pytest.mark.contract
class TestLeave:
    @pytest.mark.django_db
    def test_member_adds_edits_and_deletes_own_leave(self, workspace):
        dev = _user(workspace, "dev", 15)
        client = _client(dev)

        created = client.post(_url(workspace), _body(dev, note="family"), format="json")
        assert created.status_code == 201
        pk = created.json()["id"]

        changed = client.patch(_url(workspace, pk), {"end_date": "2026-12-18"}, format="json")
        assert changed.status_code == 200
        assert changed.json()["start_date"] == "2026-12-16" and changed.json()["end_date"] == "2026-12-18"

        assert [row["id"] for row in client.get(_url(workspace)).json()] == [pk]
        assert client.delete(_url(workspace, pk)).status_code == 204
        assert client.get(_url(workspace)).json() == []

    @pytest.mark.django_db
    def test_only_self_or_admin_can_change_and_see_the_note(self, session_client, workspace):
        dev = _user(workspace, "dev", 15)
        other = _user(workspace, "other", 15)
        pk = _client(dev).post(_url(workspace), _body(dev, note="family"), format="json").json()["id"]
        peer = _client(other)

        assert peer.post(_url(workspace), _body(dev, "2027-01-04", "2027-01-04"), format="json").status_code == 403
        assert peer.patch(_url(workspace, pk), {"note": "x"}, format="json").status_code == 403
        assert peer.delete(_url(workspace, pk)).status_code == 403
        assert peer.get(_url(workspace)).json()[0]["note"] is None
        # session_client is the workspace admin
        assert session_client.get(_url(workspace)).json()[0]["note"] == "family"
        assert session_client.post(_url(workspace), _body(other), format="json").status_code == 201

    @pytest.mark.django_db
    def test_guests_are_kept_out(self, workspace):
        guest = _user(workspace, "guest", 5)
        assert _client(guest).get(_url(workspace)).status_code == 403

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "change",
        [
            {"start_date": "2026-12-18", "end_date": "2026-12-16"},
            {"start_date": "not-a-date"},
            {"end_date": None},
            {"end_date": "2028-01-01"},
            {"member_id": "nope"},
            {"note": "x" * 501},
        ],
    )
    def test_bad_input_is_refused(self, session_client, workspace, change):
        dev = _user(workspace, "dev", 15)
        response = session_client.post(_url(workspace), {**_body(dev), **change}, format="json")
        assert response.status_code == 400
        assert MemberLeave.objects.count() == 0

    @pytest.mark.django_db
    def test_one_persons_leave_cannot_overlap(self, session_client, workspace):
        dev = _user(workspace, "dev", 15)
        assert session_client.post(_url(workspace), _body(dev), format="json").status_code == 201
        overlap = session_client.post(_url(workspace), _body(dev, "2026-12-17", "2026-12-21"), format="json")
        assert overlap.status_code == 400
        after = session_client.post(_url(workspace), _body(dev, "2026-12-18", "2026-12-18"), format="json")
        assert after.status_code == 201
