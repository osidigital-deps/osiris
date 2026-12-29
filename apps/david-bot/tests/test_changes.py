import datetime as dt

import pytest

import plan_changes as pc
from plane_client import NoAnswer, PlaneError
from roadmap import Roadmap


@pytest.fixture
def loaded(plane):
    plane.goal("g1", "3.1 ABM", description="Aim for 24.", target_date="2027-09-30")
    plane.goal("g2", "1.1 Hiring")
    for number in range(1, 6):
        plane.ticket(number, "g1", name=f"ABM: company {number}")
    plane.ticket(6, "g1", name="Playbook", start_date="2027-01-10", target_date="2027-01-20", assignees=["u1", "u2"])
    return Roadmap.load("sam@example.com")


@pytest.mark.parametrize("text", ["Yes", "ok go ahead", "Approved.", "yes, save this plan", "looks good"])
def test_clear_yes(text):
    assert pc.is_approval(text)


@pytest.mark.parametrize(
    "text", ["no", "yes but make it 8", "don’t apply it", "ok wait", "what is the plan?", "", "not yet, looks good though"]
)
def test_anything_else_is_not_a_yes(text):
    assert not pc.is_approval(text)


def test_date_change_shows_old_and_new_and_refuses_due_before_start(loaded):
    ticket = loaded.find_ticket("DE27-6")
    op = pc.change_op(loaded, ticket, due_date="2027-01-27")
    assert op["patch"] == {"target_date": "2027-01-27"}
    assert "due 20 Jan 2027 → 27 Jan 2027" in op["line"]
    with pytest.raises(PlaneError, match="Change both dates"):
        pc.change_op(loaded, ticket, due_date="2027-01-05")
    with pytest.raises(PlaneError, match="YYYY-MM-DD"):
        pc.change_op(loaded, ticket, due_date="next Friday")


def test_owner_must_be_a_member(loaded, plane):
    with pytest.raises(PlaneError, match="isn't a member"):
        pc.change_op(loaded, loaded.find_ticket("6"), owner="Ravi")
    assert plane.writes == []


def test_shifting_a_goal_moves_its_dated_tickets(loaded):
    ops = pc.shift_ops(loaded, loaded.find_goal("ABM"), 7)
    assert [(op["kind"], op["patch"]) for op in ops] == [
        ("goal", {"target_date": "2027-10-07"}),
        ("ticket", {"start_date": "2027-01-17", "target_date": "2027-01-27"}),
    ]


def test_schedule_spreads_over_months_and_years(loaded):
    ops = pc.schedule_ops(loaded, goal="ABM", first_month="2027-11", per_month=2, name_contains="abm:")
    dates = [op["patch"]["target_date"] for op in ops]
    assert dates == ["2027-11-30", "2027-11-30", "2027-12-31", "2027-12-31", "2028-01-31"]
    assert pc._last_weekday(2027, 2) == dt.date(2027, 2, 26)


def test_goal_note_keeps_the_description(loaded):
    ops = pc.draft_ops(loaded, goal_changes=[{"goal": "ABM", "note": "Target is 30."}])
    assert ops[0]["patch"] == {"description": "Aim for 24.\n\nTarget is 30."}


def test_same_ticket_twice_and_empty_plans_are_refused(loaded):
    with pytest.raises(PlaneError, match="twice"):
        pc.draft_ops(loaded, ticket_changes=[{"ticket": "1", "due_date": "2027-02-01"}], cancel_tickets=["DE27-1"])
    with pytest.raises(PlaneError, match="no changes"):
        pc.draft_ops(loaded)


def test_ticket_changed_since_the_draft_is_skipped(loaded, plane):
    ops = pc.draft_ops(loaded, cancel_tickets=["1", "2"])
    plane.tickets["t1"]["state"] = "s-prog"
    saved, problems, retry = pc.apply_ops(Roadmap.load("sam@example.com"), ops)
    assert len(saved) == 1 and "it changed since this was drafted" in problems[0] and retry == []
    assert plane.tickets["t1"]["state"] == "s-prog" and plane.tickets["t2"]["state"] == "s-canc"


def test_new_ticket_is_created_once_when_filing_it_fails(loaded, plane):
    ops = pc.draft_ops(loaded, new_tickets=[{"goal": "Hiring", "name": "Hire lead", "owner": "Asha"}])
    plane.fail_on = lambda m, p: PlaneError("down") if m == "POST" and p.endswith("module-issues/") else None
    saved, problems, retry = pc.apply_ops(loaded, ops)
    assert saved == [] and len(problems) == 1 and retry[0]["kind"] == "link"
    plane.fail_on = None
    saved, problems, retry = pc.apply_ops(loaded, retry)
    assert len(saved) == 1 and problems == retry == []
    assert len([w for w in plane.writes if w[1].endswith("/work-items/")]) == 1
    assert len(Roadmap.load("sam@example.com").find_goal("Hiring").tickets) == 1


def test_unanswered_create_is_not_tried_again(loaded, plane):
    ops = pc.draft_ops(loaded, new_tickets=[{"goal": "Hiring", "name": "Hire lead"}])
    plane.fail_on = lambda m, p: NoAnswer("Plane didn't answer") if m == "POST" else None
    saved, problems, retry = pc.apply_ops(loaded, ops)
    assert saved == retry == [] and "check whether it was created" in problems[0]


def test_comment_is_escaped(loaded, plane):
    pc.add_comment(loaded, loaded.find_ticket("1"), "Asha", "<script>x</script> done")
    assert "&lt;script&gt;" in plane.writes[0][2]["comment_html"]
