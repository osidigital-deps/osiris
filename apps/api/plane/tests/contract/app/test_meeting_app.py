# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.urls import reverse
from rest_framework import status

from plane.db.models import Board, Issue, Meeting, Project, ProjectMember, State, Workspace, WorkspaceMember


@pytest.mark.contract
class TestMeetingAPI:
    """Contract tests for Whisper Flow meeting recording, AI/heuristic summary, and ticket generation."""

    @pytest.fixture
    def workspace_setup(self, create_user):
        workspace = Workspace.objects.create(name="Product Ops", slug="product-ops", owner=create_user)
        WorkspaceMember.objects.create(workspace=workspace, member=create_user, role=20, is_active=True)
        project = Project.objects.create(
            workspace=workspace,
            name="Core Platform",
            identifier="CORE",
            created_by=create_user,
        )
        ProjectMember.objects.create(
            workspace=workspace,
            project=project,
            member=create_user,
            role=20,
            is_active=True,
        )
        backlog = State.objects.create(
            workspace=workspace,
            project=project,
            name="Backlog",
            color="#60646C",
            group="backlog",
            sequence=1000,
            default=True,
        )
        board = Board.objects.create(
            workspace=workspace,
            project=project,
            name="Sprint Architecture Board",
            created_by=create_user,
            data={"version": 1, "nodes": [], "edges": []},
        )
        return {
            "user": create_user,
            "workspace": workspace,
            "project": project,
            "backlog": backlog,
            "board": board,
        }

    @pytest.mark.django_db
    def test_meeting_create_with_transcript_analyzes_and_crud(self, session_client, workspace_setup, monkeypatch):
        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]

        # Ensure deterministic offline heuristic fallback (no live network call in contract test)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("LLM_API_KEY", raising=False)

        list_url = reverse("workspace-meetings", kwargs={"slug": ws.slug})
        transcript = (
            "We decided to move all background uploads to 90-second Opus chunks. "
            "Action item: Implement retry logic for failed audio chunks before Friday. "
            "Need to add dark mode validation for the meeting detail page."
        )
        create_res = session_client.post(
            list_url,
            {
                "title": "Q4 Architecture Standup",
                "project_id": str(proj.id),
                "transcript": transcript,
            },
            format="json",
        )
        assert create_res.status_code == status.HTTP_201_CREATED
        meeting_id = create_res.data["id"]
        assert create_res.data["status"] == Meeting.STATUS_COMPLETED
        assert create_res.data["summary"]
        assert len(create_res.data["action_items"]) >= 1

        # List meetings
        list_res = session_client.get(f"{list_url}?search=Architecture")
        assert list_res.status_code == status.HTTP_200_OK
        assert len(list_res.data["meetings"]) == 1
        assert list_res.data["meetings"][0]["id"] == meeting_id

        # Patch title
        detail_url = reverse("workspace-meeting-detail", kwargs={"slug": ws.slug, "pk": meeting_id})
        patch_res = session_client.patch(detail_url, {"title": "Q4 Architecture Standup (Updated)"}, format="json")
        assert patch_res.status_code == status.HTTP_200_OK
        assert patch_res.data["title"] == "Q4 Architecture Standup (Updated)"

        # Delete meeting
        del_res = session_client.delete(detail_url)
        assert del_res.status_code == status.HTTP_204_NO_CONTENT
        assert Meeting.objects.filter(workspace=ws).count() == 0

    @pytest.mark.django_db
    def test_meeting_finalize_auto_creates_tickets_and_drops_on_board(self, session_client, workspace_setup, monkeypatch):
        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]
        board = workspace_setup["board"]

        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("LLM_API_KEY", raising=False)

        # 1. Start an active recording meeting linked to a project and board
        list_url = reverse("workspace-meetings", kwargs={"slug": ws.slug})
        start_res = session_client.post(
            list_url,
            {
                "title": "Sprint 14 Planning",
                "project_id": str(proj.id),
                "board_id": str(board.id),
                "auto_create_tickets": False,
            },
            format="json",
        )
        assert start_res.status_code == status.HTTP_201_CREATED
        assert start_res.data["status"] == Meeting.STATUS_RECORDING
        meeting_id = start_res.data["id"]

        # 2. Finalize meeting with browser transcript
        finalize_url = reverse("workspace-meeting-finalize", kwargs={"slug": ws.slug, "pk": meeting_id})
        fin_res = session_client.post(
            finalize_url,
            {
                "transcript": (
                    "Agreed to launch the new search bar on Monday. "
                    "TODO: Build the live transcript waveform component. "
                    "Follow up: Write unit tests for the meeting ticket generator."
                ),
                "duration_seconds": 420,
                "transcription_provider": "browser_speech",
            },
            format="json",
        )
        assert fin_res.status_code == status.HTTP_200_OK
        assert fin_res.data["status"] == Meeting.STATUS_COMPLETED
        assert fin_res.data["duration_seconds"] == 420
        assert len(fin_res.data["action_items"]) >= 2

        # 3. Convert action items into real Plane Issues and drop them onto the Miro Board
        create_tickets_url = reverse("workspace-meeting-create-tickets", kwargs={"slug": ws.slug, "pk": meeting_id})
        ticket_res = session_client.post(
            create_tickets_url,
            {
                "project_id": str(proj.id),
                "board_id": str(board.id),
            },
            format="json",
        )
        assert ticket_res.status_code == status.HTTP_201_CREATED
        created = ticket_res.data["created_issues"]
        assert len(created) >= 2
        assert ticket_res.data["board_placed_count"] == len(created)
        assert Issue.objects.filter(project=proj).count() == len(created)

        # Verify the Miro Board received a Meeting frame + ticket cards
        board.refresh_from_db()
        nodes = board.data.get("nodes", [])
        frames = [n for n in nodes if n.get("type") == "frame"]
        tickets = [n for n in nodes if n.get("type") == "ticket"]
        assert len(frames) == 1
        assert frames[0]["title"] == "Meeting: Sprint 14 Planning"
        assert len(tickets) == len(created)

    @pytest.mark.django_db
    def test_meeting_private_vs_public_visibility(self, session_client, workspace_setup, monkeypatch):
        from rest_framework.test import APIClient
        from plane.db.models import User

        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]

        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("LLM_API_KEY", raising=False)

        # Create a second regular workspace member (non-admin)
        teammate = User.objects.create(
            email="teammate@example.com",
            username="teammate",
            first_name="Teammate",
            last_name="Member",
            is_active=True,
        )
        WorkspaceMember.objects.create(workspace=ws, member=teammate, role=15, is_active=True)
        teammate_client = APIClient()
        teammate_client.force_authenticate(user=teammate)

        list_url = reverse("workspace-meetings", kwargs={"slug": ws.slug})

        # 1. Creator creates a private meeting (default is_public=False)
        create_res = session_client.post(
            list_url,
            {"title": "1:1 Confidential Sync", "project_id": str(proj.id), "is_public": False},
            format="json",
        )
        assert create_res.status_code == status.HTTP_201_CREATED
        assert create_res.data["is_public"] is False
        assert create_res.data["visibility"] == "private"
        meeting_id = create_res.data["id"]
        detail_url = reverse("workspace-meeting-detail", kwargs={"slug": ws.slug, "pk": meeting_id})

        # Teammate CANNOT see it in list or access it directly
        assert teammate_client.get(list_url).data["meetings"] == []
        assert teammate_client.get(detail_url).status_code == status.HTTP_404_NOT_FOUND
        assert teammate_client.patch(detail_url, {"title": "Hijack"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert teammate_client.delete(detail_url).status_code == status.HTTP_404_NOT_FOUND

        # 2. Owner makes the meeting Public -> teammate can now list & read it, but cannot toggle visibility or delete
        pub_res = session_client.patch(detail_url, {"is_public": True}, format="json")
        assert pub_res.status_code == status.HTTP_200_OK
        assert pub_res.data["is_public"] is True
        assert pub_res.data["visibility"] == "public"

        tm_list = teammate_client.get(f"{list_url}?visibility=public")
        assert len(tm_list.data["meetings"]) == 1
        assert tm_list.data["meetings"][0]["id"] == meeting_id
        assert teammate_client.get(detail_url).status_code == status.HTTP_200_OK
        assert teammate_client.patch(detail_url, {"is_public": False}, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert teammate_client.delete(detail_url).status_code == status.HTTP_403_FORBIDDEN

        # 3. Owner flips it back to Private -> teammate is blocked again
        priv_res = session_client.patch(detail_url, {"is_public": False}, format="json")
        assert priv_res.status_code == status.HTTP_200_OK
        assert priv_res.data["is_public"] is False
        assert teammate_client.get(detail_url).status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.django_db
    def test_meeting_analysis_uses_anthropic_api_key(self, session_client, workspace_setup, monkeypatch):
        import json
        import sys
        from types import SimpleNamespace

        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]

        captured = {}

        class FakeBetaMessages:
            def create(self, **kwargs):
                captured["model"] = kwargs["model"]
                payload = {
                    "summary": "Team aligned on shipping Anthropic-powered AI features.",
                    "notes": ["Switched board and meeting AI from Bedrock to Anthropic API."],
                    "decisions": ["Use ANTHROPIC_API_KEY directly across all AI workflows."],
                    "topics": ["Anthropic API Migration"],
                    "action_items": [
                        {
                            "title": "Verify ANTHROPIC_API_KEY on production",
                            "description": "Confirm SSM parameter /plane/anthropic-api-key is active.",
                            "priority": "high",
                            "assignee_name": "",
                            "due_date": "",
                            "category": "task",
                        }
                    ],
                }
                return SimpleNamespace(
                    model="claude-opus-5-5",
                    content=[SimpleNamespace(type="text", text=json.dumps(payload))],
                )

        class FakeAnthropic:
            def __init__(self, api_key, timeout=None):
                captured["api_key"] = api_key
                self.beta = SimpleNamespace(messages=FakeBetaMessages())

        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-meeting-test-456")
        monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=FakeAnthropic))

        list_url = reverse("workspace-meetings", kwargs={"slug": ws.slug})
        res = session_client.post(
            list_url,
            {
                "title": "AI Provider Sync",
                "project_id": str(proj.id),
                "transcript": "Let us switch all AI features to the Anthropic API with ANTHROPIC_API_KEY.",
            },
            format="json",
        )
        assert res.status_code == status.HTTP_201_CREATED
        assert captured["api_key"] == "sk-ant-meeting-test-456"
        assert res.data["summary_model"] == "claude-opus-5-5"
        assert res.data["summary"] == "Team aligned on shipping Anthropic-powered AI features."
        assert len(res.data["action_items"]) == 1
