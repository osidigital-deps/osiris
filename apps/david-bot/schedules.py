"""Jobs a chat asked David to do on a timer: when each one runs, in India time, and how to say so.

A schedule belongs to the chat it was made in. The timer looks for due ones every five minutes.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from typing import Any

from plane_client import PlaneError
from roadmap import TIMEZONE, format_day

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MAX_PER_CHAT, MAX_TASK = 20, 2_000
CATCH_UP = dt.timedelta(minutes=60)  # a run missed by more than this is skipped
LOOK_AHEAD = 800  # days
_TEXT = {"type": "string"}

SCHEDULE_TOOL = {
    "name": "save_schedule",
    "description": (
        "Do something in this chat on a timer: keep watch and speak up when things slip, remind people, or post a report, "
        "as a message, a card or a PDF, Word or Excel file. Once, daily, weekly, every few weeks or monthly. It belongs to "
        "this chat. Call it only when the person has said how often and at what time, or said yes to the times you suggested. "
        "Give an id to change an existing one: pass every field again."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "The schedule to replace, from list_schedules."},
            "title": {"type": "string", "description": "Short name, such as Weekly roadmap check."},
            "task": {
                "type": "string",
                "description": "What to do each time, complete enough to follow without this chat: what to look at, what counts as a "
                "problem, who to tag, and the format or file. No figures: they are read fresh each time.",
            },
            "times": {"type": "array", "items": _TEXT, "description": "India time as HH:MM, 24 hour. Up to 4 a day."},
            "date": {"type": "string", "description": "Only for something that happens once: YYYY-MM-DD."},
            "days": {"type": "array", "items": {"type": "string", "enum": list(DAYS)}, "description": "Weekdays to run on. All seven for daily."},
            "every_weeks": {"type": "integer", "minimum": 1, "maximum": 12, "description": "With days: 2 is every other week. Default 1."},
            "week_of_month": {"type": "integer", "enum": [1, 2, 3, 4, -1], "description": "With days: 1 is the first such day of each month, -1 the last."},
            "day_of_month": {"type": "integer", "minimum": 1, "maximum": 31, "description": "Monthly by date. 31 means the last day."},
            "when_fine": {
                "type": "string",
                "enum": ["say_so", "stay_quiet"],
                "description": "For a watch that finds nothing wrong: post one line, or nothing. Default say_so.",
            },
        },
        "required": ["title", "task", "times"],
    },
}  # fmt: skip


def now_ist() -> dt.datetime:
    return dt.datetime.now(TIMEZONE)


def checked(asked: dict[str, Any], now: dt.datetime) -> dict[str, Any]:
    """The timing and task to store, or a PlaneError saying what to ask for."""
    title, task = (" ".join(str(asked.get(key) or "").split()) for key in ("title", "task"))
    if not title or len(title) > 100 or not task or len(task) > MAX_TASK:
        raise PlaneError(f"A schedule needs a short title and a task of at most {MAX_TASK} characters.")
    times = sorted({str(time).strip() for time in asked.get("times") or []})
    if not 1 <= len(times) <= 4 or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time) for time in times):
        raise PlaneError("Give 1 to 4 times as HH:MM, 24 hour, in India time. Ask if they didn't say.")
    days = [day for day in DAYS if day in [str(d).lower() for d in asked.get("days") or []]]
    if sum(map(bool, (asked.get("date"), days, asked.get("day_of_month")))) != 1:
        raise PlaneError("Give one of date, days or day_of_month. Ask how often if they didn't say.")
    timing: dict[str, Any] = {"times": times, "created": now.isoformat()}
    if asked.get("date"):
        try:
            timing["date"] = dt.date.fromisoformat(str(asked["date"])).isoformat()
        except ValueError:
            raise PlaneError("The date has to be YYYY-MM-DD.") from None
    elif days:
        timing["days"], every, nth = days, int(asked.get("every_weeks") or 1), asked.get("week_of_month")
        if not 1 <= every <= 12 or nth not in (None, 1, 2, 3, 4, -1) or (nth and every > 1):
            raise PlaneError("Use every_weeks from 1 to 12, or week_of_month as 1, 2, 3, 4 or -1, not both.")
        timing.update({"every_weeks": every} if every > 1 else {}, **({"week_of_month": nth} if nth else {}))
    else:
        timing["day_of_month"] = int(asked["day_of_month"])
        if not 1 <= timing["day_of_month"] <= 31:
            raise PlaneError("day_of_month is 1 to 31.")
    first = next_run(timing, now)
    if first is None:
        raise PlaneError("That time has already passed. Ask for a later one.")
    if "every_weeks" in timing:
        timing["first_week"] = _week(first.date()).isoformat()
    when_fine = "stay_quiet" if asked.get("when_fine") == "stay_quiet" else "say_so"
    return {"title": title, "task": task, "when_fine": when_fine, **timing}


def _week(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=day.weekday())


def _runs_on(schedule: dict[str, Any], day: dt.date) -> bool:
    if "date" in schedule:
        return day.isoformat() == schedule["date"]
    if "day_of_month" in schedule:
        return day.day == min(schedule["day_of_month"], calendar.monthrange(day.year, day.month)[1])
    if DAYS[day.weekday()] not in schedule["days"]:
        return False
    if nth := schedule.get("week_of_month"):
        return (day + dt.timedelta(days=7)).month != day.month if nth == -1 else (day.day - 1) // 7 + 1 == nth
    if first := schedule.get("first_week"):
        return (_week(day) - dt.date.fromisoformat(first)).days // 7 % schedule["every_weeks"] == 0
    return True


def _runs(schedule: dict[str, Any], day: dt.date) -> list[dt.datetime]:
    if not _runs_on(schedule, day):
        return []
    return [dt.datetime.combine(day, dt.time.fromisoformat(time), TIMEZONE) for time in schedule["times"]]


def next_run(schedule: dict[str, Any], after: dt.datetime) -> dt.datetime | None:
    start = after.astimezone(TIMEZONE).date()
    if "date" in schedule:
        return next((run for run in _runs(schedule, dt.date.fromisoformat(schedule["date"])) if run > after), None)
    days = (start + dt.timedelta(days=n) for n in range(LOOK_AHEAD))
    return next((run for day in days for run in _runs(schedule, day) if run > after), None)


def due_run(schedule: dict[str, Any], now: dt.datetime) -> dt.datetime | None:
    """The latest run that should have started by now, if it is recent and the schedule existed by then."""
    earliest = max(now - CATCH_UP, dt.datetime.fromisoformat(schedule["created"]))
    today = now.astimezone(TIMEZONE).date()
    runs = [run for day in (today - dt.timedelta(days=1), today) for run in _runs(schedule, day)]
    return max((run for run in runs if earliest < run <= now), default=None)


def _clock(time: str) -> str:
    return dt.time.fromisoformat(time).strftime("%I:%M %p").lstrip("0")


def when(schedule: dict[str, Any]) -> str:
    """'every Monday at 9:30 AM IST'"""
    times = " and ".join(_clock(time) for time in schedule["times"])
    if "date" in schedule:
        return f"on {format_day(dt.date.fromisoformat(schedule['date']))} at {times} IST"
    if "day_of_month" in schedule:
        number = schedule["day_of_month"]
        day = "on the last day of every month" if number == 31 else f"on day {number} of every month"
        return f"{day} at {times} IST"
    names = [day.capitalize() for day in schedule["days"]]
    listed = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    if nth := schedule.get("week_of_month"):
        which = {1: "first", 2: "second", 3: "third", 4: "fourth", -1: "last"}[nth]
        return f"on the {which} {listed} of every month at {times} IST"
    if every := schedule.get("every_weeks"):
        return f"every {every} weeks on {listed} at {times} IST"
    if len(names) == 7:
        return f"every day at {times} IST"
    if schedule["days"] == list(DAYS[:5]):
        return f"every weekday at {times} IST"
    return f"every {listed} at {times} IST"


def says_next(schedule: dict[str, Any], now: dt.datetime) -> str:
    run = next_run(schedule, now)
    return f"{run.strftime('%a')} {format_day(run.date())}, {_clock(run.strftime('%H:%M'))} IST" if run else "none"
