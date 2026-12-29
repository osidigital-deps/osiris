import json
import sys
from pathlib import Path

import httpx
import pytest

APPS = Path(__file__).resolve().parents[2]
# David's own modules win; the ones he shares with Max come after, as in the Docker image.
sys.path[:0] = [str(APPS / "david-bot"), str(APPS / "max-bot")]

import context_store  # noqa: E402
import david_store  # noqa: E402
import roadmap  # noqa: E402
import plane_client  # noqa: E402
from plane_client import NoAnswer, PlaneError  # noqa: E402

SAM = "sam@example.com"
MEMBERS = [
    {"id": "u1", "first_name": "Sam", "last_name": "D", "email": SAM},
    {"id": "u2", "first_name": "Asha", "last_name": "K", "email": "asha@example.com"},
]
STATES = [
    {"id": "s-back", "name": "Backlog", "group": "backlog", "sequence": 1},
    {"id": "s-hold", "name": "On hold", "group": "unstarted", "sequence": 9},
    {"id": "s-todo", "name": "Todo", "group": "unstarted", "sequence": 2},
    {"id": "s-prog", "name": "In Progress", "group": "started", "sequence": 3},
    {"id": "s-done", "name": "Done", "group": "completed", "sequence": 4},
    {"id": "s-canc", "name": "Cancelled", "group": "cancelled", "sequence": 5},
]


class FakePlane:
    """Plane's REST API in memory, for one project."""

    def __init__(self):
        self.goals, self.tickets, self.links = {}, {}, {}
        self.writes: list[tuple[str, str, dict]] = []
        self.default_assignee = "u1"
        self.fail_on = None  # (method, path) -> exception or None

    def goal(self, gid, name, **fields):
        self.goals[gid] = {"id": gid, "name": name, "lead": None, "description": "", **fields}
        self.links[gid] = set()

    def ticket(self, number, goal, name="", state="s-todo", **fields):
        tid = f"t{number}"
        self.tickets[tid] = {
            "id": tid, "sequence_id": number, "name": name or f"Ticket {number}", "state": state, "lead": None,
            "assignees": [], "updated_at": "2026-12-28T10:00:00Z", **fields,
        }  # fmt: skip
        self.links[goal].add(tid)

    def request(self, method, path, params=None, body=None):
        if self.fail_on and (error := self.fail_on(method, path)):
            raise error
        parts = path.strip("/").split("/")
        if method != "GET":
            self.writes.append((method, path, body))
        if parts == ["projects"]:
            return {"results": [{"id": "p1", "identifier": "DE27"}]}
        kind, rest = parts[2], parts[3:]
        if kind == "members":
            return MEMBERS
        if kind == "states":
            return {"results": STATES}
        table = self.goals if kind == "modules" else self.tickets
        if not rest and method == "GET":
            return {"results": [dict(row) for row in table.values()]}
        if not rest and kind == "modules":
            self.goal(gid := f"g{len(self.goals) + 100}", **body)
            return {"id": gid}
        if not rest:
            number = 900 + len(self.tickets)
            self.tickets[f"t{number}"] = {"id": f"t{number}", "sequence_id": number, **body}
            self.tickets[f"t{number}"]["assignees"] = body.get("assignees") or [self.default_assignee]
            return {"id": f"t{number}"}
        if rest[-1] == "module-issues":
            if method == "POST":
                self.links[rest[0]] |= set(body["issues"])
            return {"results": [{"id": i} for i in self.links[rest[0]]]}
        if rest[-1] == "comments":
            return {"results": []}
        if method == "DELETE":
            del table[rest[0]]
            for ids in self.links.values():
                ids.discard(rest[0])
            return {}
        if method == "PATCH":
            table[rest[0]].update(body)
        return dict(table[rest[0]])


@pytest.fixture
def plane(monkeypatch):
    fake = FakePlane()

    def respond(method, url, *, params=None, json=None, **_):
        try:
            data = fake.request(method, url.split("/workspaces/test", 1)[1], params, json)
        except NoAnswer as exc:
            raise httpx.ConnectError("no answer") from exc
        except PlaneError:
            return httpx.Response(500)
        return httpx.Response(200, json=data)

    monkeypatch.setenv("PLANE_WORKSPACE_SLUG", "test")
    monkeypatch.setenv("MAX_BOT_SERVICE_TOKEN", "test")
    monkeypatch.setattr(plane_client.httpx, "request", respond)
    return fake


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    people = [
        {"name": "Sam", "teams_email": "sam@corp.example", "plane_email": SAM},
        {"name": "Asha", "teams_email": "asha@example.com"},
    ]
    monkeypatch.setenv("DAVID_EXECUTIVES", json.dumps(people))
    monkeypatch.setenv("DAVID_OWNER_EMAIL", "sam@corp.example")
    monkeypatch.delenv("CONTEXT_TABLE_NAME", raising=False)
    david_store._memory.clear()
    roadmap._goal_links.clear()
    context_store._MEM_STORE.clear()
