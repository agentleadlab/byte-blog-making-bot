"""The rebuttal laid out the way Franklin's are (10 Dec 2026): three sections,
US Letter, Arial, fixed 6.5" tables, the summary's opening facts by reason
code, the elements table, the pull quote and the exhibit list."""

import struct
import zlib
from pathlib import Path

import docx
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn

from wilbyte import rebuttal as r, rebuttaldoc as rd


def _png(wide, tall):
    raw = b"".join(b"\x00" + b"\xc8\xdc\xd2" * wide for _ in range(tall))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, tall, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


DISPUTE = ("Customer Name: Madison McGill\nCustomer Email: mcgillmadison63@gmail.com\n"
           "Dispute Amount: $1,583.55\nTransaction Date: 10/12/2026\nDispute Date: 11/20/2026\n"
           "ARN: 74027566249000000000001\nMID: 123456789\nCard: XXXX-4421\nReason Code: 53")
BODY = """SUMMARY:
**The cardholder closed a sale from the leads.** On October 20 the sale was posted (Exhibit A).

ARGUMENT: The cardholder closed a sale from these leads (Exhibit A)
The cardholder wrote {{got the leads, thanks}} and [[check this]].
QUOTE: got the leads, thanks

ELEMENTS:
Not as described | 50 leads delivered as ordered (Exhibit C)
Attempted to resolve | No complaint on record (Exhibit A)

CONCLUSION:
We ask that this be resolved in the merchant's favor and the $1,583.55 restored."""


def _built(tmp_path, *, companions=()):
    dispute = r.read_facts(DISPUTE)
    found = r.Gathered(invoice="Invoice #19748: $1,583.55", companions=list(companions))
    exhibits = r.letter_them([
        r.Exhibit(name="sheet.png", data=_png(1800, 600), kind="sheet", caption="Lead sheet"),
        r.Exhibit(name="phone.png", data=_png(300, 900), kind="texts", caption="Text, Oct 14"),
        r.Exhibit(name="invoice.png", data=_png(800, 1000), kind="invoice", caption="Invoice INV-19748"),
    ])
    where = tmp_path / "r.docx"
    rd.build(dispute, {"body": BODY, "messages": "Oct 14 | Cardholder | got the leads"}, found, exhibits, into=where)
    return docx.Document(str(where)), exhibits


def test_three_sections_upright_upright_sideways_on_us_letter(tmp_path):
    made, _ = _built(tmp_path)
    sections = made.sections
    assert [one.orientation for one in sections] == [WD_ORIENT.PORTRAIT, WD_ORIENT.PORTRAIT, WD_ORIENT.LANDSCAPE]
    first, last = sections[0], sections[2]
    assert (first.page_width.twips, first.page_height.twips) == (12240, 15840)
    assert (last.page_width.twips, last.page_height.twips) == (15840, 12240)
    for one in sections:
        assert (one.top_margin.twips, one.bottom_margin.twips) == (1100, 1100)
        assert (one.left_margin.twips, one.right_margin.twips) == (1300, 1300)


def test_the_sheets_are_lettered_last_and_go_sideways(tmp_path):
    made, exhibits = _built(tmp_path)
    assert [(one.letter, one.kind) for one in exhibits] == [("A", "texts"), ("B", "invoice"), ("C", "sheet")]
    widths = [round(one.width.inches, 2) for one in made.inline_shapes]
    assert widths[-1] == 9.2                                      # the sheet, full width on its side
    assert max(one.height.inches for one in made.inline_shapes) <= 8.01


def test_arial_and_the_sizes(tmp_path):
    made, _ = _built(tmp_path)
    title = made.paragraphs[0].runs[0]
    assert (title.font.name, title.font.size.pt, title.bold, str(title.font.color.rgb)) == ("Arial", 15, True, "1F4E3D")
    subtitle = made.paragraphs[1].runs[0]
    assert subtitle.font.size.pt == 11 and str(subtitle.font.color.rgb) == "555555"
    assert made.paragraphs[1].text.endswith("Response to Reason Code 53, Defective / Not as Described")
    assert all(run.font.name == "Arial" for p in made.paragraphs for run in p.runs if run.text.strip())


def test_every_table_is_fixed_at_six_and_a_half_inches(tmp_path):
    made, _ = _built(tmp_path)
    for table in made.tables:
        widths = [int(one.get(qn("w:w"))) for one in table._tbl.tblGrid.findall(qn("w:gridCol"))]
        assert sum(widths) == 9360
        assert table._tbl.tblPr.find(qn("w:tblLayout")).get(qn("w:type")) == "fixed"
        edge = table._tbl.tblPr.find(qn("w:tblBorders")).find(qn("w:top"))
        assert (edge.get(qn("w:sz")), edge.get(qn("w:color"))) == ("4", "BBBBBB")


def test_the_metadata_table_has_no_shaded_header_and_names_the_order(tmp_path):
    made, _ = _built(tmp_path)
    facts = made.tables[0]
    rows = [[cell.text for cell in row.cells] for row in facts.rows]
    assert ["Order Reference", "Invoice #19748"] in rows
    assert facts.rows[0].cells[0]._tc.tcPr.find(qn("w:shd")) is None


def test_a_companion_dispute_is_cross_referenced_by_arn(tmp_path):
    other = r.Dispute(customer_name="Madison McGill", amount="$507.15", arn="74027566249000000000009")
    made, _ = _built(tmp_path, companions=[other])
    note = made.paragraphs[2]
    assert note.text.startswith("Document 1 of 2") and "74027566249000000000009" in note.text
    assert note.runs[0].italic and str(note.runs[0].font.color.rgb) == "7A4B00"
    last = [cell.text for cell in made.tables[0].rows[-1].cells]
    assert last[0] == "Companion Dispute" and "74027566249000000000009" in last[1]


def test_elements_quote_and_markup(tmp_path):
    made, _ = _built(tmp_path)
    heads = [[cell.text for cell in t.rows[0].cells] for t in made.tables]
    assert ["What Reason Code 53 requires", "What the record shows"] in heads
    assert any(p.text == "2.  Elements of Reason Code 53" for p in made.paragraphs)
    quote = next(p for p in made.paragraphs if p.text == "“got the leads, thanks”")
    assert quote.runs[0].italic and quote._p.pPr.find(qn("w:pBdr")).find(qn("w:left")) is not None
    said = next(p for p in made.paragraphs if p.text.startswith("The cardholder wrote"))
    italic = next(run for run in said.runs if run.text == "got the leads, thanks")
    marked = next(run for run in said.runs if run.text == "check this")
    assert italic.italic and marked.font.highlight_color is not None
    assert "{{" not in said.text and "[[" not in said.text


def test_exhibits_start_clean_and_the_signature_stays_together(tmp_path):
    made, _ = _built(tmp_path)
    heads = [p for p in made.paragraphs if p.text.startswith("Exhibit ") and " — " in p.text]
    # A in section 2 doesn't break (first there), B does; C is first in section 3.
    assert [bool(p.paragraph_format.page_break_before) for p in heads] == [False, True, False]
    signed = next(p for p in made.paragraphs if p.text == "Submitted by:")
    assert signed.paragraph_format.keep_with_next
    assert any(p.text == "Exhibits" for p in made.paragraphs)


def test_the_summary_opens_with_the_strongest_fact_for_the_code():
    for code, opens in (("53", "a sale the cardholder closed"), ("37", "AVS match"),
                        ("13.1", "editor access"), ("8002", "no refunds or credits"),
                        ("7030", "no reference number")):
        asked = r.writing_prompt(r.read_facts(f"Customer Name: X\nDispute Amount: $1\nReason Code: {code}"),
                                 r.Gathered(), [])
        assert opens in asked, code
    asked = r.writing_prompt(r.read_facts(DISPUTE), r.Gathered(), [])
    for label in ("SUMMARY:", "ARGUMENT:", "QUOTE:", "ELEMENTS:", "CONCLUSION:", "Four to six paragraphs",
                  "resolved in the merchant's favor and the $1,583.55 restored", "written statement"):
        assert label in asked, label


def test_the_elements_table_is_not_taken_for_key_messages():
    from wilbyte.bot import jobs

    written = jobs._split_written("SUMMARY:\nx\n\nKEY MESSAGES:\nOct 1 | Cardholder | hi\n\n"
                                  "ELEMENTS:\na | b\n\nCONCLUSION:\nend")
    assert written["messages"] == "Oct 1 | Cardholder | hi"
    assert "ELEMENTS:\na | b" in written["body"]
