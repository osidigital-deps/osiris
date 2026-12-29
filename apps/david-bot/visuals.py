"""The card David lays out itself for any question no ready-made card answers: tiles, charts, tables, lists.

Claude picks the blocks and the figures; code draws them. Every figure must be one the roadmap returned (or the
person wrote) in this conversation, or the card must say how it was worked out. Pure.

Brought over from Friday, PRISM's Teams bot (packages/friday-bot in the PRISM repo).
"""

from __future__ import annotations

import json
import re
from typing import Any

from card_parts import banner, card, columns, fits, literal, money, open_url, opening_row, progress_squares, text_block

MAX_BLOCKS = 10
MAX_ITEMS = {"tiles": 4, "bars": 12, "donut": 7, "progress": 5, "table": 20, "list": 20, "facts": 12}
MAX_SERIES, MAX_LABELS, MAX_COLUMNS = 4, 14, 6
SQUARES = ("🟩", "🟦", "🟨", "🟧", "🟥")
SERIES_COLORS = ("categoricalBlue", "neutral", "categoricalTeal", "categoricalMarigold")
TONES = ("default", "accent", "good", "warning", "attention")

_NUMBER = {"type": "number"}
_TEXT = {"type": "string"}
VISUAL_TOOL = {
    "name": "show_visual",
    "description": (
        "Lay out a card under your reply from tiles, charts, tables and lists. Use it whenever an answer holds figures or "
        "records worth seeing and no other show_ tool fits. Read the roadmap first, then pass its figures exactly, unrounded. "
        "Blocks, in the order shown:\n"
        "- tiles: 2 to 4 headline figures (items: label, value, tone; format usd for money, on the block or the item)\n"
        "- bars: rank or compare one figure across names, such as open tickets by owner (items: label, value)\n"
        "- columns: compare years or groups across the same labels, or a short trend (labels, series); stacked=true for parts of a whole\n"
        "- line: a trend over 6 or more dates (labels as YYYY-MM-DD, series)\n"
        "- donut: shares of a whole, 2 to 7 parts (items: label, value)\n"
        "- progress: how far towards a goal; the parts add up to the goal (items: label, value)\n"
        "- table: records with several fields (columns, rows)\n"
        "- list: records people open for more (items: label, detail, right, more)\n"
        "- facts: label and value pairs about one thing (items: label, detail)\n"
        "- text: one short sentence (text)\n"
        "A good card is tiles, then one or two charts, then a table or list. Link a record as [name](Plane url) in a table cell or label."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "title": _TEXT,
            "subtitle": {"type": "string", "description": "The scope and how recent the figures are."},
            "worked_out": {
                "type": "string",
                "description": "Only when a figure is not in the tools' answers as it is: how you got it, in a few words. Shown on the card.",
            },
            "link": {"type": "string", "description": "The Plane page to open for more."},
            "blocks": {
                "type": "array",
                "maxItems": MAX_BLOCKS,
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["tiles", "bars", "columns", "line", "donut", "progress", "table", "list", "facts", "text"]},
                        "heading": _TEXT,
                        "format": {"type": "string", "enum": ["number", "usd", "percent"], "description": "How the block's figures read. Default number."},
                        "stacked": {"type": "boolean"},
                        "text": _TEXT,
                        "items": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": _TEXT, "value": _NUMBER, "tone": {"type": "string", "enum": list(TONES)},
                                    "format": {"type": "string", "enum": ["number", "usd", "percent"]},
                                    "detail": _TEXT, "right": _TEXT, "more": {"type": "array", "items": _TEXT},
                                },
                                "required": ["label"],
                            },
                        },
                        "labels": {"type": "array", "items": _TEXT},
                        "series": {
                            "type": "array",
                            "items": {"type": "object", "properties": {"name": _TEXT, "values": {"type": "array", "items": _NUMBER}}, "required": ["name", "values"]},
                        },
                        "columns": {"type": "array", "items": _TEXT},
                        "rows": {"type": "array", "items": {"type": "array", "items": _TEXT}},
                    },
                    "required": ["type"],
                },
            },
        },
        "required": ["title", "blocks"],
    },
}


class VisualError(ValueError):
    """What Claude has to change; the message is shown to it."""


# ── Are the figures real? ────────────────────────────────────────────────────

_SCALES = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
_FIGURE_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s?([kmb](?![a-z]))?", re.IGNORECASE)
_DOLLARS_RE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([kmb](?![a-z]))?", re.IGNORECASE)
EXACT, ROUNDED = 0.001, 0.06  # "$1.2M" may stand for 1,155,000


def _figures(pattern: re.Pattern[str], text: str) -> list[float]:
    return [float(number.replace(",", "")) * _SCALES.get(scale.lower(), 1) for number, scale in pattern.findall(text)]


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    return [text for item in value for text in _strings(item)] if isinstance(value, list) else []


def unknown_figures(blocks: list[dict[str, Any]], seen: list[str]) -> list[float]:
    """The figures on the card that are in none of the texts seen: the tools' answers and what the person wrote."""
    known = {figure for text in seen for figure in _figures(_FIGURE_RE, text)}

    def is_known(figure: float, within: float) -> bool:
        return figure == 0 or any(abs(figure - one) <= within * abs(one) for one in known)

    charted = [item["value"] for block in blocks for item in block.get("items") or [] if item.get("value") is not None]
    charted += [value for block in blocks for series in block.get("series") or [] for value in series["values"]]
    written = [figure for text in _strings(blocks) for figure in _figures(_DOLLARS_RE, text)]
    return [f for f in charted if not is_known(abs(f), EXACT)] + [f for f in written if not is_known(f, ROUNDED)]


# ── Drawing ──────────────────────────────────────────────────────────────────


def _shown(value: float, style: str | None) -> str:
    if style == "usd":
        return money(value) if value >= 0 else f"-{money(-value)}"
    text = f"{value:,.1f}".removesuffix(".0")
    return f"{text}%" if style == "percent" else text


_LINK_RE = re.compile(r"\[([^\[\]]+)\]\((https?://[^\s()]+)\)")


def _rich(text: Any, base: str) -> str:
    """Claude's words as literal text, keeping only links into Plane."""
    out, last = "", 0
    for match in _LINK_RE.finditer(str(text or "")):
        label, url = match.groups()
        out += literal_keep(str(text)[last:match.start()]) + (f"[{literal(label)}]({url})" if url == base or url.startswith(f"{base}/") else literal(label))
        last = match.end()
    return out + literal_keep(str(text or "")[last:])


def literal_keep(text: str) -> str:
    """`literal`, keeping the space at either end, which joins it to a link."""
    inner = literal(text)
    return (" " if text[:1].isspace() else "") + inner + (" " if inner and text[-1:].isspace() else "")


def _items(block: dict[str, Any], *, valued: bool) -> list[dict[str, Any]]:
    kind, items = block["type"], block.get("items") or []
    if not items or len(items) > MAX_ITEMS[kind]:
        raise VisualError(f"{kind} takes 1 to {MAX_ITEMS[kind]} items, not {len(items)}. Show the top ones and say how many more there are.")
    if valued and any(item.get("value") is None for item in items):
        raise VisualError(f"Every item of {kind} needs a value.")
    return items


def _words(pairs: list[tuple[str, str]]) -> str:
    return ", ".join(f"{literal(label)} {value}" for label, value in pairs)


def _tiles(block: dict[str, Any], _base: str) -> list[dict[str, Any]]:
    return [columns(*[
        ("stretch", [
            text_block(_shown(item["value"], item.get("format") or block.get("format")), size="extraLarge", weight="bolder", color=item.get("tone") or "default", horizontalAlignment="center"),
            text_block(literal(item["label"]), size="small", isSubtle=True, spacing="none", horizontalAlignment="center"),
        ])
        for item in _items(block, valued=True)
    ])]


def _chart_title(block: dict[str, Any]) -> str:
    return " ".join(filter(None, [str(block.get("heading") or ""), {"usd": "(US$)", "percent": "(%)"}.get(block.get("format") or "", "")]))


def _single(chart: str, block: dict[str, Any], key: str, amount: str, **style: Any) -> list[dict[str, Any]]:
    items = _items(block, valued=True)
    if any(item["value"] < 0 for item in items):
        raise VisualError(f"{block['type']} cannot show a value below zero; use a table.")
    words = _words([(item["label"], _shown(item["value"], block.get("format"))) for item in items])
    return [{
        "type": chart, "title": _chart_title(block), **style,
        "data": [{key: str(item["label"]), amount: item["value"]} for item in items],
        "fallback": text_block(words),
    }]


def _bars(block: dict[str, Any], _base: str) -> list[dict[str, Any]]:
    return _single("Chart.HorizontalBar", block, "x", "y", displayMode="AbsoluteWithAxis")


def _donut(block: dict[str, Any], _base: str) -> list[dict[str, Any]]:
    return _single("Chart.Donut", block, "legend", "value")


def _series_chart(chart: str, block: dict[str, Any], **style: Any) -> list[dict[str, Any]]:
    labels, series = block.get("labels") or [], block.get("series") or []
    if not 1 <= len(labels) <= MAX_LABELS or not 1 <= len(series) <= MAX_SERIES:
        raise VisualError(f"{block['type']} takes 1 to {MAX_LABELS} labels and 1 to {MAX_SERIES} series.")
    if any(len(one["values"]) != len(labels) for one in series):
        raise VisualError(f"Every series of {block['type']} needs one value for each of the {len(labels)} labels.")
    words = "\n\n".join(f"**{literal(one['name'])}:** " + _words([(label, _shown(value, block.get("format"))) for label, value in zip(labels, one["values"])]) for one in series)
    return [{
        "type": chart, "title": _chart_title(block), **style,
        "data": [
            {"legend": str(one["name"]), "color": color, "values": [{"x": str(label), "y": value} for label, value in zip(labels, one["values"])]}
            for one, color in zip(series, SERIES_COLORS)
        ],
        "fallback": text_block(words),
    }]


def _columns(block: dict[str, Any], _base: str) -> list[dict[str, Any]]:
    return _series_chart("Chart.VerticalBar.Grouped", block, stacked=bool(block.get("stacked")), showBarValues=not block.get("stacked"))


def _line(block: dict[str, Any], _base: str) -> list[dict[str, Any]]:
    if not all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(label)) for label in block.get("labels") or []):
        raise VisualError("line needs dates written YYYY-MM-DD as labels; use columns for anything else.")
    return _series_chart("Chart.Line", block)


def _progress(block: dict[str, Any], _base: str) -> list[dict[str, Any]]:
    items = _items(block, valued=True)
    legend = "  ".join(f"{square} {literal(item['label'])} {_shown(item['value'], block.get('format'))}" for item, square in zip(items, SQUARES))
    return [text_block(progress_squares([(item["value"], square) for item, square in zip(items, SQUARES)])), text_block(legend, size="small", isSubtle=True, spacing="small")]


def _table(block: dict[str, Any], base: str) -> list[dict[str, Any]]:
    head, rows = block.get("columns") or [], block.get("rows") or []
    if not 1 <= len(head) <= MAX_COLUMNS or not 1 <= len(rows) <= MAX_ITEMS["table"]:
        raise VisualError(f"table takes 1 to {MAX_COLUMNS} columns and 1 to {MAX_ITEMS['table']} rows. Show the top ones and say how many more there are.")
    if any(len(row) != len(head) for row in rows):
        raise VisualError(f"Every row of the table needs {len(head)} cells.")

    def row_of(cells: list[str], **style: Any) -> dict[str, Any]:
        return {"type": "TableRow", "cells": [{"type": "TableCell", "items": [text_block(_rich(cell, base), size="small", **style)]} for cell in cells]}

    return [{
        "type": "Table", "firstRowAsHeader": True, "showGridLines": False, "roundedCorners": True,
        "columns": [{"width": 2 if index == 0 else 1} for index in range(len(head))],
        "rows": [row_of(head, weight="bolder"), *(row_of(row) for row in rows)],
    }]


def _list(block: dict[str, Any], base: str, prefix: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(_items(block, valued=False)):
        left = [text_block(_rich(item["label"], base), weight="bolder")]
        if item.get("detail"):
            left.append(text_block(_rich(item["detail"], base), size="small", isSubtle=True, spacing="none"))
        right = text_block(_rich(item.get("right"), base) or " ", horizontalAlignment="right")
        if item.get("more"):
            rows += opening_row(f"{prefix}_{index}", literal(item["label"]), left, right, [text_block(_rich(line, base), size="small") for line in item["more"]])
        else:
            rows.append(columns(("stretch", left), ("auto", right), spacing="small"))
    return rows


def _facts(block: dict[str, Any], base: str) -> list[dict[str, Any]]:
    return [{"type": "FactSet", "facts": [{"title": literal(item["label"]), "value": _rich(item.get("detail") or _shown(item.get("value") or 0, block.get("format")), base)} for item in _items(block, valued=False)]}]


def _text(block: dict[str, Any], base: str) -> list[dict[str, Any]]:
    return [text_block(_rich(block.get("text"), base))]


DRAW = {"tiles": _tiles, "bars": _bars, "columns": _columns, "line": _line, "donut": _donut, "progress": _progress, "table": _table, "facts": _facts, "text": _text}


def _in_words(block: dict[str, Any], base: str) -> str:
    """The block in markdown, for when Teams refuses the card."""
    lines = [f"**{literal(block['heading'])}**"] if block.get("heading") else []
    if block["type"] == "table":
        lines += [f"- {' · '.join(_rich(cell, base) for cell in row)}" for row in block["rows"]]
    elif block.get("series"):
        lines += [f"- {literal(one['name'])}: {_words([(label, _shown(value, block.get('format'))) for label, value in zip(block['labels'], one['values'])])}" for one in block["series"]]
    elif block["type"] == "text":
        lines.append(_rich(block.get("text"), base))
    for item in block.get("items") or []:
        shown = [_shown(item["value"], item.get("format") or block.get("format"))] if item.get("value") is not None else []
        lines.append(f"- {' · '.join([_rich(item['label'], base), *shown, *(_rich(item[key], base) for key in ('detail', 'right') if item.get(key))])}")
    return "\n".join(lines)


def visual_card(asked: dict[str, Any], seen: list[str], web_url: str) -> tuple[dict[str, Any], str]:
    """The card and its markdown twin; raises VisualError with what to change."""
    base, blocks, title = web_url.rstrip("/"), asked.get("blocks") or [], str(asked.get("title") or "").strip()
    if not title or not 1 <= len(blocks) <= MAX_BLOCKS:
        raise VisualError(f"A card needs a title and 1 to {MAX_BLOCKS} blocks.")
    worked_out = str(asked.get("worked_out") or "").strip()
    unknown = [] if worked_out else unknown_figures(blocks, seen)
    if unknown:
        raise VisualError(
            f"These figures are not in the roadmap: {', '.join(f'{f:g}' for f in unknown[:8])}. Read them with the tools first and pass them "
            "unrounded, or, if you added or divided figures the tools gave you, say how in worked_out. Never estimate."
        )
    body = [banner("DE Growth Roadmap", title, str(asked.get("subtitle") or ""), "accent")]
    for index, block in enumerate(blocks):
        if block.get("heading"):
            body.append(text_block(literal(block["heading"]), weight="bolder", size="medium", separator=True, spacing="medium"))
        body += _list(block, base, f"list{index}") if block["type"] == "list" else DRAW[block["type"]](block, base)
    if worked_out:
        body.append(text_block(f"Worked out: {literal(worked_out)}", size="small", isSubtle=True, separator=True))
    if not fits(body):
        raise VisualError("The card is too long for Teams. Show fewer rows or blocks.")
    link = str(asked.get("link") or "")
    actions = [open_url("Open in Plane", link)] if link == base or link.startswith(f"{base}/") else []
    words = [f"**{literal(title)}**", *(_in_words(block, base) for block in blocks), *([f"Worked out: {literal(worked_out)}"] if worked_out else [])]
    return card(body, actions, title), "\n\n".join(words)


def show_visual(asked: dict[str, Any], seen: list[str], web_url: str) -> tuple[str, bool, dict[str, Any] | None]:
    """Returns (what Claude is told, is_error, {content, text} or None)."""
    try:
        content, text = visual_card(asked, seen, web_url)
    except VisualError as problem:
        return str(problem), True, None
    note = "The card is shown under your reply. Don't repeat its figures: say in one or two sentences what matters most."
    return json.dumps({"note": note}), False, {"content": content, "text": text}
