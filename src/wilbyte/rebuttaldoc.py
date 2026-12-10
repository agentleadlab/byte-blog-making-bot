"""The rebuttal as a .docx, laid out the way Franklin's own are.

One file, three sections:

    1  portrait   the argument - title, metadata, summary, numbered sections,
                  elements table, conclusion, exhibit list, signature
    2  portrait   exhibits that fit upright - invoices, contracts, payment
                  panels, phone screenshots
    3  landscape  the wide exhibits - the Google Sheets lead files, which are
                  unreadable in portrait

US Letter, 1100 twips top and bottom and 1300 either side: 6.7" of text
upright and 9.2" on its side, which is why a landscape picture is always 9.2"
wide. Every table is 9360 twips (6.5") of fixed columns, so they line up down
the page and don't reflow when a processor converts the file to PDF.

All Arial. Not taste: it is the face that survives being printed, faxed,
scanned and re-rendered by a processor's uploader. Every picture carries a
caption that says what is in it, because the picture is the part that
degrades and the caption is the part that survives.

A .docx rather than a PDF because it is read before it is submitted - a wrong
date or a name spelled two ways is worth catching, and a document you cannot
edit is one that goes out wrong.
"""

from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path

from . import rebuttal

FACE = "Arial"
INK = (0x1A, 0x1A, 0x1A)
SUB = (0x55, 0x55, 0x55)          # subtitle, exhibit sub-lines and sub-labels
QUIET = (0x66, 0x66, 0x66)        # captions
AMBER = (0x7A, 0x4B, 0x00)        # "Document 1 of 2"
WARN = (0xA6, 0x1B, 0x1B)
BORDER = "BBBBBB"

# Agent Lead Lab's green: the title, the headings and their rules, and the
# shaded header row of every table.
HOUSE = (0x1F, 0x4E, 0x3D)
HOUSE_HEX = "1F4E3D"
TINT = "DCEFE6"

# The page, in twips (1440 to the inch).
PAGE_SHORT, PAGE_LONG = 12240, 15840
MARGIN_TB, MARGIN_LR = 1100, 1300
TABLE_TWIPS = 9360

# Pictures, in inches: (width, tallest it may be). Inside the 6.7" and 9.2"
# of text width; a tall phone screenshot is scaled down rather than spilling
# onto a second page.
UPRIGHT = (6.5, 8.0)
SIDEWAYS = (9.2, 5.2)

# Fixed column widths in twips, each set adding up to TABLE_TWIPS.
LABEL_VALUE = (3100, 6260)
COMPARE = (3000, 6360)
TRANSCRIPT = (1900, 7460)
PAYMENTS = (2000, 1500, 2800, 3060)
NUMBERED = (700, 8660)
THREE = (2400, 2400, 4560)
EXHIBIT_LIST = (1400, 7960)

# What each exhibit's pictures are captioned when the reading didn't give one.
CAPTIONS = {
    "contract": "Signed agreement",
    "invoice": "Invoice, marked paid",
    "payment": "Payment authorization record",
    "texts": "Message from the cardholder",
    "discord": "Support channel",
    "sheet": "Delivered lead sheet",
    "sale": "Posted sale from the delivered leads",
    "other": "Supporting document",
}

# The kinds that are wide - a spreadsheet capture - and go in the landscape
# section at the back.
WIDE = ("sheet",)

_BOLD = re.compile(r"\*\*(.+?)\*\*")
# **bold**, {{italic}} and [[highlight]] - the builder's shorthand.
_MARKS = re.compile(r"\*\*(.+?)\*\*|\{\{(.+?)\}\}|\[\[(.+?)\]\]")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*")
_BULLET = re.compile(r"^\s{0,3}[-*•]\s+")
_NUMBERED = re.compile(r"^\s{0,3}\d+[.)]\s+")
# The labels the writing is asked for. Markers rather than shapes: a heading
# guessed from "a numbered line with no full stop" rendered every argument as
# a bullet the day the writing came back with full stops.
_ARGUMENT = re.compile(r"^\s{0,3}ARGUMENT\s*[:.\-—]\s*(.+?)\s*$", re.IGNORECASE)
_TABLE = re.compile(r"^\s{0,3}TABLE\s*[:.]\s*(.+?)\s*$", re.IGNORECASE)
_ELEMENTS = re.compile(r"^\s{0,3}ELEMENTS\s*[:.]?\s*(.*?)\s*$", re.IGNORECASE)
_QUOTE = re.compile(r"^\s{0,3}QUOTE\s*[:.]\s*(.+?)\s*$", re.IGNORECASE)
_SECTION = re.compile(
    r"^\s{0,3}(SUMMARY|CONCLUSION|TIMELINE|BACKGROUND)\s*[:.]?\s*$", re.IGNORECASE
)
_INVOICE_NO = re.compile(r"\bInvoice\s*#\s*([A-Z0-9][A-Z0-9-]{2,})|\b(INV-\d{3,})\b", re.IGNORECASE)


class DocError(RuntimeError):
    """python-docx isn't installed, or the file could not be written."""


def _docx():
    try:
        import docx  # noqa: F401
    except ImportError as exc:  # pragma: no cover - depends on the machine
        raise DocError(
            "Building a .docx needs python-docx. On the Mac:\n"
            "`cd ~/Desktop/byte-blog-making-bot && "
            ".venv/bin/pip install python-docx`"
        ) from exc
    return docx


def build(
    dispute: rebuttal.Dispute,
    written: dict,
    found: rebuttal.Gathered,
    exhibits: list,
    *,
    into: Path,
) -> Path:
    """Write the file and return where it went."""
    docx = _docx()
    doc = docx.Document()
    _set_up(doc)
    companions = list(getattr(found, "companions", None) or [])

    # Section 1: the argument.
    _title(doc, dispute, companions)
    _facts(doc, dispute, found, companions)
    holes = rebuttal.what_is_missing(found, exhibits, dispute)
    if holes:
        _holes(doc, holes)

    body = str(written.get("body") or written.get("summary") or "").strip()
    messages = str(written.get("messages") or "").strip()
    opening, arguments = _split_at_first_argument(body)
    counted = [0]
    if opening:
        _prose(doc, opening, counted, dispute)
    if messages:
        _heading(doc, "The Cardholder's Own Words")
        _message_table(doc, messages)
    if arguments:
        _prose(doc, arguments, counted, dispute)
    if not body:
        waited = rebuttal.waited_line(dispute)
        if waited:
            _prose(doc, waited, counted, dispute)

    if found.timeline:
        _heading(doc, "Timeline")
        for when, what in found.timeline:
            line = _para(doc, style="List Bullet")
            _ink(line.add_run(f"{when}   "), bold=True)
            _ink(line.add_run(what))

    groups = rebuttal.exhibit_groups(exhibits)
    if groups:
        _exhibit_list(doc, groups)
    _signature(doc, dispute)

    # Sections 2 and 3: the evidence, upright then sideways.
    upright = [one for one in groups if one[2][0].kind not in WIDE]
    sideways = [one for one in groups if one[2][0].kind in WIDE]
    if upright:
        _new_section(doc, landscape=False)
        _exhibits(doc, upright, landscape=False)
    if sideways:
        _new_section(doc, landscape=True)
        _exhibits(doc, sideways, landscape=True)

    into.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(into))
    return into


# ------------------------------------------------------------------ the page


def _page(section, *, landscape: bool) -> None:
    from docx.enum.section import WD_ORIENT
    from docx.shared import Twips

    section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
    section.page_width = Twips(PAGE_LONG if landscape else PAGE_SHORT)
    section.page_height = Twips(PAGE_SHORT if landscape else PAGE_LONG)
    section.top_margin = section.bottom_margin = Twips(MARGIN_TB)
    section.left_margin = section.right_margin = Twips(MARGIN_LR)


def _new_section(doc, *, landscape: bool) -> None:
    from docx.enum.section import WD_SECTION

    _page(doc.add_section(WD_SECTION.NEW_PAGE), landscape=landscape)


def _set_up(doc) -> None:
    """Arial throughout, 10.5pt body with 7pt after and 1.15 lines, US Letter
    portrait for the first section."""
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    normal = doc.styles["Normal"]
    normal.font.name = FACE
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FACE)
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(*INK)
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.15

    for name in ("List Bullet", "List Number"):
        try:
            style = doc.styles[name]
        except KeyError:  # pragma: no cover - depends on the template
            continue
        style.font.name = FACE
        style.font.size = Pt(10.5)
        style.font.color.rgb = RGBColor(*INK)
        style.paragraph_format.space_after = Pt(3)

    for level in (1, 2):
        try:
            style = doc.styles[f"Heading {level}"]
        except KeyError:  # pragma: no cover - depends on the template
            continue
        style.font.name = FACE
        style.font.color.rgb = RGBColor(*HOUSE)
        style.font.bold = True
        style.font.size = Pt(12)

    for section in doc.sections:
        _page(section, landscape=False)


def _para(doc, *, style=None, before=None, after=None, keep_next=False, page_break=False, align=None):
    from docx.shared import Pt

    line = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    look = line.paragraph_format
    if before is not None:
        look.space_before = Pt(before)
    if after is not None:
        look.space_after = Pt(after)
    if keep_next:
        look.keep_with_next = True
    if page_break:
        look.page_break_before = True
    if align is not None:
        line.alignment = align
    return line


def _ink(run, *, size: float = 10.5, bold=False, italic=False, colour=INK, highlight=False) -> None:
    from docx.enum.text import WD_COLOR_INDEX
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    run.font.name = FACE
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FACE)
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor(*colour)
    run.bold = bold
    run.italic = italic
    if highlight:
        run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _rule(paragraph, colour: str = HOUSE_HEX, *, eighths: int = 6) -> None:
    """A rule under a paragraph - 6 eighths of a point is 0.75pt."""
    _border(paragraph, "bottom", colour, eighths, space=4)


def _border(paragraph, edge: str, colour: str, eighths: int, *, space: int) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    marks = paragraph._p.get_or_add_pPr()
    borders = marks.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        marks.append(borders)
    one = OxmlElement(f"w:{edge}")
    one.set(qn("w:val"), "single")
    one.set(qn("w:sz"), str(eighths))
    one.set(qn("w:space"), str(space))
    one.set(qn("w:color"), colour)
    borders.append(one)


# ------------------------------------------------------------------ section 1


def _title(doc, dispute, companions) -> None:
    title = _para(doc, after=2)
    _ink(title.add_run("CHARGEBACK REBUTTAL / REPRESENTMENT"), size=15, bold=True, colour=HOUSE)
    under = _para(doc, after=4 if companions else 10)
    _ink(under.add_run(subtitle(dispute)), size=11, colour=SUB)
    if companions:
        note = _para(doc, after=10)
        _ink(note.add_run(cross_reference(companions)), size=9.5, italic=True, colour=AMBER)


def subtitle(dispute) -> str:
    """The reason code spelled out in words, not just its number: it tells the
    analyst what the merchant thinks it has to prove."""
    named = rebuttal.what_the_code_means(dispute.code)
    if named:
        return f"{dispute.dba} — Response to Reason Code {dispute.code}, {named[0]}"
    return f"{dispute.dba} — Response to Cardholder Dispute"


def cross_reference(companions) -> str:
    """"Document 1 of 2" when the same cardholder has another dispute open."""
    arns = [one.arn for one in companions if one.arn]
    total = len(companions) + 1
    said = f"Document 1 of {total}. The same cardholder has {len(companions)} other dispute(s) open"
    if arns:
        said += " — ARN " + ", ".join(arns)
    return said + "; each is answered in its own document."


def facts(dispute, found, companions) -> list[tuple[str, str]]:
    """The metadata table: what the analyst needs to match this document to
    their case file in five seconds. The companion dispute last, by ARN."""
    rows = rebuttal.header(dispute, found)
    order = order_reference(found)
    if order:
        at = next((n for n, (label, _v) in enumerate(rows) if label == "Amount"), len(rows) - 1) + 1
        rows.insert(at, ("Order Reference", order))
    for one in companions:
        bits = [f"ARN {one.arn}" if one.arn else "", one.amount or "",
                rebuttal.spelled(one.transaction_date) if one.transaction_date else "",
                f"reason code {one.code}" if one.code else ""]
        rows.append(("Companion Dispute", ", ".join(bit for bit in bits if bit)))
    return rows


def order_reference(found) -> str:
    """The invoice number, off what Payra or the invoice said."""
    said = str(getattr(found, "invoice", "") or "")
    hit = _INVOICE_NO.search(said)
    if not hit:
        return ""
    number = hit.group(1) or hit.group(2)
    return number if number.upper().startswith("INV") else f"Invoice #{number}"


def _facts(doc, dispute, found, companions) -> None:
    rows = facts(dispute, found, companions)
    if rows:
        _table(doc, None, [[label, str(value)] for label, value in rows], LABEL_VALUE, label_column=True)


def _holes(doc, holes) -> None:
    """What is still needed, at the top where somebody reads it - and saying
    on the page to delete it is what makes sure it is."""
    line = _para(doc, before=10, after=4)
    _ink(line.add_run("BEFORE YOU SEND THIS — still needed"), size=11, bold=True, colour=WARN)
    for hole in holes:
        _ink(_para(doc, style="List Bullet").add_run(hole), size=9.5, colour=WARN)
    note = _para(doc, after=12)
    _ink(note.add_run("Delete this whole section before submitting."), size=9, italic=True, colour=WARN)
    _rule(note, "BFBFBF")


def _heading(doc, text) -> None:
    """A real Word heading: 12pt bold green, a 0.75pt green rule under it,
    14pt before and 6pt after, kept with what follows."""
    line = _para(doc, style="Heading 1", before=14, after=6, keep_next=True)
    for run in list(line.runs):
        run.text = ""
    _ink(line.add_run(text), size=12, bold=True, colour=HOUSE)
    _rule(line)


def _split_at_first_argument(body: str) -> tuple[str, str]:
    """(the summary, everything from the first argument on), so the
    cardholder's own words can go between them. Nothing is dropped."""
    lines = str(body or "").splitlines()
    for number, line in enumerate(lines):
        if _ARGUMENT.match(line):
            return "\n".join(lines[:number]).strip(), "\n".join(lines[number:]).strip()
    return str(body or "").strip(), ""


def _prose(doc, text, numbered, dispute) -> None:
    """The writing, as headings, paragraphs, tables, a pull quote and the
    elements table - never as markup."""
    lines = str(text or "").split("\n")
    at = 0
    while at < len(lines):
        line = lines[at].rstrip()
        at += 1
        if not line.strip():
            continue
        gridded = _TABLE.match(line)
        if gridded:
            head = _cells(gridded.group(1))
            rows = []
            while at < len(lines) and "|" in lines[at]:
                rows.append(_cells(lines[at]))
                at += 1
            _grid(doc, head, rows)
            continue
        elements = _ELEMENTS.match(line)
        if elements:
            rows = []
            while at < len(lines) and (not lines[at].strip() or "|" in lines[at]):
                if lines[at].strip():
                    rows.append(_cells(lines[at])[:2])
                at += 1
            _elements(doc, rows, numbered, dispute)
            continue
        quoted = _QUOTE.match(line)
        if quoted:
            _pull_quote(doc, quoted.group(1))
            continue
        if _HEADING.match(line):
            bare = _HEADING.sub("", line).strip().strip("*")
            if bare:
                small = _para(doc, before=8, after=2, keep_next=True)
                _ink(small.add_run(bare), bold=True)
            continue
        section = _SECTION.match(line)
        if section:
            _heading(doc, section.group(1).title())
            continue
        argued = _ARGUMENT.match(line)
        if argued:
            numbered[0] += 1
            _heading(doc, f"{numbered[0]}.  {argued.group(1).strip().rstrip('.')}")
            continue
        if _BULLET.match(line):
            _runs(_para(doc, style="List Bullet"), _BULLET.sub("", line))
            continue
        if _NUMBERED.match(line):
            _runs(_para(doc, style="List Number"), _NUMBERED.sub("", line))
            continue
        _runs(_para(doc), line.strip())


def _elements(doc, rows, numbered, dispute) -> None:
    """The analyst's checklist: what the reason code requires, beside what
    the record shows. The part they copy into their decision notes."""
    rows = [row + [""] * (2 - len(row)) for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return
    numbered[0] += 1
    code = dispute.code
    _heading(doc, f"{numbered[0]}.  Elements of Reason Code {code}" if code else f"{numbered[0]}.  Elements of the Dispute")
    head = [f"What Reason Code {code} requires" if code else "What the dispute requires", "What the record shows"]
    _table(doc, head, rows, COMPARE)


def _pull_quote(doc, said) -> None:
    """The single sentence that decides the case: italic, indented 0.26", a
    1.5pt green bar down its left."""
    from docx.shared import Inches

    said = said.strip().strip("\"“”")
    line = _para(doc, before=6, after=10)
    line.paragraph_format.left_indent = Inches(0.26)
    _border(line, "left", HOUSE_HEX, 12, space=8)
    _runs(line, f"“{said}”", italic=True)


def _cells(line: str) -> list[str]:
    """One table row, split on the pipes, with its markup taken off."""
    return [
        _MARKS.sub(lambda m: m.group(1) or m.group(2) or m.group(3), part).strip()
        for part in str(line or "").strip().strip("|").split("|")
    ]


def _column_widths(head, rows, wide: int) -> list[int] | None:
    """Fixed widths in twips, adding up to TABLE_TWIPS. A "# | Fact" table
    gets a narrow first column rather than a label's width of white space."""
    if wide < 1:
        return None
    longest = max((len(one[0]) for one in [head, *rows] if one), default=0)
    if wide == 2:
        return list(NUMBERED if longest <= 4 else COMPARE)
    if wide == 3:
        return list(THREE)
    if wide == 4:
        return list(PAYMENTS)
    each = TABLE_TWIPS // wide
    return [each] * (wide - 1) + [TABLE_TWIPS - each * (wide - 1)]


def _grid(doc, head, rows) -> None:
    """A table the writing asked for, with a shaded header row."""
    wide = max([len(head)] + [len(one) for one in rows]) if head else 0
    if wide < 2 or not rows:
        return
    _table(doc, head, rows, _column_widths(head, rows, wide))


def _message_table(doc, messages) -> None:
    """The messages that decide it: a narrow column for who and when, and a
    wide one for what they said."""
    rows = []
    for line in messages.splitlines():
        parts = [part.strip() for part in line.split("|")]
        if len(parts) >= 3 and any(parts):
            when, who, what = parts[:3]
            rows.append([f"{who}\n{when}".strip(), what])
    if rows:
        _table(doc, ["Who / When", "What was said"], rows, TRANSCRIPT)


def _table(doc, head, rows, widths, *, label_column: bool = False) -> None:
    """Every table the same way: fixed DXA widths adding up to 6.5", a 0.5pt
    light grey border on every edge, 0.05" by 0.08" of padding, 10.5pt text,
    and - where there is one - a bold header row shaded pale green."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Twips

    wide = len(widths)
    table = doc.add_table(rows=0, cols=wide)
    table.autofit = False
    marks = table._tbl.tblPr

    def element(name, **attrs):
        one = OxmlElement(name)
        for key, value in attrs.items():
            one.set(qn(f"w:{key}"), str(value))
        return one

    for old in marks.findall(qn("w:tblW")) + marks.findall(qn("w:tblLayout")):
        marks.remove(old)
    marks.append(element("w:tblW", w=sum(widths), type="dxa"))
    marks.append(element("w:tblLayout", type="fixed"))
    borders = element("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(element(f"w:{edge}", val="single", sz=4, space=0, color=BORDER))
    marks.append(borders)
    margins = element("w:tblCellMar")
    for edge, twips in (("top", 72), ("bottom", 72), ("left", 115), ("right", 115)):
        margins.append(element(f"w:{edge}", w=twips, type="dxa"))
    marks.append(margins)
    grid = table._tbl.tblGrid
    for column, twips in zip(grid.findall(qn("w:gridCol")), widths):
        column.set(qn("w:w"), str(twips))

    def write(said, *, header: bool):
        cells = table.add_row().cells
        for at, (cell, text) in enumerate(zip(cells, list(said) + [""] * wide)):
            cell.width = Twips(widths[at])
            if header:
                _fill(cell, TINT)
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = 0
            paragraph.paragraph_format.line_spacing = 1.0
            bits = str(text).split("\n")
            for number, bit in enumerate(bits):
                if number:
                    paragraph.add_run().add_break()
                if header or (label_column and at == 0):
                    _ink(paragraph.add_run(_plain(bit)), bold=True)
                else:
                    _runs(paragraph, bit)
        if header:
            row_marks = table.rows[-1]._tr.get_or_add_trPr()
            row_marks.append(element("w:tblHeader"))

    if head:
        write(head, header=True)
    for one in rows:
        write(one, header=False)
    _para(doc, after=4)


def _fill(cell, colour: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    shade = OxmlElement("w:shd")
    shade.set(qn("w:val"), "clear")
    shade.set(qn("w:color"), "auto")
    shade.set(qn("w:fill"), colour)
    cell._tc.get_or_add_tcPr().append(shade)


def _plain(text: str) -> str:
    return _MARKS.sub(lambda m: m.group(1) or m.group(2) or m.group(3), str(text or ""))


def _runs(paragraph, text, *, italic: bool = False) -> None:
    """One paragraph's text, with **bold**, {{italic}} and [[highlight]] set
    rather than printed."""
    where = 0
    text = str(text or "")
    for found in _MARKS.finditer(text):
        if found.start() > where:
            _ink(paragraph.add_run(text[where:found.start()]), italic=italic)
        bold, slanted, marked = found.groups()
        _ink(paragraph.add_run(bold or slanted or marked), bold=bool(bold),
             italic=italic or bool(slanted), highlight=bool(marked))
        where = found.end()
    if where < len(text):
        _ink(paragraph.add_run(text[where:]), italic=italic)


def _exhibit_list(doc, groups) -> None:
    """Letter to description, so the analyst knows what they're holding
    before they turn the page."""
    _heading(doc, "Exhibits")
    rows = []
    for letter, what, group in groups:
        about = group[0].caption if len(group) == 1 and group[0].caption else (
            f"{len(group)} screenshots" if len(group) > 1 else "")
        where = " (landscape, at the back)" if group[0].kind in WIDE else ""
        rows.append([f"Exhibit {letter}", f"**{what}**{where}" + (f"\n{about}" if about else "")])
    _table(doc, ["Exhibit", "Description"], rows, EXHIBIT_LIST)


def _signature(doc, dispute) -> None:
    """Kept together, so "Submitted by:" never sits alone at the foot of a page."""
    _ink(_para(doc, before=18, after=2, keep_next=True).add_run("Submitted by:"), bold=True)
    _ink(_para(doc, after=0, keep_next=True).add_run(dispute.dba.title() if dispute.dba.isupper() else dispute.dba))
    _ink(_para(doc, after=0).add_run(f"{date.today():%B} {date.today().day}, {date.today().year}"), colour=SUB)


# ------------------------------------------------------------ sections 2 & 3


def _exhibits(doc, groups, *, landscape: bool) -> None:
    """One exhibit to a page: heading, sub-line, picture, caption. The first
    in a section doesn't break, or it would leave a blank page behind it."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    for at, (letter, what, group) in enumerate(groups):
        head = _para(doc, after=2, keep_next=True, page_break=at > 0)
        _ink(head.add_run(f"Exhibit {letter} — {what}"), size=14, bold=True, colour=HOUSE)
        about = _para(doc, after=8, keep_next=True)
        _ink(about.add_run(_about(group)), size=9.5, colour=SUB)
        _rule(about)

        for number, one in enumerate(group):
            if one.of > 1:
                label = _para(doc, after=4, keep_next=True, page_break=number > 0)
                _ink(label.add_run(f"Exhibit {letter} – screenshot {one.number} of {one.of}"),
                     size=9, bold=True, colour=SUB)
            if one.is_pdf():
                _the_file(doc, one)
            else:
                _picture(doc, one, landscape=landscape, align=WD_ALIGN_PARAGRAPH.CENTER)


def fitted(data: bytes, *, landscape: bool) -> float:
    """The width in inches a picture goes in at: the full width, unless that
    makes it taller than the page allows - then narrower, keeping its shape."""
    wide, tallest = SIDEWAYS if landscape else UPRIGHT
    try:
        from docx.image.image import Image

        shape = Image.from_blob(data)
        across, down = shape.px_width, shape.px_height
    except Exception:
        return wide
    if not across or not down:
        return wide
    return round(min(wide, tallest * across / down), 2)


def _picture(doc, exhibit, *, landscape: bool, align) -> None:
    """bimg (bordered, it is itself a document) upright; pimg (no border,
    centred) for the wide spreadsheet captures. A caption under each that
    transcribes what it says, in 8.5pt italic grey - the part that survives
    when the picture doesn't."""
    from docx.shared import Inches, Pt

    holder = _para(doc, before=6, after=2, keep_next=True, align=align)
    try:
        shape = holder.add_run().add_picture(io.BytesIO(exhibit.data),
                                             width=Inches(fitted(exhibit.data, landscape=landscape)))
    except Exception:
        _ink(holder.add_run(f"[couldn't embed {exhibit.name} — attach it by hand]"),
             size=9, italic=True, colour=WARN)
        return
    if not landscape:
        _outline(shape)

    caption = _para(doc, after=8, align=align)
    _ink(caption.add_run(exhibit.caption or CAPTIONS.get(exhibit.kind, CAPTIONS["other"])),
         size=8.5, italic=True, colour=QUIET)
    lines = [row.strip() for row in str(exhibit.transcript or "").splitlines() if row.strip()]
    if lines:
        said = _para(doc, after=10)
        said.paragraph_format.line_spacing = 1.0
        said.paragraph_format.left_indent = Inches(0.2)
        said.paragraph_format.space_before = Pt(2)
        for number, row in enumerate(lines):
            run = said.add_run(row)
            _ink(run, size=8.5, italic=True, colour=QUIET)
            if number < len(lines) - 1:
                run.add_break()


def _outline(shape) -> None:
    """A thin grey border round a picture, so it reads as an exhibit."""
    from docx.oxml import OxmlElement

    try:
        properties = shape._inline.graphic.graphicData.pic.spPr
    except AttributeError:  # pragma: no cover - python-docx internals
        return
    line = OxmlElement("a:ln")
    line.set("w", "9525")                                   # 0.75pt
    fill = OxmlElement("a:solidFill")
    colour = OxmlElement("a:srgbClr")
    colour.set("val", BORDER)
    fill.append(colour)
    line.append(fill)
    properties.append(line)


def _about(group) -> str:
    """The grey line under an exhibit's heading: what it is, without
    repeating the caption that sits under the picture itself."""
    if len(group) == 1:
        one = group[0]
        if one.is_pdf():
            return "Submitted alongside this document."
        return "Reproduced in full, with what it shows transcribed beneath it."
    return f"{len(group)} screenshots, in the order they happened, each with what it shows beneath it."


def _the_file(doc, exhibit) -> None:
    """A PDF exhibit: named, described, and submitted beside the rebuttal -
    a six-page agreement flattened into a screenshot is one nobody can read."""
    _ink(_para(doc, after=3).add_run(f"Submitted as a separate file: {exhibit.name}"), size=10, bold=True)
    if exhibit.text:
        said = " ".join(exhibit.text.split())
        _ink(_para(doc, after=6).add_run(said[:900] + ("…" if len(said) > 900 else "")),
             size=8.5, italic=True, colour=QUIET)
