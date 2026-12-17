"""OSI fork: the board MCP tool creates canvases, manipulates elements, and links/creates Plane tickets."""

from __future__ import annotations

import asyncio
import json
import os

import pytest
import requests
from fastmcp import FastMCP

os.environ.setdefault("PLANE_API_KEY", "test")
os.environ.setdefault("PLANE_WORKSPACE_SLUG", "test")

WS = os.environ["PLANE_WORKSPACE_SLUG"]
BOARD_ID = "22222222-2222-2222-2222-222222222222"
PROJECT_ID = "11111111-1111-1111-1111-111111111111"
ISSUE_ID = "33333333-3333-3333-3333-333333333333"


class FakeResponse:
    status_code = 200
    reason = "OK"
    headers = {"content-type": "application/json"}

    def __init__(self, body=None):
        self.content = json.dumps(body if body is not None else {"ok": True}).encode()
        self.text = self.content.decode()

    def json(self):
        return json.loads(self.text)


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def make(method):
        def handler(self, url, headers=None, params=None, json=None, timeout=None, **_):
            seen.append((method, url, params, json))
            return FakeResponse()

        return handler

    for verb in ("get", "post", "patch", "delete"):
        monkeypatch.setattr(requests.Session, verb, make(verb.upper()))
    return seen


@pytest.fixture(scope="module")
def mcp():
    from plane_mcp.tools import register_tools

    server = FastMCP("fork-board")
    register_tools(server)
    return server


def call(mcp, args):
    return asyncio.new_event_loop().run_until_complete(mcp.call_tool("board", args))


def test_board_crud_and_elements(mcp, calls):
    call(mcp, {"action": "list", "starred": True})
    assert calls[-1][0] == "GET" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/")
    assert calls[-1][2] == {"starred": "true"}

    call(mcp, {"action": "create", "name": "System Architecture", "project_id": PROJECT_ID, "template_key": "flowchart"})
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/")
    assert calls[-1][3]["name"] == "System Architecture"
    assert calls[-1][3]["template_key"] == "flowchart"

    call(mcp, {"action": "retrieve", "board_id": BOARD_ID})
    assert calls[-1][0] == "GET" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/")

    call(
        mcp,
        {
            "action": "manage_elements",
            "board_id": BOARD_ID,
            "add_nodes": [{"type": "sticky", "text": "Build API", "x": 100, "y": 100}],
            "add_edges": [{"fromNodeId": "n1", "toNodeId": "n2", "label": "blocks"}],
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/elements/")
    assert len(calls[-1][3]["add_nodes"]) == 1
    assert calls[-1][3]["add_edges"][0]["label"] == "blocks"

    call(mcp, {"action": "duplicate", "board_id": BOARD_ID})
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/duplicate/")

    call(mcp, {"action": "delete", "board_id": BOARD_ID})
    assert calls[-1][0] == "DELETE" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/")


def test_board_ticket_linking_creation_and_update(mcp, calls):
    call(mcp, {"action": "search_tickets", "query": "CORE-1"})
    assert calls[-1][0] == "GET" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/issues/search/")
    assert calls[-1][2] == {"q": "CORE-1"}

    call(
        mcp,
        {
            "action": "link_tickets",
            "board_id": BOARD_ID,
            "workitem_ids": [ISSUE_ID],
            "frame_id": "frame-1",
            "connect_from_node_id": "sticky-1",
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/tickets/")
    assert calls[-1][3]["mode"] == "link"
    assert calls[-1][3]["issue_ids"] == [ISSUE_ID]
    assert calls[-1][3]["frame_id"] == "frame-1"

    call(
        mcp,
        {
            "action": "create_ticket",
            "board_id": BOARD_ID,
            "project_id": PROJECT_ID,
            "name": "Ship Miro board integration",
            "priority": "high",
            "convert_node_id": "sticky-1",
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/tickets/")
    assert calls[-1][3]["mode"] == "create"
    assert calls[-1][3]["name"] == "Ship Miro board integration"
    assert calls[-1][3]["convert_node_id"] == "sticky-1"

    call(mcp, {"action": "update_ticket", "workitem_id": ISSUE_ID, "priority": "urgent"})
    assert calls[-1][0] == "PATCH" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/issues/{ISSUE_ID}/")
    assert calls[-1][3] == {"priority": "urgent"}

    call(
        mcp,
        {
            "action": "generate_architecture",
            "board_id": BOARD_ID,
            "prompt": "AWS Serverless RAG with API Gateway, Lambda, Bedrock, and OpenSearch",
            "direction": "LR",
            "render_style": "sketch",
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/generate-architecture/")
    assert calls[-1][3]["direction"] == "LR"
    assert calls[-1][3]["render_style"] == "sketch"

    call(mcp, {"action": "list_arch_catalog", "category": "enterprise", "search": "salesforce"})
    assert calls[-1][0] == "GET" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/arch-catalog/")
    assert calls[-1][2] == {"category": "enterprise", "search": "salesforce"}

    call(
        mcp,
        {
            "action": "apply_diagram_code",
            "board_id": BOARD_ID,
            "code": 'group "AWS VPC" {\n  sf [icon: salesforce, label: "Salesforce CRM"]\n  snow [icon: snowflake, label: "Snowflake"]\n}\nsf > snow: CDC',
            "direction": "LR",
            "replace": True,
            "render_style": "clean",
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/apply-code/")
    assert calls[-1][3]["replace"] is True

    call(
        mcp,
        {
            "action": "embed_board",
            "board_id": BOARD_ID,
            "source_board_id": "55555555-5555-5555-5555-555555555555",
            "title": "Master Cloud Architecture",
            "x": 100,
            "y": 100,
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/elements/")
    added = calls[-1][3]["add_nodes"][0]
    assert added["type"] == "embed"
    assert added["sourceBoardId"] == "55555555-5555-5555-5555-555555555555"
    assert added["locked"] is True

    call(mcp, {"action": "set_style", "board_id": BOARD_ID, "render_style": "sketch", "lock_diagram": True})
    assert calls[-1][0] == "PATCH" and calls[-1][1].endswith(f"/workspaces/{WS}/boards/{BOARD_ID}/style/")
    assert calls[-1][3] == {"render_style": "sketch", "lock_diagram": True}


def test_board_validation_guards(mcp, calls):
    assert "board_id" in str(call(mcp, {"action": "retrieve"}))
    assert "workitem_ids" in str(call(mcp, {"action": "link_tickets", "board_id": BOARD_ID}))
    assert "priority" in str(
        call(mcp, {"action": "create_ticket", "board_id": BOARD_ID, "name": "Bad", "priority": "critical"})
    )
    assert not calls
