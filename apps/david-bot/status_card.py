"""David's ready-made cards: the roadmap status, and lists of changes. Built by code from real values.

Each comes with a markdown twin, for clients that refuse the card and for David's memory of the chat.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from card_parts import banner, card, columns, count_of, fits, literal, open_url, opening_row, progress_squares, text_block, toggle
from roadmap import format_day

SAVE_PLAN = "save_plan"
MAX_LINES = 5
HEALTH = {
    "decision": ("🟪", "Needs a decision", "attention"),
    "behind": ("🟥", "Behind", "attention"),
    "at_risk": ("🟨", "At risk", "warning"),
    "on_track": ("🟩", "On track", "good"),
    "no_dates": ("⬜", "No dates yet", "default"),
    "done": ("🟦", "Done", "accent"),
}


def _counts(facts: dict[str, Any]) -> dict[str, int]:
    return {key: sum(1 for g in facts["goals"] if g["health"] == key) for key in HEALTH}


def headline(facts: dict[str, Any]) -> str:
    counts = _counts(facts)
    parts = [f"{counts[key]} {label.lower()}" for key, (_, label, _) in HEALTH.items() if counts[key]]
    return "DE Growth Roadmap: " + (", ".join(parts) or "no goals yet")


def _heading(text: str, color: str = "default") -> dict[str, Any]:
    return text_block(text, weight="bolder", size="medium", color=color, separator=True, spacing="medium")


def _row(title: str, detail: str, right: str) -> dict[str, Any]:
    left = [text_block(title, weight="bolder"), text_block(detail, size="small", isSubtle=True, spacing="none")]
    return columns(("stretch", left), ("auto", text_block(right, size="small", horizontalAlignment="right")), spacing="small")


def _short_day(iso: str) -> str:
    day = dt.date.fromisoformat(iso)
    return f"{day.day} {day:%b}"


def _ticket_title(ticket: dict[str, Any]) -> str:
    return f"[{ticket['key']} {literal(ticket['name'])}]({ticket['url']})"


def _gaps(facts: dict[str, Any]) -> str:
    parts = []
    if facts["without_date"]:
        parts.append(f"{facts['without_date']} of {facts['open_tickets']} open tickets have no date, so I can't chase them.")
    if facts["without_owner"]:
        parts.append(f"{count_of(facts['without_owner'], 'open ticket')} without an owner.")
    if facts["goals_without_owner"]:
        parts.append(f"{count_of(facts['goals_without_owner'], 'goal')} without an owner.")
    return " ".join(parts)


def status_card(facts: dict[str, Any]) -> dict[str, Any]:
    """{"content": the card, "text": its markdown twin}"""
    counts = _counts(facts)
    tiles = [
        (counts["on_track"], "On track", "good"),
        (counts["at_risk"] + counts["behind"], "Behind or at risk", "warning"),
        (counts["decision"], "Need a decision", "attention"),
        (counts["no_dates"], "No dates yet", "default"),
    ]
    used = [key for key in HEALTH if counts[key]]
    body = [
        banner("DE Growth Roadmap", "Where we stand", format_day(dt.date.fromisoformat(facts["today"])), "accent"),
        columns(
            *[
                (
                    "stretch",
                    [
                        text_block(
                            str(number),
                            size="extraLarge",
                            weight="bolder",
                            color=color if number else "default",
                            horizontalAlignment="center",
                        ),
                        text_block(label, size="small", isSubtle=True, spacing="none", horizontalAlignment="center"),
                    ],
                )
                for number, label, color in tiles
            ]
        ),
        text_block(progress_squares([(counts[key], HEALTH[key][0]) for key in used]), spacing="medium"),
        text_block(
            "  ".join(f"{HEALTH[key][0]} {HEALTH[key][1]} {counts[key]}" for key in used),
            size="small",
            isSubtle=True,
            spacing="small",
        ),
    ]
    if not used:
        body[2:] = [text_block("No goals yet. Tell me what they are and I'll draft them.", spacing="medium")]
    words = [f"**{headline(facts)}**"]

    def section(title: str, color: str, rows: list[tuple[str, str, str]]) -> None:
        if not rows:
            return
        body.append(_heading(title, color))
        body.extend(_row(*row) for row in rows[:MAX_LINES])
        lines = [f"- {row[0]}: {row[1]}, {row[2]}" for row in rows[:MAX_LINES]]
        if len(rows) > MAX_LINES:
            more = f"and {len(rows) - MAX_LINES} more"
            body.append(text_block(more, size="small", isSubtle=True, spacing="small"))
            lines.append(f"- {more}")
        words.append(f"**{title}**\n" + "\n".join(lines))

    for key in ("decision", "behind", "at_risk"):
        rows = [(literal(g["name"]), g["reason"], g["owner"]) for g in facts["goals"] if g["health"] == key]
        section(HEALTH[key][1], HEALTH[key][2], rows)
    section("Due this week", "accent", [(_ticket_title(t), t["owner"], _short_day(t["due"])) for t in facts["due_this_week"]])
    section("Finished last week", "good", [(_ticket_title(t), t["owner"], "✅") for t in facts["finished_last_week"]])
    gaps = _gaps(facts)
    if gaps:
        body.append(text_block(gaps, size="small", isSubtle=True, separator=True, spacing="medium"))
        words.append(gaps)

    actions = [open_url("Open the roadmap", facts["url"])]
    all_goals = {
        "type": "Container",
        "id": "all_goals",
        "isVisible": False,
        "items": [
            _heading("All goals"),
            *(
                _row(f"{HEALTH[g['health']][0]} {literal(g['name'])}", g["reason"], g["owner"])
                for g in facts["goals"]
            ),
        ],
    }
    if fits([*body, all_goals]):
        body.append(all_goals)
        actions.insert(0, toggle("All goals", "all_goals"))
    return {"content": card(body, actions, headline(facts)), "text": "\n\n".join(words)}


def _tiles(counts: list[tuple[int, str]]) -> dict[str, Any]:
    return columns(
        *[
            (
                "stretch",
                [
                    text_block(str(number), size="extraLarge", weight="bolder", color="accent", horizontalAlignment="center"),
                    text_block(label, size="small", isSubtle=True, spacing="none", horizontalAlignment="center"),
                ],
            )
            for number, label in counts
        ]
    )


def _by_owner(views: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Tickets by owner, the busiest first and those without an owner last."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for view in views:
        groups.setdefault(view["owner"] if view["owner"] != "no owner" else "", []).append(view)
    return dict(sorted(groups.items(), key=lambda pair: (not pair[0], -len(pair[1]))))


def _owner_counts(views: list[dict[str, Any]]) -> str:
    return " · ".join(f"{literal(name) or 'No owner yet'} {len(theirs)}" for name, theirs in _by_owner(views).items())


def _ticket_count(number: int) -> dict[str, Any]:
    # Coloured like a link, because a tap on the row opens it.
    return text_block(count_of(number, "ticket") if number else " ", size="small", color="accent", horizontalAlignment="right")


def _open_and_close(body: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Buttons to open or close every goal on the card. Teams people miss that the rows open."""
    keys = [str(block["id"]) for block in body if str(block.get("id", "")).startswith("goal_")]
    if not keys:
        return []

    def button(title: str, is_open: bool) -> dict[str, Any]:
        states = [(key, is_open) for key in keys] + [(f"{key}_open", is_open) for key in keys]
        states += [(f"{key}_closed", not is_open) for key in keys]
        targets = [{"elementId": name, "isVisible": visible} for name, visible in states]
        return {"type": "Action.ToggleVisibility", "title": title, "targetElements": targets}

    return [button("Expand all", True), button("Collapse all", False)]


def sheet_card(count: int, days: int, url: str) -> dict[str, Any]:
    detail = f"{count_of(count, 'ticket')}, with owners and dates to fill in"
    steps = "Download it, fill in the yellow columns, and send it back on the same page. I'll post the changes here to approve."
    note = f"Anyone with this link can open the sheet. It works for {days} days."
    body = [
        banner("DE Growth Roadmap", "Roadmap in Excel", detail, "accent"),
        text_block(steps),
        text_block(note, size="small", isSubtle=True),
    ]
    words = f"**Roadmap in Excel** ({detail})\n[Open the sheet page]({url})\n{steps} {note}"
    return {"content": card(body, [open_url("Open the sheet page", url)], "Roadmap in Excel"), "text": words}


def file_card(title: str, name: str, days: int, url: str) -> dict[str, Any]:
    note = f"Anyone with this link can download it. It works for {days} days."
    kind = {"xlsx": "Excel file", "docx": "Word document", "pdf": "PDF"}[name.rsplit(".", 1)[1]]
    body = [banner("DE Growth Roadmap", literal(title), kind, "accent"), text_block(note, size="small", isSubtle=True)]
    words = f"**{literal(title)}** ({kind})\n[Download]({url})\n{note}"
    return {"content": card(body, [open_url("Download", url)], title), "text": words}


def _ticket_table(tickets: list[dict[str, Any]]) -> dict[str, Any]:
    def row(cells: tuple[str, ...], **style: Any) -> dict[str, Any]:
        items = [{"type": "TableCell", "items": [text_block(cell, size="small", **style)]} for cell in cells]
        return {"type": "TableRow", "cells": items}

    rows = [
        row(
            (
                _ticket_title(t),
                literal(t["owner"]) if t["owner"] != "no owner" else "-",
                format_day(dt.date.fromisoformat(t["due"])) if t["due"] else "-",
            )
        )
        for t in tickets
    ]
    return {
        "type": "Table",
        "firstRowAsHeader": True,
        "showGridLines": False,
        "columns": [{"width": 5}, {"width": 2}, {"width": 2}],
        "rows": [row(("Task", "Owner", "Due"), weight="bolder"), *rows],
    }


def _ticket_list(tickets: list[dict[str, Any]]) -> dict[str, Any]:
    lines = []
    for t in tickets:
        due = f"due {format_day(dt.date.fromisoformat(t['due']))}" if t["due"] else "no date"
        lines.append(f"- {_ticket_title(t)} · {literal(t['owner'])} · {due}")
    return text_block("\n".join(lines), size="small")


def _date_span(tickets: list[dict[str, Any]]) -> str:
    dates = sorted(dt.date.fromisoformat(t["due"]) for t in tickets if t["due"])
    if not dates:
        return "No dates yet"
    span = f"Due {format_day(dates[0])}" + (f" to {format_day(dates[-1])}" if dates[0] != dates[-1] else "")
    missing = len(tickets) - len(dates)
    return f"{span}, {missing} without a date" if missing else span


def tickets_card(title: str, groups: list[tuple[str, list[dict[str, Any]]]], url: str, noun: str = "goal") -> dict[str, Any] | None:
    """Every ticket by goal, region or whatever `noun` says: a row per group that opens to its tasks, owners and dates. None when it can't fit."""
    total = sum(len(tickets) for _, tickets in groups)
    where = f"in {count_of(len(groups), 'goal')}" if noun == "goal" else f"by {noun}"
    detail = f"{count_of(total, 'ticket')} {where}"
    # A table takes more room than a list, and Teams refuses a card that is too big.
    for draw in (_ticket_table, _ticket_list):
        body = [banner("DE Growth Roadmap", title, detail, "accent")]
        for index, (name, tickets) in enumerate(groups):
            left = [text_block(literal(name), weight="bolder")]
            views = [{"owner": t["owner"]} for t in tickets]
            left.append(text_block(f"👤 {_owner_counts(views)}", size="small", isSubtle=True, spacing="none"))
            left.append(text_block(f"📅 {_date_span(tickets)}", size="small", isSubtle=True, spacing="none"))
            rows = opening_row(
                f"goal_{index}", literal(name), left, _ticket_count(len(tickets)), [draw(tickets)], is_open=total <= 10
            )
            rows[0] = {**rows[0], "spacing": "medium", "separator": True}
            body.extend(rows)
        if fits(body):
            words = [f"**{title}** ({detail})"]
            words += [f"- {literal(name)}: {count_of(len(tickets), 'ticket')}" for name, tickets in groups]
            actions = [*_open_and_close(body), open_url("Open the roadmap", url)]
            return {"content": card(body, actions, title), "text": "\n".join(words)}
    return None


def _ticket_line(view: dict[str, Any]) -> str:
    details = [view["what"]] if view["what"] else []
    if view["due"]:
        details.append(f"due {format_day(dt.date.fromisoformat(view['due']))}")
    return f"- {' · '.join([view['title'], *details])}"


def _goal_group(key: str, name: str, ops: list[dict[str, Any]], is_open: bool) -> list[dict[str, Any]]:
    """One goal with its changes: a row with the totals, which opens to its tickets under their owners."""
    goals = [op for op in ops if op["view"]["is_goal"]]
    tickets = [op["view"] for op in ops if not op["view"]["is_goal"]]
    new = next((op["view"] for op in goals if op["kind"] == "create_goal"), None)
    facts = ["New goal"] if new else []
    if new and new["due"]:
        facts.append(f"due {format_day(dt.date.fromisoformat(new['due']))}")
    if new and new["owner"]:
        facts.append(f"led by {literal(new['owner'])}")
    left = [text_block(literal(name) or "No goal", weight="bolder")]
    if facts:
        left.append(text_block(" · ".join(facts), size="small", isSubtle=True, spacing="none"))
    if tickets:
        left.append(text_block(f"👤 {_owner_counts(tickets)}", size="small", spacing="none"))
    inside = [text_block(op["view"]["what"], size="small", isSubtle=True) for op in goals if op["view"]["what"]]
    for owner, theirs in _by_owner(tickets).items():
        inside.append(text_block(f"👤 {literal(owner) or 'No owner yet'}", weight="bolder", color="accent", spacing="medium"))
        # One list per owner: a block per ticket would make a long plan too big for Teams.
        inside.append(text_block("\n".join(_ticket_line(view) for view in theirs), size="small", spacing="small"))
    right = _ticket_count(len(tickets))
    if not inside:
        return [columns(("stretch", left), ("auto", right), spacing="medium")]
    rows = opening_row(key, literal(name) or "tickets without a goal", left, right, inside, is_open=is_open)
    rows[0] = {**rows[0], "spacing": "medium", "separator": True}
    return rows


def _grouped(ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The changes by goal. Deletions come first and are never folded away."""
    body: list[dict[str, Any]] = []
    deleted = [op for op in ops if op["kind"] == "delete"]
    others = [op for op in ops if op["kind"] != "delete"]
    if others:
        created = sum(op["kind"] in ("create", "link") for op in others)
        new_goals = sum(op["kind"] == "create_goal" for op in others)
        counts = [(new_goals, "New goals"), (created, "New tickets"), (len(others) - created - new_goals, "Updates")]
        body.append(_tiles([(number, label) for number, label in counts if number]))
    if deleted:
        body.append(_heading("Deleted for good", "attention"))
        body.extend(text_block(op["line"], size="small", spacing="small") for op in deleted)
    groups: dict[str, list[dict[str, Any]]] = {}
    for op in others:
        groups.setdefault(op["view"]["goal"], []).append(op)
    if len(groups) > 1 and (tickets := [op["view"] for op in others if not op["view"]["is_goal"]]):
        body.append(text_block(f"👤 {_owner_counts(tickets)}", size="small", spacing="medium"))
    for index, (name, theirs) in enumerate(groups.items()):
        body.extend(_goal_group(f"goal_{index}", name, theirs, is_open=len(others) <= MAX_LINES))
    return body


def _listed(lines: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    shown, rest = lines[:10], lines[10:]
    body = [text_block(line, spacing="small") for line in shown]
    if not rest:
        return body, []
    items = [text_block(line, spacing="small") for line in rest]
    body.append({"type": "Container", "id": "rest", "isVisible": False, "items": items})
    return body, [toggle(f"Show {len(rest)} more", "rest")]


def changes_card(
    title: str,
    detail: str,
    lines: list[str],
    *,
    style: str,
    plan_id: str = "",
    ops: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A list of changes, grouped by goal and owner when their `ops` are given.

    With `plan_id` it is a proposal, with a button that saves exactly this plan.
    """
    top = [banner("DE Growth Roadmap", title, detail, style)]
    # Plans drafted before cards were grouped have no view.
    groups = _grouped(ops) if ops and all("view" in op or op["kind"] == "delete" for op in ops) else []
    changes, actions = (groups, _open_and_close(groups)) if groups and fits([*top, *groups]) else _listed(lines)
    body = [*top, *changes]
    if plan_id:
        body.append(text_block("Nothing is saved yet. Save it here, reply yes, or tell me what to change.", separator=True))
        # messageBack reaches David without a mention, and shows in the chat who approved.
        message = {"type": "messageBack", "displayText": "Yes, save this plan", "text": "Yes, save this plan"}
        save = {"type": "Action.Submit", "title": "Save this plan", "style": "positive"}
        actions.insert(0, {**save, "data": {"msteams": message, "david": SAVE_PLAN, "plan_id": plan_id}})
    text = f"**{title}**\n" + "\n".join(f"- {line}" for line in lines)
    if plan_id:
        text += "\n\nNothing is saved yet. Reply yes to save it, or tell me what to change."
    return {"content": card(body, actions, title), "text": text}
