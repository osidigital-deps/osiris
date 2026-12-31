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
    r"\b(yes|yep|yup|yeah|yea|ya|sure|ok|okay|k|alright|all right|absolutely|definitely|of course|certainly|agreed?|approved?|"
    r"confirm(ed)?|correct|perfect|fine|proceed|continue|apply|go ahead|go for it|go with|go on|do it|do that|do so|please do|"
    r"make it happen|ship it|save|sounds (good|great|fine)|looks (good|great|fine)|lgtm|works for me|all good|why not|"
    r"option (\d|[a-d]|one|two|three)|the (first|second|third|last)( one| option)?)\b"
    r"|[\U0001F44D\u2705\U0001F44C]",
    re.I,
)
# Polite words that hold a "no" without meaning it.
_HARMLESS = re.compile(r"\b(no (problem|worries|issues?|objections?)|why not)\b", re.I)
_NOT_YES = re.compile(r"\b(no|not|don'?t|do not|wait|hold on|stop|cancel|instead|but)\b", re.I)


def is_approval(message: str) -> bool:
    """A clear yes with no second thoughts. 'Yes, but make it 8' is a change request."""
    return bool(_YES.search(message)) and not _NOT_YES.search(_HARMLESS.sub(" ", message.replace("\u2019", "'")))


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
    # Only when set, so plans drafted before review dates existed still match.
    review = {"review": item.review.isoformat()} if isinstance(item, Ticket) and item.review else {}
    return {**_dates(item.start, item.due), **review, "owners": sorted(owners), "state": state, "name": item.name}


def _as_html(text: str) -> str:
    return "".join(f"<p>{escape(line.strip())}</p>" for line in text.splitlines() if line.strip())


def _goal_of(roadmap: Roadmap, ticket: Ticket) -> str:
    return next((g.name for g in roadmap.goals if any(t.id == ticket.id for t in g.tickets)), "")


def _view(goal: str, title: str, *, what: str = "", owner: str = "", due: str | None = None, is_goal: bool = False) -> dict[str, Any]:
    """What the plan card shows for a change. `title` and `what` are ready to show; `goal` and `owner` are plain names."""
    return {"goal": goal, "title": title, "what": what, "owner": owner, "due": due, "is_goal": is_goal}


def change_op(
    roadmap: Roadmap,
    item: Ticket | Goal,
    *,
    due_date: str = "",
    start_date: str = "",
    owner: str = "",
    name: str = "",
    note: str = "",
    details: str = "",
    close_as: str = "",
    review_date: str = "",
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
    if review_date:
        if not is_ticket:
            raise PlaneError("Only tickets have a review date, not goals.")
        if (review := _day(review_date)) != item.review:
            patch["review_date"] = review.isoformat()
            parts.append(f"review {_show(item.review)} → {_show(review)}")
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
    if details.strip() and is_ticket:
        parts.append(f"details added: {literal(details)}")
    if close_as and is_ticket and item.state_group != close_as:
        patch["state"] = roadmap.state_id(close_as)
        parts.append("done" if close_as == "completed" else "cancelled")
    if not patch and not (details.strip() and is_ticket):
        raise PlaneError(f"{item.name} already has those values.")
    label = f"[{item.key} {literal(item.name)}]({item.url})" if is_ticket else f"Goal {literal(item.name)}"
    return {
        "kind": "ticket" if is_ticket else "goal",
        "id": item.id,
        "patch": patch,
        "details": details.strip() if is_ticket else "",
        "was": _snapshot(item),
        "line": f"{label}: {', '.join(parts)}",
        "view": _view(
            _goal_of(roadmap, item) if is_ticket else item.name,
            label,
            what=", ".join(parts),
            owner=roadmap.owner_names([patch["lead"]] if "lead" in patch else item.owner_ids if is_ticket else []),
            is_goal=not is_ticket,
        ),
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


def new_goal_op(
    roadmap: Roadmap, *, name: str, due_date: str = "", start_date: str = "", owner: str = "", note: str = ""
) -> dict[str, Any]:
    title = name.strip()
    if not title:
        raise PlaneError("A new goal needs a name.")
    if any(goal.name.lower() == title.lower() for goal in roadmap.goals):
        raise PlaneError(f"There is already a goal called '{title}'.")
    body: dict[str, Any] = {"name": title, "status": "planned"}
    parts = []
    start, due = (_day(raw) if raw else None for raw in (start_date, due_date))
    if start and due and start > due:
        raise PlaneError(f"'{title}' would start {_show(start)}, after it is due {_show(due)}. Change one of them.")
    for key, label, day in (("start_date", "start", start), ("target_date", "due", due)):
        if day:
            body[key] = day.isoformat()
            parts.append(f"{label} {_show(day)}")
    if owner:
        body["lead"] = roadmap.find_person(owner)
        parts.append(f"owner {roadmap.owner_names([body['lead']])}")
    if note.strip():
        body["description"] = note.strip()
        parts.append(literal(note.strip()))
    detail = f" ({', '.join(parts)})" if parts else ""
    # Tickets of this goal in the same plan point at `ref` until Plane gives the goal its id.
    return {
        "kind": "create_goal",
        "ref": f"new:{title.lower()}",
        "body": body,
        "line": f"New goal '{literal(title)}'{detail}",
        "view": _view(
            title,
            literal(title),
            what=literal(note.strip()),
            owner=roadmap.owner_names([body["lead"]]) if owner else "",
            due=body.get("target_date"),
            is_goal=True,
        ),
    }


def new_ticket_op(
    roadmap: Roadmap,
    *,
    goal: str,
    name: str,
    due_date: str = "",
    owner: str = "",
    details: str = "",
    new_goals: dict[str, str] | None = None,
    review_date: str = "",
) -> dict[str, Any]:
    """`new_goals` holds the names of goals created in the same plan, by reference."""
    ref = f"new:{goal.strip().lower()}"
    if new_goals and ref in new_goals:
        goal_id, goal_name = ref, new_goals[ref]
    else:
        target = roadmap.find_goal(goal)
        goal_id, goal_name = target.id, target.name
    title = name.strip()
    if not title:
        raise PlaneError("A new ticket needs a name.")
    body: dict[str, Any] = {"name": title, "state": roadmap.state_id("unstarted")}
    parts = []
    if due_date:
        body["target_date"] = _day(due_date).isoformat()
        parts.append(f"due {_show(_day(due_date))}")
    if review_date:
        body["review_date"] = _day(review_date).isoformat()
        parts.append(f"review {_show(_day(review_date))}")
    if owner:
        person = roadmap.find_person(owner)
        body.update({"assignees": [person], "lead": person})
        parts.append(f"owner {roadmap.owner_names([person])}")
    if details.strip():
        body["description_html"] = _as_html(details)
        parts.append(literal(details))
    detail = f" ({', '.join(parts)})" if parts else ""
    return {
        "kind": "create",
        "body": body,
        "goal_id": goal_id,
        "line": f"New ticket '{literal(title)}' in {literal(goal_name)}{detail}",
        "view": _view(
            goal_name,
            literal(title),
            what=literal(details),
            owner=roadmap.owner_names(body.get("assignees", [])),
            due=body.get("target_date"),
        ),
    }


def delete_ops(roadmap: Roadmap, tickets: list[Ticket]) -> list[dict[str, Any]]:
    """Delete tickets for good. Plane deletes a ticket's sub-tickets with it, so those must be named too."""
    going = {t.id for t in tickets}
    for ticket in tickets:
        if left := [t.key for t in roadmap.tickets if t.parent_id == ticket.id and t.id not in going]:
            raise PlaneError(f"Deleting {ticket.key} would also delete its sub-tickets {', '.join(left)}. Include them or keep it.")
    # Sub-tickets first, so each one is deleted by its own line.
    tickets = sorted(tickets, key=lambda t: t.parent_id not in going)
    return [
        {
            "kind": "delete",
            "id": t.id,
            "was": _snapshot(t),
            "line": f"Delete for good: [{t.key} {literal(t.name)}]({t.url})",
        }
        for t in tickets
    ]


def draft_ops(
    roadmap: Roadmap,
    *,
    ticket_changes: list[dict[str, str]] | None = None,
    goal_changes: list[dict[str, str]] | None = None,
    new_goals: list[dict[str, str]] | None = None,
    new_tickets: list[dict[str, str]] | None = None,
    cancel_tickets: list[str] | None = None,
    delete_tickets: list[str] | None = None,
) -> list[dict[str, Any]]:
    ops = []
    touched: set[str] = set()

    def once(item: Ticket | Goal) -> Ticket | Goal:
        if item.id in touched:
            raise PlaneError(f"{item.name} appears twice in this plan. Put its changes together.")
        touched.add(item.id)
        return item

    # First, so the card never hides a deletion behind "Show more" while other changes show.
    ops.extend(delete_ops(roadmap, [once(roadmap.find_ticket(key)) for key in delete_tickets or []]))
    for change in goal_changes or []:
        fields = {k: v for k, v in change.items() if k != "goal"}
        ops.append(change_op(roadmap, once(roadmap.find_goal(change["goal"])), **fields))
    for change in ticket_changes or []:
        fields = {k: v for k, v in change.items() if k != "ticket"}
        ops.append(change_op(roadmap, once(roadmap.find_ticket(change["ticket"])), **fields))
    created = [new_goal_op(roadmap, **goal) for goal in new_goals or []]
    names = {op["ref"]: op["body"]["name"] for op in created}
    if len(names) < len(created):
        raise PlaneError("Two new goals in this plan have the same name.")
    ops.extend(created)
    ops.extend(new_ticket_op(roadmap, **ticket, new_goals=names) for ticket in new_tickets or [])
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
        path, patch = f"{base}/work-items/{op['id']}/", op["patch"]
        if op.get("details"):
            # Added below what the ticket says now, never in place of it.
            before = client.request("GET", path).get("description_html") or ""
            patch = {**patch, "description_html": before + _as_html(op["details"])}
        client.request("PATCH", path, body=patch)
    elif op["kind"] == "delete":
        client.request("DELETE", f"{base}/work-items/{op['id']}/")
        roadmap.forget_goal_links()
    elif op["kind"] == "create_goal":
        op["id"] = str(client.request("POST", f"{base}/modules/", body=op["body"])["id"])
    elif op["kind"] == "goal":
        client.request("PATCH", f"{base}/modules/{op['id']}/", body=op["patch"])
    else:
        if op["kind"] == "create":
            created = client.request("POST", f"{base}/work-items/", body=op["body"])
            # From here a retry must only finish the ticket, never create it again.
            op.update({"kind": "link", "id": str(created["id"])})
            # Plane gives a ticket without an owner to the board's default assignee. The plan said no owner.
            op["clear_owner"] = not op["body"].get("assignees")
        if op.get("clear_owner"):
            client.request("PATCH", f"{base}/work-items/{op['id']}/", body={"assignees": []})
            op["clear_owner"] = False


def _file(roadmap: Roadmap, ops: list[dict[str, Any]]) -> None:
    """Put new tickets under their goal, all in one request: Plane allows about 60 a minute."""
    path = f"{roadmap.path}/modules/{ops[0]['goal_id']}/module-issues/"
    roadmap.client.request("POST", path, body={"issues": [op["id"] for op in ops]})
    roadmap.forget_goal_links()


def apply_ops(roadmap: Roadmap, ops: list[dict[str, Any]]) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Save the changes. Returns (saved lines, skipped or failed lines, changes worth trying again)."""
    current = {item.id: item for item in [*roadmap.tickets, *roadmap.goals]}
    saved: list[str] = []
    problems: list[str] = []
    retry: list[dict[str, Any]] = []
    going = {op["id"] for op in ops if op["kind"] == "delete"}
    waiting: set[str] = set()  # goals of this plan that weren't created
    unfiled: list[dict[str, Any]] = []  # created tickets of one goal, not under it yet

    def file_tickets() -> None:
        if not unfiled:
            return
        try:
            _file(roadmap, unfiled)
            saved.extend(op["line"] for op in unfiled)
        except PlaneError as exc:
            problems.extend(f"{op['line']} (not saved: {exc})" for op in unfiled)
            retry.extend(unfiled)
        unfiled.clear()

    for op in ops:
        if unfiled and op.get("goal_id") != unfiled[0]["goal_id"]:
            file_tickets()
        if op.get("goal_id") in waiting:
            problems.append(f"{op['line']} (not saved: its goal wasn't created)")
            retry.append(op)
            continue
        if "was" in op:
            item = current.get(op["id"])
            if item is None or _snapshot(item) != op["was"]:
                problems.append(f"{op['line']} (skipped: it changed since this was drafted)")
                continue
            if op["kind"] == "delete" and any(t.parent_id == op["id"] and t.id not in going for t in roadmap.tickets):
                problems.append(f"{op['line']} (skipped: it has sub-tickets now, and they would go with it)")
                continue
        try:
            _save(roadmap, op)
            if op["kind"] == "link":
                unfiled.append(op)
                continue
            saved.append(op["line"])
            if op["kind"] == "create_goal":
                for later in ops:
                    if later.get("goal_id") == op["ref"]:
                        later["goal_id"] = op["id"]
        except PlaneError as exc:
            if op["kind"] == "create_goal":
                # Safe to try again: Plane refuses a second goal with the same name.
                waiting.add(op["ref"])
            if op["kind"] == "create" and isinstance(exc, NoAnswer):
                # Trying again could create it twice.
                problems.append(f"{op['line']} (Plane didn't answer, so check whether it was created)")
                continue
            problems.append(f"{op['line']} (not saved: {exc})")
            retry.append(op)
    file_tickets()
    return saved, problems, retry


def bullet_list(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)


def add_comment(roadmap: Roadmap, ticket: Ticket, author: str, text: str) -> None:
    html = f"<p><strong>Update from {escape(author)} in Teams:</strong> {escape(text.strip())}</p>"
    roadmap.client.request("POST", f"{roadmap.path}/work-items/{ticket.id}/comments/", body={"comment_html": html})
