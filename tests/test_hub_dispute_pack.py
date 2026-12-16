""""i want ryte to learn how to do this from fetching all information to actually
creating the right thing" (16 Dec 2026) - the Lead Lab hub's dispute pack in
RYTE's rebuttal, and the ElevateQS steps from the Loom walkthrough."""

from types import SimpleNamespace

import httpx

from wilbyte import hub, rebuttal
from wilbyte.bot import jobs

NOTICE = ("Customer Name: Pat Client\nCustomer Email: pat@example.com\nDispute Dollar Amount: $828.00\n"
          "Acquirer's Reference Number: 74000012345678901234567\nCard Number: ending in 4242\n"
          "Transaction Date: 11/14/2026\nReason Code: 10.4\nDispute Date: 12/10/2026")

PACK = {
    "ok": True,
    "customer": {"name": "Pat Client", "email": "pat@example.com"},
    "contract": [{"id": 7, "status": "signed", "signed_at": "2026-11-14T18:09:00Z", "viewed_at": "2026-11-14T18:07:00Z",
                  "signer_name": "Pat Client", "signed_email": "pat@example.com", "ip": "203.0.113.7",
                  "browser": "Mozilla/5.0 iPhone", "doc_sha256": "abc123",
                  "pdf": "https://hub.agentleadlab.com/distro/contract/tok/pdf"}],
    "hub_rows": [{"row": 1, "lead_type": "VET", "ordered": 30, "delivered": 30,
                  "sent": [{"channel": "sheet", "leads": 30, "first": "2026-11-15T15:00:00Z",
                            "last": "2026-11-17T15:00:00Z"}]}],
    "orders": [{"order": "LL-9", "lead_type": "MORTGAGE", "qty": 25, "paid_at": "2026-11-01T10:00:00Z",
                "aged_pull": {"status": "filled", "count": 25, "at": "2026-11-01T12:00:00Z"}}],
    "texts": {"messages": [
        {"at": "2026-11-14T17:10:00+00:00", "from_me": True, "body": "you want 30 vets in TX, is that correct?"},
        {"at": "2026-11-14T17:11:00+00:00", "from_me": False, "body": "yes that's correct"},
        {"at": "2026-11-14T17:13:00+00:00", "from_me": False, "body": "got them thanks"}],
        "client_quotes": [{"at": "2026-11-14T17:11:00+00:00", "text": "yes that's correct"},
                          {"at": "2026-11-14T17:13:00+00:00", "text": "got them thanks"}]},
    "notes": [],
}


def test_the_texts_quote_them_with_what_they_answered():
    said = rebuttal.hub_texts(PACK)
    assert "we wrote: “you want 30 vets in TX, is that correct?”" in said
    assert "the cardholder replied: “yes that's correct”" in said
    assert "November 14, 2026" in said
    assert rebuttal.hub_texts({"texts": {"messages": [], "client_quotes": []}}) == ""


def test_the_hub_contract_says_who_signed_from_where():
    said = rebuttal.hub_contract_said(rebuttal.hub_contract(PACK))
    assert "November 14, 2026" in said and "203.0.113.7" in said and "Pat Client" in said and "abc123" in said
    assert rebuttal.hub_contract({"contract": [{"status": "sent"}]}) is None


def test_the_delivery_is_counted_fresh_and_aged():
    said = rebuttal.hub_delivery(PACK)
    assert "30 VET leads delivered by sheet between November 15, 2026 and November 17, 2026" in said
    assert "25 MORTGAGE aged leads delivered to their sheet on November 1, 2026 (LL-9)" in said


def test_only_what_is_empty_is_filled():
    found = rebuttal.Gathered(contract="PandaDoc: signed 11/14", texts="pasted by Franklin")
    used = rebuttal.from_hub(found, PACK)
    assert found.contract == "PandaDoc: signed 11/14" and found.texts == "pasted by Franklin"
    assert used == ["the hub's delivery record"]
    empty = rebuttal.Gathered(aged=True)
    used = rebuttal.from_hub(empty, PACK)
    assert "their texts" in used and "the contract signed on the hub (IP and time)" in used
    assert "203.0.113.7" in empty.contract and not empty.aged
    assert rebuttal.from_hub(rebuttal.Gathered(), None) == []


def test_a_filled_contract_and_texts_take_their_holes_away():
    found = rebuttal.Gathered()
    rebuttal.from_hub(found, PACK)
    still = rebuttal.what_is_missing(found, [], rebuttal.read_facts(NOTICE))
    assert not any("signed contract" in one.lower() for one in still)
    assert not any("texts or messages" in one for one in still)


def test_elevate_steps_on_a_fraud_code():
    one = rebuttal.read_facts(NOTICE)
    steps = "\n".join(rebuttal.elevate_steps(one, [], rebuttal.Gathered(contract="x")))
    assert "PandaDoc" in steps and "evidence / documentation to prove the cardholder is in possession" in steps
    assert "invoice → the bank's dispute form, signed → contract → screenshots" in steps
    plain = "\n".join(rebuttal.elevate_steps(rebuttal.read_facts(NOTICE.replace("Reason Code: 10.4", "")),
                                             [], rebuttal.Gathered()))
    assert "No reason code" in plain and "bank's dispute form" not in plain


class _Reply:
    def __init__(self, status, body=None, content=b""):
        self.status_code, self._body, self.content = status, body, content

    def json(self):
        return self._body


def _config(token="k" * 20):
    return SimpleNamespace(secrets=SimpleNamespace(hub_api_token=token, hub_api_url=""))


def test_asked_by_arn_with_the_key_in_a_header(monkeypatch):
    asked = []

    def get(url, params=None, headers=None, timeout=None, **kw):
        asked.append((url, params, headers))
        return _Reply(200, PACK)

    monkeypatch.setattr(httpx, "get", get)
    assert hub.dispute_pack(_config().secrets, arn="740") == PACK
    url, params, headers = asked[0]
    assert url.endswith("/distro/api/readonly/dispute") and params == {"arn": "740"}
    assert headers["Authorization"] == "Bearer " + "k" * 20 and "k" * 20 not in url


def test_unknown_is_none_and_refused_is_an_error(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Reply(404, {"ok": False}))
    assert hub.dispute_pack(_config().secrets, arn="1") is None
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Reply(403, {"ok": False}))
    try:
        hub.dispute_pack(_config().secrets, arn="1")
        raise AssertionError("a refused key must be said")
    except hub.HubError as exc:
        assert "k" * 20 not in str(exc)


def test_rebuttal_evidence_takes_the_hub_and_the_pdf(monkeypatch):
    monkeypatch.setattr(hub, "dispute_pack", lambda secrets, arn="", email="": PACK if arn else None)
    monkeypatch.setattr(hub, "contract_pdf", lambda url: b"%PDF-1.4 hub contract")
    found = rebuttal.Gathered()
    jobs._hub_evidence(_config(), rebuttal.read_facts(NOTICE), found)
    assert found.contract_pdf == b"%PDF-1.4 hub contract" and found.contract_name == "Signed-contract-7.pdf"
    assert "their texts" in found.hub_used and "yes that's correct" in found.texts


def test_another_customers_pack_is_never_used(monkeypatch):
    other = dict(PACK, customer={"email": "someone.else@example.com"})
    monkeypatch.setattr(hub, "dispute_pack", lambda secrets, arn="", email="": other)
    found = rebuttal.Gathered()
    jobs._hub_evidence(_config(), rebuttal.read_facts(NOTICE), found)
    assert not found.texts and not found.contract and not found.hub_used
    assert any("another email" in one for one in found.holes)


def test_no_key_reads_nothing_and_a_down_hub_is_a_hole(monkeypatch):
    def boom(*a, **k):
        raise hub.HubError("Couldn't reach the hub: ConnectTimeout")

    monkeypatch.setattr(hub, "dispute_pack", boom)
    found = rebuttal.Gathered()
    jobs._hub_evidence(_config(token=""), rebuttal.read_facts(NOTICE), found)
    assert found.holes == []
    jobs._hub_evidence(_config(), rebuttal.read_facts(NOTICE), found)
    assert any("hub's record" in one for one in found.holes)
