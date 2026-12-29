import datetime as dt
import json

import pytest

import david_agent
import david_store
import lambda_handler as lh
import schedules
from plane_client import PlaneError
from roadmap import TIMEZONE
from test_chat import ASHA, BOT, CHAT, call, claude, goals, message, post, teams, text  # noqa: F401

TUESDAY = dt.datetime(2026, 12, 29, 16, 0, tzinfo=TIMEZONE)


def make(now=TUESDAY, **timing):
    return schedules.checked({"title": "Check", "task": "Look", "times": ["09:30"], **timing}, now)


def runs(schedule, count, after=TUESDAY):
    found = []
    for _ in range(count):
        found.append(after := schedules.next_run(schedule, after))
    return [run.strftime("%d %b %H:%M") for run in found]


def test_next_runs():
    assert runs(make(days=["monday"]), 2) == ["04 Jan 09:30", "11 Jan 09:30"]
    assert runs(make(days=["monday"], every_weeks=2), 2) == ["04 Jan 09:30", "18 Jan 09:30"]
    assert runs(make(days=["friday"], week_of_month=-1), 2) == ["29 Jan 09:30", "26 Feb 09:30"]
    assert runs(make(days=["monday"], week_of_month=1), 2) == ["04 Jan 09:30", "01 Feb 09:30"]
    assert runs(make(day_of_month=31), 3) == ["31 Dec 09:30", "31 Jan 09:30", "28 Feb 09:30"]
    assert runs(make(date="2026-12-30", times=["17:00", "09:00"]), 2) == ["30 Dec 09:00", "30 Dec 17:00"]
    assert schedules.when(make(days=list(schedules.DAYS[:5]))) == "every weekday at 9:30 AM IST"
    assert schedules.when(make(days=["friday", "monday"], times=["14:00"])) == "every Monday and Friday at 2:00 PM IST"


@pytest.mark.parametrize(
    "timing",
    [{}, {"days": ["monday"], "date": "2027-01-01"}, {"days": ["monday"], "times": []}, {"days": ["monday"], "times": ["9:30am"]},
     {"date": "2026-12-29"}, {"date": "soon"}, {"day_of_month": 40}],
)  # fmt: skip
def test_unclear_times_are_refused(timing):
    with pytest.raises(PlaneError):
        make(**timing)


def test_due_only_just_after_its_time():
    daily, hour = make(days=list(schedules.DAYS)), dt.timedelta(hours=1)
    at = dt.datetime(2026, 12, 30, 9, 30, tzinfo=TIMEZONE)
    assert schedules.due_run(daily, at) == schedules.due_run(daily, at + hour / 2) == at
    assert schedules.due_run(daily, at - hour / 60) is None and schedules.due_run(daily, at + hour * 2) is None
    # Made at 4 PM for 3:30 PM: today's has gone, so it must not fire at once.
    assert schedules.due_run(make(days=list(schedules.DAYS), times=["15:30"]), TUESDAY) is None


@pytest.fixture
def chat(teams, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lh, "_chat_members", lambda chat: {ASHA: {"id": "29:b", "name": "Asha K"}})
    monkeypatch.setattr(schedules, "now_ist", lambda: TUESDAY)
    post(message("set up this chat"))
    teams.clear()


WEEKLY = {"title": "Weekly check", "task": "Say what slips", "times": ["09:30"], "days": ["wednesday"]}
AT = TUESDAY.replace(day=30, hour=9, minute=31)


def save(claude, **more):  # noqa: F811
    claude.answers = [call("save_schedule", **WEEKLY, **more), text("I'll do that.")]
    post(message("every wednesday at 9:30 tell us what slips", sender=ASHA))


def test_saved_in_its_chat_and_run_once_with_tags(goals, claude, teams, chat):  # noqa: F811
    save(claude)
    assert "every Wednesday at 9:30 AM IST. Next: Wed 30 Dec" in teams[-1]["text"]
    assert david_store.list_schedules("another chat") == []
    assert lh.run_due_schedules(None, TUESDAY)["started"] == []
    claude.answers = [call("set_owner", person="Asha", ticket="DE27-1"), text("<at>Asha K</at> and <at>Bob</at>: 5 tickets have no date.")]
    assert len(lh.run_due_schedules(None, AT)["started"]) == 1
    assert goals.writes == []  # a timed run can't change the roadmap
    assert teams[-1]["text"] == "<at>Asha K</at> and Bob: 5 tickets have no date."
    assert [e["mentioned"]["id"] for e in teams[-1]["entities"]] == ["29:b"]
    assert "Say what slips" in claude.asked[-1][0]["content"]
    count = len(teams)
    assert lh.run_due_schedules(None, AT)["started"] == [] and len(teams) == count


def test_nothing_to_report_posts_nothing(goals, claude, teams, chat):  # noqa: F811
    save(claude, when_fine="stay_quiet")
    count, claude.answers = len(teams), [text("NOTHING_TO_REPORT")]
    lh.run_due_schedules(None, AT)
    assert len(teams) == count


def test_failures_retry_then_tell_the_chat(goals, claude, teams, chat, monkeypatch):  # noqa: F811
    save(claude)
    count = len(teams)
    event = {"id": david_store.list_schedules(CHAT)[0]["id"], "run": AT.replace(minute=30).isoformat()}

    def broken(**_):
        raise RuntimeError("down")

    monkeypatch.setattr(david_agent, "_call_anthropic_with_fallback", broken)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            lh._run_schedule(event)
    assert len(teams) == count
    assert lh._run_schedule(event) == {"status": "failed"} and "couldn't do **Weekly check**" in teams[-1]["text"]


def test_one_time_reminder_is_gone_afterwards(goals, claude, teams, chat):  # noqa: F811
    claude.answers = [call("save_schedule", title="Call", task="Remind Asha", times=["09:30"], date="2026-12-30"), text("Ok.")]
    post(message("remind asha tomorrow 9:30 to call"))
    claude.answers = [text("<at>Asha K</at>, time to call.")]
    lh.run_due_schedules(None, AT)
    assert teams[-1]["text"].endswith("time to call.") and david_store.list_schedules() == []


def test_list_and_stop_including_the_built_in_ones(goals, claude, teams, chat):  # noqa: F811
    save(claude)
    mine = david_store.list_schedules(CHAT)[0]["id"]
    claude.answers = [call("list_schedules"), call("remove_schedule", id=mine), call("remove_schedule", id="monday-status"), text("Done.")]
    post(message("stop all of it"))
    assert david_store.list_schedules() == [] and "Stopped" in teams[-1]["text"]
    listed = json.dumps(claude.asked[-1][2]["content"], default=str)
    assert "Weekly check" in listed and "due-reminders" in listed
    assert lh.run_daily(today=dt.date(2027, 1, 4))["posted"] == []
    save(claude)
    post(message("leave this chat"))
    assert david_store.list_schedules() == []


def test_schedule_from_another_chat_cannot_be_touched(goals, claude, teams, chat):  # noqa: F811
    david_store.save_schedule({**make(days=["monday"]), "id": "x1", "conversation_id": "other", "chat": {}, "person": {"name": "Z"}})
    claude.answers = [call("remove_schedule", id="x1"), text("I can't find it.")]
    post(message("stop x1"))
    assert len(david_store.list_schedules("other")) == 1
