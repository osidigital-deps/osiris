# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.urls import reverse
from rest_framework import status

from plane.db.models import Board, Issue, Project, ProjectMember, State, Workspace, WorkspaceMember


@pytest.mark.contract
class TestBoardAPI:
    """Contract tests for workspace infinite-canvas Boards and live Plane work item integration."""

    @pytest.fixture
    def workspace_setup(self, create_user):
        workspace = Workspace.objects.create(name="Design Studio", slug="design-studio", owner=create_user)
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
        in_progress = State.objects.create(
            workspace=workspace,
            project=project,
            name="In Progress",
            color="#F59E0B",
            group="started",
            sequence=2000,
        )
        return {
            "user": create_user,
            "workspace": workspace,
            "project": project,
            "backlog": backlog,
            "in_progress": in_progress,
        }

    @pytest.mark.django_db
    def test_board_crud_star_and_duplicate(self, session_client, workspace_setup):
        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]

        list_url = reverse("workspace-boards", kwargs={"slug": ws.slug})
        create_res = session_client.post(
            list_url,
            {
                "name": "Q4 Architecture Board",
                "project_id": str(proj.id),
                "template_key": "flowchart",
                "data": {
                    "version": 1,
                    "nodes": [
                        {"id": "s1", "type": "sticky", "x": 10, "y": 20, "width": 180, "height": 180, "fill": "#FEF08A", "text": "Idea"}
                    ],
                    "edges": [],
                },
            },
            format="json",
        )
        assert create_res.status_code == status.HTTP_201_CREATED
        board_id = create_res.data["id"]
        assert create_res.data["name"] == "Q4 Architecture Board"
        assert create_res.data["project_identifier"] == "CORE"
        assert create_res.data["thumbnail_summary"]["sticky_count"] == 1

        # Star and update board
        detail_url = reverse("workspace-board-detail", kwargs={"slug": ws.slug, "pk": board_id})
        patch_res = session_client.patch(
            detail_url,
            {"name": "Q4 Architecture v2", "is_starred": True},
            format="json",
        )
        assert patch_res.status_code == status.HTTP_200_OK
        assert patch_res.data["name"] == "Q4 Architecture v2"
        assert patch_res.data["is_starred"] is True

        # Filter starred boards
        starred_res = session_client.get(f"{list_url}?starred=true")
        assert starred_res.status_code == status.HTTP_200_OK
        assert len(starred_res.data) == 1

        # Duplicate board
        dup_url = reverse("workspace-board-duplicate", kwargs={"slug": ws.slug, "pk": board_id})
        dup_res = session_client.post(dup_url, {}, format="json")
        assert dup_res.status_code == status.HTTP_201_CREATED
        assert dup_res.data["name"] == "Q4 Architecture v2 (Copy)"
        assert Board.objects.filter(workspace=ws).count() == 2

        # Delete original board
        del_res = session_client.delete(detail_url)
        assert del_res.status_code == status.HTTP_204_NO_CONTENT
        assert Board.objects.filter(workspace=ws).count() == 1

    @pytest.mark.django_db
    def test_board_private_vs_public_visibility(self, session_client, workspace_setup):
        from rest_framework.test import APIClient
        from plane.db.models import User

        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]

        # Create a second regular workspace member (non-admin)
        teammate = User.objects.create(
            email="board-teammate@example.com",
            username="board-teammate",
            first_name="Teammate",
            last_name="Member",
            is_active=True,
        )
        WorkspaceMember.objects.create(workspace=ws, member=teammate, role=15, is_active=True)
        teammate_client = APIClient()
        teammate_client.force_authenticate(user=teammate)

        list_url = reverse("workspace-boards", kwargs={"slug": ws.slug})

        # 1. New boards default to Public
        create_res = session_client.post(list_url, {"name": "Roadmap", "project_id": str(proj.id)}, format="json")
        assert create_res.status_code == status.HTTP_201_CREATED
        assert create_res.data["is_public"] is True
        assert create_res.data["visibility"] == "public"
        assert create_res.data["is_owner"] is True
        public_board_id = create_res.data["id"]

        # 2. Explicitly private board on create -> teammate cannot see or reach it
        priv_create_res = session_client.post(
            list_url, {"name": "Comp Review", "project_id": str(proj.id), "is_public": False}, format="json"
        )
        assert priv_create_res.status_code == status.HTTP_201_CREATED
        assert priv_create_res.data["is_public"] is False
        private_board_id = priv_create_res.data["id"]
        detail_url = reverse("workspace-board-detail", kwargs={"slug": ws.slug, "pk": private_board_id})

        tm_list_ids = {b["id"] for b in teammate_client.get(list_url).data}
        assert public_board_id in tm_list_ids
        assert private_board_id not in tm_list_ids
        assert teammate_client.get(detail_url).status_code == status.HTTP_404_NOT_FOUND
        assert teammate_client.patch(detail_url, {"name": "Hijack"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert teammate_client.delete(detail_url).status_code == status.HTTP_404_NOT_FOUND
        assert (
            teammate_client.patch(detail_url, {"is_public": True}, format="json").status_code
            == status.HTTP_404_NOT_FOUND
        )

        # 3. Owner makes it Public -> teammate can list/read/share-link it, but still cannot toggle visibility
        pub_res = session_client.patch(detail_url, {"visibility": "public"}, format="json")
        assert pub_res.status_code == status.HTTP_200_OK
        assert pub_res.data["is_public"] is True
        assert pub_res.data["can_change_visibility"] is True

        tm_board = teammate_client.get(detail_url)
        assert tm_board.status_code == status.HTTP_200_OK
        assert tm_board.data["can_change_visibility"] is False
        assert (
            teammate_client.patch(detail_url, {"visibility": "private"}, format="json").status_code
            == status.HTTP_403_FORBIDDEN
        )
        # A non-owner CAN delete a Public board - that part of today's behavior is unchanged.
        assert teammate_client.delete(detail_url).status_code == status.HTTP_204_NO_CONTENT

    @pytest.mark.django_db
    def test_board_ticket_quick_create_search_hydrate_and_update(self, session_client, workspace_setup):
        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]
        in_progress = workspace_setup["in_progress"]

        # Quick-create a real Plane ticket from the board
        quick_create_url = reverse("workspace-board-issue-quick-create", kwargs={"slug": ws.slug})
        issue_res = session_client.post(
            quick_create_url,
            {
                "project_id": str(proj.id),
                "name": "Build infinite canvas pen engine",
                "priority": "high",
            },
            format="json",
        )
        assert issue_res.status_code == status.HTTP_201_CREATED
        issue_data = issue_res.data["issue"]
        assert issue_data["identifier"] == "CORE-1"
        assert issue_data["state_name"] == "Backlog"
        assert Issue.objects.filter(pk=issue_data["id"]).exists()

        # Search issues across workspace
        search_url = reverse("workspace-board-issue-search", kwargs={"slug": ws.slug})
        search_res = session_client.get(f"{search_url}?q=CORE-1")
        assert search_res.status_code == status.HTTP_200_OK
        assert len(search_res.data["issues"]) == 1
        assert search_res.data["issues"][0]["id"] == issue_data["id"]

        # Create board referencing this ticket node and verify live hydration
        list_url = reverse("workspace-boards", kwargs={"slug": ws.slug})
        board_res = session_client.post(
            list_url,
            {
                "name": "Sprint Planning",
                "data": {
                    "version": 1,
                    "nodes": [
                        {
                            "id": "ticket-1",
                            "type": "ticket",
                            "x": 100,
                            "y": 100,
                            "width": 310,
                            "height": 136,
                            "issueId": issue_data["id"],
                            "projectId": str(proj.id),
                        }
                    ],
                    "edges": [],
                },
            },
            format="json",
        )
        assert board_res.status_code == status.HTTP_201_CREATED
        assert issue_data["id"] in board_res.data["linked_issues"]
        assert str(proj.id) in board_res.data["project_states"]

        # Quick-update ticket state directly from the board card
        update_url = reverse(
            "workspace-board-issue-quick-update",
            kwargs={"slug": ws.slug, "issue_id": issue_data["id"]},
        )
        upd_res = session_client.patch(update_url, {"state_id": str(in_progress.id)}, format="json")
        assert upd_res.status_code == status.HTTP_200_OK
        assert upd_res.data["state_name"] == "In Progress"

        # Re-fetch board and confirm live hydrated state reflects the update
        detail_url = reverse("workspace-board-detail", kwargs={"slug": ws.slug, "pk": board_res.data["id"]})
        refreshed = session_client.get(detail_url)
        assert refreshed.status_code == status.HTTP_200_OK
        assert refreshed.data["linked_issues"][issue_data["id"]]["state_name"] == "In Progress"

        # Atomic elements mutation (used by MCP manage_elements)
        elements_url = reverse("workspace-board-elements", kwargs={"slug": ws.slug, "pk": board_res.data["id"]})
        elem_res = session_client.post(
            elements_url,
            {
                "add_nodes": [{"id": "note-1", "type": "sticky", "text": "Convert me to a ticket", "x": 40, "y": 40}],
                "add_edges": [{"fromNodeId": "note-1", "toNodeId": "ticket-1", "label": "related"}],
            },
            format="json",
        )
        assert elem_res.status_code == status.HTTP_200_OK
        assert len(elem_res.data["added_nodes"]) == 1
        assert len(elem_res.data["added_edges"]) == 1

        # Create a brand-new Plane ticket by converting note-1 in place (used by MCP create_ticket)
        tickets_url = reverse("workspace-board-tickets", kwargs={"slug": ws.slug, "pk": board_res.data["id"]})
        conv_res = session_client.post(
            tickets_url,
            {
                "mode": "create",
                "project_id": str(proj.id),
                "name": "Converted from sticky note",
                "priority": "urgent",
                "convert_node_id": "note-1",
            },
            format="json",
        )
        assert conv_res.status_code == status.HTTP_201_CREATED
        assert conv_res.data["placed_nodes"][0]["id"] == "note-1"
        assert conv_res.data["placed_nodes"][0]["type"] == "ticket"
        assert Issue.objects.filter(name="Converted from sticky note").exists()

    @pytest.mark.django_db
    def test_board_generate_architecture_and_arch_nodes(self, session_client, workspace_setup, monkeypatch):
        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]

        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

        list_url = reverse("workspace-boards", kwargs={"slug": ws.slug})
        board_res = session_client.post(
            list_url,
            {"name": "Cloud Architecture Studio", "project_id": str(proj.id)},
            format="json",
        )
        assert board_res.status_code == status.HTTP_201_CREATED
        board_id = board_res.data["id"]

        gen_url = reverse("workspace-board-generate-architecture", kwargs={"slug": ws.slug, "pk": board_id})
        gen_res = session_client.post(
            gen_url,
            {
                "prompt": "AWS Serverless RAG architecture with API Gateway, Lambda, Bedrock, OpenSearch, and S3",
                "direction": "LR",
                "replace": True,
                "apply": True,
                "render_style": "sketch",
            },
            format="json",
        )
        assert gen_res.status_code == status.HTTP_200_OK
        assert gen_res.data["applied"] is True
        assert "eraser_dsl" in gen_res.data
        assert "group " in gen_res.data["eraser_dsl"]
        arch_nodes = [n for n in gen_res.data["nodes"] if n.get("type") == "arch"]
        assert len(arch_nodes) >= 5
        assert len(gen_res.data["edges"]) >= 4

        board = Board.objects.get(pk=board_id)
        assert board.data.get("renderStyle") == "sketch"
        assert len(board.data.get("nodes") or []) == len(gen_res.data["nodes"])

        # Embed this architecture board inside a second Planning Board and confirm live hydration
        planning_res = session_client.post(
            list_url,
            {"name": "Sprint Planning & Markup Board", "project_id": str(proj.id)},
            format="json",
        )
        assert planning_res.status_code == status.HTTP_201_CREATED
        planning_id = planning_res.data["id"]

        embed_url = reverse("workspace-board-elements", kwargs={"slug": ws.slug, "pk": planning_id})
        embed_res = session_client.post(
            embed_url,
            {
                "add_nodes": [
                    {
                        "id": "embed-1",
                        "type": "embed",
                        "sourceBoardId": board_id,
                        "title": "Cloud Architecture Studio",
                        "locked": True,
                        "x": 80,
                        "y": 80,
                        "width": 760,
                        "height": 460,
                    }
                ]
            },
            format="json",
        )
        assert embed_res.status_code == status.HTTP_200_OK
        assert board_id in embed_res.data["embedded_boards"]
        assert len(embed_res.data["embedded_boards"][board_id]["nodes"]) == len(gen_res.data["nodes"])

    @pytest.mark.django_db
    def test_board_arch_catalog_apply_code_and_style(self, session_client, workspace_setup):
        ws = workspace_setup["workspace"]
        proj = workspace_setup["project"]

        # 1. Architecture catalog endpoint (106+ icons & 18+ VPC/Subnet/Cloud/K8s zones)
        catalog_url = reverse("workspace-board-arch-catalog", kwargs={"slug": ws.slug})
        cat_res = session_client.get(catalog_url)
        assert cat_res.status_code == status.HTTP_200_OK
        assert cat_res.data["icon_count"] >= 100
        assert cat_res.data["zone_count"] >= 18
        icon_keys = {item["iconKey"] for item in cat_res.data["icons"]}
        zone_keys = {item["key"] for item in cat_res.data["zones"]}
        assert {"salesforce", "oracle-db", "snowflake", "azure-aks", "aws-vpc-gw", "kubernetes"}.issubset(icon_keys)
        assert {"vpc", "private-subnet", "k8s-namespace", "aws-cloud"}.issubset(zone_keys)

        ent_res = session_client.get(f"{catalog_url}?category=enterprise&search=salesforce")
        assert ent_res.status_code == status.HTTP_200_OK
        assert any(item["iconKey"] == "salesforce" for item in ent_res.data["icons"])
        assert all(item["provider"] == "enterprise" for item in ent_res.data["icons"])

        # 2. Apply Eraser Diagram-as-Code to a board
        list_url = reverse("workspace-boards", kwargs={"slug": ws.slug})
        board_res = session_client.post(
            list_url,
            {"name": "Enterprise Integration Map", "project_id": str(proj.id)},
            format="json",
        )
        assert board_res.status_code == status.HTTP_201_CREATED
        board_id = board_res.data["id"]

        apply_url = reverse("workspace-board-apply-code", kwargs={"slug": ws.slug, "pk": board_id})
        dsl = """
direction right

group "AWS VPC" {
  sf [icon: salesforce, label: "Salesforce CRM"]
  ora [icon: oracle-db, label: "Oracle ERP"]
  lake [icon: snowflake, label: "Snowflake"]
}

sf > ora: REST Sync
ora > lake: CDC Stream
"""
        apply_res = session_client.post(
            apply_url,
            {"code": dsl, "replace": True, "render_style": "sketch"},
            format="json",
        )
        assert apply_res.status_code == status.HTTP_200_OK
        assert apply_res.data["applied"] is True
        frames = [n for n in apply_res.data["nodes"] if n.get("type") == "frame"]
        arch_nodes = [n for n in apply_res.data["nodes"] if n.get("type") == "arch"]
        assert len(frames) == 1
        assert frames[0].get("badge") == "VPC"
        assert {n["iconKey"] for n in arch_nodes} == {"salesforce", "oracle-db", "snowflake"}
        assert len(apply_res.data["edges"]) == 2
        assert "eraser_dsl" in apply_res.data

        # 3. Auto-fill provider/accentColor for arch node added via elements endpoint + sticky annotation
        elements_url = reverse("workspace-board-elements", kwargs={"slug": ws.slug, "pk": board_id})
        elem_res = session_client.post(
            elements_url,
            {
                "add_nodes": [
                    {"id": "extra-arch", "type": "arch", "iconKey": "snowflake", "text": "Analytics WH", "x": 60, "y": 520},
                    {"id": "review-sticky", "type": "sticky", "text": "Check latency SLA", "x": 320, "y": 520},
                ]
            },
            format="json",
        )
        assert elem_res.status_code == status.HTTP_200_OK
        added_arch = next(n for n in elem_res.data["added_nodes"] if n["id"] == "extra-arch")
        assert added_arch["provider"] == "data"
        assert added_arch["accentColor"] == "#29B5E8"

        # 4. Toggle Annotate Lock & Render Style via PATCH /style/
        style_url = reverse("workspace-board-style", kwargs={"slug": ws.slug, "pk": board_id})
        lock_res = session_client.patch(
            style_url,
            {"render_style": "sketch", "lock_diagram": True},
            format="json",
        )
        assert lock_res.status_code == status.HTTP_200_OK
        assert lock_res.data["renderStyle"] == "sketch"
        assert lock_res.data["affected_backdrop_nodes"] >= 5

        board = Board.objects.get(pk=board_id)
        by_id = {n["id"]: n for n in board.data["nodes"]}
        assert by_id["extra-arch"]["locked"] is True
        assert by_id["review-sticky"].get("locked") is not True

        unlock_res = session_client.patch(
            style_url,
            {"render_style": "clean", "lock_diagram": False},
            format="json",
        )
        assert unlock_res.status_code == status.HTTP_200_OK
        assert unlock_res.data["renderStyle"] == "clean"
        assert unlock_res.data["affected_backdrop_nodes"] >= 5
        board.refresh_from_db()
        assert board.data["renderStyle"] == "clean"
        assert all(not n.get("locked") for n in board.data["nodes"])

    @pytest.mark.django_db
    def test_board_generate_architecture_uses_anthropic_api_key(self, session_client, workspace_setup, monkeypatch):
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
                    "title": "Salesforce to Snowflake Sync",
                    "direction": "LR",
                    "groups": [{"id": "g1", "title": "AWS VPC"}],
                    "nodes": [
                        {"id": "sf", "label": "Salesforce CRM", "sublabel": "REST API", "icon_key": "salesforce", "group_id": "g1"},
                        {"id": "lake", "label": "Snowflake", "sublabel": "Warehouse", "icon_key": "snowflake", "group_id": "g1"},
                    ],
                    "edges": [{"from_id": "sf", "to_id": "lake", "label": "CDC Sync", "dashed": False}],
                }
                return SimpleNamespace(
                    model="claude-opus-5-5",
                    content=[SimpleNamespace(type="text", text=json.dumps(payload))],
                )

        class FakeAnthropic:
            def __init__(self, api_key, timeout=None):
                captured["api_key"] = api_key
                self.beta = SimpleNamespace(messages=FakeBetaMessages())

        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key-123")
        monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=FakeAnthropic))

        list_url = reverse("workspace-boards", kwargs={"slug": ws.slug})
        board_res = session_client.post(list_url, {"name": "Anthropic Arch Board", "project_id": str(proj.id)}, format="json")
        assert board_res.status_code == status.HTTP_201_CREATED
        board_id = board_res.data["id"]

        gen_url = reverse("workspace-board-generate-architecture", kwargs={"slug": ws.slug, "pk": board_id})
        gen_res = session_client.post(
            gen_url,
            {"prompt": "Sync Salesforce CRM to Snowflake inside an AWS VPC", "apply": True},
            format="json",
        )
        assert gen_res.status_code == status.HTTP_200_OK
        assert captured["api_key"] == "sk-ant-test-key-123"
        assert gen_res.data["model"] == "claude-opus-5-5"
        arch_keys = {n["iconKey"] for n in gen_res.data["nodes"] if n.get("type") == "arch"}
        assert arch_keys == {"salesforce", "snowflake"}
