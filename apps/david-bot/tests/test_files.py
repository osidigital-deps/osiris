import base64
import datetime as dt
import io

import pytest
from docx import Document
from openpyxl import load_workbook

import files
from plane_client import PlaneError
from test_chat import ASHA, call, claude, goals, message, post, teams, text  # noqa: F401
from test_sheet import visit

NONE = [["none"], []]
REPORT = [
    {"type": "heading", "text": "Where we stand"},
    {"type": "text", "text": "One **big** thing."},
    {"type": "steps", "items": ["Call them", "Write it up"]},
    {"type": "table", "heading": "Sales: by region", "columns": ["Region", "Won", "Share", "Closed", "Year"],
     "rows": [["=India", "$1,200", "12.5%", "2027-02-28", "2027"], ["", "-$30", "soon", "2027-02-31", "007"]]},
]  # fmt: skip


def make(kind, blocks=REPORT, seen=("won 1200, lost 30",), **more):
    return files.checked({"format": kind, "title": "Q1 / report", "blocks": blocks, **more}, list(seen), lambda b: NONE)


def test_excel_cells_are_real_numbers_and_dates():
    made = make("excel")
    book = load_workbook(io.BytesIO(files.build(made)))
    assert files.file_name(made) == "Q1 report.xlsx" and book.sheetnames == ["Notes", "Sales by region"]
    page = book["Sales by region"]
    assert [c.value for c in page[2]] == ["=India", 1200, 0.125, dt.datetime(2027, 2, 28), 2027]
    assert page["A2"].data_type == "s" and page["B2"].number_format == "$#,##0" and page["C2"].number_format == "0.0%"
    assert files._typed("3722613") == (3722613, "#,##0") and book.active.title == "Sales by region"
    assert [c.value for c in page[3]] == [None, -30, "soon", "2027-02-31", "007"]


def test_word_holds_everything_in_order():
    book = Document(io.BytesIO(files.build(make("word", subtitle="As of today"))))
    words = [p.text for p in book.paragraphs if p.text]
    assert words == ["Q1 / report", "As of today", "Where we stand", "One big thing.", "1. Call them", "2. Write it up", "Sales: by region"]
    assert [c.text for c in book.tables[0].rows[1].cells] == ["=India", "$1,200", "12.5%", "28 Feb 2027", "2027"]


def test_pdf_holds_everything():
    long = [{"type": "table", "columns": ["Note", "N"], "rows": [["word " * 400, "1"]] + [["\u20b9 row", str(n)] for n in range(80)]}]
    for blocks in (REPORT, long):
        made = make("pdf", blocks, subtitle="\u20b9 and \u2013", worked_out="added up")
        assert files.build(made).startswith(b"%PDF") and files.file_name(made) == "Q1 report.pdf"


def test_bad_files_are_refused():
    with pytest.raises(PlaneError, match="1,200"):
        make("word", seen=())
    assert make("word", seen=(), worked_out="added up")["worked_out"] == "added up"
    for blocks in ([], [{"type": "text"}], [{"type": "pie"}], [{"type": "table", "columns": ["A"], "rows": [["1", "2"]]}]):
        with pytest.raises(PlaneError):
            make("excel", blocks)
    with pytest.raises(PlaneError, match="too much"):
        make("word", [{"type": "text", "text": "x" * files.MAX_STORED}])
    files.build(make("word", [{"type": "text", "text": "odd \x0b\x00 bytes"}]))


def test_david_makes_a_file_people_can_download(goals, claude, teams):  # noqa: F811
    post(message("set up this chat"))
    asked = {"format": "word", "title": "Roadmap brief", "blocks": [{"type": "text", "text": "Hello"}, {"type": "tickets", "heading": "Tickets"}]}
    claude.answers = [call("make_file", **asked), text("Here is the brief.")]
    post(message("give me a word doc of the roadmap", sender=ASHA))
    path = "/file/" + teams[-1]["attachments"][0]["content"]["actions"][0]["url"].split("/file/")[1]
    got = visit(path)
    assert got["statusCode"] == 200 and "Roadmap brief.docx" in got["headers"]["Content-Disposition"]
    table = Document(io.BytesIO(base64.b64decode(got["body"]))).tables[0]
    assert [c.text for c in table.rows[0].cells] == ["Ticket", "Goal", "Task", "Owner", "Status", "Due"]
    assert len(table.rows) > 1 and table.rows[1].cells[0].text.startswith("DE27-")
    # A finished file has no upload page, and an unknown link opens nothing.
    assert visit(path.replace("/file/", "/sheet/"))["statusCode"] == visit("/file/nope")["statusCode"] == 404
