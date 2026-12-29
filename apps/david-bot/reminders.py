"""Who David chases today, and what he says to them."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict

from card_parts import literal
from executives import Executive
from roadmap import Roadmap, Ticket, format_day

MAX_LINES = 10


def _weekday_on_or_before(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=max(0, day.weekday() - 4))


def _weekday_after(day: dt.date) -> dt.date:
    day += dt.timedelta(days=1)
    while day.weekday() > 4:
        day += dt.timedelta(days=1)
    return day


def needs_reminder(due: dt.date, today: dt.date) -> bool:
    """A week before, the day before, the first weekday after the due date, then every Monday while late."""
    if today.weekday() > 4:
        return False
    if due < today:
        return today == _weekday_after(due) or today.weekday() == 0
    return today in (
        _weekday_on_or_before(due - dt.timedelta(days=7)),
        _weekday_on_or_before(due - dt.timedelta(days=1)),
    )


def pick_reminders(roadmap: Roadmap, executives: list[Executive], today: dt.date) -> list[tuple[Executive, list[Ticket]]]:
    """One entry per executive with something to chase. Owners who aren't executives are left alone."""
    by_email = {person.plane_email: person for person in executives}
    picked: dict[Executive, list[Ticket]] = defaultdict(list)
    for ticket in roadmap.tickets:
        if not ticket.is_open or not ticket.due or not needs_reminder(ticket.due, today):
            continue
        for owner_id in ticket.owner_ids:
            person = by_email.get(roadmap.people.get(owner_id, {}).get("email", ""))
            if person:
                picked[person].append(ticket)
    return [(person, sorted(tickets, key=lambda t: t.due)) for person, tickets in picked.items()]


def _when(due: dt.date, today: dt.date) -> str:
    days = (due - today).days
    if days < 0:
        return f"{-days} day{'s' if days != -1 else ''} late (due {format_day(due)})"
    if days == 0:
        return "due today"
    return f"due {format_day(due)}"


def reminder_text(greeting: str, tickets: list[Ticket], today: dt.date) -> str:
    count = f"{len(tickets)} roadmap item{'s' if len(tickets) != 1 else ''}"
    lines = [f"- [{t.key} {literal(t.name)}]({t.url}): {_when(t.due, today)}" for t in tickets[:MAX_LINES]]
    if len(tickets) > MAX_LINES:
        lines.append(f"- and {len(tickets) - MAX_LINES} more")
    return (
        f"{greeting}, I need an update on {count}:\n\n" + "\n".join(lines) + "\n\n"
        "Where are you on this? Mention me with a short update or a new date and I'll save it."
    )
