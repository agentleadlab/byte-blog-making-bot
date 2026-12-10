""""create a new column ARN, and back track the disputes and put the ARN
information of all the agents" (10 Dec 2026)."""

import asyncio
from types import SimpleNamespace

from wilbyte import gsheets, rebuttal as rules_doc
from wilbyte.bot import client, jobs

HEADINGS = ["Name of Disputer", "Date of Transaction", "Amount", "Closer", "Status"]
ROWS = [
    HEADINGS + ["", "Closer"],                                       # the summary beside it, after a gap
    ["Caleb Keys", "9/6/2026", "$879.75", "Arnold Tarpley", "Pending", "", "Arnold Tarpley"],
    ["Caleb Keys", "8/27/2026", "$957.37", "", "Pending"],
    ["Luke Gowan", "11/17/2026", "$776.25", "", "Pending"],
    ["Luke Gowan", "11/17/2026", "$225.00", "", "Pending"],
    ["Wesley Zurschmit", "10/27/2026", "$1,319.62", "", "Pending"],
]
ARN_1, ARN_2, ARN_3, ARN_4 = ("74027566249000000000001", "74027566249000000000002",
                              "74027566249000000000003", "74027566249000000000004")


def _notice(name, amount, arn):
    return rules_doc.Dispute(customer_name=name, amount=amount, arn=arn)


NOTICES = [_notice("Caleb Keys", "$879.75", ARN_1), _notice("caleb keys", "$957.37", ARN_2),
           _notice("Luke Gowan", "$225.00", ARN_3), _notice("Luke Gowan", "$776.25", ARN_4)]


def test_each_row_gets_the_arn_of_its_own_notice():
    got = rules_doc.arns_for_tracker(NOTICES, ROWS, name_at=0, amount_at=2, arn_at=5)
    assert [(number, arn) for number, arn, _who in got] == [(2, ARN_1), (3, ARN_2), (4, ARN_4), (5, ARN_3)]


def test_a_row_with_an_arn_already_is_left_alone():
    rows = [HEADINGS + ["ARN"], ["Caleb Keys", "9/6/2026", "$879.75", "", "Pending", "999"]]
    assert rules_doc.arns_for_tracker(NOTICES, rows, name_at=0, amount_at=2, arn_at=5) == []


def test_an_arn_is_written_as_text():
    assert jobs.as_text(ARN_1) == "'" + ARN_1
    assert jobs.as_text("$879.75") == "$879.75" and jobs.as_text("9/6/2026") == "9/6/2026"


def test_the_arn_heading_is_recognised_and_a_new_row_fills_it():
    headings = HEADINGS + ["ARN"]
    assert rules_doc.column_of(headings, "arn") == 5
    assert rules_doc.column_of(headings, "closer") == 3
    row = rules_doc.row_for_tracker(headings, _notice("Caleb Keys", "$879.75", ARN_1), rules_doc.Gathered(), when=None)
    assert row[5] == ARN_1


def test_the_column_goes_in_without_the_status_dropdown(monkeypatch):
    sent = []
    sheets = gsheets.SheetsClient.__new__(gsheets.SheetsClient)
    monkeypatch.setattr(sheets, "_request", lambda method, path, **kw: sent.append(kw["json"]) or {}, raising=False)
    sheets.insert_column("S", 7, 5, heading_like=4, body_like=0, rows=30)
    asks = sent[0]["requests"]
    assert asks[0]["insertDimension"] == {"range": {"sheetId": 7, "dimension": "COLUMNS", "startIndex": 5,
                                                    "endIndex": 6}, "inheritFromBefore": False}
    assert asks[1]["copyPaste"]["source"]["startColumnIndex"] == 4          # heading looks like Status's
    assert asks[2]["copyPaste"]["source"]["startColumnIndex"] == 0          # cells look like the names'
    assert jobs._letter_at(5) == "F" and jobs._letter_at(26) == "AA"


class Button:
    press = True

    def __init__(self, **kw):
        self.confirmed = False

    async def wait(self):
        self.confirmed = self.press


def _run(monkeypatch, *, press=True):
    monkeypatch.setattr(jobs, "tracker_everything", lambda config: ({"Dec 2026": ROWS}, []))

    async def notices(bot, config):
        return NOTICES, ""

    monkeypatch.setattr(client, "_arn_notices", notices)
    columns, cells = [], []
    monkeypatch.setattr(jobs, "tracker_add_columns", lambda config, adds: (columns.extend(adds) or [t for t, *_ in adds], []))
    monkeypatch.setattr(jobs, "tracker_fill_cells", lambda config, fills: (cells.extend(fills) or len(fills), []))
    monkeypatch.setattr(client.views, "ConfirmView", type("Pressed", (Button,), {"press": press}))
    said = []

    async def send(content=None, **kw):
        said.append(content or "")

    config = SimpleNamespace(discord=SimpleNamespace(approval_timeout_seconds=1))
    asyncio.run(client._fill_arns(None, SimpleNamespace(send=send, requester_id=1), config))
    return said, columns, cells


def test_backtracking_adds_the_column_and_every_arn(monkeypatch):
    said, columns, cells = _run(monkeypatch)
    assert columns == [("Dec 2026", 5, "ARN", len(ROWS) + 50)]
    assert cells == [("Dec 2026", "F2", ARN_1), ("Dec 2026", "F3", ARN_2),
                     ("Dec 2026", "F4", ARN_4), ("Dec 2026", "F5", ARN_3)]
    text = "\n".join(said)
    assert "Adding an ARN column" in text and "**4 ARN(s)**" in text
    assert "Wesley Zurschmit (Dec 2026)" in text                     # no notice with an ARN for him
    assert "Added the ARN column to 1 tab(s), filled **4** ARN(s)." in said[-1]


def test_nothing_changes_without_the_button(monkeypatch):
    _said, columns, cells = _run(monkeypatch, press=False)
    assert columns == [] and cells == []


def test_the_rebuttals_notice_reader_is_not_replaced():
    """The ARN reader once shadowed the rebuttal's own `_dispute_notices`,
    and every rebuttal's "other disputes" step got a tuple instead of texts."""
    import inspect

    assert "most" in inspect.signature(client._dispute_notices).parameters
    assert client._arn_notices is not client._dispute_notices
