"""The roadmap as an Excel sheet people can edit, and an edited sheet as changes to approve.

A hidden copy of the values as they were tells an edit from a value that was merely old by the time it came back.
"""

from __future__ import annotations

import datetime as dt
import io
import zipfile
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from plan_changes import change_op, new_ticket_op
from plane_client import PlaneError
from roadmap import Roadmap, Ticket

COLUMNS = (("Ticket", 12), ("Goal", 34), ("Task", 60), ("Owner", 26), ("Start", 14), ("Due", 14))
ORIGINAL, PEOPLE = "Original", "People"
SPARE_ROWS = 100  # below the tickets, with the same owner list and date format, for new ones
MAX_FILE = 2_000_000
MAX_UNPACKED = 30_000_000
MAX_ROWS = 2_000
MAX_WRITES = 180  # Plane allows about 60 a minute, and a save has five
DATE_FORMATS = ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y")


def _goal_names(roadmap: Roadmap) -> dict[str, str]:
    return {ticket.id: goal.name for goal in roadmap.goals for ticket in goal.tickets}


def _values(roadmap: Roadmap, ticket: Ticket, goal: str) -> list[Any]:
    owner = roadmap.owner_names(ticket.owner_ids) if ticket.owner_ids else ""
    return [ticket.key, goal, ticket.name, owner, ticket.start, ticket.due]


def _write(page: Any, row: int, values: list[Any]) -> None:
    for column, value in enumerate(values, 1):
        cell = page.cell(row, column, value)
        if isinstance(value, str):
            cell.data_type = "s"  # a name that starts with "=" must stay text, not become a formula
        if column > 4:
            cell.number_format = "d mmm yyyy"


def build(roadmap: Roadmap, tickets: list[Ticket]) -> bytes:
    goals = _goal_names(roadmap)
    number = {t.id: int(t.key.rsplit("-", 1)[1]) for t in tickets}
    tickets = sorted(tickets, key=lambda t: (goals.get(t.id, "\uffff"), number[t.id]))
    book = Workbook()
    page = book.active
    page.title = "Roadmap"
    original, people = book.create_sheet(ORIGINAL), book.create_sheet(PEOPLE)
    original.sheet_state = people.sheet_state = "hidden"
    for sheet in (page, original):
        _write(sheet, 1, [name for name, _ in COLUMNS])
        for row, ticket in enumerate(tickets, 2):
            _write(sheet, row, _values(roadmap, ticket, goals.get(ticket.id, "")))
    names = sorted(person["name"] for person in roadmap.people.values())
    for row, name in enumerate(names, 1):
        _write(people, row, [name])

    last = len(tickets) + 1 + SPARE_ROWS
    for index, (_, width) in enumerate(COLUMNS, 1):
        head = page.cell(1, index)
        head.font = Font(bold=True, color="FFFFFF")
        head.fill = PatternFill("solid", fgColor="5B5FC7")
        page.column_dimensions[head.column_letter].width = width
    for row in range(2, last + 1):
        for column in (4, 5, 6):  # the ones people fill in
            page.cell(row, column).fill = PatternFill("solid", fgColor="FFF9E5")
        for column in (5, 6):
            page.cell(row, column).number_format = "d mmm yyyy"
        for column in (2, 3):
            page.cell(row, column).alignment = Alignment(wrap_text=True, vertical="top")
    owners = DataValidation("list", formula1=f"{PEOPLE}!$A$1:$A${max(1, len(names))}", allow_blank=True)
    owners.error, owners.showErrorMessage = "Pick someone from the list.", True
    days = DataValidation("date", operator="greaterThan", formula1="36526", allow_blank=True)
    days.error, days.showErrorMessage = "Enter a date, such as 28 Feb 2027.", True
    owners.add(f"D2:D{last}")
    days.add(f"E2:F{last}")
    page.add_data_validation(owners)
    page.add_data_validation(days)
    page.freeze_panes = "D2"
    page.auto_filter.ref = f"A1:F{len(tickets) + 1}"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _open(data: bytes) -> Any:
    if len(data) > MAX_FILE:
        raise PlaneError("That file is too big. Send back the sheet I made, as .xlsx.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            if sum(part.file_size for part in packed.infolist()) > MAX_UNPACKED:
                raise PlaneError("That file is too big once it is opened.")
        return load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except PlaneError:
        raise
    except Exception as exc:
        raise PlaneError("I can't open that file. Save it as .xlsx and try again.") from exc


def _text(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _date(value: Any) -> str:
    """A date as YYYY-MM-DD, or "" for an empty cell. Typed dates are read day first, as in India."""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    text = _text(value)
    if not text:
        return ""
    for pattern in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    raise PlaneError(f"'{text[:40]}' isn't a date I can read. Use one like 28 Feb 2027.")


def _rows(page: Any) -> list[dict[str, Any]]:
    """The rows under the heading, by column name, whatever order the columns are in now."""
    wanted = {name.lower() for name, _ in COLUMNS}
    heads: list[str] = []
    rows = []
    for number, cells in enumerate(page.iter_rows(values_only=True, max_row=MAX_ROWS, max_col=40), 1):
        if not heads:
            names = [_text(cell).lower() for cell in cells]
            if {"ticket", "task"} <= set(names):
                heads = names
            continue
        row = {head: cell for head, cell in zip(heads, cells) if head in wanted}
        if any(_text(value) for value in row.values()):
            rows.append({**row, "row": number})
    if not heads:
        raise PlaneError("I can't find the Ticket and Task columns. Send back the sheet I made.")
    return rows


def _same(name: str, now: Any, before: Any) -> bool:
    if name not in ("start", "due"):
        return _text(now) == _text(before)
    try:
        return _date(now) == _date(before)
    except PlaneError:
        return False


def read(roadmap: Roadmap, data: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """The changes in an edited sheet, and what was left out and why, in words for the chat."""
    book = _open(data)
    page = book["Roadmap"] if "Roadmap" in book.sheetnames else book[book.sheetnames[0]]
    try:
        rows = _rows(page)
        originals = {_text(r.get("ticket")).upper(): r for r in _rows(book[ORIGINAL])} if ORIGINAL in book.sheetnames else {}
    except PlaneError:
        raise
    except Exception as exc:
        raise PlaneError("I can't read that sheet. Save it as .xlsx and try again.") from exc
    goals = _goal_names(roadmap)
    ops: list[dict[str, Any]] = []
    left_out: list[str] = []
    seen: set[str] = set()

    def edited(row: dict[str, Any], ticket: Ticket) -> list[str]:
        shown = dict(zip((name.lower() for name, _ in COLUMNS), _values(roadmap, ticket, goals.get(ticket.id, ""))))
        before = originals.get(ticket.key, shown)
        return [name for name in ("goal", "task", "owner", "start", "due") if name in row and not _same(name, row[name], before.get(name))]

    for row in rows:
        key = _text(row.get("ticket")).upper()
        label = key or f"Row {row['row']}"
        try:
            if not key:
                if not _text(row.get("goal")) or not _text(row.get("task")):
                    raise PlaneError("a new ticket needs a goal and a task")
                if _date(row.get("start")):
                    left_out.append(f"{label}: a new ticket gets its start date later")
                ops.append(
                    new_ticket_op(
                        roadmap,
                        goal=_text(row["goal"]),
                        name=_text(row["task"]),
                        owner=_text(row.get("owner")),
                        due_date=_date(row.get("due")),
                    )
                )
                continue
            if key in seen:
                raise PlaneError("it is in the sheet twice, so I used the first one")
            seen.add(key)
            ticket = roadmap.find_ticket(key)
            fields: dict[str, str] = {}
            for name in edited(row, ticket):
                if name == "goal":
                    left_out.append(f"{label}: I can't move a ticket to another goal")
                elif not _text(row[name]):
                    left_out.append(f"{label}: the {name} is empty now, and I kept what it was")
                elif name == "task":
                    if _text(row[name]) != ticket.name:
                        fields["name"] = _text(row[name])
                elif name == "owner":
                    if ticket.owner_ids != [roadmap.find_person(_text(row[name]))]:
                        fields["owner"] = _text(row[name])
                else:
                    day, now = _date(row[name]), ticket.start if name == "start" else ticket.due
                    if day != (now.isoformat() if now else ""):
                        fields[f"{name}_date"] = day
            if fields:
                ops.append(change_op(roadmap, ticket, **fields))
        except PlaneError as exc:
            left_out.append(f"{label}: {exc}")
    if sum(2 if op["kind"] == "create" else 1 for op in ops) > MAX_WRITES:
        raise PlaneError(f"That is {len(ops)} changes, too many to save at once. Send the sheet back in two parts.")
    return ops, left_out
