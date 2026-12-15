""""can ryte add the closer here on the tracker" - the closer is who made the
invoice in Payra, double-checked against the win in #sales (10 Dec 2026)."""

import asyncio
from types import SimpleNamespace

from wilbyte import payraapi, rebuttal as rules_doc
from wilbyte.bot import client, jobs

HEADINGS = ["Name of Disputer", "Date of Transaction", "Amount", "Closer", "Status"]
TRACKER = {"Dec 2026": [
    HEADINGS,
    ["Drew Johnson", "9/21/2026", "$1,293.75", "Arnold Tarpley", "Pending"],
    ["Madison McGill", "10/12/2026", "$1,583.55", "", "Pending"],
    ["Luke Gowan", "11/17/2026", "$776.25", "", "Pending"],
]}


def test_who_made_it_in_payra():
    assert payraapi.made_by({"created_by": {"first_name": "Arnold", "last_name": "Tarpley"}}) == "Arnold Tarpley"
    assert payraapi.made_by({"user": "Santiago Villegas"}) == "Santiago Villegas"
    assert payraapi.made_by({"customer": {"created_by_name": "Austin Macadam"}}) == "Austin Macadam"
    # An id or an email is not a name.
    assert payraapi.made_by({"created_by": "64f0c2a9e1", "owner": "a@b.com"}) == ""


def test_the_tracker_row_has_a_closer():
    one = rules_doc.Dispute(customer_name="Madison McGill", amount="$1,583.55", transaction_date="10/12/2026")
    row = rules_doc.row_for_tracker(HEADINGS, one, rules_doc.Gathered(closer="Arnold Tarpley"), when=None)
    assert row[0] == "Madison McGill" and row[3] == "Arnold Tarpley"


def test_sales_double_check():
    wins = [{"email": "mcgillmadison63@gmail.com", "name": "Madison McGill", "tagged": ["Arnold T", "arnold.t"], "url": ""},
            {"email": "", "name": "Luke Gowan", "tagged": ["Santiago Villegas"], "url": ""}]
    assert client.closer_check("Arnold Tarpley", "Madison McGill", "", wins) == "✅ #sales agrees"
    assert "Santiago Villegas" in client.closer_check("Arnold Tarpley", "Luke Gowan", "", wins)
    assert client.closer_check("Arnold Tarpley", "Nobody Here", "", wins) == "no win for them in #sales"


class Button:
    press = True

    def __init__(self, **kw):
        self.confirmed = False

    async def wait(self):
        self.confirmed = self.press


def _run(monkeypatch, *, press=True, tracker=None, makers=None, known=()):
    monkeypatch.setattr(jobs, "tracker_everything", lambda config: (tracker or TRACKER, []))
    monkeypatch.setattr(jobs, "tracker_closer_names", lambda config: list(known))
    makers = makers or {"Madison McGill": "Arnold Tarpley"}
    monkeypatch.setattr(jobs, "payra_closers", lambda config, disputes: [
        {"closer": makers.get(one.customer_name, ""), "invoice": "19748" if one.customer_name in makers else "",
         "problem": "" if one.customer_name in makers else "no invoice for them in Payra"} for one in disputes])
    written = []
    monkeypatch.setattr(jobs, "tracker_fill_closers", lambda config, fills: (written.extend(fills) or len(fills), []))

    async def wins(bot, config, **kw):
        return [{"email": "", "name": "Madison McGill", "tagged": ["Arnold Tarpley"], "url": ""}], ""

    monkeypatch.setattr(client, "_sales_wins", wins)
    Pressed = type("Pressed", (Button,), {"press": press})
    monkeypatch.setattr(client.views, "ConfirmView", Pressed)
    said = []

    async def send(content=None, **kw):
        said.append(content or "")

    config = SimpleNamespace(discord=SimpleNamespace(approval_timeout_seconds=1))
    asyncio.run(client._fill_closers(None, SimpleNamespace(send=send, requester_id=1), config))
    return said, written


def test_fills_only_the_empty_closers_it_knows(monkeypatch):
    said, written = _run(monkeypatch)
    assert written == [("Dec 2026", "D3", "Arnold Tarpley")]          # Madison only; Drew already had one
    text = "\n".join(said)
    assert "Madison McGill — $1,583.55 → **Arnold Tarpley** (INV 19748) — ✅ #sales agrees" in text
    assert "Luke Gowan — $776.25 (Dec 2026) — no invoice for them in Payra" in text
    assert "Filled 1 closer(s)" in said[-1]


def test_nothing_written_without_the_button(monkeypatch):
    _said, written = _run(monkeypatch, press=False)
    assert written == []


def test_payra_lookup_asks_for_the_invoice_by_id(monkeypatch):
    data = {"invoices": {"inv1": {"id": "inv1", "number": "INV-19748", "name": "Madison McGill",
                                  "email": "mcgillmadison63@gmail.com", "total": 1583.55, "payment_ids": ["p1"]}},
            "payments": {"p1": {"id": "p1", "amount": 1583.55, "paid_on": "2026-10-12T15:00:00Z",
                                "invoice_id": "inv1", "invoice_ids": ["inv1"], "customer": "Madison McGill"}}}
    monkeypatch.setattr(payraapi, "load", lambda *a, **k: data)
    asked = []

    class Payra:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def one(self, kind, external_id):
            asked.append((kind, external_id))
            return {"_id": "inv1", "created_by": {"first_name": "Arnold", "last_name": "Tarpley"}}

    monkeypatch.setattr(payraapi, "PayraClient", Payra)
    config = SimpleNamespace(secrets=SimpleNamespace(payra_api_token="t", payra_site_id="s"))
    madison = rules_doc.Dispute(customer_name="Madison McGill", amount="$1,583.55", transaction_date="10/12/2026")
    nobody = rules_doc.Dispute(customer_name="Nobody Known", amount="$5.00", transaction_date="10/12/2026")
    got = jobs.payra_closers(config, [madison, nobody])
    assert got[0] == {"closer": "Arnold Tarpley", "invoice": "INV-19748", "problem": ""}
    assert got[1]["closer"] == "" and "no invoice" in got[1]["problem"]
    assert asked == [("invoice", "inv1")]


def test_a_win_in_sales_is_read(monkeypatch):
    post = ("NEW WIN\n<@77>\nClient Name: Carlos Mendoza\nClient Email: carlosrmendoza@gmail.com\n"
            "Amount Paid: $448\nPayment Type: Paid - US (Follow up)")
    message = SimpleNamespace(content=post, embeds=[], mentions=[], jump_url="u")
    member = SimpleNamespace(display_name="Andrea Brazon", name="andreabrazon")
    channel = SimpleNamespace(name="💲│sales", guild=SimpleNamespace(get_member=lambda uid: member if uid == 77 else None))

    def history(limit=None):
        async def gen():
            yield message
        return gen()

    channel.history = history
    monkeypatch.setattr(client, "_sales_channel", lambda bot, config: channel)
    wins, trouble = asyncio.run(client._sales_wins(None, None))
    assert trouble == ""
    assert wins == [{"email": "carlosrmendoza@gmail.com", "name": "Carlos Mendoza",
                     "tagged": ["Andrea Brazon", "andreabrazon"], "url": "u"}]


# 15 Dec 2026: the tracker said "Santigao Villegas" (Payra's spelling) while
# the summary beside it counts "Santiago Villegas" - so his rows never counted.

SUMMARY_TAB = [
    ["Name of Disputer", "Date of Transaction", "Amount", "Closer", "Status", "ARN", "", ""],
    ["Jacob Sides", "11/18/2026", "$1,397.25", "Arnold Tarpley", "Win", "6455", "", "Closer", "Losses"],
    ["Durojaiye Farinloye", "11/10/2026", "$1,035.00", "Santigao Villegas", "Win", "2455", "", "Arnold Tarpley", "0"],
    ["Yaj Patel", "11/27/2026", "$776.25", "", "Pending", "6455", "", "Santiago Villegas", "0"],
    ["", "", "", "", "", "", "", "Austin Macadam", "0"],
    ["", "", "", "", "", "", "", "TOTAL", "0"],
]


def test_the_summary_names_are_read():
    assert jobs.summary_closers(SUMMARY_TAB) == ["Arnold Tarpley", "Santiago Villegas", "Austin Macadam"]


def test_spelled_as_the_summary():
    known = ["Arnold Tarpley", "Santiago Villegas", "Austin Macadam"]
    assert jobs.spelled_as("Santigao Villegas", known) == "Santiago Villegas"
    assert jobs.spelled_as("arnold  tarpley", known) == "Arnold Tarpley"
    assert jobs.spelled_as("Somebody New", known) == "Somebody New"
    assert jobs.spelled_as("Santigao Villegas", []) == "Santigao Villegas"


def test_misspelled_closers_are_offered_a_fix(monkeypatch):
    tracker = {"Dec 2026": [row[:6] for row in SUMMARY_TAB[:4]]}
    said, written = _run(monkeypatch, tracker=tracker, makers={"Yaj Patel": "Santigao Villegas"},
                         known=["Arnold Tarpley", "Santiago Villegas", "Austin Macadam"])
    assert ("Dec 2026", "D4", "Santiago Villegas") in written                       # new, spelled right
    assert ("Dec 2026", "D3", "Santiago Villegas", "Santigao Villegas") in written  # the fix, only if unchanged
    text = "\n".join(said)
    assert "Payra spells it Santigao Villegas" in text
    assert "Durojaiye Farinloye (Dec 2026 D3): Santigao Villegas → **Santiago Villegas**" in text


def test_a_fix_is_written_only_over_what_it_was(monkeypatch):
    from wilbyte import gsheets

    cells = {"'Dec 2026'!D3": [["Santigao Villegas"]], "'Dec 2026'!D4": [["Santiago V."]]}
    put = []

    class Sheets:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def rows(self, sheet, span):
            return cells.get(span, [])

        def put(self, sheet, span, values):
            put.append((span, values))

    monkeypatch.setattr(gsheets, "SheetsClient", Sheets)
    monkeypatch.setattr(gsheets, "credentials", lambda secrets: None)
    config = SimpleNamespace(secrets=SimpleNamespace(tracker_sheet_id="abc"))
    done, problems = jobs.tracker_fill_closers(config, [
        ("Dec 2026", "D3", "Santiago Villegas", "Santigao Villegas"),
        ("Dec 2026", "D4", "Santiago Villegas", "Santigao Villegas"),
    ])
    assert done == 1 and put == [("'Dec 2026'!D3", [["Santiago Villegas"]])]
    assert problems == ["Dec 2026 D4 was changed meanwhile - left as it is"]
