"""The sale: Lead Type | English's prices on Tuesday 1 AM, back Friday 11:59 PM."""

from datetime import datetime, timedelta

from wilbyte import ghl, saleprices
from wilbyte.bot import client

ORIGINAL = [
    "Text-Verified Veteran Leads [FRESH - $45/Lead]",
    "Text-Verified Mortgage Leads [FRESH - $43/Lead]",
    "Final Expense [FRESH - $28/Lead]",
    "Aged Veteran - 180+ days [AGED - $1/Lead]",
    "Aged IUL [AGED - $7/Lead]",
    "SPANISH Mortgage [FRESH - $43/Lead]",
    "SPANISH Aged [AGED - $9/Lead]",
]


def test_franklins_table():
    """The New Year sale (22 Dec): a true 30% off, fresh Mortgage 20%, to the cent; Spanish the same."""
    planned, left = saleprices.plan(ORIGINAL)
    assert planned == [
        "Text-Verified Veteran Leads [FRESH - $31.50/Lead]",
        "Text-Verified Mortgage Leads [FRESH - $34.40/Lead]",
        "Final Expense [FRESH - $28/Lead]",                  # $28 isn't on the list: left alone
        "Aged Veteran - 180+ days [AGED - $0.70/Lead]",
        "Aged IUL [AGED - $4.90/Lead]",
        "SPANISH Mortgage [FRESH - $43/Lead]",               # not Spanish IUL: not in the sale
        "SPANISH Aged [AGED - $9/Lead]",
    ]
    assert left == ["Final Expense [FRESH - $28/Lead] - fresh $28 isn't in the sale table",
                    "SPANISH Mortgage [FRESH - $43/Lead] - this Spanish product isn't in the sale",
                    "SPANISH Aged [AGED - $9/Lead] - this Spanish product isn't in the sale"]
    for was, now in (("32", "22.40"), ("40", "28.00"), ("43", "34.40"), ("45", "31.50"), ("60", "42.00"),
                     ("45.00", "31.50")):
        assert saleprices.sale_text(f"X [FRESH - ${was}/Lead]")[0] == f"X [FRESH - ${now}/Lead]", was
    for was, now in (("9", "6.30"), ("8", "5.60"), ("7", "4.90"), ("6", "4.20"), ("5", "3.50"), ("4", "2.80"),
                     ("3", "2.10"), ("1", "0.70"), ("1.00", "0.70")):
        assert saleprices.sale_text(f"Aged X [AGED - ${was}/Lead]")[0] == f"Aged X [AGED - ${now}/Lead]", was
    assert saleprices.sale_text("SPANISH IUL Plus [FRESH - $40/Lead]")[0] == "SPANISH IUL Plus [FRESH - $28.00/Lead]"
    # "the prices are just this, not more spanish fex or anything" - only Spanish IUL is in the sale.
    assert saleprices.sale_text("SPANISH Text-Verified IUL Leads [FRESH - $40/Lead]")[0].endswith("$28.00/Lead]")
    assert saleprices.sale_text("SPANISH Aged IUL - 30-90 days [AGED - $8/Lead]")[0].endswith("$5.60/Lead]")
    fex = saleprices.sale_text("SPANISH Text-Verified Final Expense Leads [FRESH - $32/Lead]")
    assert fex == (None, "this Spanish product isn't in the sale")
    assert saleprices.sale_text("Odd [FRESH - $99/Lead]")[0] is None
    assert saleprices.sale_text("Aged Odd [AGED - $12/Lead]")[1] == "aged $12 isn't in the sale table"


def test_on_sale_is_told_apart_from_regular_prices():
    """$28 (Final Expense's normal price) is also IUL Plus's sale price: the normal list mustn't read as on sale."""
    regular = ["Veteran Widows [FRESH - $32/Lead]", "IUL Plus [FRESH - $40/Lead]", "Mortgage [FRESH - $43/Lead]",
               "Veteran [FRESH - $45/Lead]", "Trucker IUL [FRESH - $60/Lead]", "Final Expense [FRESH - $28/Lead]",
               "Aged Veteran [AGED - $7/Lead]"]
    assert not saleprices.looks_on_sale(regular)
    planned, _ = saleprices.plan(regular)
    assert saleprices.looks_on_sale(planned)
    # Spanish Final Expense keeps its normal $32 through the sale - it mustn't hide that the rest is on sale.
    with_fex = regular + ["SPANISH Text-Verified Final Expense Leads [FRESH - $32/Lead]"]
    assert not saleprices.looks_on_sale(with_fex)
    assert saleprices.looks_on_sale(saleprices.plan(with_fex)[0])


def test_clock():
    held = {"original": ORIGINAL}
    before = saleprices.APPLY_AT - timedelta(minutes=1)
    assert saleprices.due(held, before) == ""
    assert saleprices.due(held, saleprices.APPLY_AT) == "apply"
    held["applied_at"] = "x"
    assert saleprices.due(held, saleprices.APPLY_AT + timedelta(hours=5)) == ""
    assert saleprices.due(held, saleprices.RESTORE_AT) == "restore"
    held["restored_at"] = "y"
    assert saleprices.due(held, saleprices.RESTORE_AT + timedelta(hours=1)) == ""
    # Never applied: nothing to put back. Three failed tries: left to a person.
    assert saleprices.due({"original": ORIGINAL}, saleprices.RESTORE_AT) == ""
    assert saleprices.due({"original": ORIGINAL, "tries_apply": 3}, saleprices.APPLY_AT) == ""


class FakeGHL:
    """A GHL that keeps one dropdown, and takes new options only as "options"."""

    location_id = "loc"

    def __init__(self, options, *, takes="options"):
        self.fields = {"f1": {"id": "f1", "name": "Lead Type | English", "dataType": "SINGLE_OPTIONS",
                              "picklistOptions": list(options), "position": 3, "model": "contact"},
                       "f2": {"id": "f2", "name": "Lead Type | Spanish", "picklistOptions": ["x $9"]}}
        self.takes = takes
        self.puts = []

    def _request(self, method, path, **kw):
        if method == "GET" and path.endswith("/customFields"):
            return {"customFields": list(self.fields.values())}
        field_id = path.rsplit("/", 1)[-1]
        if method == "GET":
            return {"customField": dict(self.fields[field_id], picklistOptions=list(self.fields[field_id]["picklistOptions"]))}
        if method == "PUT":
            self.puts.append((field_id, kw["json"]))
            if self.takes in kw["json"]:
                self.fields[field_id]["picklistOptions"] = list(kw["json"][self.takes])
            return {}
        if method == "POST":
            self.fields["t"] = {"id": "t", "name": kw["json"]["name"], "picklistOptions": kw["json"]["options"]}
            return {"customField": {"id": "t"}}
        if method == "DELETE":
            del self.fields[field_id]
            return {}
        raise AssertionError(path)

    def close(self):
        pass


def _wired(monkeypatch, fake):
    monkeypatch.setattr(ghl, "GHLClient", lambda *a, **k: fake)

    class Secrets:
        ghl_api_token = "t"
        ghl_location_id = "loc"

    class Config:
        secrets = Secrets()

    return Config()


def test_on_and_back_touches_only_that_field(monkeypatch):
    fake = FakeGHL(ORIGINAL, takes="picklistOptions")
    config = _wired(monkeypatch, fake)
    held, problem = client._sale_snapshot(config)
    assert not problem and held["original"] == ORIGINAL

    # Somebody adds an option during the sale: it's kept, not wiped.
    worked, said = client._sale_change(config, "on")
    assert worked, said
    assert fake.fields["f1"]["picklistOptions"][0].endswith("$31.50/Lead]")
    fake.fields["f1"]["picklistOptions"].append("New Product [FRESH - $50/Lead]")

    worked, said = client._sale_change(config, "off")
    assert worked, said
    assert fake.fields["f1"]["picklistOptions"] == ORIGINAL + ["New Product [FRESH - $50/Lead]"]
    assert {field_id for field_id, _ in fake.puts} == {"f1"}
    assert fake.fields["f2"]["picklistOptions"] == ["x $9"]
    assert saleprices.load()["restored_at"]


def test_wont_save_a_list_already_on_sale(monkeypatch):
    on_sale, _ = saleprices.plan(ORIGINAL)
    config = _wired(monkeypatch, FakeGHL(on_sale))
    held, problem = client._sale_snapshot(config)
    assert "already reads at sale prices" in problem and not held.get("original")


def test_the_test_field(monkeypatch):
    fake = FakeGHL(ORIGINAL)
    shape, said = saleprices.test_run(fake)
    assert shape == "options"
    assert "t" not in fake.fields and fake.fields["f1"]["picklistOptions"] == ORIGINAL
    refusing = FakeGHL(ORIGINAL, takes="nothing")
    shape, said = saleprices.test_run(refusing)
    assert shape == "" and any("wouldn't take" in one for one in said)


def test_renamed_during_the_sale_still_goes_back():
    """Franklin made "Text-Verified IUL Leads" "Text-Verified IUL Plus Leads"
    with the sale on - it still has to go back to $40 on Friday."""
    original = ["Text-Verified IUL Standard Leads [FRESH - $28/Lead]",
                "Text-Verified IUL Leads [FRESH - $40/Lead]",
                "SPANISH Text-Verified IUL Leads [FRESH - $40/Lead]"]
    planned, _ = saleprices.plan(original)
    now = list(planned)
    now[1] = "Text-Verified IUL Plus Leads [FRESH - $28.00/Lead]"
    back = saleprices.swap(now, planned, original)
    assert back == ["Text-Verified IUL Standard Leads [FRESH - $28/Lead]",
                    "Text-Verified IUL Plus Leads [FRESH - $40/Lead]",
                    "SPANISH Text-Verified IUL Leads [FRESH - $40/Lead]"]
    assert saleprices.renames(now, planned) == [(planned[1], now[1])]
    # Moved as well as renamed: found by its words.
    moved = [now[1], now[0], now[2]]
    assert saleprices.swap(moved, planned, original)[0] == "Text-Verified IUL Plus Leads [FRESH - $40/Lead]"
    # A brand-new option is left alone.
    added = now + ["Text-Verified Annuity Leads [FRESH - $50/Lead]"]
    assert saleprices.swap(added, planned, original)[-1] == "Text-Verified Annuity Leads [FRESH - $50/Lead]"


def test_friday_with_a_renamed_option(monkeypatch):
    fake = FakeGHL(ORIGINAL, takes="options")
    config = _wired(monkeypatch, fake)
    client._sale_snapshot(config)
    assert client._sale_change(config, "on")[0]
    # Veteran is on sale at $31.50 this time (Final Expense $28 isn't on the list, so it never changed).
    fake.fields["f1"]["picklistOptions"][0] = "Text-Verified Veteran Plus Leads [FRESH - $31.50/Lead]"
    worked, said = client._sale_change(config, "off")
    assert worked, said
    assert fake.fields["f1"]["picklistOptions"][0] == "Text-Verified Veteran Plus Leads [FRESH - $45/Lead]"
    assert "Renamed since" in said and "added after" not in said


def test_a_second_round_with_its_own_dates(monkeypatch):
    """"need ryte to do the pricing again" - after Black Friday went back."""
    import asyncio
    from datetime import datetime as dt, timezone as tz

    fake = FakeGHL(ORIGINAL, takes="options")
    config = _wired(monkeypatch, fake)
    client._sale_snapshot(config)
    assert client._sale_change(config, "on")[0] and client._sale_change(config, "off")[0]
    held = saleprices.load()
    held["shape"] = "options"
    saleprices.save(held)

    sent = []

    class Responder:
        async def send(self, text=None, **kw):
            sent.append(text or "")

    class Channel:
        id = 7

    class Message:
        channel = Channel()

    class Bot:
        pass

    bot = Bot()
    bot.config = config
    monkeypatch.setattr(client, "_today", lambda config: dt(2026, 11, 29).date())

    asyncio.run(client._sale_prices(bot, Responder(), Message(), "go|11/30 1am to 12/2 11:59pm"))
    assert "round's finished" in sent[-1]

    asyncio.run(client._sale_prices(bot, Responder(), Message(), "new"))
    held = saleprices.load()
    assert held["original"] == ORIGINAL and not held.get("applied_at") and len(held["rounds"]) == 1
    assert held["shape"] == "options"

    asyncio.run(client._sale_prices(bot, Responder(), Message(), "go|11/30 1am to 12/2 11:59pm"))
    held = saleprices.load()
    on, back = saleprices.window(held)
    assert held["armed"] and on == dt(2026, 11, 30, 6, 0, tzinfo=tz.utc) and back == dt(2026, 12, 3, 4, 59, tzinfo=tz.utc)
    assert saleprices.due(held, dt(2026, 11, 30, 5, 59, tzinfo=tz.utc)) == ""
    assert saleprices.due(held, on) == "apply"
    assert "Nov 30" in sent[-1] and "1:00 AM - 11:59 PM Eastern" in sent[-1]
