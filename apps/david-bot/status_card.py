"""David's ready-made cards: the roadmap status, and lists of changes. Built by code from real values.

Each comes with a markdown twin, for clients that refuse the card and for David's memory of the chat.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from card_parts import banner, card, columns, count_of, fits, literal, open_url, progress_squares, text_block, toggle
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


def changes_card(title: str, detail: str, lines: list[str], *, style: str, plan_id: str = "") -> dict[str, Any]:
    """A list of changes. With `plan_id` it is a proposal, with a button that saves exactly this plan."""
    shown, rest = lines[:10], lines[10:]
    body = [banner("DE Growth Roadmap", title, detail, style), *(text_block(line, spacing="small") for line in shown)]
    actions: list[dict[str, Any]] = []
    if rest:
        body.append(
            {
                "type": "Container",
                "id": "rest",
                "isVisible": False,
                "items": [text_block(line, spacing="small") for line in rest],
            }
        )
        actions.append(toggle(f"Show {len(rest)} more", "rest"))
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
