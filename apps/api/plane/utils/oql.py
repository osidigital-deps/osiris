# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Zero-dependency OQL (OSIris Query Language) lexer, recursive-descent parser, and Django Q compiler.

Compiles OQL filter expressions and ``ORDER BY`` clauses into Django ``Q`` objects and
``order_issue_queryset`` ordering keys without duplicating root queryset rows (M2M/reverse
relations use ``Exists(OuterRef("pk"))`` or ``Q(pk__in=...)`` subqueries).
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from django.db import models
from django.db.models import Exists, F, OuterRef, Q, Sum
from django.utils import timezone

from plane.db.models import (
    Cycle,
    CycleIssue,
    CustomProperty,
    CustomPropertyValue,
    EstimatePoint,
    FileAsset,
    Issue,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    IssueLink,
    IssueMention,
    IssueRelation,
    IssueSubscriber,
    IssueType,
    IssueWorkLog,
    ModuleIssue,
    State,
    User,
)

MAX_AST_DEPTH = 20
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)-(\d+)$")
_REL_OFFSET_RE = re.compile(r"^([+-]?\d+)\s*([dwmyDWMY])$")
_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([wdhmWDHM])")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$")


class OqlError(ValueError):
    """Raised when a OQL query has a syntax error or references an unknown field/function."""

    def __init__(self, message: str, position: int | None = None):
        super().__init__(message)
        self.message = message
        self.position = position

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"message": self.message, "code": "invalid_oql"}
        if self.position is not None:
            payload["position"] = self.position
        return payload


# ---------------------------------------------------------------------------
# Lexer
# ---------------------------------------------------------------------------

_KEYWORDS = {"AND", "OR", "NOT", "IN", "IS", "EMPTY", "NULL", "ORDER", "BY", "ASC", "DESC"}


@dataclass(frozen=True)
class Token:
    kind: str  # IDENT, STRING, CF_FIELD, OP, LPAREN, RPAREN, COMMA, KEYWORD, EOF
    value: str
    position: int


def tokenize_oql(text: str) -> list[Token]:
    """Tokenize a OQL query string into a list of Tokens ending with EOF."""
    tokens: list[Token] = []
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue

        # Parentheses and comma
        if ch == "(":
            tokens.append(Token("LPAREN", "(", i))
            i += 1
            continue
        if ch == ")":
            tokens.append(Token("RPAREN", ")", i))
            i += 1
            continue
        if ch == ",":
            tokens.append(Token("COMMA", ",", i))
            i += 1
            continue

        # Two-char operators
        two = text[i : i + 2]
        if two in ("!=", ">=", "<=", "!~"):
            tokens.append(Token("OP", two, i))
            i += 2
            continue

        # Single-char operators
        if ch in ("=", ">", "<", "~"):
            tokens.append(Token("OP", ch, i))
            i += 1
            continue

        # Quoted strings ("..." or '...')
        if ch in ('"', "'"):
            quote = ch
            start = i
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if c == quote:
                    closed = True
                    i += 1
                    break
                buf.append(c)
                i += 1
            if not closed:
                raise OqlError("Unterminated string literal", start)
            tokens.append(Token("STRING", "".join(buf), start))
            continue

        # Custom property bracket syntax: cf[Name] or cf["Name"] or cf['Name']
        if text[i : i + 3].lower() == "cf[":
            start = i
            i += 3
            while i < n and text[i].isspace():
                i += 1
            if i < n and text[i] in ('"', "'"):
                q = text[i]
                i += 1
                name_buf: list[str] = []
                closed = False
                while i < n:
                    if text[i] == "\\" and i + 1 < n:
                        name_buf.append(text[i + 1])
                        i += 2
                        continue
                    if text[i] == q:
                        closed = True
                        i += 1
                        break
                    name_buf.append(text[i])
                    i += 1
                if not closed:
                    raise OqlError("Unterminated custom property name", start)
                while i < n and text[i].isspace():
                    i += 1
                if i >= n or text[i] != "]":
                    raise OqlError("Expected ']' closing custom property reference", i)
                i += 1
                prop_name = "".join(name_buf).strip()
            else:
                name_start = i
                while i < n and text[i] != "]":
                    i += 1
                if i >= n or text[i] != "]":
                    raise OqlError("Expected ']' closing custom property reference", start)
                prop_name = text[name_start:i].strip()
                i += 1

            if not prop_name:
                raise OqlError("Custom property name inside cf[...] cannot be empty", start)
            tokens.append(Token("CF_FIELD", prop_name, start))
            continue

        # Unexpected '!' alone
        if ch == "!":
            raise OqlError("Unexpected '!' (use '!=', '!~', or 'NOT')", i)

        # Bare word / identifier / number / date / duration / email / key
        if ch not in "[]{}":
            start = i
            while i < n:
                c = text[i]
                if c.isspace() or c in "(),=!<>~[]\"'":
                    break
                i += 1
            word = text[start:i]
            upper = word.upper()
            if upper in _KEYWORDS:
                tokens.append(Token("KEYWORD", upper, start))
            else:
                tokens.append(Token("IDENT", word, start))
            continue

        raise OqlError(f"Unexpected character '{ch}'", i)

    tokens.append(Token("EOF", "", n))
    return tokens


# ---------------------------------------------------------------------------
# AST nodes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LiteralValue:
    value: str
    quoted: bool
    position: int


@dataclass(frozen=True)
class FunctionCall:
    name: str
    args: tuple[LiteralValue, ...]
    position: int


ValueNode = LiteralValue | FunctionCall


@dataclass(frozen=True)
class FieldRef:
    name: str
    is_custom: bool
    position: int


@dataclass(frozen=True)
class ComparisonNode:
    field: FieldRef
    operator: str  # =, !=, ~, !~, >, >=, <, <=
    value: ValueNode
    position: int


@dataclass(frozen=True)
class InNode:
    field: FieldRef
    values: tuple[ValueNode, ...]
    negated: bool
    position: int


@dataclass(frozen=True)
class IsEmptyNode:
    field: FieldRef
    negated: bool
    position: int


@dataclass(frozen=True)
class BinaryLogicNode:
    op: str  # AND | OR
    left: ExprNode
    right: ExprNode


@dataclass(frozen=True)
class NotNode:
    child: ExprNode


ExprNode = ComparisonNode | InNode | IsEmptyNode | BinaryLogicNode | NotNode


@dataclass(frozen=True)
class OrderByItem:
    field: FieldRef
    direction: str  # ASC | DESC
    position: int


@dataclass(frozen=True)
class ParsedOql:
    expr: ExprNode | None
    order_by: tuple[OrderByItem, ...] = ()


# ---------------------------------------------------------------------------
# Recursive-descent parser
# ---------------------------------------------------------------------------


class _Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def advance(self) -> Token:
        tok = self.peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def match_keyword(self, kw: str) -> bool:
        tok = self.peek()
        if tok.kind == "KEYWORD" and tok.value == kw:
            self.advance()
            return True
        return False

    def parse(self) -> ParsedOql:
        if self.peek().kind == "EOF":
            return ParsedOql(expr=None, order_by=())

        expr: ExprNode | None = None
        if not (self.peek().kind == "KEYWORD" and self.peek().value == "ORDER"):
            expr = self.parse_or(depth=0)

        order_by: tuple[OrderByItem, ...] = ()
        if self.match_keyword("ORDER"):
            if not self.match_keyword("BY"):
                tok = self.peek()
                raise OqlError("Expected 'BY' after 'ORDER'", tok.position)
            order_by = tuple(self.parse_order_by_list())

        if self.peek().kind != "EOF":
            tok = self.peek()
            raise OqlError(f"Unexpected token '{tok.value}'", tok.position)

        return ParsedOql(expr=expr, order_by=order_by)

    def parse_or(self, depth: int) -> ExprNode:
        if depth > MAX_AST_DEPTH:
            raise OqlError("Query nesting exceeds maximum allowed depth", self.peek().position)
        left = self.parse_and(depth)
        while self.match_keyword("OR"):
            right = self.parse_and(depth)
            left = BinaryLogicNode("OR", left, right)
        return left

    def parse_and(self, depth: int) -> ExprNode:
        left = self.parse_not(depth)
        while self.match_keyword("AND"):
            right = self.parse_not(depth)
            left = BinaryLogicNode("AND", left, right)
        return left

    def parse_not(self, depth: int) -> ExprNode:
        if self.match_keyword("NOT"):
            return NotNode(self.parse_not(depth + 1))
        if self.peek().kind == "LPAREN":
            lp = self.advance()
            if self.peek().kind == "RPAREN":
                raise OqlError("Empty parentheses '()' are not valid", lp.position)
            inner = self.parse_or(depth + 1)
            if self.peek().kind != "RPAREN":
                raise OqlError("Expected ')' to close parenthesized expression", self.peek().position)
            self.advance()
            return inner
        return self.parse_predicate()

    def parse_field_ref(self) -> FieldRef:
        tok = self.peek()
        if tok.kind == "CF_FIELD":
            self.advance()
            return FieldRef(name=tok.value, is_custom=True, position=tok.position)
        if tok.kind in ("IDENT", "STRING"):
            self.advance()
            return FieldRef(name=tok.value, is_custom=False, position=tok.position)
        if tok.kind == "EOF":
            raise OqlError("Expected a field name", tok.position)
        raise OqlError(f"Expected a field name, got '{tok.value}'", tok.position)

    def parse_predicate(self) -> ExprNode:
        field_ref = self.parse_field_ref()
        tok = self.peek()

        # IS [NOT] (EMPTY | NULL)
        if tok.kind == "KEYWORD" and tok.value == "IS":
            self.advance()
            negated = self.match_keyword("NOT")
            target = self.peek()
            if target.kind == "KEYWORD" and target.value in ("EMPTY", "NULL"):
                self.advance()
                return IsEmptyNode(field=field_ref, negated=negated, position=tok.position)
            raise OqlError("Expected EMPTY or NULL after IS", target.position)

        # [NOT] IN (...) or [NOT] IN func()
        if tok.kind == "KEYWORD" and tok.value == "NOT":
            next_tok = self.peek(1)
            if next_tok.kind == "KEYWORD" and next_tok.value == "IN":
                self.advance()  # NOT
                self.advance()  # IN
                values = self.parse_in_values(tok.position)
                return InNode(field=field_ref, values=values, negated=True, position=tok.position)

        if tok.kind == "KEYWORD" and tok.value == "IN":
            self.advance()
            values = self.parse_in_values(tok.position)
            return InNode(field=field_ref, values=values, negated=False, position=tok.position)

        # Comparison operators
        if tok.kind == "OP":
            op_tok = self.advance()
            val = self.parse_value()
            return ComparisonNode(field=field_ref, operator=op_tok.value, value=val, position=op_tok.position)

        raise OqlError(
            f"Expected operator (=, !=, ~, !~, >, >=, <, <=, IN, IS EMPTY) after field '{field_ref.name}'",
            tok.position,
        )

    def parse_in_values(self, op_pos: int) -> tuple[ValueNode, ...]:
        # Allow both `sprint IN openSprints()` and `sprint IN (openSprints(), ...)`
        if self.peek().kind != "LPAREN":
            val = self.parse_value()
            if isinstance(val, FunctionCall):
                return (val,)
            raise OqlError("Expected '(' after IN", self.peek().position)

        self.advance()  # consume '('
        if self.peek().kind == "RPAREN":
            raise OqlError("IN (...) list cannot be empty", op_pos)

        values: list[ValueNode] = [self.parse_value()]
        while self.peek().kind == "COMMA":
            self.advance()
            values.append(self.parse_value())

        if self.peek().kind != "RPAREN":
            raise OqlError("Expected ')' or ',' in IN (...) list", self.peek().position)
        self.advance()
        return tuple(values)

    def parse_value(self) -> ValueNode:
        tok = self.peek()
        if tok.kind == "STRING":
            self.advance()
            return LiteralValue(value=tok.value, quoted=True, position=tok.position)

        if tok.kind == "IDENT":
            # Check for function call: ident(...)
            if self.peek(1).kind == "LPAREN":
                fn_tok = self.advance()
                self.advance()  # '('
                args: list[LiteralValue] = []
                if self.peek().kind != "RPAREN":
                    while True:
                        arg_tok = self.peek()
                        if arg_tok.kind == "STRING":
                            self.advance()
                            args.append(LiteralValue(arg_tok.value, quoted=True, position=arg_tok.position))
                        elif arg_tok.kind == "IDENT":
                            self.advance()
                            args.append(LiteralValue(arg_tok.value, quoted=False, position=arg_tok.position))
                        else:
                            raise OqlError(
                                f"Invalid argument in {fn_tok.value}(...)",
                                arg_tok.position,
                            )
                        if self.peek().kind == "COMMA":
                            self.advance()
                            continue
                        break
                if self.peek().kind != "RPAREN":
                    raise OqlError(f"Expected ')' closing {fn_tok.value}(...)", self.peek().position)
                self.advance()
                return FunctionCall(name=fn_tok.value, args=tuple(args), position=fn_tok.position)

            self.advance()
            return LiteralValue(value=tok.value, quoted=False, position=tok.position)

        if tok.kind == "KEYWORD" and tok.value in ("EMPTY", "NULL"):
            self.advance()
            return LiteralValue(value="EMPTY", quoted=False, position=tok.position)

        raise OqlError("Expected a value", tok.position)

    def parse_order_by_list(self) -> list[OrderByItem]:
        field_ref = self.parse_field_ref()
        direction = "ASC"
        tok = self.peek()
        if tok.kind == "KEYWORD" and tok.value in ("ASC", "DESC"):
            direction = tok.value
            self.advance()
        if self.peek().kind == "COMMA":
            raise OqlError(
                "Multiple ORDER BY fields are not supported; sort by a single field",
                self.peek().position,
            )
        return [OrderByItem(field=field_ref, direction=direction, position=field_ref.position)]


def parse_oql(query: str) -> ParsedOql:
    """Parse a OQL string into a validated AST (does not hit the database)."""
    tokens = tokenize_oql(query)
    return _Parser(tokens).parse()


# ---------------------------------------------------------------------------
# Field registry & helpers
# ---------------------------------------------------------------------------

# Maps normalized lower-case field alias -> canonical field id
FIELD_ALIASES: dict[str, str] = {
    "project": "project",
    "key": "key",
    "type": "type",
    "issuetype": "type",
    "issue_type": "type",
    "status": "status",
    "state": "status",
    "stategroup": "state_group",
    "state_group": "state_group",
    "statuscategory": "state_group",
    "status_category": "state_group",
    "priority": "priority",
    "assignee": "assignee",
    "assignees": "assignee",
    "reporter": "reporter",
    "creator": "reporter",
    "createdby": "reporter",
    "created_by": "reporter",
    "lead": "lead",
    "reviewer": "reviewer",
    "heldfor": "held_for",
    "held_for": "held_for",
    "heldby": "held_for",
    "held_by": "held_for",
    "watcher": "watcher",
    "watchers": "watcher",
    "subscriber": "watcher",
    "subscribers": "watcher",
    "mention": "mention",
    "mentions": "mention",
    "label": "label",
    "labels": "label",
    "sprint": "sprint",
    "cycle": "sprint",
    "epic": "epic",
    "module": "module",
    "parent": "parent",
    "summary": "summary",
    "title": "summary",
    "name": "summary",
    "description": "description",
    "comment": "comment",
    "comments": "comment",
    "text": "text",
    "estimate": "estimate",
    "storypoints": "estimate",
    "story_points": "estimate",
    "points": "estimate",
    "point": "estimate",
    "timespent": "time_spent",
    "time_spent": "time_spent",
    "loggedtime": "time_spent",
    "logged_time": "time_spent",
    "created": "created",
    "createdat": "created",
    "created_at": "created",
    "updated": "updated",
    "updatedat": "updated",
    "updated_at": "updated",
    "startdate": "start_date",
    "start_date": "start_date",
    "due": "due",
    "duedate": "due",
    "due_date": "due",
    "targetdate": "due",
    "target_date": "due",
    "completed": "completed",
    "completedat": "completed",
    "completed_at": "completed",
    "resolved": "completed",
    "resolutiondate": "completed",
    "actualenddate": "actual_end_date",
    "actual_end_date": "actual_end_date",
    "reviewdate": "review_date",
    "review_date": "review_date",
    "hassubtasks": "has_subtasks",
    "has_subtasks": "has_subtasks",
    "subtask": "subtask",
    "issubtask": "subtask",
    "hasworklogs": "has_work_logs",
    "has_work_logs": "has_work_logs",
    "haslinks": "has_links",
    "has_links": "has_links",
    "hasattachments": "has_attachments",
    "has_attachments": "has_attachments",
    "blockedby": "blocked_by",
    "blocked_by": "blocked_by",
    "isblocked": "is_blocked",
    "is_blocked": "is_blocked",
}

# Maps canonical date field -> (model column, is_datetime)
_DATE_FIELDS: dict[str, tuple[str, bool]] = {
    "created": ("created_at", True),
    "updated": ("updated_at", True),
    "start_date": ("start_date", False),
    "due": ("target_date", False),
    "completed": ("completed_at", True),
    "actual_end_date": ("actual_end_date", False),
    "review_date": ("review_date", False),
}

# Maps canonical ORDER BY field -> Plane ISSUE_ORDER_BY_ALLOWLIST key
_ORDER_BY_MAP: dict[str, str] = {
    "priority": "priority",
    "status": "state__name",
    "state_group": "state__group",
    "created": "created_at",
    "updated": "updated_at",
    "start_date": "start_date",
    "due": "target_date",
    "completed": "completed_at",
    "actual_end_date": "actual_end_date",
    "review_date": "review_date",
    "key": "sequence_id",
    "assignee": "assignees__first_name",
    "label": "labels__name",
    "epic": "issue_module__module__name",
    "module": "issue_module__module__name",
    "lead": "lead__first_name",
    "reviewer": "reviewer__first_name",
}

_STATE_GROUP_ALIASES: dict[str, str] = {
    "backlog": "backlog",
    "unstarted": "unstarted",
    "todo": "unstarted",
    "to do": "unstarted",
    "started": "started",
    "in progress": "started",
    "inprogress": "started",
    "completed": "completed",
    "done": "completed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}

_TEXT_OPS = {"=", "!=", "~", "!~"}
_COMPARE_OPS = {"=", "!=", ">", ">=", "<", "<="}


def _normalize_field_name(field_ref: FieldRef) -> str:
    if field_ref.is_custom:
        return field_ref.name
    key = field_ref.name.strip().lower()
    canonical = FIELD_ALIASES.get(key)
    if canonical is None:
        raise OqlError(f"Unknown field '{field_ref.name}'", field_ref.position)
    return canonical


_PG_INT32_MIN = -2_147_483_648
_PG_INT32_MAX = 2_147_483_647


def _is_uuid(val: str) -> bool:
    return bool(_UUID_RE.match(val.strip()))


def _parse_pg_int32(raw: str, *, allow_negative: bool = False) -> int | None:
    try:
        val = int(raw)
    except ValueError:
        return None
    low = _PG_INT32_MIN if allow_negative else 0
    return val if low <= val <= _PG_INT32_MAX else None


def _parse_bool(val: ValueNode) -> bool:
    if not isinstance(val, LiteralValue):
        raise OqlError("Expected boolean literal (true/false)", val.position)
    low = val.value.strip().lower()
    if low in ("true", "yes", "1"):
        return True
    if low in ("false", "no", "0"):
        return False
    raise OqlError(f"Invalid boolean value '{val.value}' (expected true or false)", val.position)


def parse_duration_minutes(val: ValueNode) -> int:
    """Parse durations like '8h', '30m', '1.5h', '2d' (1d = 8h, 1w = 5d), or bare minutes."""
    if not isinstance(val, LiteralValue):
        raise OqlError("Expected duration literal (e.g. 8h, 30m, 1.5h, 2d)", val.position)
    raw = val.value.strip()
    if not raw:
        raise OqlError("Empty duration value", val.position)

    try:
        numeric = float(raw)
        if numeric < 0:
            raise OqlError("Duration cannot be negative", val.position)
        return int(round(numeric))
    except ValueError:
        pass

    parts = _DURATION_PART_RE.findall(raw)
    reconstructed = _DURATION_PART_RE.sub("", raw).strip()
    if not parts or reconstructed:
        raise OqlError(f"Invalid duration '{raw}' (examples: 30m, 1.5h, 8h, 2d)", val.position)

    unit_minutes = {"m": 1.0, "h": 60.0, "d": 480.0, "w": 2400.0}
    total = 0.0
    for amount_str, unit in parts:
        total += float(amount_str) * unit_minutes[unit.lower()]
    return int(round(total))


def _shift_months(base_date: dt.date, months: int) -> dt.date:
    total_months = (base_date.year * 12 + (base_date.month - 1)) + months
    year = total_months // 12
    month = (total_months % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    return dt.date(year, month, min(base_date.day, last_day))


def _apply_offset_to_datetime(base: dt.datetime, offset_str: str, pos: int) -> dt.datetime:
    match = _REL_OFFSET_RE.match(offset_str.strip())
    if not match:
        raise OqlError(f"Invalid relative date offset '{offset_str}' (examples: -7d, +3d, -2w, +1m)", pos)
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if unit == "d":
        return base + dt.timedelta(days=amount)
    if unit == "w":
        return base + dt.timedelta(weeks=amount)
    if unit == "m":
        shifted_date = _shift_months(base.date(), amount)
        return base.replace(year=shifted_date.year, month=shifted_date.month, day=shifted_date.day)
    if unit == "y":
        shifted_date = _shift_months(base.date(), amount * 12)
        return base.replace(year=shifted_date.year, month=shifted_date.month, day=shifted_date.day)
    raise OqlError(f"Unsupported date offset unit '{unit}'", pos)


def _apply_offset_to_date(base: dt.date, offset_str: str, pos: int) -> dt.date:
    match = _REL_OFFSET_RE.match(offset_str.strip())
    if not match:
        raise OqlError(f"Invalid relative date offset '{offset_str}'", pos)
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if unit == "d":
        return base + dt.timedelta(days=amount)
    if unit == "w":
        return base + dt.timedelta(weeks=amount)
    if unit == "m":
        return _shift_months(base, amount)
    if unit == "y":
        return _shift_months(base, amount * 12)
    raise OqlError(f"Unsupported date offset unit '{unit}'", pos)


@dataclass(frozen=True)
class ResolvedDateValue:
    """Represents a resolved point-in-time or full-day window for Date / DateTime comparisons."""

    start_dt: dt.datetime
    end_dt: dt.datetime
    date_only: bool


def _make_day_window(d: dt.date, tz: Any) -> ResolvedDateValue:
    start = timezone.make_aware(dt.datetime.combine(d, dt.time.min), tz)
    end = timezone.make_aware(dt.datetime.combine(d, dt.time.max), tz)
    return ResolvedDateValue(start_dt=start, end_dt=end, date_only=True)


def _resolve_date_value(val: ValueNode, now: dt.datetime) -> ResolvedDateValue:
    tz = timezone.get_current_timezone()
    local_now = timezone.localtime(now, tz) if timezone.is_aware(now) else timezone.make_aware(now, tz)
    local_today = local_now.date()

    if isinstance(val, FunctionCall):
        fn = val.name.lower()
        offset_arg = val.args[0].value if val.args else None
        if len(val.args) > 1:
            raise OqlError(f"Function {val.name}() accepts at most 1 offset argument", val.position)

        if fn == "now":
            dt_val = _apply_offset_to_datetime(local_now, offset_arg, val.args[0].position) if offset_arg else local_now
            return ResolvedDateValue(start_dt=dt_val, end_dt=dt_val, date_only=False)

        if fn == "today":
            d = _apply_offset_to_date(local_today, offset_arg, val.args[0].position) if offset_arg else local_today
            return _make_day_window(d, tz)

        if fn == "startofday":
            d = _apply_offset_to_date(local_today, offset_arg, val.args[0].position) if offset_arg else local_today
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.min), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        if fn == "endofday":
            d = _apply_offset_to_date(local_today, offset_arg, val.args[0].position) if offset_arg else local_today
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.max), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        if fn == "startofweek":
            # Monday = 0
            d = local_today - dt.timedelta(days=local_today.weekday())
            if offset_arg:
                d = _apply_offset_to_date(d, offset_arg, val.args[0].position)
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.min), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        if fn == "endofweek":
            d = local_today + dt.timedelta(days=(6 - local_today.weekday()))
            if offset_arg:
                d = _apply_offset_to_date(d, offset_arg, val.args[0].position)
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.max), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        if fn == "startofmonth":
            d = local_today.replace(day=1)
            if offset_arg:
                d = _apply_offset_to_date(d, offset_arg, val.args[0].position)
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.min), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        if fn == "endofmonth":
            d = local_today.replace(day=calendar.monthrange(local_today.year, local_today.month)[1])
            if offset_arg:
                d = _apply_offset_to_date(d, offset_arg, val.args[0].position)
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.max), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        if fn == "startofyear":
            d = dt.date(local_today.year, 1, 1)
            if offset_arg:
                d = _apply_offset_to_date(d, offset_arg, val.args[0].position)
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.min), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        if fn == "endofyear":
            d = dt.date(local_today.year, 12, 31)
            if offset_arg:
                d = _apply_offset_to_date(d, offset_arg, val.args[0].position)
            pt = timezone.make_aware(dt.datetime.combine(d, dt.time.max), tz)
            return ResolvedDateValue(start_dt=pt, end_dt=pt, date_only=False)

        raise OqlError(f"Unsupported date function '{val.name}()'", val.position)

    raw = val.value.strip()
    if _REL_OFFSET_RE.match(raw):
        target_d = _apply_offset_to_date(local_today, raw, val.position)
        return _make_day_window(target_d, tz)

    if _ISO_DATE_RE.match(raw):
        try:
            d = dt.date.fromisoformat(raw)
        except ValueError as exc:
            raise OqlError(f"Invalid date '{raw}'", val.position) from exc
        return _make_day_window(d, tz)

    if _ISO_DATETIME_RE.match(raw):
        iso = raw.replace("Z", "+00:00")
        try:
            parsed = dt.datetime.fromisoformat(iso)
        except ValueError as exc:
            raise OqlError(f"Invalid datetime '{raw}'", val.position) from exc
        if timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed, tz)
        return ResolvedDateValue(start_dt=parsed, end_dt=parsed, date_only=False)

    raise OqlError(
        f"Invalid date value '{raw}' (use YYYY-MM-DD, -7d/+3d, today(), startOfWeek(), etc.)",
        val.position,
    )


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------


@dataclass
class CompiledOql:
    q: Q
    order_by: str | None = None
    order_by_fields: list[str] = field(default_factory=list)
    has_filter: bool = False


def _parse_uuid_list(raw_project_id: UUID | str | list[str] | tuple[str, ...] | None) -> list[str]:
    if not raw_project_id:
        return []
    if isinstance(raw_project_id, UUID):
        return [str(raw_project_id)]
    if isinstance(raw_project_id, str):
        tokens = [tok.strip() for tok in raw_project_id.split(",") if tok.strip()]
    else:
        tokens = [str(tok).strip() for tok in raw_project_id if tok and str(tok).strip()]
    return [tok for tok in tokens if _is_uuid(tok)]


class OqlCompiler:
    def __init__(
        self,
        *,
        workspace_id: UUID | str | None = None,
        project_id: UUID | str | list[str] | tuple[str, ...] | None = None,
        user: Any = None,
        now: dt.datetime | None = None,
    ):
        self.workspace_id = workspace_id
        self.project_ids = _parse_uuid_list(project_id)
        self.project_id = self.project_ids[0] if len(self.project_ids) == 1 else None
        self.user = user
        self.now = now or timezone.now()
        self._cycle_dates_are_datetime = Cycle._meta.get_field("start_date").get_internal_type() == "DateTimeField"

    def compile(self, query: str | None) -> CompiledOql:
        if not query or not query.strip():
            return CompiledOql(q=Q(), order_by=None, order_by_fields=[], has_filter=False)

        ast = parse_oql(query)
        q = self._compile_expr(ast.expr) if ast.expr is not None else Q()
        order_fields: list[str] = []
        for item in ast.order_by:
            if item.field.is_custom:
                raise OqlError(f"ORDER BY is not supported on custom property cf[{item.field.name}]", item.position)
            canonical = _normalize_field_name(item.field)
            orm_field = _ORDER_BY_MAP.get(canonical)
            if orm_field is None:
                raise OqlError(f"Field '{item.field.name}' cannot be used in ORDER BY", item.position)
            prefix = "-" if item.direction == "DESC" else ""
            order_fields.append(f"{prefix}{orm_field}")

        primary_order = order_fields[0] if order_fields else None
        return CompiledOql(
            q=q,
            order_by=primary_order,
            order_by_fields=order_fields,
            has_filter=ast.expr is not None,
        )

    def _compile_expr(self, node: ExprNode) -> Q:
        if isinstance(node, BinaryLogicNode):
            left_q = self._compile_expr(node.left)
            right_q = self._compile_expr(node.right)
            return (left_q & right_q) if node.op == "AND" else (left_q | right_q)

        if isinstance(node, NotNode):
            return ~self._compile_expr(node.child)

        if isinstance(node, IsEmptyNode):
            return self._compile_is_empty(node)

        if isinstance(node, InNode):
            return self._compile_in(node)

        if isinstance(node, ComparisonNode):
            return self._compile_comparison(node)

        raise OqlError("Unsupported OQL AST node")

    # ---- IS EMPTY / IS NOT EMPTY ----

    def _compile_is_empty(self, node: IsEmptyNode) -> Q:
        if node.field.is_custom:
            self._ensure_custom_property_exists(node.field.name, node.field.position)
            q = ~self._custom_property_exists_q(node.field.name)
            return ~q if node.negated else q

        canonical = _normalize_field_name(node.field)
        empty_q: Q

        if canonical in _DATE_FIELDS:
            col, _ = _DATE_FIELDS[canonical]
            empty_q = Q(**{f"{col}__isnull": True})
        elif canonical == "assignee":
            empty_q = ~Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
        elif canonical == "label":
            empty_q = ~Exists(IssueLabel.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
        elif canonical == "sprint":
            empty_q = ~Exists(CycleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
        elif canonical == "module":
            empty_q = ~Exists(ModuleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
        elif canonical == "epic":
            empty_q = ~Exists(ModuleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True)) & ~Exists(
                Issue.objects.filter(pk=OuterRef("parent_id"), deleted_at__isnull=True, type__is_epic=True)
            )
        elif canonical == "watcher":
            empty_q = ~Exists(IssueSubscriber.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
        elif canonical == "mention":
            empty_q = ~Exists(IssueMention.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
        elif canonical == "comment":
            empty_q = ~Exists(IssueComment.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
        elif canonical == "description":
            empty_q = Q(description_stripped__isnull=True) | Q(description_stripped="")
        elif canonical == "type":
            empty_q = Q(type__isnull=True)
        elif canonical == "lead":
            empty_q = Q(lead__isnull=True)
        elif canonical == "reviewer":
            empty_q = Q(reviewer__isnull=True)
        elif canonical == "held_for":
            empty_q = Q(held_for__isnull=True)
        elif canonical == "reporter":
            empty_q = Q(created_by__isnull=True)
        elif canonical == "parent":
            empty_q = Q(parent__isnull=True)
        elif canonical == "estimate":
            empty_q = Q(estimate_point__isnull=True, point__isnull=True)
        elif canonical == "time_spent":
            empty_q = ~Exists(
                IssueWorkLog.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, minutes__gt=0)
            )
        else:
            raise OqlError(f"IS EMPTY is not supported for field '{node.field.name}'", node.position)

        return ~empty_q if node.negated else empty_q

    # ---- IN / NOT IN ----

    def _compile_in(self, node: InNode) -> Q:
        if node.field.is_custom:
            or_q = Q()
            for v in node.values:
                or_q |= self._compile_custom_comparison(node.field.name, "=", v, node.position)
            return ~or_q if node.negated else or_q

        canonical = _normalize_field_name(node.field)
        or_q = Q()
        for v in node.values:
            or_q |= self._compile_canonical_comparison(canonical, "=", v, node.position, node.field.name)
        return ~or_q if node.negated else or_q

    # ---- Comparisons ----

    def _compile_comparison(self, node: ComparisonNode) -> Q:
        op = node.operator
        # Handle `field = EMPTY` / `field != EMPTY`
        if isinstance(node.value, LiteralValue) and not node.value.quoted and node.value.value.upper() == "EMPTY":
            if op == "=":
                return self._compile_is_empty(IsEmptyNode(field=node.field, negated=False, position=node.position))
            if op == "!=":
                return self._compile_is_empty(IsEmptyNode(field=node.field, negated=True, position=node.position))

        if node.field.is_custom:
            if op in ("!=", "!~"):
                pos_op = "=" if op == "!=" else "~"
                return ~self._compile_custom_comparison(node.field.name, pos_op, node.value, node.position)
            return self._compile_custom_comparison(node.field.name, op, node.value, node.position)

        canonical = _normalize_field_name(node.field)
        if op == "!=":
            return ~self._compile_canonical_comparison(canonical, "=", node.value, node.position, node.field.name)
        if op == "!~":
            return ~self._compile_canonical_comparison(canonical, "~", node.value, node.position, node.field.name)
        return self._compile_canonical_comparison(canonical, op, node.value, node.position, node.field.name)

    def _compile_canonical_comparison(
        self, canonical: str, op: str, val: ValueNode, pos: int, raw_field: str
    ) -> Q:
        # 1. Date / DateTime fields (including field-to-field comparisons)
        if canonical in _DATE_FIELDS:
            if op not in _COMPARE_OPS:
                raise OqlError(f"Operator '{op}' is not valid for date field '{raw_field}'", pos)
            return self._compile_date_comparison(canonical, op, val, pos)

        # 2. Text fields
        if canonical == "summary":
            text = self._require_string(val)
            if op == "=":
                return Q(name__iexact=text)
            if op == "~":
                return Q(name__icontains=text)
            raise OqlError(f"Operator '{op}' is not valid for field '{raw_field}'", pos)

        if canonical == "description":
            text = self._require_string(val)
            if op == "=":
                return Q(description_stripped__isnull=False, description_stripped__iexact=text)
            if op == "~":
                return Q(description_stripped__isnull=False, description_stripped__icontains=text)
            raise OqlError(f"Operator '{op}' is not valid for field '{raw_field}'", pos)

        if canonical == "comment":
            text = self._require_string(val)
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for field '{raw_field}'", pos)
            lookup = "comment_stripped__iexact" if op == "=" else "comment_stripped__icontains"
            return Exists(
                IssueComment.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, **{lookup: text})
            )

        if canonical == "text":
            text = self._require_string(val)
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for field 'text'", pos)
            q = (
                Q(name__icontains=text)
                | Q(description_stripped__isnull=False, description_stripped__icontains=text)
                | Exists(
                    IssueComment.objects.filter(
                        issue_id=OuterRef("pk"),
                        deleted_at__isnull=True,
                        comment_stripped__icontains=text,
                    )
                )
            )
            key_match = _KEY_RE.match(text.strip())
            if key_match:
                seq = _parse_pg_int32(key_match.group(2))
                if seq is not None:
                    q |= Q(project__identifier__iexact=key_match.group(1), sequence_id=seq)
            elif text.strip().isdigit():
                seq = _parse_pg_int32(text.strip())
                if seq is not None:
                    q |= Q(sequence_id=seq)
            return q

        # 3. Enumerated / exact lookup fields
        if canonical == "priority":
            if op != "=":
                raise OqlError(f"Operator '{op}' is not valid for priority (use =, !=, IN, NOT IN)", pos)
            text = self._require_string(val).strip().lower()
            return Q(priority__iexact=text)

        if canonical == "status":
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for status", pos)
            text = self._require_string(val).strip()
            if op == "=" and _is_uuid(text):
                return Q(state_id__isnull=False, state_id=text)
            lookup = "name__iexact" if op == "=" else "name__icontains"
            return Exists(State.objects.filter(pk=OuterRef("state_id"), **{lookup: text}))

        if canonical == "state_group":
            if op != "=":
                raise OqlError(f"Operator '{op}' is not valid for stateGroup", pos)
            raw = self._require_string(val).strip().lower()
            if raw == "triage":
                raise OqlError("State group 'triage' is managed in Intake and cannot be queried in OQL", pos)
            mapped = _STATE_GROUP_ALIASES.get(raw, raw)
            return Exists(State.objects.filter(pk=OuterRef("state_id"), group__iexact=mapped))

        if canonical == "type":
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for type", pos)
            text = self._require_string(val).strip()
            if op == "=" and _is_uuid(text):
                return Q(type_id__isnull=False, type_id=text)
            lookup = "name__iexact" if op == "=" else "name__icontains"
            return Exists(IssueType.objects.filter(pk=OuterRef("type_id"), **{lookup: text}))

        if canonical == "project":
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for project", pos)
            text = self._require_string(val).strip()
            if op == "=" and _is_uuid(text):
                return Q(project_id=text)
            if op == "=":
                return Q(project__identifier__iexact=text) | Q(project__name__iexact=text)
            return Q(project__identifier__icontains=text) | Q(project__name__icontains=text)

        if canonical == "key":
            text = self._require_string(val).strip()
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for key", pos)
            key_match = _KEY_RE.match(text)
            if key_match:
                seq = _parse_pg_int32(key_match.group(2))
                if seq is None:
                    return Q(pk__in=[])
                return Q(project__identifier__iexact=key_match.group(1), sequence_id=seq)
            if text.isdigit():
                seq = _parse_pg_int32(text)
                if seq is None:
                    return Q(pk__in=[])
                return Q(sequence_id=seq)
            if op == "~":
                return Q(project__identifier__icontains=text)
            return Q(pk__in=[])

        if canonical in ("parent", "held_for"):
            return self._compile_issue_fk(canonical, raw_field, op, val, pos)

        # 4. User fields (direct FK & M2M)
        if canonical in ("assignee", "watcher", "mention", "reporter", "lead", "reviewer"):
            return self._compile_user_field(canonical, op, val, pos)

        # 5. Labels
        if canonical == "label":
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for label", pos)
            text = self._require_string(val).strip()
            if op == "=" and _is_uuid(text):
                return Exists(
                    IssueLabel.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, label_id=text)
                )
            lookup = "label__name__iexact" if op == "=" else "label__name__icontains"
            return Exists(
                IssueLabel.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, **{lookup: text})
            )

        # 6. Sprint / Cycle
        if canonical == "sprint":
            return self._compile_sprint(op, val, pos)

        # 7. Module / Epic
        if canonical == "module":
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for module", pos)
            text = self._require_string(val).strip()
            if op == "=" and _is_uuid(text):
                return Exists(
                    ModuleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, module_id=text)
                )
            lookup = "module__name__iexact" if op == "=" else "module__name__icontains"
            return Exists(
                ModuleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, **{lookup: text})
            )

        if canonical == "epic":
            if op not in ("=", "~"):
                raise OqlError(f"Operator '{op}' is not valid for epic", pos)
            text = self._require_string(val).strip()
            if op == "=" and _is_uuid(text):
                return Exists(
                    ModuleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, module_id=text)
                ) | Exists(
                    Issue.objects.filter(
                        pk=OuterRef("parent_id"),
                        deleted_at__isnull=True,
                        type__is_epic=True,
                        pk__in=[text],
                    )
                )
            key_match = _KEY_RE.match(text)
            if key_match:
                seq = _parse_pg_int32(key_match.group(2))
                if seq is None:
                    return Q(pk__in=[])
                return Exists(
                    Issue.objects.filter(
                        pk=OuterRef("parent_id"),
                        deleted_at__isnull=True,
                        type__is_epic=True,
                        project__identifier__iexact=key_match.group(1),
                        sequence_id=seq,
                    )
                )
            mod_lookup = "module__name__iexact" if op == "=" else "module__name__icontains"
            par_lookup = "name__iexact" if op == "=" else "name__icontains"
            return Exists(
                ModuleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, **{mod_lookup: text})
            ) | Exists(
                Issue.objects.filter(
                    pk=OuterRef("parent_id"),
                    deleted_at__isnull=True,
                    type__is_epic=True,
                    **{par_lookup: text},
                )
            )

        # 8. Estimate / story points
        if canonical == "estimate":
            return self._compile_estimate(op, val, pos)

        # 9. Time spent (IssueWorkLog minutes sum via Q(pk__in=...))
        if canonical == "time_spent":
            return self._compile_time_spent(op, val, pos)

        # 10. Boolean / structural flags
        if canonical == "has_subtasks":
            if op != "=":
                raise OqlError("Use = true / = false for hasSubtasks", pos)
            flag = _parse_bool(val)
            ex = Exists(Issue.objects.filter(parent_id=OuterRef("pk"), deleted_at__isnull=True))
            return ex if flag else ~ex

        if canonical == "subtask":
            if op != "=":
                raise OqlError("Use = true / = false for subtask", pos)
            flag = _parse_bool(val)
            return Q(parent__isnull=not flag)

        if canonical == "has_work_logs":
            if op != "=":
                raise OqlError("Use = true / = false for hasWorkLogs", pos)
            flag = _parse_bool(val)
            ex = Exists(IssueWorkLog.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
            return ex if flag else ~ex

        if canonical == "has_links":
            if op != "=":
                raise OqlError("Use = true / = false for hasLinks", pos)
            flag = _parse_bool(val)
            ex = Exists(IssueLink.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True))
            return ex if flag else ~ex

        if canonical == "has_attachments":
            if op != "=":
                raise OqlError("Use = true / = false for hasAttachments", pos)
            flag = _parse_bool(val)
            ex = Exists(
                FileAsset.objects.filter(
                    issue_id=OuterRef("pk"),
                    entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
                    deleted_at__isnull=True,
                )
            )
            return ex if flag else ~ex

        if canonical == "is_blocked":
            if op != "=":
                raise OqlError("Use = true / = false for isBlocked", pos)
            flag = _parse_bool(val)
            ex = Exists(
                IssueRelation.objects.filter(
                    issue_id=OuterRef("pk"), relation_type="blocked_by", deleted_at__isnull=True
                )
            )
            return ex if flag else ~ex

        if canonical == "blocked_by":
            if op not in ("=", "~"):
                raise OqlError("Use = or ~ for blockedBy", pos)
            text = self._require_string(val).strip()
            key_match = _KEY_RE.match(text)
            if key_match:
                seq = _parse_pg_int32(key_match.group(2))
                if seq is None:
                    return Q(pk__in=[])
                return Exists(
                    IssueRelation.objects.filter(
                        issue_id=OuterRef("pk"),
                        relation_type="blocked_by",
                        deleted_at__isnull=True,
                        related_issue__project__identifier__iexact=key_match.group(1),
                        related_issue__sequence_id=seq,
                    )
                )
            lookup = "related_issue__name__iexact" if op == "=" else "related_issue__name__icontains"
            return Exists(
                IssueRelation.objects.filter(
                    issue_id=OuterRef("pk"), relation_type="blocked_by", deleted_at__isnull=True, **{lookup: text}
                )
            )

        raise OqlError(f"Unsupported field '{raw_field}'", pos)

    # ---- Specialized compilers ----

    def _compile_issue_fk(self, fk_name: str, raw_field: str, op: str, val: ValueNode, pos: int) -> Q:
        if op not in ("=", "~"):
            raise OqlError(f"Operator '{op}' is not valid for {raw_field}", pos)
        text = self._require_string(val).strip()
        if op == "=" and _is_uuid(text):
            return Q(**{f"{fk_name}_id__isnull": False, f"{fk_name}_id": text})
        key_match = _KEY_RE.match(text)
        if key_match:
            seq = _parse_pg_int32(key_match.group(2))
            if seq is None:
                return Q(pk__in=[])
            return Exists(
                Issue.objects.filter(
                    pk=OuterRef(f"{fk_name}_id"),
                    deleted_at__isnull=True,
                    project__identifier__iexact=key_match.group(1),
                    sequence_id=seq,
                )
            )
        lookup = "name__iexact" if op == "=" else "name__icontains"
        return Exists(
            Issue.objects.filter(
                pk=OuterRef(f"{fk_name}_id"),
                deleted_at__isnull=True,
                **{lookup: text},
            )
        )

    def _compile_date_comparison(self, canonical: str, op: str, val: ValueNode, pos: int) -> Q:
        lhs_col, lhs_is_dt = _DATE_FIELDS[canonical]

        # Field-to-field comparison (e.g. actualEndDate > due)
        if isinstance(val, LiteralValue) and not val.quoted:
            rhs_canonical = FIELD_ALIASES.get(val.value.strip().lower())
            if rhs_canonical in _DATE_FIELDS:
                rhs_col, rhs_is_dt = _DATE_FIELDS[rhs_canonical]
                lhs_expr = f"{lhs_col}__date" if (lhs_is_dt and not rhs_is_dt) else lhs_col
                rhs_expr = f"{rhs_col}__date" if (rhs_is_dt and not lhs_is_dt) else rhs_col
                op_suffix = {
                    "=": "",
                    ">": "__gt",
                    ">=": "__gte",
                    "<": "__lt",
                    "<=": "__lte",
                }[op]
                return Q(
                    **{
                        f"{lhs_col}__isnull": False,
                        f"{rhs_col}__isnull": False,
                        f"{lhs_expr}{op_suffix}": F(rhs_expr),
                    }
                )

        resolved = _resolve_date_value(val, self.now)

        if not lhs_is_dt:
            target_date = resolved.start_dt.date()
            suffix = {"=": "", ">": "__gt", ">=": "__gte", "<": "__lt", "<=": "__lte"}[op]
            return Q(**{f"{lhs_col}__isnull": False, f"{lhs_col}{suffix}": target_date})

        # DateTime field
        if op == "=" and resolved.date_only:
            return Q(
                **{
                    f"{lhs_col}__isnull": False,
                    f"{lhs_col}__gte": resolved.start_dt,
                    f"{lhs_col}__lte": resolved.end_dt,
                }
            )
        if op == ">":
            bound = resolved.end_dt if resolved.date_only else resolved.start_dt
            return Q(**{f"{lhs_col}__isnull": False, f"{lhs_col}__gt": bound})
        if op == ">=":
            return Q(**{f"{lhs_col}__isnull": False, f"{lhs_col}__gte": resolved.start_dt})
        if op == "<":
            return Q(**{f"{lhs_col}__isnull": False, f"{lhs_col}__lt": resolved.start_dt})
        if op == "<=":
            bound = resolved.end_dt
            return Q(**{f"{lhs_col}__isnull": False, f"{lhs_col}__lte": bound})
        return Q(**{f"{lhs_col}__isnull": False, lhs_col: resolved.start_dt})

    def _compile_user_field(self, canonical: str, op: str, val: ValueNode, pos: int) -> Q:
        if op not in ("=", "~"):
            raise OqlError(f"Operator '{op}' is not valid for user field '{canonical}'", pos)

        # Direct FK prefix vs M2M Exists model
        m2m_map: dict[str, tuple[type[models.Model], str]] = {
            "assignee": (IssueAssignee, "assignee"),
            "watcher": (IssueSubscriber, "subscriber"),
            "mention": (IssueMention, "mention"),
        }
        fk_map: dict[str, str] = {
            "reporter": "created_by",
            "lead": "lead",
            "reviewer": "reviewer",
        }

        if isinstance(val, FunctionCall):
            fn = val.name.lower()
            if fn == "currentuser":
                if val.args:
                    raise OqlError("currentUser() does not take any arguments", val.position)
                user_id = getattr(self.user, "id", None)
                if not user_id:
                    return Q(pk__in=[])
                if canonical in m2m_map:
                    model_cls, fk_name = m2m_map[canonical]
                    return Exists(
                        model_cls.objects.filter(
                            issue_id=OuterRef("pk"),
                            deleted_at__isnull=True,
                            **{f"{fk_name}_id": user_id},
                        )
                    )
                fk_name = fk_map[canonical]
                return Q(**{f"{fk_name}_id__isnull": False, f"{fk_name}_id": user_id})

            raise OqlError(f"Unsupported user function '{val.name}()'", val.position)

        text = val.value.strip()
        if canonical in m2m_map:
            model_cls, fk_name = m2m_map[canonical]
            if op == "=" and _is_uuid(text):
                return Exists(
                    model_cls.objects.filter(
                        issue_id=OuterRef("pk"),
                        deleted_at__isnull=True,
                        **{f"{fk_name}_id": text},
                    )
                )
            cmp = "iexact" if op == "=" else "icontains"
            user_q = (
                Q(**{f"{fk_name}__email__{cmp}": text})
                | Q(**{f"{fk_name}__display_name__{cmp}": text})
                | Q(**{f"{fk_name}__username__{cmp}": text})
                | Q(**{f"{fk_name}__first_name__{cmp}": text})
            )
            return Exists(model_cls.objects.filter(user_q, issue_id=OuterRef("pk"), deleted_at__isnull=True))

        fk_name = fk_map[canonical]
        if op == "=" and _is_uuid(text):
            return Q(**{f"{fk_name}_id__isnull": False, f"{fk_name}_id": text})
        cmp = "iexact" if op == "=" else "icontains"
        user_q = (
            Q(**{f"email__{cmp}": text})
            | Q(**{f"display_name__{cmp}": text})
            | Q(**{f"username__{cmp}": text})
            | Q(**{f"first_name__{cmp}": text})
        )
        return Exists(User.objects.filter(user_q, pk=OuterRef(f"{fk_name}_id")))

    def _compile_sprint(self, op: str, val: ValueNode, pos: int) -> Q:
        if op not in ("=", "~"):
            raise OqlError(f"Operator '{op}' is not valid for sprint", pos)

        if isinstance(val, FunctionCall):
            if op != "=":
                raise OqlError(f"Operator '{op}' cannot be used with {val.name}()", pos)
            fn = val.name.lower()
            if val.args:
                raise OqlError(f"{val.name}() does not take any arguments", val.position)
            now_bound: Any = (
                self.now
                if self._cycle_dates_are_datetime
                else (timezone.localtime(self.now).date() if timezone.is_aware(self.now) else self.now.date())
            )
            base_qs = CycleIssue.objects.filter(
                issue_id=OuterRef("pk"),
                deleted_at__isnull=True,
                cycle__deleted_at__isnull=True,
            )
            if fn == "opensprints":
                return Exists(base_qs.filter(cycle__start_date__lte=now_bound, cycle__end_date__gte=now_bound))
            if fn == "futuresprints":
                return Exists(base_qs.filter(cycle__start_date__gt=now_bound))
            if fn == "closedsprints":
                return Exists(base_qs.filter(cycle__end_date__lt=now_bound))
            raise OqlError(f"Unsupported sprint function '{val.name}()'", val.position)

        text = val.value.strip()
        if op == "=" and _is_uuid(text):
            return Exists(CycleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, cycle_id=text))
        lookup = "cycle__name__iexact" if op == "=" else "cycle__name__icontains"
        return Exists(CycleIssue.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, **{lookup: text}))

    def _compile_estimate(self, op: str, val: ValueNode, pos: int) -> Q:
        if op not in _COMPARE_OPS:
            raise OqlError(f"Operator '{op}' is not valid for estimate", pos)
        if not isinstance(val, LiteralValue):
            raise OqlError("Expected numeric or label value for estimate", val.position)
        raw = val.value.strip()
        try:
            num = int(raw)
        except ValueError:
            if op != "=":
                raise OqlError(f"Expected integer for estimate {op} comparison, got '{raw}'", pos)
            return Exists(EstimatePoint.objects.filter(pk=OuterRef("estimate_point_id"), value__iexact=raw))

        if not (_PG_INT32_MIN <= num <= _PG_INT32_MAX):
            raise OqlError(f"Estimate value '{raw}' is out of 32-bit integer range", pos)

        suffix = {"=": "", ">": "__gt", ">=": "__gte", "<": "__lt", "<=": "__lte"}[op]
        return Exists(
            EstimatePoint.objects.filter(pk=OuterRef("estimate_point_id"), **{f"key{suffix}": num})
        ) | Q(**{f"point__isnull": False, f"point{suffix}": num})

    def _compile_time_spent(self, op: str, val: ValueNode, pos: int) -> Q:
        if op not in _COMPARE_OPS:
            raise OqlError(f"Operator '{op}' is not valid for timeSpent", pos)
        minutes = parse_duration_minutes(val)

        agg = IssueWorkLog.objects.filter(deleted_at__isnull=True)
        if self.workspace_id:
            agg = agg.filter(workspace_id=self.workspace_id)
        if self.project_ids:
            agg = agg.filter(project_id__in=self.project_ids)
        agg = agg.values("issue_id").annotate(total=Sum("minutes"))

        any_positive = Exists(
            IssueWorkLog.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True, minutes__gt=0)
        )

        if op == "=":
            if minutes == 0:
                return ~any_positive
            return Q(pk__in=agg.filter(total=minutes).values("issue_id"))

        if op == ">":
            return Q(pk__in=agg.filter(total__gt=minutes).values("issue_id"))

        if op == ">=":
            if minutes == 0:
                return Q()
            return Q(pk__in=agg.filter(total__gte=minutes).values("issue_id"))

        if op == "<":
            if minutes == 0:
                return Q(pk__in=[])
            return ~Q(pk__in=agg.filter(total__gte=minutes).values("issue_id"))

        # op == "<="
        return ~Q(pk__in=agg.filter(total__gt=minutes).values("issue_id"))

    def _ensure_custom_property_exists(self, prop_name: str, pos: int) -> None:
        if not self.workspace_id:
            return
        prop_qs = CustomProperty.objects.filter(
            workspace_id=self.workspace_id,
            deleted_at__isnull=True,
            is_active=True,
            name__iexact=prop_name,
        )
        if self.project_ids:
            prop_qs = prop_qs.filter(project_id__in=self.project_ids)
        if not prop_qs.exists():
            raise OqlError(f"Unknown custom property '{prop_name}'", pos)

    def _custom_property_exists_q(self, prop_name: str, extra_q: Q | None = None) -> Exists:
        qs = CustomPropertyValue.objects.filter(
            issue_id=OuterRef("pk"),
            deleted_at__isnull=True,
            custom_property__deleted_at__isnull=True,
            custom_property__is_active=True,
            custom_property__name__iexact=prop_name,
        )
        if self.workspace_id:
            qs = qs.filter(workspace_id=self.workspace_id)
        if self.project_ids:
            qs = qs.filter(project_id__in=self.project_ids)
        if extra_q is not None:
            qs = qs.filter(extra_q)
        else:
            qs = qs.exclude(
                value_text="",
                value_number__isnull=True,
                value_option__isnull=True,
                value_user__isnull=True,
            )
        return Exists(qs)

    def _compile_custom_comparison(self, prop_name: str, op: str, val: ValueNode, pos: int) -> Q:
        # Verify property exists when scoped to a project/workspace so typos surface clearly
        self._ensure_custom_property_exists(prop_name, pos)

        if isinstance(val, FunctionCall):
            fn = val.name.lower()
            if fn == "currentuser":
                user_id = getattr(self.user, "id", None)
                if not user_id:
                    return Q(pk__in=[])
                return self._custom_property_exists_q(prop_name, Q(value_user_id=user_id))
            raise OqlError(f"Unsupported function '{val.name}()' for cf[{prop_name}]", val.position)

        raw = val.value.strip()

        if op in (">", ">=", "<", "<="):
            try:
                dec = Decimal(raw)
            except InvalidOperation as exc:
                raise OqlError(f"Expected numeric value for cf[{prop_name}] {op} comparison", pos) from exc
            suffix = {">": "__gt", ">=": "__gte", "<": "__lt", "<=": "__lte"}[op]
            return self._custom_property_exists_q(prop_name, Q(**{f"value_number{suffix}": dec}))

        if op not in ("=", "~"):
            raise OqlError(f"Unsupported operator '{op}' for cf[{prop_name}]", pos)

        cmp = "iexact" if op == "=" else "icontains"
        match_q = (
            Q(**{f"value_text__{cmp}": raw})
            | Q(**{f"value_option__name__{cmp}": raw})
            | Q(**{f"value_user__email__{cmp}": raw})
            | Q(**{f"value_user__display_name__{cmp}": raw})
            | Q(**{f"value_user__username__{cmp}": raw})
        )
        if op == "=" and _is_uuid(raw):
            match_q |= Q(value_option_id=raw) | Q(value_user_id=raw)
        if op == "=":
            try:
                dec = Decimal(raw)
                match_q |= Q(value_number=dec)
            except InvalidOperation:
                pass

        return self._custom_property_exists_q(prop_name, match_q)

    @staticmethod
    def _require_string(val: ValueNode) -> str:
        if not isinstance(val, LiteralValue):
            raise OqlError(f"Function '{val.name}()' cannot be used here", val.position)
        return val.value


def compile_oql(
    query: str | None,
    *,
    workspace_id: UUID | str | None = None,
    project_id: UUID | str | list[str] | tuple[str, ...] | None = None,
    user: Any = None,
    now: dt.datetime | None = None,
) -> CompiledOql:
    """Compile a OQL query string into a CompiledOql object."""
    return OqlCompiler(
        workspace_id=workspace_id,
        project_id=project_id,
        user=user,
        now=now,
    ).compile(query)
