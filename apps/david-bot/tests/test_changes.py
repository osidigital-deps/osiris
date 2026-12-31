import datetime as dt
import json

import pytest

import plan_changes as pc
import roadmap
from plane_client import NoAnswer, PlaneError
from roadmap import Roadmap
from status_card import changes_card


@pytest.fixture
def loaded(plane):
    plane.goal("g1", "3.1 ABM", description="Aim for 24.", target_date="2027-09-30")
    plane.goal("g2", "1.1 Hiring")
    for number in range(1, 6):
        plane.ticket(number, "g1", name=f"ABM: company {number}")
    plane.ticket(6, "g1", name="Playbook", start_date="2027-01-10", target_date="2027-01-20", assignees=["u1", "u2"])
    return Roadmap.load("sam@example.com")


@pytest.mark.parametrize("text", ["Yes", "ok go ahead", "Approved.", "yes, save this plan", "looks good", "sure", "Sure, save it and show",
    "proceed", "option 1", "go with option 1", "please do", "go for it", "👍", "no problem, go ahead", "why not", "yea do it", "Fine by me"])
def test_clear_yes(text):
    assert pc.is_approval(text)


@pytest.mark.parametrize(
    "text", ["no", "yes but make it 8", "don’t apply it", "ok wait", "what is the plan?", "", "not yet, looks good though", "not sure", "sure but later", "don't save", "hmm"]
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


def test_deleting_takes_a_plan_and_never_unnamed_sub_tickets(loaded, plane):
    plane.tickets["t2"]["parent"] = "t1"
    now = Roadmap.load("sam@example.com")
    with pytest.raises(PlaneError, match="sub-tickets DE27-2"):
        pc.draft_ops(now, delete_tickets=["1"])
    ops = pc.draft_ops(now, delete_tickets=["1", "2"])
    assert [op["id"] for op in ops] == ["t2", "t1"] and "Delete for good" in ops[0]["line"]
    assert plane.writes == []
    saved, problems, retry = pc.apply_ops(now, ops)
    assert len(saved) == 2 and problems == retry == []
    assert not {"t1", "t2"} & set(plane.tickets)


def test_delete_is_skipped_when_a_sub_ticket_was_added_since(loaded, plane):
    ops = pc.draft_ops(loaded, delete_tickets=["1"])
    plane.tickets["t2"]["parent"] = "t1"
    saved, problems, _ = pc.apply_ops(Roadmap.load("sam@example.com"), ops)
    assert saved == [] and "sub-tickets now" in problems[0] and "t1" in plane.tickets


def test_a_new_goal_and_its_tickets_go_in_one_plan(plane):
    plane.goals.clear(), plane.tickets.clear(), plane.links.clear()
    empty = Roadmap.load("sam@example.com")
    with pytest.raises(PlaneError, match="no goals yet"):
        pc.draft_ops(empty, new_tickets=[{"goal": "Outreach", "name": "Account 1"}])
    ops = pc.draft_ops(
        empty,
        new_goals=[{"name": "Outreach", "owner": "Asha", "due_date": "2027-06-30"}],
        new_tickets=[{"goal": "outreach", "name": "Account 1"}, {"goal": "Outreach", "name": "Account 2"}],
    )
    plane.fail_on = lambda m, p: PlaneError("down") if m == "POST" and p.endswith("/modules/") else None
    saved, problems, retry = pc.apply_ops(empty, ops)
    assert saved == [] and len(problems) == len(retry) == 3 and plane.tickets == {}
    plane.fail_on = None
    saved, problems, retry = pc.apply_ops(empty, json.loads(json.dumps(retry)))
    assert len(saved) == 3 and problems == retry == []
    goal = Roadmap.load("sam@example.com").find_goal("Outreach")
    assert [t.name for t in goal.tickets] == ["Account 1", "Account 2"] and goal.due == dt.date(2027, 6, 30)
    with pytest.raises(PlaneError, match="already a goal"):
        pc.draft_ops(Roadmap.load("sam@example.com"), new_goals=[{"name": "outreach"}])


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


def test_plan_card_groups_tickets_by_goal_and_owner(loaded):
    ops = pc.draft_ops(
        loaded,
        new_goals=[{"name": "Partners", "note": "One per region.", "due_date": "2027-12-31"}],
        new_tickets=[{"goal": "Partners", "name": f"Partner {n}", "owner": "Asha" if n < 3 else ""} for n in range(8)],
        ticket_changes=[{"ticket": "6", "due_date": "2027-02-01"}],
        delete_tickets=["1"],
    )
    ops = json.loads(json.dumps(ops))  # as they come back from storage
    lines = [op["line"] for op in ops]
    made = changes_card("Proposed plan", "", lines, style="accent", plan_id="p", ops=ops)
    body = made["content"]["body"]
    groups = [block for block in body if str(block.get("id", "")).startswith("goal_")]
    assert len(groups) == 2 and not any(group["isVisible"] for group in groups)
    # A deletion is always in plain sight.
    assert any("Delete for good" in block.get("text", "") for block in body)
    partners = json.dumps(groups[1], ensure_ascii=False)
    assert partners.index("One per region.") < partners.index("Asha") < partners.index("No owner yet")
    assert all(f"Partner {n}" in partners for n in range(8))
    assert "due 20 Jan 2027 → 1 Feb 2027" in json.dumps(groups[0], ensure_ascii=False)
    # The words David remembers still name every change.
    assert all(line in made["text"] for line in lines)


def test_small_plans_open_and_old_plans_stay_a_list(loaded):
    ops = pc.draft_ops(loaded, ticket_changes=[{"ticket": "6", "due_date": "2027-02-01"}])
    body = changes_card("Proposed plan", "", [ops[0]["line"]], style="accent", ops=ops)["content"]["body"]
    assert [block["isVisible"] for block in body if block.get("id") == "goal_0"] == [True]
    del ops[0]["view"]
    old = changes_card("Proposed plan", "", [ops[0]["line"]], style="accent", ops=ops)["content"]["body"]
    assert old[1]["text"] == ops[0]["line"]


def test_new_tickets_keep_no_owner_and_are_filed_together(loaded, plane):
    tickets = [{"goal": "Hiring", "name": f"Role {n}", "owner": "Asha" if n == 0 else ""} for n in range(4)]
    ops = pc.draft_ops(loaded, new_tickets=tickets)
    plane.fail_on = lambda m, p: PlaneError("down") if p.endswith("module-issues/") and m == "POST" else None
    saved, problems, retry = pc.apply_ops(loaded, ops)
    assert saved == [] and len(problems) == len(retry) == 4
    plane.fail_on = None
    plane.writes.clear()
    saved, problems, retry = pc.apply_ops(loaded, json.loads(json.dumps(retry)))
    # The tickets exist already, so trying again only files them, in one request.
    assert len(saved) == 4 and problems == retry == [] and len(plane.writes) == 1
    owners = {t.name: t.owner_ids for t in Roadmap.load("sam@example.com").find_goal("Hiring").tickets}
    assert owners == {"Role 0": ["u2"], "Role 1": [], "Role 2": [], "Role 3": []}


def test_details_go_into_the_ticket_without_losing_what_was_there(loaded, plane):
    plane.tickets["t1"]["description_html"] = "<p>Before</p>"
    ops = pc.draft_ops(
        loaded,
        ticket_changes=[{"ticket": "1", "details": "Pick 14 <names>.\nDone when Sales agrees."}],
        new_tickets=[{"goal": "Hiring", "name": "Role", "details": "Write the ad."}],
    )
    assert "Done when Sales agrees." in ops[0]["line"] and "Write the ad." in ops[1]["line"]
    saved, problems, _ = pc.apply_ops(loaded, json.loads(json.dumps(ops)))
    assert len(saved) == 2 and problems == []
    assert plane.tickets["t1"]["description_html"] == (
        "<p>Before</p><p>Pick 14 &lt;names&gt;.</p><p>Done when Sales agrees.</p>"
    )
    assert any(t.get("description_html") == "<p>Write the ad.</p>" for t in plane.tickets.values())


def test_review_date_can_be_set_on_a_ticket(loaded, plane):
    op = pc.change_op(loaded, loaded.find_ticket("DE27-6"), review_date="2027-01-15")
    assert op["patch"] == {"review_date": "2027-01-15"}
    assert "review no date → 15 Jan 2027" in op["line"]
    pc.apply_ops(loaded, [op])
    assert plane.tickets["t6"]["review_date"] == "2027-01-15"
    assert roadmap.ticket_facts(Roadmap.load("sam@example.com"), Roadmap.load("sam@example.com").find_ticket("6"))["review"] == "2027-01-15"


def test_a_new_ticket_can_have_a_review_date(loaded):
    op = pc.new_ticket_op(loaded, goal="ABM", name="Review me", review_date="2027-02-01")
    assert op["body"]["review_date"] == "2027-02-01"
    assert "review 1 Feb 2027" in op["line"]


def test_goals_have_no_review_date(loaded):
    with pytest.raises(PlaneError, match="Only tickets"):
        pc.change_op(loaded, loaded.find_goal("ABM"), review_date="2027-01-15")


def test_a_review_date_changed_since_the_draft_is_not_overwritten(loaded, plane):
    op = pc.change_op(loaded, loaded.find_ticket("6"), review_date="2027-01-15")
    plane.tickets["t6"]["review_date"] = "2027-01-18"
    _, problems, _ = pc.apply_ops(Roadmap.load("sam@example.com"), [op])
    assert "changed since" in problems[0]
