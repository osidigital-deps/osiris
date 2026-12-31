"""The roadmap as David sees it: goals (Plane modules), their tickets, and how each goal is doing."""

from __future__ import annotations

import datetime as dt
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from executives import Person, owner
from plane_client import NoRoadmapAccess, PlaneClient, PlaneError

STALE_DAYS = 42
SOON_DAYS = 7
GOAL_LINKS_TTL = 600
CLOSED_GROUPS = ("completed", "cancelled")
TIMEZONE = ZoneInfo("Asia/Kolkata")

# Which tickets belong to which goal takes one request per goal, so keep it briefly between messages.
# It holds ids only; every reader still loads the goals and tickets with their own access.
_goal_links: dict[str, tuple[float, set[str]]] = {}


def today_ist() -> dt.date:
    return dt.datetime.now(TIMEZONE).date()


def parse_date(raw: Any) -> dt.date | None:
    return dt.date.fromisoformat(str(raw)[:10]) if raw else None


def _parse_day(raw: Any) -> dt.date | None:
    """The IST day of a UTC timestamp."""
    if not raw:
        return None
    return dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(TIMEZONE).date()


@dataclass
class Ticket:
    id: str
    key: str
    name: str
    url: str
    state_group: str
    state_name: str
    start: dt.date | None
    due: dt.date | None
    owner_ids: list[str]
    updated: dt.date | None
    completed: dt.date | None
    parent_id: str = ""
    review: dt.date | None = None

    @property
    def is_open(self) -> bool:
        return self.state_group not in CLOSED_GROUPS


@dataclass
class Goal:
    id: str
    name: str
    status: str
    owner_id: str
    start: dt.date | None
    due: dt.date | None
    description: str = ""
    tickets: list[Ticket] = field(default_factory=list)

    @property
    def open_tickets(self) -> list[Ticket]:
        return [t for t in self.tickets if t.is_open]


@dataclass
class Roadmap:
    client: PlaneClient
    project_id: str
    goals: list[Goal]
    tickets: list[Ticket]
    states: list[dict[str, Any]]
    people: dict[str, dict[str, str]]  # project members by id: {"name", "email"}

    @property
    def path(self) -> str:
        return f"/projects/{self.project_id}"

    @classmethod
    def load_for(cls, person: Person) -> Roadmap:
        """The roadmap with this person's own access or, if they have none, with David's owner's.

        The owner chose this: everyone David answers can read and change the roadmap.
        """
        reader = owner()
        # Teams doesn't always give an email, and Plane can't sign anyone in without one.
        if person.plane_email or reader is None:
            try:
                return cls.load(person.plane_email)
            except NoRoadmapAccess:
                if reader is None or reader.plane_email == person.plane_email:
                    raise
        return cls.load(reader.plane_email)

    @classmethod
    def load(cls, plane_email: str) -> Roadmap:
        client = PlaneClient(plane_email)
        identifier = (os.environ.get("DAVID_PROJECT") or "DE27").strip().upper()
        projects = client.get_all("/projects/")
        project = next((p for p in projects if str(p.get("identifier")).upper() == identifier), None)
        if project is None:
            raise NoRoadmapAccess("You don't have access to the DE roadmap in Plane yet. Ask David's owner to add you.")
        base = f"/projects/{project['id']}"
        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs = [pool.submit(client.get_all, base + p) for p in ("/modules/", "/work-items/", "/states/", "/members/")]
            modules, items, states, members = [job.result() for job in jobs]

            def ticket_ids(module_id: str) -> set[str]:
                cached = _goal_links.get(module_id)
                if cached and cached[0] > time.time():
                    return cached[1]
                rows = client.get_all(f"{base}/modules/{module_id}/module-issues/", {"fields": "id"})
                ids = {str(row["id"]) for row in rows}
                _goal_links[module_id] = (time.time() + GOAL_LINKS_TTL, ids)
                return ids

            links = dict(zip([str(m["id"]) for m in modules], pool.map(ticket_ids, [str(m["id"]) for m in modules])))

        state_by_id = {str(s["id"]): s for s in states}
        tickets = []
        for item in items:
            state = state_by_id.get(str(item.get("state")), {})
            key = f"{identifier}-{item['sequence_id']}"
            tickets.append(
                Ticket(
                    id=str(item["id"]),
                    key=key,
                    name=str(item.get("name") or "Untitled").strip(),
                    url=f"{client.base_url}/{client.slug}/browse/{key}/",
                    state_group=str(state.get("group") or "backlog"),
                    state_name=str(state.get("name") or ""),
                    start=parse_date(item.get("start_date")),
                    due=parse_date(item.get("target_date")),
                    # The lead is accountable, so chase them when there is one.
                    owner_ids=[str(item["lead"])] if item.get("lead") else [str(a) for a in item.get("assignees") or []],
                    updated=_parse_day(item.get("updated_at")),
                    completed=_parse_day(item.get("completed_at")),
                    parent_id=str(item.get("parent") or ""),
                    review=parse_date(item.get("review_date")),
                )
            )
        goals = [
            Goal(
                id=str(m["id"]),
                name=str(m["name"]).strip(),
                status=str(m.get("status") or ""),
                owner_id=str(m.get("lead") or ""),
                start=parse_date(m.get("start_date")),
                due=parse_date(m.get("target_date")),
                description=str(m.get("description") or ""),
                tickets=[t for t in tickets if t.id in links[str(m["id"])]],
            )
            for m in modules
        ]
        goals.sort(key=lambda g: g.name)
        people = {
            str(m["id"]): {
                "name": f"{m.get('first_name') or ''} {m.get('last_name') or ''}".strip() or str(m.get("display_name")),
                "email": str(m.get("email") or "").lower(),
            }
            for m in members
        }
        return cls(client, str(project["id"]), goals, tickets, states, people)

    def owner_names(self, owner_ids: list[str]) -> str:
        return ", ".join(self.people.get(i, {}).get("name", "someone outside the project") for i in owner_ids) or "no owner"

    def find_ticket(self, ref: str) -> Ticket:
        wanted = ref.strip().upper()
        if wanted.isdigit():
            wanted = f"{self.tickets[0].key.rsplit('-', 1)[0]}-{wanted}" if self.tickets else wanted
        for ticket in self.tickets:
            if ticket.key == wanted:
                return ticket
        raise PlaneError(f"There is no roadmap ticket {ref}.")

    def find_goal(self, ref: str) -> Goal:
        wanted = ref.strip().lower()
        exact = [g for g in self.goals if g.name.lower() == wanted]
        found = exact or [g for g in self.goals if wanted and wanted in g.name.lower()]
        if len(found) == 1:
            return found[0]
        if not self.goals:
            raise PlaneError("The roadmap has no goals yet. Create the goal first, or in the same plan.")
        options = "; ".join(g.name for g in (found or self.goals))
        raise PlaneError(f"'{ref}' matches {'more than one goal' if found else 'no goal'}. Use one of: {options}")

    def find_person(self, name: str) -> str:
        """Return a project member's id. Plane silently drops owners who aren't members, so refuse them here."""
        wanted = name.strip().lower()
        found = [
            uid for uid, p in self.people.items() if wanted and (wanted in p["name"].lower() or wanted == p["email"])
        ]
        if len(found) == 1:
            return found[0]
        if found:
            raise PlaneError(f"More than one person matches '{name}': {self.owner_names(found)}.")
        raise PlaneError(f"{name} isn't a member of the roadmap project in Plane, so they can't own anything yet.")

    def state_id(self, group: str) -> str:
        """The first state in a group, by board order. 'On hold' shares a group with 'Todo' but sorts after it."""
        matches = sorted((s for s in self.states if s.get("group") == group), key=lambda s: s.get("sequence") or 0)
        if not matches:
            raise PlaneError(f"The roadmap has no '{group}' state.")
        return str(matches[0]["id"])

    def forget_goal_links(self) -> None:
        for goal in self.goals:
            _goal_links.pop(goal.id, None)


def assess_goal(goal: Goal, today: dt.date) -> tuple[str, str]:
    """Return (health, reason). Health: done, decision, behind, at_risk, no_dates or on_track."""
    open_tickets = goal.open_tickets
    if goal.status in ("completed", "cancelled") or (goal.tickets and not open_tickets):
        return "done", "Finished"
    if not open_tickets:
        return "no_dates", "No tickets yet"

    soon = today + dt.timedelta(days=SOON_DAYS)
    under_way = [
        t
        for t in open_tickets
        if t.state_group == "started" or (t.start and t.start <= today) or (t.due and t.due <= soon)
    ]
    last_update = max((t.updated for t in goal.tickets if t.updated), default=None)
    if under_way and last_update and (today - last_update).days >= STALE_DAYS:
        return "decision", f"Nothing updated for {(today - last_update).days // 7} weeks. Keep it or stop it?"

    late = [t for t in open_tickets if t.due and t.due < today]
    if late:
        return "behind", f"{len(late)} of {len(open_tickets)} open tickets late"
    if goal.due and goal.due < today:
        return "behind", f"Goal was due {format_day(goal.due)}"

    not_started = [
        t for t in open_tickets if t.due and t.due <= soon and t.state_group in ("backlog", "unstarted")
    ]
    if not_started:
        verb = "is" if len(not_started) == 1 else "are"
        return "at_risk", f"{len(not_started)} due within a week {verb} not started"
    if not goal.due and not any(t.due for t in open_tickets):
        return "no_dates", f"{len(open_tickets)} open, none with a date"
    return "on_track", f"{len(goal.tickets) - len(open_tickets)} of {len(goal.tickets)} closed"


def format_day(day: dt.date) -> str:
    return f"{day.day} {day:%b %Y}"


def ticket_facts(roadmap: Roadmap, ticket: Ticket) -> dict[str, Any]:
    return {
        "key": ticket.key,
        "name": ticket.name,
        "url": ticket.url,
        "state": ticket.state_name,
        "owner": roadmap.owner_names(ticket.owner_ids),
        "start": ticket.start.isoformat() if ticket.start else None,
        "due": ticket.due.isoformat() if ticket.due else None,
        "review": ticket.review.isoformat() if ticket.review else None,
    }


def status_facts(roadmap: Roadmap, today: dt.date) -> dict[str, Any]:
    """Everything the Monday status and 'anything to worry about?' are built from."""
    week_ahead = today + dt.timedelta(days=SOON_DAYS)
    week_ago = today - dt.timedelta(days=7)
    goals = []
    for goal in roadmap.goals:
        health, reason = assess_goal(goal, today)
        goals.append(
            {
                "name": goal.name,
                "health": health,
                "reason": reason,
                "owner": roadmap.owner_names([goal.owner_id] if goal.owner_id else []),
                "due": goal.due.isoformat() if goal.due else None,
                "open": len(goal.open_tickets),
                "total": len(goal.tickets),
            }
        )
    open_tickets = [t for t in roadmap.tickets if t.is_open]
    late = sorted((t for t in open_tickets if t.due and t.due < today), key=lambda t: t.due)
    due_soon = sorted((t for t in open_tickets if t.due and today <= t.due <= week_ahead), key=lambda t: t.due)
    finished = [
        t for t in roadmap.tickets if t.state_group == "completed" and t.completed and t.completed >= week_ago
    ]
    return {
        "today": today.isoformat(),
        "url": f"{roadmap.client.base_url}/{roadmap.client.slug}/projects/{roadmap.project_id}/modules/",
        "goals": goals,
        "late": [ticket_facts(roadmap, t) for t in late],
        "due_this_week": [ticket_facts(roadmap, t) for t in due_soon],
        "finished_last_week": [ticket_facts(roadmap, t) for t in finished],
        "open_tickets": len(open_tickets),
        "without_date": sum(1 for t in open_tickets if not t.due),
        "without_owner": sum(1 for t in open_tickets if not t.owner_ids),
        "goals_without_owner": sum(1 for g in goals if g["owner"] == "no owner" and g["health"] != "done"),
    }
