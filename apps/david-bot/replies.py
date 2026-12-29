"""What David writes, as Teams can show it: a message can't hold a markdown table, a card can. Pure.

Brought over from Friday, PRISM's Teams bot (packages/friday-bot in the PRISM repo).
"""

from __future__ import annotations

import re

LINES_FOR_A_CARD = 4  # this many list lines with figures read better as a card

_RULE_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$|^\s*\|\s*:?-+:?\s*\|\s*$")
_CELL_RE = re.compile(r"(?<!\\)\|")
_FIGURE_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s.*\d", re.MULTILINE)

EXPLANATION = "**What it is for**"
CARD_NOTE = (
    "Not sent, and nobody has seen it: this lists figures as text, and Teams can't show tables in a message. Put them on a card now: show_status "
    "for where the roadmap stands, or else show_visual. Then answer in one to three sentences without repeating the card. If the person asked for "
    "plain text, or these are not figures or records, give your answer again as text without a table. Write it as your first and only reply: no corrections to this one, and don't mention this note."
)


def _cells(row: str) -> list[str]:
    return [cell.strip().replace("\\|", "|") for cell in _CELL_RE.split(row.strip().removeprefix("|").removesuffix("|"))]


def _table_at(lines: list[str], index: int) -> bool:
    return "|" in lines[index] and index + 1 < len(lines) and bool(_RULE_RE.match(lines[index + 1]))


def has_table(text: str) -> bool:
    lines = text.split("\n")
    return any(_table_at(lines, index) for index in range(len(lines)))


def belongs_on_a_card(text: str, *, has_cards: bool) -> bool:
    if EXPLANATION in text and not has_table(text):
        return False  # an explanation mentions figures, but a card can't replace it
    return has_table(text) or (not has_cards and len(_FIGURE_LINE_RE.findall(text)) >= LINES_FOR_A_CARD)


def _as_line(head: list[str], row: list[str]) -> str:
    first = row[0] if not row[0] or re.search(r"[*\[]", row[0]) else f"**{row[0]}**"
    rest = ", ".join(f"{name} {cell}".strip() for name, cell in zip(head[1:], row[1:]) if cell)
    return "- " + ": ".join(part for part in (first, rest) if part)


def tables_as_lists(text: str) -> str:
    """Each table row as a list line that names its columns."""
    lines, out, index = text.split("\n"), [], 0
    while index < len(lines):
        if not _table_at(lines, index):
            out.append(lines[index])
            index += 1
            continue
        head, index = _cells(lines[index]), index + 2
        if out and out[-1].strip():
            out.append("")
        while index < len(lines) and "|" in lines[index]:
            out.append(_as_line(head, _cells(lines[index])))
            index += 1
        if index < len(lines) and lines[index].strip():
            out.append("")
    return "\n".join(out)
