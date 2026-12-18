# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import base64
import hashlib
import hmac
import json
import time

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Board, Issue, Project, ProjectMember, State, User, Workspace, WorkspaceMember


def _mint_acting_token(email: str, secret: str, exp_offset: int = 300) -> str:
    payload = json.dumps({"email": email, "exp": int(time.time()) + exp_offset}, separators=(",", ":"))
    payload_b64 = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"max_act.{payload_b64}.{sig}"


@pytest.mark.contract
class TestMaxBotPerUserAuth:
    """Verify HMAC-signed Max acting-as tokens strictly enforce per-user Plane RBAC."""

    @pytest.mark.django_db
    def test_acting_token_enforces_user_workspace_and_project_permissions(self, settings):
        settings.MAX_BOT_SERVICE_TOKEN = "max-svc-super-secret-token"

        member_user = User.objects.create(
            email="member@osius.com",
            username="member_user",
            first_name="Member",
            last_name="User",
            is_active=True,
        )
        outsider_user = User.objects.create(
            email="outsider@osius.com",
            username="outsider_user",
            first_name="Outsider",
            last_name="User",
            is_active=True,
        )

        ws = Workspace.objects.create(name="DE Presales", slug="de-presales-rbac", owner=member_user)
        WorkspaceMember.objects.create(workspace=ws, member=member_user, role=20, is_active=True)
        proj = Project.objects.create(workspace=ws, name="Secret Project", identifier="SEC", created_by=member_user)
        ProjectMember.objects.create(workspace=ws, project=proj, member=member_user, role=20, is_active=True)

        client = APIClient()
        boards_url = f"/api/v1/workspaces/{ws.slug}/boards/"

        # 1. Authorized workspace member can create & list boards (and created_by == member_user)
        member_tok = _mint_acting_token("member@osius.com", settings.MAX_BOT_SERVICE_TOKEN)
        create_res = client.post(
            boards_url,
            {"name": "Max Created Board", "project_id": str(proj.id)},
            format="json",
            HTTP_X_API_KEY=member_tok,
        )
        assert create_res.status_code == status.HTTP_201_CREATED
        assert Board.objects.get(pk=create_res.data["id"]).created_by_id == member_user.id

        # 2. Outsider (valid active user, NOT in workspace) is denied with 403 Forbidden
        outsider_tok = _mint_acting_token("outsider@osius.com", settings.MAX_BOT_SERVICE_TOKEN)
        denied_res = client.get(boards_url, HTTP_X_API_KEY=outsider_tok)
        assert denied_res.status_code == status.HTTP_403_FORBIDDEN

        # 3. Unknown email is rejected with 401/403 AuthenticationFailed
        unknown_tok = _mint_acting_token("nobody@osius.com", settings.MAX_BOT_SERVICE_TOKEN)
        unknown_res = client.get(boards_url, HTTP_X_API_KEY=unknown_tok)
        assert unknown_res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

        # 4. Tampered signature is rejected
        bad_sig_tok = _mint_acting_token("member@osius.com", "wrong-service-secret")
        bad_sig_res = client.get(boards_url, HTTP_X_API_KEY=bad_sig_tok)
        assert bad_sig_res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

        # 5. Expired token is rejected
        expired_tok = _mint_acting_token("member@osius.com", settings.MAX_BOT_SERVICE_TOKEN, exp_offset=-60)
        expired_res = client.get(boards_url, HTTP_X_API_KEY=expired_tok)
        assert expired_res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

        # 6. Disabled service token rejects all acting tokens
        settings.MAX_BOT_SERVICE_TOKEN = ""
        disabled_res = client.get(boards_url, HTTP_X_API_KEY=member_tok)
        assert disabled_res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    @pytest.mark.django_db
    def test_workspace_wide_and_project_pql_reviewer_lead_filtering(self, settings):
        settings.MAX_BOT_SERVICE_TOKEN = "max-svc-pql-secret"

        reviewer_user = User.objects.create(
            email="reviewer@osidigital.com",
            username="reviewer_user",
            first_name="Srikanth",
            last_name="Doddi",
            is_active=True,
        )
        other_user = User.objects.create(
            email="other@osidigital.com",
            username="other_user",
            first_name="Other",
            last_name="Member",
            is_active=True,
        )

        ws = Workspace.objects.create(name="DE Presales", slug="de-presales-pql", owner=reviewer_user)
        WorkspaceMember.objects.create(workspace=ws, member=reviewer_user, role=20, is_active=True)
        WorkspaceMember.objects.create(workspace=ws, member=other_user, role=15, is_active=True)

        proj_a = Project.objects.create(workspace=ws, name="DE Presales", identifier="DEPRE", created_by=reviewer_user)
        proj_b = Project.objects.create(workspace=ws, name="DE 2027", identifier="DE27", created_by=reviewer_user)
        proj_secret = Project.objects.create(workspace=ws, name="Private Proj", identifier="PRIV", created_by=other_user)

        ProjectMember.objects.create(workspace=ws, project=proj_a, member=reviewer_user, role=20, is_active=True)
        ProjectMember.objects.create(workspace=ws, project=proj_b, member=reviewer_user, role=20, is_active=True)
        # reviewer_user is NOT a member of proj_secret!
        ProjectMember.objects.create(workspace=ws, project=proj_secret, member=other_user, role=20, is_active=True)

        st_a_open = State.objects.create(workspace=ws, project=proj_a, name="In Progress", group="started", color="#f59e0b", sequence=1000)
        st_a_done = State.objects.create(workspace=ws, project=proj_a, name="Done", group="completed", color="#22c55e", sequence=2000)
        st_b_open = State.objects.create(workspace=ws, project=proj_b, name="Todo", group="unstarted", color="#3b82f6", sequence=1000)
        st_s_open = State.objects.create(workspace=ws, project=proj_secret, name="Todo", group="unstarted", color="#3b82f6", sequence=1000)

        t_open_rev = Issue.objects.create(workspace=ws, project=proj_a, name="Open Review Item", state=st_a_open, reviewer=reviewer_user, created_by=other_user)
        t_done_rev = Issue.objects.create(workspace=ws, project=proj_a, name="Done Review Item", state=st_a_done, reviewer=reviewer_user, created_by=other_user)
        t_lead_b = Issue.objects.create(workspace=ws, project=proj_b, name="Lead Item in B", state=st_b_open, lead=reviewer_user, created_by=other_user)
        # Even if set as reviewer on proj_secret, user has NO project access so it MUST be hidden!
        Issue.objects.create(workspace=ws, project=proj_secret, name="Secret Review Item", state=st_s_open, reviewer=reviewer_user, created_by=other_user)

        client = APIClient()
        tok = _mint_acting_token("reviewer@osius.com", settings.MAX_BOT_SERVICE_TOKEN)

        # 1. Workspace-wide PQL: open items where currentUser() is reviewer
        ws_url = f"/api/v1/workspaces/{ws.slug}/work-items/"
        res_open = client.get(
            ws_url,
            {"pql": "reviewer = currentUser() AND stateGroup IN openStates()"},
            HTTP_X_API_KEY=tok,
        )
        assert res_open.status_code == status.HTTP_200_OK
        ids_open = [str(item["id"]) for item in res_open.data["results"]]
        assert ids_open == [str(t_open_rev.id)]

        # 2. Workspace-wide PQL: all items where currentUser() is reviewer (both open & done, still excludes proj_secret)
        res_all = client.get(ws_url, {"pql": "reviewer = currentUser()"}, HTTP_X_API_KEY=tok)
        assert res_all.status_code == status.HTTP_200_OK
        assert {str(item["id"]) for item in res_all.data["results"]} == {str(t_open_rev.id), str(t_done_rev.id)}

        # 3. Workspace-wide PQL: lead = currentUser() across proj_b
        res_lead = client.get(ws_url, {"pql": "lead = currentUser()"}, HTTP_X_API_KEY=tok)
        assert res_lead.status_code == status.HTTP_200_OK
        assert [str(item["id"]) for item in res_lead.data["results"]] == [str(t_lead_b.id)]

        # 4. Project-scoped PQL works on /projects/<id>/work-items/
        proj_url = f"/api/v1/workspaces/{ws.slug}/projects/{proj_a.id}/work-items/"
        res_proj = client.get(proj_url, {"pql": "reviewer = currentUser() AND stateGroup IN openStates()"}, HTTP_X_API_KEY=tok)
        assert res_proj.status_code == status.HTTP_200_OK
        assert [str(item["id"]) for item in res_proj.data["results"]] == [str(t_open_rev.id)]

        # 5. Invalid PQL returns 400 with clean message
        res_bad = client.get(ws_url, {"pql": "nonexistentField = 123"}, HTTP_X_API_KEY=tok)
        assert res_bad.status_code == status.HTTP_400_BAD_REQUEST
        assert "pql" in res_bad.data
