import datetime as dt
import json

import pytest

import deals
import prism
from plane_client import PlaneError
from test_chat import ask, call, claude, goals, text  # noqa: F401

TODAY = dt.date(2026, 12, 29)


def row(n, region, value, close="2027-03-31T00:00:00.000Z", owner="Ann", **more):
    return {
        "name": f"Deal {n}", "crm_account_name": f"Company {n}", "proposed_amount": value, "stage": "Proposal", "crm_close_date": close,
        "crm_owner_name": owner, "crm_territory": region, "sales_motion": "Field Sales", "crm_cost": 777, "crm_gross_margin": 778,
        "crm_synced_at": "2026-12-05T21:32:49.579Z", **more,
    }  # fmt: skip


@pytest.fixture
def onecrm(monkeypatch):
    monkeypatch.setenv("PRISM_API_KEY", "k")
    monkeypatch.setenv("PRISM_MCP_URL", "https://prism.test/mcp")
    rows, asked = [row(1, "North", 5000), row(2, "South", 90000, owner="Bob"), row(3, "North", 1000, close="2026-12-01T00:00:00.000Z")], []

    def answer(tool, arguments):
        if tool == "summarize_deals":
            return {"data": [], "meta": {"onecrm_synced_at": "2026-12-05T20:30:00Z"}}
        asked.append(arguments)
        start = (arguments["page"] - 1) * 2
        return {"data": rows[start : start + 2], "meta": {"has_more": start + 2 < len(rows)}}

    monkeypatch.setattr(prism, "_call", answer)
    return asked


def test_pipeline_opens_to_each_deal(goals, claude, onecrm):  # noqa: F811
    claude.answers = [call("show_deals"), text("South leads.")]
    card = ask("what is our pipeline").cards[0]
    assert card["text"] == "**Open deals** (3 deals, $96K)\n- South: 1 deal, $90K\n- North: 2 deals, $6K"
    words = json.dumps(card["content"], ensure_ascii=False)
    for part in ("Company 1", "Deal 2", "👤 Bob", "closes 31 Mar 2027", "was due to close 1 Dec 2026", "5 Dec 2026"):
        assert part in words
    told = claude.asked[-1][-1]["content"][0]["content"]
    assert told.count('"is_past_close_date": true') == 1
    assert "777" not in told + words and "778" not in told + words  # costs and margins stay in PRISM
    assert [a["page"] for a in onecrm] == [1, 2] and onecrm[0]["status"] == "Active"


def test_filters_and_groups(goals, claude, onecrm):  # noqa: F811
    claude.answers = [call("show_deals", region="north", group_by="close_month"), text("Two.")]
    assert ask("north by month").cards[0]["text"].splitlines()[1:] == ["- December 2026: 1 deal, $1K", "- March 2027: 1 deal, $5K"]
    claude.answers = [call("show_deals", region="Mars"), text("None.")]
    assert ask("mars").cards == [] and "North, South" in claude.asked[-1][-1]["content"][0]["content"]
    claude.answers = [call("show_deals", status="won"), text("Which year?")]
    assert ask("won").cards == []


def test_long_lists_get_shorter_and_then_refused():
    def built(count):
        return deals.deals_card("Open", "", [prism_deal(n) for n in range(count)], "region", "open", TODAY)

    def prism_deal(n):
        return {"company": f"Company {n}", "deal": "D" * 60, "value": 1.0, "stage": "Proposal", "close_date": "", "owner": "", "region": "", "sales_motion": ""}

    assert built(5) and built(250) and built(3000) is None


def test_too_many_pages(onecrm, monkeypatch):
    monkeypatch.setattr(prism, "_call", lambda *a: {"data": [], "meta": {"has_more": True}})
    with pytest.raises(PlaneError):
        prism.deals("won", 2026)
