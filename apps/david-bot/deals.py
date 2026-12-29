"""OneCRM deals on a card: groups that open to each deal's name, value, stage, close date and owner."""

from __future__ import annotations

import datetime as dt
from collections import Counter
from typing import Any

from card_parts import banner, card, columns, count_of, fits, literal, money, opening_row, text_block
from roadmap import format_day
from status_card import _open_and_close

GROUPINGS = {"region": "No region", "owner": "No owner", "stage": "No stage", "sales_motion": "No sales motion", "close_month": "No close date"}
MONTH = "%B %Y"


def _day(deal: dict[str, Any]) -> dt.date | None:
    return dt.date.fromisoformat(deal["close_date"]) if deal["close_date"] else None


def _name(deal: dict[str, Any], by: str) -> str:
    if by == "close_month":
        return _day(deal).strftime(MONTH) if _day(deal) else GROUPINGS[by]
    return deal[by] or GROUPINGS[by]


def _value(deals: list[dict[str, Any]]) -> float:
    return sum(deal["value"] for deal in deals)


def grouped(deals: list[dict[str, Any]], by: str) -> list[tuple[str, list[dict[str, Any]]]]:
    """Biggest group first, or by date for months. Deals are biggest first inside each."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for deal in sorted(deals, key=lambda d: -d["value"]):
        groups.setdefault(_name(deal, by), []).append(deal)
    if by == "close_month":
        return sorted(groups.items(), key=lambda group: min((_day(d) or dt.date.max for d in group[1])))
    return sorted(groups.items(), key=lambda group: -_value(group[1]))


def _when(deal: dict[str, Any], status: str, today: dt.date) -> str:
    day = _day(deal)
    if not day:
        return "no close date"
    if status != "open":
        return f"{status} {format_day(day)}"
    return f"⚠️ was due to close {format_day(day)}" if day < today else f"closes {format_day(day)}"


def _facts(deal: dict[str, Any], by: str, status: str, today: dt.date) -> str:
    facts = [] if by == "stage" or status != "open" else [literal(deal["stage"])]
    facts.append(_when(deal, status, today))
    if by != "region" and deal["region"]:
        facts.append(literal(deal["region"]))
    if by != "owner":
        facts.append(f"👤 {literal(deal['owner']) or 'No owner'}")
    return " · ".join(fact for fact in facts if fact)


def _rows(deals: list[dict[str, Any]], by: str, status: str, today: dt.date) -> list[dict[str, Any]]:
    rows = []
    for deal in deals:
        left = [text_block(literal(deal["company"]), weight="bolder")]
        if deal["deal"] and deal["deal"] != deal["company"]:
            left.append(text_block(literal(deal["deal"]), size="small", spacing="none"))
        left.append(text_block(_facts(deal, by, status, today), size="small", isSubtle=True, spacing="none"))
        right = text_block(money(deal["value"]), weight="bolder", horizontalAlignment="right")
        rows.append(columns(("stretch", left), ("auto", right), spacing="medium"))
    return rows


def _lines(deals: list[dict[str, Any]], by: str, status: str, today: dt.date) -> list[dict[str, Any]]:
    lines = [f"- **{literal(d['company'])}** · {money(d['value'])} · {_facts(d, by, status, today)}" for d in deals]
    return [text_block("\n".join(lines), size="small")]


def deals_card(title: str, detail: str, deals: list[dict[str, Any]], by: str, status: str, today: dt.date) -> dict[str, Any] | None:
    """None when even the short form is too big for Teams."""
    groups = grouped(deals, by)
    # The full rows take more room than a list, and Teams refuses a card that is too big.
    for draw in (_rows, _lines):
        body = [banner("OneCRM deals", title, detail, "accent")]
        tiles = [(money(_value(deals)), f"{status.capitalize()} value"), (str(len(deals)), f"{status.capitalize()} deals")]
        late = sum(1 for d in deals if status == "open" and _day(d) and _day(d) < today)
        if late:
            tiles.append((str(late), "Past close date"))
        center = {"horizontalAlignment": "center"}
        cells = [
            ("stretch", [text_block(n, size="extraLarge", weight="bolder", **center), text_block(label, isSubtle=True, spacing="none", **center)])
            for n, label in tiles
        ]
        body.append(columns(*cells, spacing="medium"))
        for index, (name, inside) in enumerate(groups):
            owners = Counter(d["owner"] or "No owner" for d in inside).most_common(3)
            left = [text_block(literal(name), weight="bolder")]
            if by != "owner":
                more = len({d["owner"] for d in inside}) - len(owners)
                people = ", ".join(f"{literal(owner)} {n}" for owner, n in owners) + (f" and {more} more" if more > 0 else "")
                left.append(text_block(f"👤 {people}", size="small", isSubtle=True, spacing="none"))
            right = [
                text_block(money(_value(inside)), weight="bolder", horizontalAlignment="right"),
                text_block(count_of(len(inside), "deal"), size="small", color="accent", spacing="none", horizontalAlignment="right"),
            ]
            rows = opening_row(f"goal_{index}", literal(name), left, right, draw(inside, by, status, today), is_open=len(deals) <= 6)
            rows[0] = {**rows[0], "spacing": "medium", "separator": True}
            body.extend(rows)
        if fits(body):
            words = [f"**{literal(title)}** ({count_of(len(deals), 'deal')}, {money(_value(deals))})"]
            words += [f"- {literal(name)}: {count_of(len(inside), 'deal')}, {money(_value(inside))}" for name, inside in groups]
            return {"content": card(body, _open_and_close(body), title), "text": "\n".join(words)}
    return None
