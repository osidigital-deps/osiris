"""OSI fork: the meeting MCP tool manages Whisper Flow recordings, summaries, and action-item ticket creation."""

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
MEETING_ID = "44444444-4444-4444-4444-444444444444"
PROJECT_ID = "11111111-1111-1111-1111-111111111111"
BOARD_ID = "22222222-2222-2222-2222-222222222222"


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

    server = FastMCP("fork-meeting")
    register_tools(server)
    return server


def call(mcp, args):
    return asyncio.new_event_loop().run_until_complete(mcp.call_tool("meeting", args))


def test_meeting_crud_summarize_and_create_tickets(mcp, calls):
    call(mcp, {"action": "list", "project_id": PROJECT_ID, "search": "sprint", "visibility": "private"})
    assert calls[-1][0] == "GET" and calls[-1][1].endswith(f"/workspaces/{WS}/meetings/")
    assert calls[-1][2] == {"project_id": PROJECT_ID, "search": "sprint", "visibility": "private"}

    call(
        mcp,
        {
            "action": "create",
            "title": "Weekly Architecture Sync",
            "project_id": PROJECT_ID,
            "board_id": BOARD_ID,
            "transcript": "Alice: We need to ship Whisper Flow recording and auto-create Plane tickets by Friday.",
            "auto_create_tickets": True,
            "is_public": True,
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/meetings/")
    assert calls[-1][3]["title"] == "Weekly Architecture Sync"
    assert calls[-1][3]["auto_create_tickets"] is True
    assert calls[-1][3]["is_public"] is True

    call(mcp, {"action": "retrieve", "meeting_id": MEETING_ID})
    assert calls[-1][0] == "GET" and calls[-1][1].endswith(f"/workspaces/{WS}/meetings/{MEETING_ID}/")

    call(mcp, {"action": "update", "meeting_id": MEETING_ID, "title": "Updated Sync Title", "is_public": False})
    assert calls[-1][0] == "PATCH" and calls[-1][1].endswith(f"/workspaces/{WS}/meetings/{MEETING_ID}/")
    assert calls[-1][3] == {"title": "Updated Sync Title", "is_public": False}

    call(
        mcp,
        {
            "action": "summarize",
            "meeting_id": MEETING_ID,
            "transcript": "Updated transcript text",
            "replace_transcript": True,
            "duration_seconds": 900,
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/meetings/{MEETING_ID}/finalize/")
    assert calls[-1][3]["replace_transcript"] is True
    assert calls[-1][3]["duration_seconds"] == 900

    call(
        mcp,
        {
            "action": "create_tickets",
            "meeting_id": MEETING_ID,
            "project_id": PROJECT_ID,
            "board_id": BOARD_ID,
            "item_ids": ["act-1", "act-2"],
        },
    )
    assert calls[-1][0] == "POST" and calls[-1][1].endswith(f"/workspaces/{WS}/meetings/{MEETING_ID}/create-tickets/")
    assert calls[-1][3]["board_id"] == BOARD_ID
    assert calls[-1][3]["item_ids"] == ["act-1", "act-2"]

    call(mcp, {"action": "delete", "meeting_id": MEETING_ID})
    assert calls[-1][0] == "DELETE" and calls[-1][1].endswith(f"/workspaces/{WS}/meetings/{MEETING_ID}/")


def test_meeting_validation_guards(mcp, calls):
    assert "title" in str(call(mcp, {"action": "create"}))
    assert "meeting_id" in str(call(mcp, {"action": "retrieve"}))
    assert "meeting_id" in str(call(mcp, {"action": "summarize"}))
    assert "meeting_id" in str(call(mcp, {"action": "create_tickets"}))
    assert "visibility" in str(call(mcp, {"action": "list", "visibility": "secret"}))
    assert not calls
