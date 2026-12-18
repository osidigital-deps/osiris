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

from plane.db.models import Board, Project, ProjectMember, User, Workspace, WorkspaceMember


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
