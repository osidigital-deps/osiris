import datetime as dt
import json

import httpx
import pytest

from card_parts import money
from executives import find_executive, load_executives
import plane_client
from plane_client import NoAnswer, PlaneClient, PlaneError
from reminders import needs_reminder, pick_reminders
from roadmap import Roadmap, assess_goal, status_facts
from status_card import status_card

TODAY = dt.date(2027, 1, 4)  # a Monday


def health(plane, today=TODAY):
    return assess_goal(Roadmap.load("sam@example.com").goals[0], today)


@pytest.mark.parametrize(
    ("ticket", "expected"),
    [
        ({"target_date": "2027-01-01"}, "behind"),
        ({"target_date": "2027-01-06"}, "at_risk"),
        ({"target_date": "2027-01-06", "state": "s-prog"}, "on_track"),
        ({"target_date": "2027-04-30"}, "on_track"),
        ({}, "no_dates"),
        ({"state": "s-done"}, "done"),
        ({"state": "s-prog", "updated_at": "2026-11-01T00:00:00Z"}, "decision"),
        # Not touched for months, but not meant to have started either.
        ({"target_date": "2027-09-30", "updated_at": "2026-08-01T00:00:00Z"}, "on_track"),
    ],
)
def test_goal_health(plane, ticket, expected):
    plane.goal("g1", "1.1 Hiring")
    plane.ticket(1, "g1", **ticket)
    assert health(plane)[0] == expected


def test_goal_without_tickets_is_not_finished(plane):
    plane.goal("g1", "1.1 Hiring")
    assert health(plane) == ("no_dates", "No tickets yet")


def test_ambiguous_goal_and_outsider_are_refused(plane):
    plane.goal("g1", "2.2 Hiring")
    plane.goal("g2", "2.2 Training")
    loaded = Roadmap.load("sam@example.com")
    with pytest.raises(PlaneError, match="more than one goal"):
        loaded.find_goal("2.2")
    with pytest.raises(PlaneError, match="isn't a member"):
        loaded.find_person("Ravi")
    assert loaded.state_id("unstarted") == "s-todo"


def test_status_card_has_real_numbers_and_a_text_twin(plane):
    plane.goal("g1", "3.1 *ABM*", lead="u2")
    plane.goal("g2", "1.1 Hiring")
    plane.ticket(1, "g1", name="Pick [ten] companies", target_date="2027-01-01", lead="u2")
    plane.ticket(2, "g2", target_date="2027-01-06", state="s-prog")
    built = status_card(status_facts(Roadmap.load("sam@example.com"), TODAY))
    assert built["content"]["fallbackText"] == "DE Growth Roadmap: 1 behind, 1 on track"
    assert "**Behind**\n- 3.1 \\*ABM\\*: 1 of 1 open tickets late, Asha K" in built["text"]
    assert "Due this week" in built["text"]
    json.dumps(built["content"])


@pytest.mark.parametrize(
    ("due", "today", "expected"),
    [
        ("2027-01-14", "2027-01-07", True),  # a week before
        ("2027-01-14", "2027-01-13", True),  # the day before
        ("2027-01-14", "2027-01-14", False),
        ("2027-01-14", "2027-01-15", True),  # first weekday after
        ("2027-01-15", "2027-01-18", True),  # due Friday, chased Monday
        ("2027-01-14", "2027-01-19", False),  # late, midweek
        ("2027-01-14", "2027-01-25", True),  # late, every Monday
        ("2027-01-11", "2027-01-08", True),  # due Monday, chased Friday
        ("2027-01-17", "2027-01-16", False),  # never at a weekend
    ],
)
def test_reminder_days(due, today, expected):
    assert needs_reminder(dt.date.fromisoformat(due), dt.date.fromisoformat(today)) is expected


def test_reminders_go_only_to_executives_with_open_tickets(plane):
    plane.goal("g1", "1.1 Hiring")
    plane.ticket(1, "g1", target_date="2027-01-01", lead="u2", assignees=["u1"])
    plane.ticket(2, "g1", target_date="2027-01-01", lead="u2", state="s-done")
    plane.ticket(3, "g1", target_date="2027-01-01", assignees=["stranger"])
    picked = pick_reminders(Roadmap.load("sam@example.com"), load_executives(), TODAY)
    assert [(p.name, [t.key for t in ts]) for p, ts in picked] == [("Asha", ["DE27-1"])]


def test_only_listed_people_are_executives():
    assert find_executive("SAM@corp.example").plane_email == "sam@example.com"
    assert find_executive("someone@example.com") is None
    assert find_executive("") is None


def test_either_company_domain_is_the_same_person(monkeypatch):
    # The Plane account uses a third address, so only the Teams addresses can match.
    monkeypatch.setenv("MAX_BOT_EMAIL_DOMAIN_ALIASES", "short.example=long.example")
    monkeypatch.setenv(
        "DAVID_EXECUTIVES", '[{"name": "Sam", "teams_email": "sam@short.example", "plane_email": "sam@mail.example"}]'
    )
    for email in ("sam@short.example", "Sam@long.example"):
        assert find_executive(email).plane_email == "sam@mail.example"
    assert find_executive("sam@other.example") is None


def test_short_dollars_keep_enough_to_add_up():
    amounts = (5_450_000, 2_000_000, 3_450_000, 750_000, 1_500, 10_000_000, 40)
    assert [money(a) for a in amounts] == ["$5.45M", "$2M", "$3.45M", "$750K", "$1.5K", "$10M", "$40"]


def test_reads_wait_out_a_plane_restart_and_writes_are_never_repeated(monkeypatch):
    answers = [httpx.Response(502), httpx.Response(502), httpx.Response(502), httpx.Response(200, json=[{"id": 1}])]
    waited = []
    monkeypatch.setenv("MAX_BOT_SERVICE_TOKEN", "test")
    monkeypatch.setattr(plane_client.httpx, "request", lambda *a, **k: answers.pop(0))
    monkeypatch.setattr(plane_client.time, "sleep", waited.append)
    assert PlaneClient("sam@example.com").get_all("/projects/") == [{"id": 1}]
    assert waited == [2, 5, 10]

    answers.append(httpx.Response(502))
    with pytest.raises(NoAnswer, match="restarting"):
        PlaneClient("sam@example.com").request("POST", "/projects/")
    assert answers == [] and len(waited) == 3
