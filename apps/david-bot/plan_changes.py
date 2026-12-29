"""Changes to the roadmap. Each one is checked, described from real values, and only then saved.

A change is a small dict ("op"), so a plan can wait in storage until an executive approves it.
"""

from __future__ import annotations

import datetime as dt
import re
from html import escape
from typing import Any

from card_parts import literal
from plane_client import NoAnswer, PlaneError
from roadmap import Goal, Roadmap, Ticket, format_day

MAX_OPS = 80
_YES = re.compile(
    r"\b(yes|yep|yeah|go ahead|approved?|apply|do it|ok|okay|confirm(ed)?|sounds good|looks good|save it)\b", re.I
)
_NOT_YES = re.compile(r"\b(no|not|don'?t|do not|wait|hold on|stop|cancel|instead|but)\b", re.I)


def is_approval(message: str) -> bool:
    """A clear yes with no second thoughts. 'Yes, but make it 8' is a change request."""
    return bool(_YES.search(message)) and not _NOT_YES.search(message.replace("\u2019", "'"))


def _day(raw: str) -> dt.date:
    try:
        return dt.date.fromisoformat(raw)
    except (TypeError, ValueError):
        raise PlaneError(f"'{raw}' isn't a date I can use. Use YYYY-MM-DD.") from None


def _show(day: dt.date | None) -> str:
    return format_day(day) if day else "no date"


def _dates(start: dt.date | None, due: dt.date | None) -> dict[str, str | None]:
    return {"start": start.isoformat() if start else None, "due": due.isoformat() if due else None}


def _snapshot(item: Ticket | Goal) -> dict[str, Any]:
    """The values a change relies on, to notice if someone edits the item before the plan is approved."""
    owners = item.owner_ids if isinstance(item, Ticket) else [item.owner_id]
    state = item.state_group if isinstance(item, Ticket) else item.status
    return {**_dates(item.start, item.due), "owners": sorted(owners), "state": state, "name": item.name}


def change_op(
    roadmap: Roadmap,
    item: Ticket | Goal,
    *,
    due_date: str = "",
    start_date: str = "",
    owner: str = "",
    name: str = "",
    note: str = "",
    close_as: str = "",
) -> dict[str, Any]:
    """Build one change to a ticket or goal. `close_as` is 'completed' or 'cancelled' (tickets only)."""
    is_ticket = isinstance(item, Ticket)
    patch: dict[str, Any] = {}
    parts: list[str] = []
    due = _day(due_date) if due_date else item.due
    start = _day(start_date) if start_date else item.start
    if start and due and start > due:
        raise PlaneError(f"{item.name} would start {_show(start)}, after it is due {_show(due)}. Change both dates.")
    if start != item.start:
        patch["start_date"] = start.isoformat()
        parts.append(f"start {_show(item.start)} → {_show(start)}")
    if due != item.due:
        patch["target_date"] = due.isoformat()
        parts.append(f"due {_show(item.due)} → {_show(due)}")
    if owner:
        person = roadmap.find_person(owner)
        before = item.owner_ids if is_ticket else [item.owner_id] if item.owner_id else []
        if before != [person]:
            patch.update({"assignees": [person], "lead": person} if is_ticket else {"lead": person})
            parts.append(f"owner {roadmap.owner_names(before)} → {roadmap.owner_names([person])}")
    if name and name.strip() != item.name:
        patch["name"] = name.strip()
        parts.append(f"renamed to '{literal(name.strip())}'")
    if note and not is_ticket:
        patch["description"] = f"{item.description}\n\n{note.strip()}".strip()
        parts.append(f"note added: {literal(note)}")
    if close_as and is_ticket and item.state_group != close_as:
        patch["state"] = roadmap.state_id(close_as)
        parts.append("done" if close_as == "completed" else "cancelled")
    if not patch:
        raise PlaneError(f"{item.name} already has those values.")
    label = f"[{item.key} {literal(item.name)}]({item.url})" if is_ticket else f"Goal {literal(item.name)}"
    return {
        "kind": "ticket" if is_ticket else "goal",
        "id": item.id,
        "patch": patch,
        "was": _snapshot(item),
        "line": f"{label}: {', '.join(parts)}",
    }


def shift_ops(roadmap: Roadmap, item: Ticket | Goal, days: int) -> list[dict[str, Any]]:
    """Move a ticket, or a goal and all its dated open tickets, by a number of days."""
    moving: list[Ticket | Goal] = [item]
    if isinstance(item, Goal):
        moving = [i for i in [item, *item.open_tickets] if i.due or i.start]
    if not any(i.due or i.start for i in moving):
        raise PlaneError(f"{item.name} has no dates to move yet. Give me a due date for it.")
    delta = dt.timedelta(days=days)
    return [
        change_op(
            roadmap,
            i,
            due_date=(i.due + delta).isoformat() if i.due else "",
            start_date=(i.start + delta).isoformat() if i.start else "",
        )
        for i in moving
    ]


def new_ticket_op(roadmap: Roadmap, *, goal: str, name: str, due_date: str = "", owner: str = "") -> dict[str, Any]:
    target = roadmap.find_goal(goal)
    title = name.strip()
    if not title:
        raise PlaneError("A new ticket needs a name.")
    body: dict[str, Any] = {"name": title, "state": roadmap.state_id("unstarted")}
    parts = []
    if due_date:
        body["target_date"] = _day(due_date).isoformat()
        parts.append(f"due {_show(_day(due_date))}")
    if owner:
        person = roadmap.find_person(owner)
        body.update({"assignees": [person], "lead": person})
        parts.append(f"owner {roadmap.owner_names([person])}")
    detail = f" ({', '.join(parts)})" if parts else ""
    return {
        "kind": "create",
        "body": body,
        "goal_id": target.id,
        "line": f"New ticket '{literal(title)}' in {literal(target.name)}{detail}",
    }


def draft_ops(
    roadmap: Roadmap,
    *,
    ticket_changes: list[dict[str, str]] | None = None,
    goal_changes: list[dict[str, str]] | None = None,
    new_tickets: list[dict[str, str]] | None = None,
    cancel_tickets: list[str] | None = None,
) -> list[dict[str, Any]]:
    ops = []
    touched: set[str] = set()

    def once(item: Ticket | Goal) -> Ticket | Goal:
        if item.id in touched:
            raise PlaneError(f"{item.name} appears twice in this plan. Put its changes together.")
        touched.add(item.id)
        return item

    for change in goal_changes or []:
        fields = {k: v for k, v in change.items() if k != "goal"}
        ops.append(change_op(roadmap, once(roadmap.find_goal(change["goal"])), **fields))
    for change in ticket_changes or []:
        fields = {k: v for k, v in change.items() if k != "ticket"}
        ops.append(change_op(roadmap, once(roadmap.find_ticket(change["ticket"])), **fields))
    ops.extend(new_ticket_op(roadmap, **ticket) for ticket in new_tickets or [])
    ops.extend(
        change_op(roadmap, once(roadmap.find_ticket(key)), close_as="cancelled") for key in cancel_tickets or []
    )
    if not ops:
        raise PlaneError("That plan has no changes in it.")
    if len(ops) > MAX_OPS:
        raise PlaneError(f"That is {len(ops)} changes. Split it into plans of {MAX_OPS} or fewer.")
    return ops


def _last_weekday(year: int, month: int) -> dt.date:
    day = dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)
    return day - dt.timedelta(days=max(0, day.weekday() - 4))


def schedule_ops(
    roadmap: Roadmap, *, goal: str, first_month: str, per_month: int, name_contains: str = ""
) -> list[dict[str, Any]]:
    """Spread a goal's open tickets over months, `per_month` at a time, each due on the month's last weekday."""
    month = _day(f"{first_month}-01")
    if per_month < 1:
        raise PlaneError("I need at least one ticket a month.")
    wanted = name_contains.strip().lower()
    tickets = [t for t in roadmap.find_goal(goal).open_tickets if wanted in t.name.lower()]
    tickets.sort(key=lambda t: int(t.key.rsplit("-", 1)[1]))
    ops = []
    for index, ticket in enumerate(tickets):
        months = month.month - 1 + index // per_month
        due = _last_weekday(month.year + months // 12, months % 12 + 1)
        if ticket.due != due:
            ops.append(change_op(roadmap, ticket, due_date=due.isoformat()))
    if not ops:
        raise PlaneError("No open tickets there need a new date.")
    if len(ops) > MAX_OPS:
        raise PlaneError(f"That is {len(ops)} tickets. Narrow it to {MAX_OPS} or fewer.")
    return ops


def _save(roadmap: Roadmap, op: dict[str, Any]) -> None:
    client, base = roadmap.client, roadmap.path
    if op["kind"] == "ticket":
        client.request("PATCH", f"{base}/work-items/{op['id']}/", body=op["patch"])
    elif op["kind"] == "goal":
        client.request("PATCH", f"{base}/modules/{op['id']}/", body=op["patch"])
    else:
        if op["kind"] == "create":
            created = client.request("POST", f"{base}/work-items/", body=op["body"])
            # From here a retry must only file the ticket under its goal, never create it again.
            op.update({"kind": "link", "id": str(created["id"])})
        client.request("POST", f"{base}/modules/{op['goal_id']}/module-issues/", body={"issues": [op["id"]]})
        roadmap.forget_goal_links()


def apply_ops(roadmap: Roadmap, ops: list[dict[str, Any]]) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Save the changes. Returns (saved lines, skipped or failed lines, changes worth trying again)."""
    current = {item.id: item for item in [*roadmap.tickets, *roadmap.goals]}
    saved: list[str] = []
    problems: list[str] = []
    retry: list[dict[str, Any]] = []
    for op in ops:
        if "was" in op:
            item = current.get(op["id"])
            if item is None or _snapshot(item) != op["was"]:
                problems.append(f"{op['line']} (skipped: it changed since this was drafted)")
                continue
        try:
            _save(roadmap, op)
            saved.append(op["line"])
        except PlaneError as exc:
            if op["kind"] == "create" and isinstance(exc, NoAnswer):
                # Trying again could create it twice.
                problems.append(f"{op['line']} (Plane didn't answer, so check whether it was created)")
                continue
            problems.append(f"{op['line']} (not saved: {exc})")
            retry.append(op)
    return saved, problems, retry


def bullet_list(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)


def add_comment(roadmap: Roadmap, ticket: Ticket, author: str, text: str) -> None:
    html = f"<p><strong>Update from {escape(author)} in Teams:</strong> {escape(text.strip())}</p>"
    roadmap.client.request("POST", f"{roadmap.path}/work-items/{ticket.id}/comments/", body={"comment_html": html})
