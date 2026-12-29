"""The pieces David's Adaptive Cards are made of. Pure.

Brought over from Friday, PRISM's Teams bot (packages/friday-bot in the PRISM repo).
"""

from __future__ import annotations

import json
from typing import Any

BAR_SQUARES = 16
MAX_CARD_BYTES = 80_000  # what Teams promises to deliver, counted in UTF-16


def text_block(text: str, **style: Any) -> dict[str, Any]:
    return {"type": "TextBlock", "text": text, "wrap": True, **style}


def literal(text: Any) -> str:
    """A name from Plane as literal text: markdown in it must not become a link or bold."""
    out = " ".join(str(text or "").split())
    for char in "\\[]*_`":
        out = out.replace(char, "\\" + char)
    return out


def banner(eyebrow: str, title: str, detail: str, style: str) -> dict[str, Any]:
    items = [
        text_block(eyebrow.upper(), size="small", weight="bolder", spacing="none"),
        text_block(literal(title), size="extraLarge", weight="bolder", spacing="none"),
    ]
    if detail:
        items.append(text_block(detail, isSubtle=True, spacing="none"))
    return {"type": "Container", "style": style, "bleed": True, "items": items}


def columns(*parts: tuple[str, dict[str, Any] | list[dict[str, Any]]], **style: Any) -> dict[str, Any]:
    return {
        "type": "ColumnSet",
        "columns": [
            {
                "type": "Column",
                "width": width,
                "verticalContentAlignment": "center",
                "items": items if isinstance(items, list) else [items],
            }
            for width, items in parts
        ],
        **style,
    }


def open_url(title: str, url: str) -> dict[str, Any]:
    return {"type": "Action.OpenUrl", "title": title, "url": url}


def card(body: list[dict[str, Any]], actions: list[dict[str, Any]], notification: str) -> dict[str, Any]:
    return {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.5",
        "msteams": {"width": "Full"},
        "fallbackText": notification,
        "body": body,
        "actions": actions,
    }


def money(amount: float) -> str:
    """US dollars, short: $3.45M, $2M, $65K. Two decimals, so the parts on a card still add up to their total."""
    value = float(amount)
    for size, unit in ((1_000_000, "M"), (1_000, "K")):
        if value >= size:
            return f"${value / size:.2f}".rstrip("0").rstrip(".") + unit
    return f"${value:.0f}"


def toggle(title: str, *ids: str) -> dict[str, Any]:
    """Show or hide parts of the card; Teams does it by itself."""
    return {"type": "Action.ToggleVisibility", "title": title, "targetElements": list(ids)}


def opening_row(
    key: str, title: str, left: Any, right: Any, inside: list[dict[str, Any]], *, is_open: bool = False
) -> list[dict[str, Any]]:
    """A row with an arrow, and what a tap on it opens under it. `key` is unique on the card."""
    closed, opened = f"{key}_closed", f"{key}_open"
    arrows = [
        text_block("▸", id=closed, color="accent", weight="bolder", isVisible=not is_open),
        text_block("▾", id=opened, color="accent", weight="bolder", isVisible=is_open, spacing="none"),
    ]
    row = columns(
        ("auto", arrows), ("stretch", left), ("auto", right),
        spacing="small", selectAction=toggle(f"Show or hide {title}", key, closed, opened),
    )
    return [row, {"type": "Container", "id": key, "isVisible": is_open, "style": "emphasis", "items": inside}]


def fits(body: list[dict[str, Any]]) -> bool:
    return len(json.dumps(body, ensure_ascii=False).encode("utf-16-le")) < MAX_CARD_BYTES - 2_000  # the card around it


def count_of(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def progress_squares(parts: list[tuple[float, str]]) -> str:
    """A bar of coloured squares, which every Teams client and theme draws alike. Any part above zero gets a square."""
    parts = [(amount, square) for amount, square in parts if amount > 0]
    whole = sum(amount for amount, _ in parts)
    counts = [max(1, round(BAR_SQUARES * amount / whole)) for amount, _ in parts]
    if counts:
        counts[counts.index(max(counts))] += BAR_SQUARES - sum(counts)
    return "".join(square * count for count, (_, square) in zip(counts, parts))
