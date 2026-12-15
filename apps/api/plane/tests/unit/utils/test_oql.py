# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import datetime as dt

import pytest
from django.utils import timezone

from plane.utils.oql import (
    BinaryLogicNode,
    ComparisonNode,
    InNode,
    IsEmptyNode,
    LiteralValue,
    NotNode,
    OqlError,
    compile_oql,
    parse_duration_minutes,
    parse_oql,
)


@pytest.mark.unit
class TestOqlParser:
    def test_empty_query(self):
        parsed = parse_oql("   ")
        assert parsed.expr is None
        assert parsed.order_by == ()

        compiled = compile_oql("")
        assert compiled.has_filter is False
        assert compiled.order_by is None

    def test_operator_precedence_and_parentheses(self):
        # NOT binds tighter than AND, AND binds tighter than OR
        ast = parse_oql('priority = high OR NOT assignee IS EMPTY AND status != "Done"')
        assert isinstance(ast.expr, BinaryLogicNode)
        assert ast.expr.op == "OR"
        assert isinstance(ast.expr.left, ComparisonNode)
        assert isinstance(ast.expr.right, BinaryLogicNode)
        assert ast.expr.right.op == "AND"
        assert isinstance(ast.expr.right.left, NotNode)
        assert isinstance(ast.expr.right.left.child, IsEmptyNode)

        paren_ast = parse_oql('(priority = high OR priority = urgent) AND label IN (bug, "p0")')
        assert isinstance(paren_ast.expr, BinaryLogicNode)
        assert paren_ast.expr.op == "AND"
        assert isinstance(paren_ast.expr.left, BinaryLogicNode)
        assert paren_ast.expr.left.op == "OR"
        assert isinstance(paren_ast.expr.right, InNode)

    def test_custom_property_and_in_function_shorthand(self):
        ast = parse_oql('cf["Customer Tier"] = Enterprise AND sprint IN openSprints()')
        assert isinstance(ast.expr, BinaryLogicNode)
        assert ast.expr.left.field.is_custom is True
        assert ast.expr.left.field.name == "Customer Tier"
        assert isinstance(ast.expr.right, InNode)

    def test_order_by_compiling(self):
        compiled = compile_oql("priority = high ORDER BY priority DESC")
        assert compiled.has_filter is True
        assert compiled.order_by == "-priority"
        assert compiled.order_by_fields == ["-priority"]

        order_only = compile_oql("ORDER BY updated DESC")
        assert order_only.has_filter is False
        assert order_only.order_by == "-updated_at"

    @pytest.mark.parametrize(
        "bad_query",
        [
            'summary = "unterminated',
            "unknownField = foo",
            "priority =",
            "status IN ()",
            "(priority = high",
            "()",
            "priority = high ORDER priority DESC",
            "priority = high ORDER BY summary ASC",
            "priority = high ORDER BY priority DESC, due ASC",
            "archived = true",
            "draft = true",
            "stateGroup = triage",
            "sprint ~ openSprints()",
            "estimate > 99999999999",
            "cf[] = foo",
        ],
    )
    def test_invalid_queries_raise_oql_error_with_position(self, bad_query):
        with pytest.raises(OqlError) as exc_info:
            compile_oql(bad_query)
        assert exc_info.value.position is not None
        assert exc_info.value.to_dict()["code"] == "invalid_oql"

    def test_duration_parsing(self):
        assert parse_duration_minutes(LiteralValue("8h", False, 0)) == 480
        assert parse_duration_minutes(LiteralValue("30m", False, 0)) == 30
        assert parse_duration_minutes(LiteralValue("1.5h", False, 0)) == 90
        assert parse_duration_minutes(LiteralValue("2d", False, 0)) == 960
        assert parse_duration_minutes(LiteralValue("1h 30m", True, 0)) == 90

        with pytest.raises(OqlError):
            parse_duration_minutes(LiteralValue("-2h", False, 0))

    def test_relative_and_calendar_date_functions(self):
        fixed_now = timezone.make_aware(dt.datetime(2026, 4, 15, 14, 30, 0), dt.timezone.utc)
        for q in [
            "updated >= -7d",
            "due <= +3d",
            "created >= -2w",
            "due < +1m",
            "created >= today()",
            "updated <= now()",
            'created >= startOfDay("-1d")',
            "updated <= endOfDay()",
            "created >= startOfWeek()",
            "due <= endOfWeek()",
            "created >= startOfMonth()",
            "due <= endOfMonth()",
            "created >= startOfYear()",
            "actualEndDate > due",
        ]:
            compiled = compile_oql(q, now=fixed_now)
            assert compiled.has_filter is True
