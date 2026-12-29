"""Any answer as an Excel, Word or PDF file: Claude picks the contents, code builds the file."""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import re
from pathlib import Path
from typing import Any

from plane_client import PlaneError
from roadmap import format_day
from visuals import unknown_figures

_TEXT = {"type": "string"}
KINDS = {
    "excel": ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "word": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "pdf": ("pdf", "application/pdf"),
}
MAX_BLOCKS, MAX_COLUMNS, MAX_ROWS = 60, 20, 2_000
FONTS = Path(__file__).parent / "fonts"  # DejaVu, added by the Dockerfile
MAX_STORED = 300_000  # DynamoDB holds 400 KB in one item
HEAD = "5B5FC7"
FILE_TOOL = {
    "name": "make_file",
    "description": (
        "Make a PDF, Word or Excel file of anything you can answer or write: a report, brief, plan, meeting notes, comparison, "
        "list or figures. A download button goes under your reply. Look everything up first, then pass the finished "
        "contents, complete and in order. Blocks:\n"
        "- heading: a section title (text, level 1 to 3)\n"
        "- text: a paragraph (text; **bold** works)\n"
        "- bullets or steps: a list (items)\n"
        "- table: records (heading, columns, rows). Write numbers plainly, money as $1,200 and dates as YYYY-MM-DD, so "
        "Excel can sort and add them up\n"
        "- tickets: a table of tickets, filled in for you from the roadmap (heading, and goal, search, owner or "
        "include_closed to narrow it down). Always use this for tickets instead of typing them out\n"
        "In Excel each table gets its own sheet, named by its heading, and all other blocks go on a first sheet called Notes."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "format": {"type": "string", "enum": list(KINDS)},
            "title": {"type": "string", "description": "The title in the file, and its file name."},
            "subtitle": {"type": "string", "description": "What it covers and how recent it is."},
            "worked_out": {
                "type": "string",
                "description": "Only when a figure is not in the tools' answers as it is: how you got it. Shown in the file.",
            },
            "blocks": {
                "type": "array",
                "maxItems": MAX_BLOCKS,
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["heading", "text", "bullets", "steps", "table", "tickets"]},
                        "text": _TEXT,
                        "level": {"type": "integer", "minimum": 1, "maximum": 3},
                        "items": {"type": "array", "items": _TEXT},
                        "heading": _TEXT,
                        "columns": {"type": "array", "items": _TEXT},
                        "rows": {"type": "array", "items": {"type": "array", "items": _TEXT}},
                        "goal": _TEXT, "search": _TEXT, "owner": _TEXT, "include_closed": {"type": "boolean"},
                    },
                    "required": ["type"],
                },
            },
        },
        "required": ["format", "title", "blocks"],
    },
}  # fmt: skip

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_LINK_RE = re.compile(r"\[([^\[\]]+)\]\((?:https?://[^\s()]+)\)")
_NUMBER_RE = re.compile(r"(-?)(\$?)(-?)((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(%?)")


def _clean(value: Any) -> str:
    return _LINK_RE.sub(r"\1", _CONTROL_RE.sub("", str(value if value is not None else ""))).replace("\u2014", " - ").strip()


def checked(asked: dict[str, Any], seen: list[str], tickets: Any) -> dict[str, Any]:
    """What to store: clean text, and `tickets` blocks turned into tables by the `tickets(block)` callable."""
    if asked.get("format") not in KINDS:
        raise PlaneError("The format is excel, word or pdf.")
    title, blocks = _clean(asked.get("title"))[:120], []
    given = asked.get("blocks")
    if not title or not isinstance(given, list) or not given or len(given) > MAX_BLOCKS:
        raise PlaneError(f"A file needs a title and 1 to {MAX_BLOCKS} blocks.")
    for block in given:
        kind = block.get("type") if isinstance(block, dict) else None
        if kind in ("heading", "text"):
            if not _clean(block.get("text")):
                raise PlaneError(f"A {kind} block needs text.")
            level = min(3, max(1, int(block.get("level") or 1)))
            blocks.append({"type": kind, "text": _clean(block["text"]), "level": level})
        elif kind in ("bullets", "steps"):
            items = [_clean(item) for item in block.get("items") or [] if _clean(item)]
            if not items:
                raise PlaneError(f"A {kind} block needs items.")
            blocks.append({"type": kind, "items": items})
        elif kind in ("table", "tickets"):
            columns, rows = tickets(block) if kind == "tickets" else (block.get("columns") or [], block.get("rows") or [])
            if not columns or len(columns) > MAX_COLUMNS or len(rows) > MAX_ROWS:
                raise PlaneError(f"A table needs 1 to {MAX_COLUMNS} columns and at most {MAX_ROWS} rows.")
            if any(not isinstance(row, list) or len(row) != len(columns) for row in rows):
                raise PlaneError("Every row needs one cell for each column.")
            cells = [[_clean(cell) for cell in row] for row in rows]
            blocks.append(
                {"type": "table", "heading": _clean(block.get("heading")), "columns": [_clean(c) for c in columns], "rows": cells}
            )
        else:
            raise PlaneError("A block's type is heading, text, bullets, steps, table or tickets.")
    worked_out = _clean(asked.get("worked_out"))
    unknown = [] if worked_out else unknown_figures([{"blocks": blocks}], seen)
    if unknown:
        figures = ", ".join(f"{figure:,.10g}" for figure in unknown[:5])
        raise PlaneError(f"These amounts are not in anything you looked up: {figures}. Correct them, or say in worked_out how you got them.")
    made = {
        "format": asked["format"], "title": title, "subtitle": _clean(asked.get("subtitle")), "worked_out": worked_out, "blocks": blocks,
    }  # fmt: skip
    if len(json.dumps(made).encode()) > MAX_STORED:
        raise PlaneError("That is too much for one file. Split it into two.")
    return made


def file_name(made: dict[str, Any]) -> str:
    # Plain ASCII, as it goes into a header.
    words = re.sub(r"[^A-Za-z0-9 ._-]+", " ", made["title"])
    return f"{' '.join(words.split())[:80].strip(' .') or 'David'}.{KINDS[made['format']][0]}"


def build(made: dict[str, Any]) -> bytes:
    return {"excel": _excel, "word": _word, "pdf": _pdf}[made["format"]](made)


def _read(text: str) -> str:
    """A cell for reading: dates as in the chat."""
    try:
        return format_day(dt.date.fromisoformat(text)) if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else text
    except ValueError:
        return text


def _shares(block: dict[str, Any]) -> list[int]:
    """How wide each column is next to the others: room for its longest text, within reason."""
    return [
        min(45, max(8, len(name), *(len(_read(row[i])) + 2 for row in block["rows"]))) if block["rows"] else 10
        for i, name in enumerate(block["columns"])
    ]


def _is_wide(made: dict[str, Any]) -> bool:
    return any(block["type"] == "table" and len(block["columns"]) > 5 for block in made["blocks"])


def _typed(text: str) -> tuple[Any, str]:
    """A cell's value and number format, so Excel can sort and add up. Anything unclear stays text."""
    if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        try:
            return dt.date.fromisoformat(text), "d mmm yyyy"
        except ValueError:
            return text, "@"
    match = _NUMBER_RE.fullmatch(text)
    if not match or (match[2] and match[5]) or re.match(r"0\d", match[4]) or len(match[4]) > 15:
        return text, "General"
    digits = match[4].replace(",", "")
    number = float(digits) if "." in digits else int(digits)
    number = -number if match[1] or match[3] else number
    places = "." + "0" * len(digits.split(".")[1]) if "." in digits else ""
    if match[5]:
        return number / 100, f"0{places}%"
    # A bare 2027 is more likely a year than a quantity.
    grouped = "#,##0" if "," in match[4] or match[2] or abs(number) >= 10_000 else "0"
    return number, f"{match[2] and '$'}{grouped}{places}"


def _excel(made: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    used: set[str] = set()

    def sheet(name: str) -> Any:
        base = re.sub(r"[\[\]:*?/\\\s]+", " ", name).strip(" '")[:27] or "Table"
        title, number = base, 2
        while title.lower() in used:
            title, number = f"{base} {number}", number + 1
        used.add(title.lower())
        return book.create_sheet(title)

    def put(page: Any, row: int, column: int, value: Any, style: str = "General") -> Any:
        cell = page.cell(row, column, value)
        cell.number_format = style
        if isinstance(value, str):
            cell.data_type = "s"  # text that starts with "=" must stay text, not become a formula
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        return cell

    words = [block for block in made["blocks"] if block["type"] != "table"]
    if words or made["subtitle"] or made["worked_out"]:
        notes, row = sheet("Notes"), 1
        notes.column_dimensions["A"].width = 100
        put(notes, row, 1, made["title"]).font = Font(bold=True, size=16)
        for line in (made["subtitle"], made["worked_out"] and f"Worked out: {made['worked_out']}"):
            if line:
                row += 1
                put(notes, row, 1, line).font = Font(color="616161")
        for block in words:
            row += 1
            if block["type"] == "heading":
                row += 1
                put(notes, row, 1, block["text"]).font = Font(bold=True, size=13)
            elif block["type"] == "text":
                put(notes, row, 1, block["text"].replace("**", ""))
            else:
                for number, item in enumerate(block["items"], 1):
                    mark = "\u2022" if block["type"] == "bullets" else f"{number}."
                    put(notes, row, 1, f"{mark} {item.replace('**', '')}")
                    row += 1
                row -= 1
    for block in made["blocks"]:
        if block["type"] != "table":
            continue
        page = sheet(block["heading"] or made["title"])
        for column, name in enumerate(block["columns"], 1):
            head = put(page, 1, column, name)
            head.font, head.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=HEAD)
            longest = max([len(name) + 3, *(len(line[column - 1]) for line in block["rows"])])
            page.column_dimensions[get_column_letter(column)].width = min(60, max(10, longest + 2))
        for number, line in enumerate(block["rows"], 2):
            for column, text in enumerate(line, 1):
                if text:
                    put(page, number, column, *_typed(text.replace("**", "")))
        page.freeze_panes = "A2"
        page.auto_filter.ref = f"A1:{get_column_letter(len(block['columns']))}{len(block['rows']) + 1}"
    if len(book.sheetnames) > 1 and book.sheetnames[0] == "Notes":
        book.active = 1  # open on the first table
        book["Notes"].sheet_view.tabSelected = False
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _word(made: dict[str, Any]) -> bytes:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    book = Document()
    book.core_properties.title, book.core_properties.author = made["title"], "David"
    book.styles["Normal"].font.name, book.styles["Normal"].font.size = "Calibri", Pt(11)
    page = book.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    if _is_wide(made):
        page.orientation, page.page_width, page.page_height = WD_ORIENT.LANDSCAPE, Cm(29.7), Cm(21)
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Cm(2)
    room = page.page_width - page.left_margin - page.right_margin

    def write(paragraph: Any, text: str, **look: Any) -> None:
        for index, part in enumerate(text.split("**")):
            if part:
                run = paragraph.add_run(part)
                run.bold = bool(index % 2) or look.get("bold", False)
                if "size" in look:
                    run.font.size = Pt(look["size"])
                if "color" in look:
                    run.font.color.rgb = RGBColor.from_string(look["color"])

    def mark(properties: Any, tag: str, **values: str) -> None:
        element = OxmlElement(tag)
        for name, value in values.items():
            element.set(qn(f"w:{name}"), value)
        properties.append(element)

    def table(block: dict[str, Any]) -> None:
        columns, rows = block["columns"], block["rows"]
        grid = book.add_table(rows=1 + len(rows), cols=len(columns))
        grid.style, grid.autofit = "Table Grid", False
        sizes = _shares(block)
        widths = [int(room * size / sum(sizes)) for size in sizes]
        for column, width in zip(grid.columns, widths):
            column.width = width
        # Reading table.cell() one at a time is slow on long tables, so go through the rows.
        for number, line in enumerate(grid.rows):
            mark(line._tr.get_or_add_trPr(), "w:cantSplit")
            if number == 0:
                mark(line._tr.get_or_add_trPr(), "w:tblHeader")
            for cell, width, text in zip(line.cells, widths, columns if number == 0 else rows[number - 1]):
                cell.width = width
                look = {"size": 9.5, "bold": True, "color": "FFFFFF"} if number == 0 else {"size": 9.5}
                write(cell.paragraphs[0], _read(text), **look)
                spacing = cell.paragraphs[0].paragraph_format
                spacing.space_before, spacing.space_after, spacing.line_spacing = Pt(3), Pt(3), 1.0
                if number == 0:
                    mark(cell._tc.get_or_add_tcPr(), "w:shd", val="clear", color="auto", fill=HEAD)
        book.add_paragraph()

    book.add_heading(made["title"], 0)
    if made["subtitle"]:
        write(book.add_paragraph(), made["subtitle"], color="616161")
    for block in made["blocks"]:
        if block["type"] == "heading":
            book.add_heading(block["text"].replace("**", ""), block["level"])
        elif block["type"] == "text":
            write(book.add_paragraph(), block["text"])
        elif block["type"] == "bullets":
            for item in block["items"]:
                write(book.add_paragraph(style="List Bullet"), item)
        elif block["type"] == "steps":
            for number, item in enumerate(block["items"], 1):  # typed numbers, as Word's own would run on between lists
                step = book.add_paragraph()
                step.paragraph_format.left_indent, step.paragraph_format.first_line_indent = Cm(1), Cm(-0.6)
                step.paragraph_format.space_after = Pt(3)
                write(step, f"{number}. {item}")
        else:
            if block["heading"]:
                book.add_heading(block["heading"], 2)
            table(block)
    if made["worked_out"]:
        write(book.add_paragraph(), f"Worked out: {made['worked_out']}", size=9, color="616161")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _pdf(made: dict[str, Any]) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    logging.getLogger("fontTools").setLevel(logging.WARNING)
    has_font = (FONTS / "DejaVuSans.ttf").exists()
    font, purple, grey = "DejaVu" if has_font else "Helvetica", (91, 95, 199), (97, 97, 97)

    def safe(text: str) -> str:
        # Without the bundled font, only Western European letters can be drawn.
        return text if has_font else text.replace("\u2022", "-").encode("latin-1", "replace").decode("latin-1")

    class Report(FPDF):
        def footer(self) -> None:
            self.set_y(-12)
            self.set_font(font, size=8)
            self.set_text_color(*grey)
            self.cell(0, 6, safe(made["title"])[:90])
            self.set_x(self.l_margin)
            self.cell(0, 6, f"Page {self.page_no()} of {{nb}}", align="R")

    book = Report(orientation="L" if _is_wide(made) else "P", format="A4")
    if has_font:
        book.add_font(font, "", str(FONTS / "DejaVuSans.ttf"))
        book.add_font(font, "B", str(FONTS / "DejaVuSans-Bold.ttf"))
    book.set_title(made["title"])
    book.set_author("David")
    book.set_margins(18, 16)
    book.set_auto_page_break(True, 18)
    book.add_page()

    def write(text: str, size: float = 10, color: tuple = (36, 36, 36), bold: bool = False, indent: float = 0, after: float = 2) -> None:
        book.set_text_color(*color)
        left = book.l_margin
        book.set_left_margin(left + indent)
        book.set_x(left + indent)
        for index, part in enumerate(text.split("**")):
            if part:
                book.set_font(font, "B" if bold or index % 2 else "", size)
                book.write(size * 0.52, safe(part))
        book.set_left_margin(left)
        book.ln(size * 0.52 + after)

    def heading(text: str, level: int) -> None:
        size = {1: 14, 2: 12, 3: 10.5}[level]
        if book.will_page_break(30):  # keep a heading with what follows it
            book.add_page()
        book.ln(3)
        write(text.replace("**", ""), size, purple, bold=True, after=1.5)

    def table(block: dict[str, Any]) -> None:
        book.set_font(font, size=8.5)
        book.set_text_color(36, 36, 36)
        book.set_draw_color(209, 209, 209)
        head = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=purple)
        with book.table(col_widths=_shares(block), headings_style=head, line_height=4.6, padding=1.3, text_align="LEFT") as grid:
            for line in [block["columns"], *block["rows"]]:
                row = grid.row()
                for text in line:
                    row.cell(safe(_read(text.replace("**", ""))))
        book.ln(4)

    write(made["title"], 20, purple, bold=True, after=1)
    if made["subtitle"]:
        write(made["subtitle"], 9.5, grey, after=3)
    for block in made["blocks"]:
        if block["type"] == "heading":
            heading(block["text"], block["level"])
        elif block["type"] == "text":
            write(block["text"])
        elif block["type"] == "table":
            if block["heading"]:
                heading(block["heading"], 2)
            table(block)
        else:
            for number, item in enumerate(block["items"], 1):
                mark = "\u2022" if block["type"] == "bullets" else f"{number}."
                write(f"{mark} {item}", indent=4, after=1)
            book.ln(1.5)
    if made["worked_out"]:
        write(f"Worked out: {made['worked_out']}", 8.5, grey)
    return bytes(book.output())
