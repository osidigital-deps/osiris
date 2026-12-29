import base64
import datetime as dt
import io
import json

import pytest
from openpyxl import load_workbook

import david_store
import lambda_handler as lh
import sheet
from plane_client import PlaneError
from roadmap import Roadmap
from test_chat import ASHA, CHAT, call, claude, goals, message, post, teams, text  # noqa: F401


@pytest.fixture
def loaded(goals):  # noqa: F811
    goals.goal("g2", "1.1 Hiring")
    goals.ticket(6, "g2", name="=1+1", start_date="2027-01-10", target_date="2027-01-20", lead="u1")
    return Roadmap.load("sam@example.com")


def edit(data, **cells):
    book = load_workbook(io.BytesIO(data))
    for cell, value in cells.items():
        book["Roadmap"][cell] = value
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_sheet_is_ready_to_fill_in(loaded):
    book = load_workbook(io.BytesIO(sheet.build(loaded, loaded.tickets)))
    page = book["Roadmap"]
    # By goal, then number; a name that looks like a formula stays text.
    assert [page.cell(r, 1).value for r in range(1, 5)] == ["Ticket", "DE27-6", "DE27-1", "DE27-2"]
    assert page["C2"].data_type == "s" and page["F2"].value == dt.datetime(2027, 1, 20)
    assert {str(v.sqref).split(":")[0] for v in page.data_validations.dataValidation} == {"D2", "E2"}
    assert [c.value for c in book["People"]["A"]] == ["Asha K", "Sam D"] and book["Original"].sheet_state == "hidden"


def test_only_edits_come_back(loaded, goals):  # noqa: F811
    data = sheet.build(loaded, loaded.tickets)
    with_nothing = sheet.read(loaded, data)
    assert with_nothing == ([], [])
    data = edit(
        data, D3="Sam D", F3="28 Feb 2027", F4=dt.datetime(2027, 3, 1), D5="Zed", F6="soon", D7=None,
        B9="Hiring", C9="Write the ad", D9="Asha",
    )  # fmt: skip
    # Someone moves ticket 6 after the download. The old date in the sheet must not undo that.
    goals.tickets["t6"]["target_date"] = "2027-02-02"
    ops, left_out = sheet.read(Roadmap.load("sam@example.com"), data)
    lines = "\n".join(op["line"] for op in ops)
    assert len(ops) == 3 and "owner Asha K → Sam D" in lines and "28 Feb 2027" in lines and "1 Mar 2027" in lines
    assert "New ticket 'Write the ad' in 1.1 Hiring" in lines and "DE27-6" not in lines
    assert [line.split(":")[0] for line in left_out] == ["DE27-3", "DE27-4", "DE27-5"]


@pytest.mark.parametrize("data", [b"", b"not a workbook", b"x" * (sheet.MAX_FILE + 1)])
def test_other_files_are_refused(loaded, data):
    with pytest.raises(PlaneError):
        sheet.read(loaded, data)


def visit(path, method="GET", data=None):
    event = {"requestContext": {"http": {"method": method, "path": path}, "domainName": "david.test"}}
    if data is not None:
        event.update(body=base64.b64encode(data).decode(), isBase64Encoded=True)
    return lh.handler(event)


def test_excel_goes_out_and_comes_back_as_a_plan(goals, claude, teams):  # noqa: F811
    post(message("set up this chat"))
    claude.answers = [call("share_sheet"), text("Here it is.")]
    post(message("can I get the tasks in excel", sender=ASHA))
    url = teams[-1]["attachments"][0]["content"]["actions"][0]["url"]
    path = "/sheet/" + url.split("/sheet/")[1]
    shown = visit(path)
    assert shown["statusCode"] == 200 and "Download Excel" in shown["body"] and shown["headers"]["Cache-Control"] == "no-store"
    made = visit(path + "/download")
    assert made["isBase64Encoded"] and ".xlsx" in made["headers"]["Content-Disposition"]
    data = base64.b64decode(made["body"])

    assert visit(path, "POST", data)["statusCode"] == 422  # nothing was edited
    before = len(teams)
    done = visit(path, "POST", edit(data, D2="Sam D"))
    assert done["statusCode"] == 200 and "1 change" in json.loads(done["body"])["message"]
    assert len(teams) == before + 1 and goals.writes == []
    claude.answers = [call("apply_plan"), text("Saved.")]
    post(message("sure", mention=False))
    assert len(goals.writes) == 1 and goals.tickets["t1"]["lead"] == "u1"


def test_unknown_and_expired_links_open_nothing(goals):  # noqa: F811
    assert visit("/sheet/nope")["statusCode"] == visit("/sheet/nope", "POST", b"x")["statusCode"] == 404
    david_store.save_link("old", {"conversation_id": CHAT})
    item = david_store._memory[(david_store.LINKS_PK, "old")]
    item["value"] = json.dumps({**json.loads(item["value"]), "expires": 1})
    assert visit("/sheet/old/download")["statusCode"] == 404
