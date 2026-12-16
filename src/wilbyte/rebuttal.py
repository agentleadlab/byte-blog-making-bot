"""A chargeback rebuttal, from the dispute facts and what the board remembers.

A customer signs a contract, gets their leads, works them for weeks, and then
disputes the charge. Answering it means assembling the same five things every
time - the signed contract, the paid invoice, the onboarding and delivery,
the lead sheet with the client's own notes on it, and anything they said
afterwards - and most of that is already in systems RYTE reads all day.

So: Franklin pastes the dispute facts and attaches what only he has, and the
rest is gathered. Nothing here invents evidence. Every line in the finished
document traces to a message, a row, a card or a file, and a proof with
nothing behind it is left out rather than written around.

Everything in this module is pure. Reading Discord and the sheet lives in
`bot.jobs`; building the file lives in `bot.rebuttaldoc`. This decides what
the document says and what shape it is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

# The facts off the dispute notice, by what the label sounds like rather than
# by its exact wording: every acquirer names these differently and the block
# gets pasted from whatever portal it came out of.
FIELDS = (
    ("mid", r"\bmid\b|merchant\s*id"),
    ("dba", r"\bdba\b|doing\s+business"),
    ("dispute_date", r"dispute\s*date|chargeback\s*date|case\s*date"),
    ("dispute_type", r"dispute\s*type"),
    ("reason", r"reason\b|dispute\s*reason|reason\s*code|^\s*code\b"),
    ("amount", r"dollar\s*amount|dispute\s*amount|\bamount\b"),
    ("arn", r"\barn\b|acquirer.?s?\s*reference"),
    ("card", r"card\s*(?:number|no)|\bcard\b"),
    # The bare words too, because RYTE's own flag card says "Customer" and
    # "Transaction" where the acquirer's notice says "Customer Name" and
    # "Transaction Date" - and replying to that card is the obvious way to ask
    # for a rebuttal.
    #
    # "Transaction ID" is not a date, and "Customer Email" is claimed by the
    # field below this one, which is only reached if this one lets it past.
    ("transaction_date", r"transaction(?!\s*id)|sale\s*date|purchase\s*date"),
    ("customer_name",
     r"customer\s*name|customer\b(?!\s*e-?mail)|cardholder(?:\s*name)?|client\s*name"),
    ("customer_email", r"customer\s*email|cardholder\s*email|\bemail\b"),
)

_MONEY = re.compile(r"\$?\s*([\d,]+(?:\.\d{1,2})?)")
_DATE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b")
_LINE = re.compile(r"^\s*(?P<label>[^:]{2,60}?)\s*:\s*(?P<value>.+?)\s*$")

# The shape RYTE writes when it flags a chargeback of its own:
#
#     • Customer — Juliana Hernandez
#     • Amount — $129.37
#
# Replying to that card is the obvious way to ask for the rebuttal - it is the
# message in front of you, and it carries every fact - and it parsed as
# nothing at all, because the fields are bulleted and separated by a dash
# rather than a colon. The bullet is required: prose is full of dashes, and
# "the leads - all 25 of them - arrived" is not a labelled field.
_BULLETED = re.compile(
    r"^\s*[•·*+\-\u2022]\s*(?P<label>[^—–:]{2,60}?)\s*[—–]\s*(?P<value>.+?)\s*$"
)

# The notification arrives as a Discord embed with its labels in bold, so the
# line is "**ARN:** 2455640616780894270" - the label match stops at the first
# colon and the closing asterisks stay on the front of the value. Every field
# came out as "** Jose Zambrano".
_EMPHASIS = re.compile(r"\*\*|__|^\s*[*_]+|[*_]+\s*$", re.MULTILINE)


def _unbolded(line: str) -> str:
    """One line with its markdown emphasis taken off."""
    return _EMPHASIS.sub("", line or "").strip()


@dataclass
class Dispute:
    """What the acquirer sent, as fields rather than a block of text."""

    mid: str = ""
    dba: str = "AGENT LEAD LAB"
    dispute_date: str = ""
    dispute_type: str = ""
    reason: str = ""
    amount: str = ""
    arn: str = ""
    card: str = ""
    transaction_date: str = ""
    customer_name: str = ""
    customer_email: str = ""
    #: The block as it was pasted. Kept because the reason code does not
    #: reliably arrive on the line labelled "Reason" - Jose Zambrano's notice
    #: said "Reason: Not as Described" and put "code: 13.3" underneath it, and
    #: the first line claimed the field and the second was dropped.
    raw: str = ""

    @property
    def code(self) -> str:
        """The reason code, off whichever line happened to carry it."""
        return code_in(f"{self.reason}\n{self.dispute_type}\n{self.raw}")

    def missing(self) -> list[str]:
        """The fields a rebuttal cannot be written without."""
        needed = {
            "customer_name": "Customer Name",
            "amount": "Dispute Dollar Amount",
            "transaction_date": "Transaction Date",
        }
        return [said for name, said in needed.items() if not getattr(self, name)]

    def paid(self) -> date | None:
        return as_date(self.transaction_date)

    def disputed(self) -> date | None:
        return as_date(self.dispute_date)

    def days_waited(self) -> int | None:
        """How long the cardholder waited before disputing.

        The number that makes the argument: somebody who received nothing does
        not wait three months to say so, and does not spend those months
        working the thing they say never arrived.
        """
        paid, disputed = self.paid(), self.disputed()
        if paid is None or disputed is None:
            return None
        return (disputed - paid).days


#: What a reason code actually asserts, and what answers it.
#:
#: The code is the whole shape of the document. Juliana Hernandez's was 37 -
#: the cardholder saying she never authorised the payment at all - and the
#: answer to that is who paid: the AVS match on her own home address, the
#: order she confirmed by text from the number on her invoice, the payment
#: link she clicked herself. Jose Zambrano's was "not as described", where
#: none of that matters and the answer is what was promised and delivered:
#: the tier he chose in writing, the clauses of the agreement he signed, the
#: leads landing in his own CRM, and him working them for months afterwards.
#:
#: Written out here because a rebuttal aimed at the wrong question is a
#: rebuttal that loses while being entirely true.
CODES = {
    "37": (
        "No Cardholder Authorization",
        "that the cardholder never authorised this payment at all - that "
        "somebody else used the card",
        "proof of WHO paid. The gateway's own authorisation record: whether "
        "the payment was customer-initiated, the AVS result on the billing "
        "address, the billing name captured at payment, the issuer's "
        "approval. Then everything tying the payment to the cardholder "
        "personally - an order they confirmed from their own phone number, "
        "an invoice sent to their own email and opened, a payment link they "
        "clicked, delivery to their own address. Quality, description and "
        "usefulness are not the question and arguing them concedes the point",
    ),
    "10.4": (
        "Other Fraud - Card Absent Environment",
        "that the cardholder never authorised this payment at all",
        "the same as code 37: proof of who paid rather than what was sold",
    ),
    "4837": (
        "No Cardholder Authorization",
        "that the cardholder never authorised this payment at all",
        "the same as code 37: proof of who paid rather than what was sold",
    ),
    "13.3": (
        "Not as Described or Defective Merchandise/Services",
        "that what arrived was not what was described, or did not work",
        "proof of WHAT was promised and WHAT arrived. What the cardholder was "
        "shown before buying and what they chose in their own words; the "
        "terms of any signed agreement, quoted by section, especially any "
        "defining what counts as delivered and any saying results are not "
        "guaranteed; what was actually delivered, field by field, against "
        "what was promised; and every sign the cardholder used it afterwards "
        "- a lead worked through a pipeline is not a defective one",
    ),
    "13.1": (
        "Merchandise/Services Not Received",
        "that nothing ever arrived",
        "proof of delivery and of its date: where it was sent, to which "
        "address, when, and anything showing the cardholder received or "
        "opened it. The cardholder's own acknowledgement afterwards is "
        "worth more than any internal record",
    ),
    "13.6": (
        "Credit Not Processed",
        "that a refund was promised or owed and never given",
        "the terms that say what is refundable and what is not, and what was "
        "actually said to the cardholder about a refund",
    ),
    "13.7": (
        "Cancelled Merchandise/Services",
        "that the order was cancelled and charged anyway",
        "when the cancellation was said to have happened, what the terms say "
        "about cancelling, and what had already been delivered by then",
    ),
    "4853": (
        "Cardholder Dispute",
        "that what arrived was not what was described",
        "the same as 13.3: what was promised, what arrived, and what the "
        "cardholder did with it",
    ),
    # Elevate's own numbering, the two Franklin answers most: Gavin
    # Mathieu's $507.15 was a 4553 and his $724.50 an 8002.
    "4553": (
        "Quality of Goods and Services",
        "that the leads were poor quality or not as good as promised",
        "proof the leads were DELIVERED and WORKED, and that they produced: "
        "the leads delivered against the number ordered, and when; the sales "
        "the cardholder closed from them (the rows marked Sold on their own "
        "sheet) and the appointments booked; anything they said afterwards "
        "that shows they were satisfied or ordered again. Then the signed "
        "terms saying results are not guaranteed. Lead with delivery and the "
        "sales - a lead that closed a sale is not a poor-quality lead",
    ),
    "53": (
        "Defective / Not as Described",
        "that what arrived was defective or not what was described",
        "the same as 13.3: what was promised, what arrived, and what the "
        "cardholder did with it - a sale closed from the leads, or a "
        "complaint they raised and we resolved",
    ),
    "7030": (
        "Authorization",
        "that the transaction was not properly authorised by the issuer",
        "the authorisation and settlement record: the approval, and the "
        "reference number settlement produced - a declined authorisation "
        "produces no reference number",
    ),
    "8002": (
        "Credit Not Processed",
        "that a refund or credit was promised or owed and never given",
        "the signed agreement's no-refund / no-credit clause, quoted word for "
        "word, with when and how it was signed (and initialled, if it was); "
        "that nobody ever promised a refund or credit - nothing in the "
        "conversations says so; and that the leads were delivered in full, "
        "so nothing was left owing. Lead with the no-credit clause",
    ),
}

#: What the summary opens with, by code. Strongest fact first - and which
#: fact is strongest depends entirely on what the code says went wrong.
OPENS = {
    **dict.fromkeys(("37", "10.4", "4837"), (
        "the gateway's authorisation record: the AVS match, \"Initiated By: "
        "Customer\", and the cardholder's own form submission")),
    "13.1": ("the delivery file, and that the cardholder's own email address "
             "has editor access to it"),
    **dict.fromkeys(("53", "13.3", "4553", "4853"), (
        "either a sale the cardholder closed from the leads, or a complaint "
        "they raised and we resolved")),
    "7030": ("the settlement record - a declined authorisation produces no "
             "reference number, so a settled payment carrying one was approved"),
    **dict.fromkeys(("8002", "13.6"), (
        "the contract clause saying there are no refunds or credits")),
}

#: The codes that ask WHO paid rather than what was sold. On these the
#: gateway's own authorisation record is the exhibit that answers the dispute,
#: so its absence is worth saying out loud rather than writing around.
WHO_PAID = ("37", "10.4", "4837")

# Not part of a longer number. "Dispute Amount: $ 129.37" ends in the digits
# of reason code 37, and reading it as one would aim the entire document at
# the wrong question while looking perfectly correct.
_CODE = re.compile(r"(?<![.\d])(\d{1,2}\.\d{1,2}|\d{2,4})(?![.\d])")

# The line the code is actually on, when there is one.
_CODE_LINE = re.compile(r"^.*\b(?:code|reason)\b.*$", re.IGNORECASE | re.MULTILINE)


def code_in(text: str) -> str:
    """The reason code out of whatever was pasted, or "".

    "Code: 37 - No Cardholder Authorization", "13.3" and a bare "37" all come
    out as the key.

    The line that says "code" or "reason" is read first, because a dispute
    notice is full of numbers that are not reason codes - an ARN, a card's
    last four, an amount, three dates. Only codes this knows about come back:
    guessing one is worse than not having it, since the document is built
    around whichever question it is told to answer.
    """
    said = str(text or "")
    for where in ("\n".join(_CODE_LINE.findall(said)), said):
        for found in _CODE.finditer(where):
            if found.group(1) in CODES:
                return found.group(1)
    return _code_named(said)


def _plainly(said: str) -> str:
    """Text flattened enough to compare a code's name against.

    Dashes first. The acquirer writes "Other Fraud - Card Absent Environment"
    with a hyphen and the notice is pasted with an en dash, and those are the
    same words as far as anybody reading them is concerned.
    """
    flat = str(said or "")
    for dash in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212":
        flat = flat.replace(dash, "-")
    return " ".join(flat.replace("-", " - ").split()).casefold()


def _code_named(said: str) -> str:
    """The code whose name is written out in the text, or "".

    A dispute is as often named as numbered. Franklin asked for David
    Pereira's rebuttal with "Code: Other Fraud - Card Absent Environment" and
    no digits at all; that is 10.4, a fraud code, and finding nothing built
    him a document arguing what was delivered - which for a fraud claim, in
    this file's own words, concedes the point.

    The longest name that fits, so a code whose name contains another's does
    not lose to it.
    """
    flat = _plainly(said)
    if not flat:
        return ""
    found = [
        (len(_plainly(name)), code) for code, (name, *_rest) in CODES.items()
        if _plainly(name) and _plainly(name) in flat
    ]
    # Ties keep the order they are written in above, where the fullest entry
    # comes first: "No Cardholder Authorization" is the name of both 37 and
    # 4837, and 37 is the one that spells out what answers it.
    return max(found, key=lambda one: one[0])[1] if found else ""


def what_the_code_means(code: str) -> tuple[str, str, str] | None:
    """(its name, what it asserts, what answers it) or None if unknown."""
    return CODES.get(" ".join(str(code or "").split()))


def as_date(said: str) -> date | None:
    """A date out of "6/15/2026", "06/15/26" or "2026-06-15"."""
    text = str(said or "").strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    found = _DATE.search(text)
    if not found:
        return None
    month, day, year = (int(part) for part in found.groups())
    if year < 100:
        year += 2000
    try:
        return date(year, month, day)
    except ValueError:
        return None


def money(said: str) -> str:
    """"$1,552.50" from whatever was pasted, or "" if there was no number."""
    found = _MONEY.search(str(said or ""))
    if not found:
        return ""
    try:
        return f"${float(found.group(1).replace(',', '')):,.2f}"
    except ValueError:
        return ""


# Where the pasted dispute block stops and the payment record starts. The two
# arrive in one message and are read differently: the first is labelled fields,
# the second is whatever the portal happened to lay out.
PAYMENT_MARKER = re.compile(
    r"^[ \t]*(?:payment|gateway|authoriz(?:ation|ed)|authoris(?:ation|ed)|"
    r"transaction\s+details?|invoice\s+log|portal)\b[ \t]*:?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def split_payment(text: str) -> tuple[str, str]:
    """(the dispute block, the payment record) out of one pasted message.

    Everything after a line that says PAYMENT: - or GATEWAY:, or TRANSACTION
    DETAILS: - is the payment portal's own record and is not parsed as fields.
    It is laid out however the portal laid it out, and trying to read labels
    out of it would turn "AVS Response  Y" into a customer email.

    No marker means the whole thing is the dispute block, which is how every
    rebuttal before this one worked.
    """
    said = str(text or "")
    found = PAYMENT_MARKER.search(said)
    if not found:
        return said, ""
    return said[: found.start()].rstrip(), said[found.end():].strip()


def _money_of(said: str) -> str:
    found = _MONEY.search(str(said or ""))
    return found.group(1).replace(",", "") if found else ""


def _same_cardholder(one: "Dispute", other: "Dispute") -> bool:
    from .rookqc import same_person_strict

    if one.customer_email and other.customer_email:
        return one.customer_email.strip().casefold() == other.customer_email.strip().casefold()
    return bool(one.customer_name and other.customer_name
                and same_person_strict(one.customer_name, other.customer_name))


def other_disputes(this: "Dispute", notices: list[str]) -> list["Dispute"]:
    """The same cardholder's other disputes among these notices - not this
    one again (same ARN, or same amount and transaction date: the notice and
    Ryte's own flag card of it both say it), and each counted once."""
    mine = (this.arn, _money_of(this.amount), as_date(this.transaction_date))
    seen, out = set(), []
    for said in notices:
        other = read_facts(said)
        if not other.amount or not _same_cardholder(this, other):
            continue
        key = (_money_of(other.amount), as_date(other.transaction_date))
        if (other.arn and other.arn == this.arn) or key == mine[1:]:
            continue
        if (other.arn and other.arn in seen) or key in seen:
            continue
        seen.update({key} | ({other.arn} if other.arn else set()))
        out.append(other)
    return out


def _last4(said: str) -> str:
    digits = re.sub(r"\D", "", str(said or ""))
    return digits[-4:] if len(digits) >= 4 else ""


def against_bank(alert: "Dispute", bank_text: str) -> list[str]:
    """What the bank's "New Chargeback Notification" says differently from
    the alert - name, amount, card, transaction date - and fills the alert's
    blanks from it. [] when they agree. Only fields both carry are compared."""
    from .rookqc import same_person_strict

    bank = read_facts(bank_text)
    wrong = []
    if alert.customer_name and bank.customer_name and not same_person_strict(alert.customer_name, bank.customer_name):
        wrong.append(f"name: alert says {alert.customer_name}, bank says {bank.customer_name}")
    if _money_of(alert.amount) and _money_of(bank.amount) and \
            float(_money_of(alert.amount)) != float(_money_of(bank.amount)):
        wrong.append(f"amount: alert says {alert.amount}, bank says {bank.amount}")
    if _last4(alert.card) and _last4(bank.card) and _last4(alert.card) != _last4(bank.card):
        wrong.append(f"card: alert says {alert.card}, bank says {bank.card}")
    if as_date(alert.transaction_date) and as_date(bank.transaction_date) and \
            as_date(alert.transaction_date) != as_date(bank.transaction_date):
        wrong.append(f"transaction date: alert says {alert.transaction_date}, bank says {bank.transaction_date}")
    if not wrong:
        for name in ("mid", "dispute_date", "dispute_type", "arn", "card", "customer_email", "reason",
                     "customer_name", "amount", "transaction_date"):
            if not getattr(alert, name) and getattr(bank, name):
                setattr(alert, name, getattr(bank, name))
    return wrong


def pattern_said(others: list["Dispute"]) -> str:
    """The other disputes, one line each, for the rebuttal."""
    if not others:
        return ""
    lines = [f"{len(others)} other dispute(s) filed by this same cardholder, from our dispute notices:"]
    for one in others:
        bits = [f"${_money_of(one.amount)}"]
        if one.transaction_date:
            bits.append(f"charged {spelled(one.transaction_date)}")
        if one.dispute_date:
            bits.append(f"disputed {spelled(one.dispute_date)}")
        if one.code:
            bits.append(f"reason code {one.code} ({CODES[one.code][0]})")
        if one.card:
            bits.append(f"card {one.card}")
        if one.arn:
            bits.append(f"ARN {one.arn}")
        lines.append("- " + ", ".join(bits))
    return "\n".join(lines)


def read_facts(text: str) -> Dispute:
    """The dispute block, parsed. Unknown labels are ignored rather than
    guessed at - a field RYTE invented is worse than one left blank.
    """
    found = Dispute()
    seen = set()
    for line in (text or "").splitlines():
        said = _unbolded(line)
        matched = _LINE.match(said) or _BULLETED.match(said)
        if not matched:
            continue
        label = matched.group("label").strip().casefold()
        value = matched.group("value").strip()
        if not value:
            continue
        for name, pattern in FIELDS:
            if name in seen or not re.search(pattern, label, re.IGNORECASE):
                continue
            setattr(found, name, money(value) if name == "amount" else value)
            seen.add(name)
            break
    found.raw = str(text or "")
    return found


def named_in(text: str) -> str:
    """The customer's name off the command line - `rebuttal Jose Zambrano`.

    Nothing off a line that is telling RYTE the reason code. "code: 37 - No
    Cardholder Authorization rebuttal" is an instruction, and reading a name
    out of it addressed a rebuttal to a customer called "code".
    """
    first = ((text or "").splitlines() or [""])[0]
    if code_in(first) and _CODE_LINE.match(first):
        return ""
    said = re.sub(
        r"^\s*(?:trello\s+)?(?:rebuttal|chargeback|dispute)\b", "",
        (text or "").splitlines()[0] if text else "", count=1, flags=re.IGNORECASE,
    )
    said = said.split(":")[0] if ":" not in said[:3] else said
    return " ".join(said.split()[:4]).strip(" -–—,")


# ------------------------------------------------------------------ exhibits

# What a file attached to the command turns out to be. RYTE works it out by
# looking rather than by asking Franklin to label six screenshots, and files
# each under the proof it belongs to.
EXHIBITS = {
    "contract": "the signed agreement, or a page of it",
    "invoice": "an invoice or receipt",
    "payment": (
        "a payment gateway or invoice portal record - AVS result, "
        "authorisation response, billing name and address, whether the "
        "payment was customer-initiated, or an invoice's event log showing "
        "it sent, opened, clicked and paid"
    ),
    "texts": "a text-message or SMS conversation",
    "discord": "a Discord conversation or channel",
    "sheet": "a spreadsheet of leads, or a lead record",
    "sale": "a posted sale, commission or win",
    "other": "anything else",
}

# Which proof each kind of exhibit sits under.
UNDER = {
    "contract": 1, "invoice": 2, "payment": 3, "discord": 4, "sheet": 5,
    "sale": 6, "texts": 7,
}


@dataclass
class Exhibit:
    """One file Franklin attached, and what it turned out to be."""

    name: str
    data: bytes = b""
    kind: str = "other"
    caption: str = ""
    text: str = ""
    #: "A", "B"... assigned once they are grouped, so the argument can cite
    #: them and the reader can find them at the back.
    letter: str = ""
    #: Which of its kind it is: "screenshot 3 of 6".
    number: int = 0
    of: int = 0
    #: What it actually says, in English. The WhatsApp is in Spanish and the
    #: person reading this at the acquirer will not be.
    transcript: str = ""

    def label(self) -> str:
        if self.of > 1:
            return f"Exhibit {self.letter} — screenshot {self.number} of {self.of}"
        return f"Exhibit {self.letter}"

    def is_image(self) -> bool:
        return bool(re.search(r"\.(png|jpe?g|gif|webp)$", self.name, re.IGNORECASE))

    def is_pdf(self) -> bool:
        return self.name.lower().endswith(".pdf")


# -------------------------------------------------------------- the document

PROOFS = (
    (1, "Signed Contract, Fully Executed and Initialed"),
    (2, "Paid Invoice"),
    (3, "Onboarded and Leads Delivered On Schedule, Confirmed in Writing"),
    (4, "Full Lead Sheet Delivered and Personally Worked"),
    (5, "Confirmed Activity From the Delivered Leads"),
    (6, "The Cardholder's Own Words"),
)


@dataclass
class Gathered:
    """What was found, per proof. Empty means the proof is left out."""

    #: Who made the disputed invoice in Payra - the tracker's Closer.
    closer: str = ""

    contract: str = ""
    invoice: str = ""
    delivery: str = ""
    sheet: str = ""
    activity: str = ""
    texts: str = ""
    #: The day the sheet was handed over, "YYYY-MM-DD", off the comment that
    #: carried the link. The timeline's missing middle without it.
    delivered_on: str = ""
    #: The signed contract as PandaDoc emailed it, so it can go in as an
    #: exhibit rather than being described. The clause is in the document.
    contract_pdf: bytes = b""
    contract_name: str = ""
    #: An aged-leads re-order rather than a new agent's setup. "aged leads we
    #: dont have contracts, only fresh/new agents" - so asking for one is
    #: asking for a document that was never signed, and a rebuttal that goes
    #: out with a red line demanding it reads as though something is missing
    #: when nothing is.
    aged: bool = False
    #: The gateway's own record, pasted from the payment portal. AVS, whether
    #: the payment was customer-initiated, the billing name and address it
    #: captured, the invoice's event log. None of it is in the receipt email
    #: and none of it is reachable by any API we have - and against a
    #: no-authorisation code it is the whole argument.
    payment: str = ""
    #: Other disputes from the same cardholder, off the dispute channel -
    #: "a pattern of disputes is strong evidence". Gavin Mathieu had $507.15
    #: and $724.50 open on the same card.
    pattern: str = ""
    #: What they bought, for the tracker's own column.
    product: str = ""
    #: What the rebuttal file was called, so the row points at it.
    rebuttal_name: str = ""
    timeline: list = field(default_factory=list)
    holes: list = field(default_factory=list)
    #: The same cardholder's other disputes, as Disputes - for the
    #: "Document 1 of 2" note and the metadata table's last row, by ARN.
    companions: list = field(default_factory=list)
    #: What came from the Lead Lab hub's dispute pack (texts, the hub-signed
    #: contract, its delivery record), for the reply - see `from_hub`.
    hub_used: list = field(default_factory=list)


def spelled(said: str) -> str:
    """"June 15, 2026" from "6/15/2026". A slashed date in a legal document
    reads as a form somebody filled in; a written one reads as a statement."""
    when = as_date(said)
    return f"{when:%B %-d, %Y}" if when else str(said or "")


def answering(one: Dispute) -> str:
    """The document's subtitle: which dispute, on which code, this answers.

    "Response to Cardholder Dispute" says nothing the title has not already
    said. The acquirer's reader has a queue of these and sorts them by code,
    and naming it in the second line says at a glance which question this
    document is aimed at - which is also the one thing a rebuttal can get
    wrong while being entirely true.
    """
    named = what_the_code_means(one.code)
    if named:
        return f"{one.dba} — Response to Reason Code {one.code}, {named[0]}"
    return f"{one.dba} — Response to Cardholder Dispute"


def header(one: Dispute, found: "Gathered | None" = None) -> list[tuple[str, str]]:
    """The fact table at the top: the acquirer's index to the case.

    What was bought belongs on it. A reader deciding a dispute wants to know
    the product in the first ten seconds, and having to find it in paragraph
    four of the summary is ten seconds spent on the wrong thing.
    """
    named = what_the_code_means(one.code)
    rows = [
        ("Merchant (DBA)", one.dba),
        ("MID", one.mid),
        ("Acquirer Reference Number", one.arn),
        ("Cardholder", f"{one.customer_name}"
         + (f" ({one.customer_email})" if one.customer_email else "")),
        ("Card", one.card),
        ("Transaction Date", spelled(one.transaction_date)),
        ("Amount", one.amount),
        ("Product", getattr(found, "product", "") if found is not None else ""),
        ("Dispute Date", spelled(one.dispute_date)),
        (
            "Reason Code" if named else "Reason",
            f"{one.code} — {named[0]}" if named else (one.reason or one.dispute_type),
        ),
    ]
    return [(label, value) for label, value in rows if str(value).strip()]


#: What a conversation screenshot is of, so a set of them can be put back in
#: the order it happened. WhatsApp hands them over newest first, and a
#: conversation read backwards is one nobody follows.
_WHEN = re.compile(
    r"\b(\d{4})-(\d{2})-(\d{2})\b"
    r"|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b",
    re.IGNORECASE,
)
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def happened_on(transcript: str) -> tuple:
    """The earliest date a transcript mentions, for sorting. () when none."""
    found = _WHEN.search(transcript or "")
    if not found:
        return ()
    if found.group(1):
        return (int(found.group(1)), int(found.group(2)), int(found.group(3)))
    month = _MONTHS.index(found.group(4)[:3].casefold()) + 1
    return (0, month, int(found.group(5)))


def only_once(exhibits: list) -> list:
    """The attachments with the byte-for-byte repeats dropped, first kept.

    The same screenshot gets attached twice easily - it is two taps on a
    phone - and Juliana Hernandez's rebuttal went out with the same text
    conversation as Exhibit A screenshot 1 of 2 and screenshot 2 of 2. RYTE
    even captioned the second one "Duplicate SMS thread" and filed it anyway,
    which reads worse than not noticing: a document going to an acquirer with
    the same picture in it twice invites being read as one nobody checked.
    """
    kept, seen = [], set()
    for one in exhibits:
        mark = one.data if isinstance(one.data, bytes) else None
        if mark is not None:
            if mark in seen:
                continue
            seen.add(mark)
        kept.append(one)
    return kept


def letter_them(exhibits: list) -> list:
    """Group the attachments by kind and letter each group A, B, C...

    So the argument can cite them and the reader can find them at the back.
    In the order they are argued rather than the order they were attached:
    the messages before the purchase come before the contract, which comes
    before the invoice, which comes before what was delivered.
    """
    # The lead sheets last: they are the landscape section at the back of
    # the document, and lettered anywhere else the letters would run out of
    # order down the page.
    order = (
        "texts", "discord", "contract", "invoice", "payment", "sale", "other",
        "sheet",
    )
    lettered = []
    letter = ord("A")
    for kind in order:
        group = [one for one in exhibits if one.kind == kind]
        if not group:
            continue
        # Oldest first. WhatsApp hands its screenshots over newest first, so
        # the conversation arrived backwards: the first exhibit was the last
        # thing said. One with no date it could read keeps its place.
        if kind in ("texts", "discord"):
            dated = [(happened_on(one.transcript), n, one) for n, one in enumerate(group)]
            group = [one for when, _n, one in sorted(dated, key=lambda x: (not x[0], x[0], x[1]))]
        for number, one in enumerate(group, start=1):
            one.letter = chr(letter)
            one.number = number
            one.of = len(group)
            lettered.append(one)
        letter += 1
    return lettered


def exhibit_groups(exhibits: list) -> list[tuple[str, str, list]]:
    """(letter, what the group is, its files), in the order they are lettered."""
    named = {
        "texts": "WhatsApp / Text Conversation with the Cardholder",
        "discord": "Support Channel",
        "contract": "Signed Service Agreement",
        "invoice": "Invoice and Payment",
        "payment": "Payment Authorization Record",
        "sheet": "Lead Delivery Records",
        "sale": "Sale Posted by the Cardholder",
        "other": "Further Supporting Material",
    }
    groups: dict[str, list] = {}
    for one in exhibits:
        if one.letter:
            groups.setdefault(one.letter, []).append(one)
    return [
        (letter, named.get(group[0].kind, "Supporting Material"), group)
        for letter, group in sorted(groups.items())
    ]


def waited_line(one: Dispute) -> str:
    """The sentence about the gap, or "" when the dates do not support one."""
    days = one.days_waited()
    if days is None or days < 14:
        return ""
    return (
        f"The cardholder waited **{days} days** between the transaction "
        f"({one.transaction_date}) and this dispute ({one.dispute_date}) — a "
        "period during which, as the evidence below shows, they remained in "
        "their dedicated support channel and worked the leads they now say "
        "they did not receive."
    )


def writing_prompt(one: Dispute, found: Gathered, exhibits: list) -> str:
    """What to ask Claude to write, given only what was actually gathered.

    Numbered arguments rather than a fixed list of proofs. A rebuttal is read
    by somebody deciding whether the service was as described, so it has to
    argue that - "the service was clearly described before purchase" - rather
    than list the documents and leave the reader to join them up.
    """
    have = [
        (name, text) for name, text in (
            ("the signed agreement", found.contract),
            ("the order and invoice", found.invoice),
            ("onboarding and delivery, in writing", found.delivery),
            ("the delivered lead sheet", found.sheet),
            ("what the cardholder did with the leads", found.activity),
            ("the cardholder's own messages", found.texts),
            ("other disputes from this same cardholder", found.pattern),
        ) if str(text).strip()
    ]
    seen = "\n\n".join(f"### {name}\n{text}" for name, text in have)

    said = []
    for letter, what, group in exhibit_groups(exhibits):
        lines = [f"EXHIBIT {letter} — {what}"]
        for shown in group:
            if shown.transcript:
                lines.append(f"  {shown.label()}:\n{shown.transcript}")
            elif shown.caption:
                lines.append(f"  {shown.label()}: {shown.caption}")
        said.append("\n".join(lines))
    files = "\n\n".join(said) or "(nothing attached)"

    return (
        "You are writing a chargeback rebuttal for Agent Lead Lab, a "
        "lead-generation company, to be submitted to the card acquirer. It "
        "will be read by somebody deciding whether the service was delivered "
        "as described.\n\n"
        f"THE DISPUTE\nCardholder: {one.customer_name} ({one.customer_email})\n"
        f"Amount: {one.amount}\nTransaction: {spelled(one.transaction_date)}\n"
        f"Disputed: {spelled(one.dispute_date)}\n"
        f"Reason given: {one.reason or one.dispute_type or 'not stated'}"
        + (f"\nDays waited: {one.days_waited()}" if one.days_waited() else "")
        + aimed_at(one)
        + (
            "\n\nTHE GATEWAY'S OWN RECORD OF THE PAYMENT\nThis came out of the "
            "payment portal. Quote its fields exactly as they are written and "
            "say what each one means - an AVS match is a match on the "
            "cardholder's own billing address, and customer-initiated means "
            "the cardholder started the payment rather than the merchant "
            "keying it in.\n" + found.payment
            if found.payment else ""
        )
        + f"\n\nWHAT OUR RECORDS SHOW\n{seen}\n\nEXHIBITS ATTACHED\n{files}\n\n"
        + opens_with(one)
        + (
            "\n\nTHE SAME CARDHOLDER'S OTHER DISPUTES\n" + found.pattern
            if str(found.pattern).strip() else ""
        )
        + "\n\nWrite it in this order, with these labels.\n\n"
        "SUMMARY:\nFour to six paragraphs. Assume this is the only part that "
        "gets read: if the analyst stops here, they must have the case. Each "
        "paragraph opens with ONE sentence in **double asterisks** that is the "
        "complete argument of that paragraph, then supports it with dates, "
        "sums and exhibit letters. Strongest fact first - see WHAT TO OPEN "
        "WITH above.\n\n"
        "Then the numbered sections, each one expanding one summary "
        "paragraph, in this order - leaving out any the evidence above cannot "
        "support rather than padding it:\n"
        "1. The single strongest fact, in full.\n"
        "2. The cardholder's own order or authorization - their words, with "
        "when they said them.\n"
        "3. What was described against what was delivered - as a two-column "
        "table, \"TABLE: Described | Delivered\", one row per promise.\n"
        "4. Their conduct after the transaction - further purchases, "
        "continued contact, the leads worked.\n"
        "5. The companion dispute - only if the cardholder's other disputes "
        "are listed above; cite it by its ARN.\n"
        "Write each as:\n\n"
        "ARGUMENT: The cardholder placed the order in writing (Exhibit A)\n"
        "Then the paragraphs making it, quoting the messages, the notes and "
        "the terms with their dates.\n\n"
        "The line after ARGUMENT: is a heading - a short phrase naming the "
        "argument, at most twelve words, with the exhibits it rests on in "
        "brackets, and no full stop at the end. Do not number them; they are "
        "numbered when the document is set.\n\n"
        "Where an argument rests on a set of fields rather than on a story - "
        "the gateway's authorisation data, an invoice's event log, a payment "
        "history - put them in a table under the sentences:\n\n"
        "TABLE: Field | Value | What it means\n"
        "Initiated By | Customer | The cardholder started the payment; we did "
        "not key it in.\n"
        "AVS Response | Y | Full match on the billing street address and the "
        "postal code.\n\n"
        "The line after TABLE: is the headings; every line under it with a | "
        "is a row, and the first line without one ends the table. Two to four "
        "columns, each cell a phrase or one short sentence. A payment history "
        "is four columns: Date | Amount | What it paid for | Status.\n\n"
        "Once, inside whichever section it belongs to, the single sentence "
        "from the cardholder that decides the case, word for word, as:\n"
        "QUOTE: (their exact words, copied from the exhibits)\n"
        "Only words the cardholder actually wrote. Leave it out if there are "
        "none.\n\n"
        "Then ELEMENTS: and, one per line, what this reason code requires and "
        "what the record shows against it, as `requirement | what the record "
        "shows (Exhibit X)`. Three to six rows. This is the analyst's "
        "checklist, so keep each cell short enough to tick.\n\n"
        "Then KEY MESSAGES: and, one per line, the handful of messages that "
        "decide this - at most eight - as `when | who | what they said`. Use "
        "'Cardholder' and 'Agent Lead Lab' as the sender. Quote the words, "
        "translated, and keep each under twenty-five words. Leave this out "
        "entirely if there are no messages in the exhibits.\n\n"
        "Then CONCLUSION: and three or four paragraphs restating the case in "
        "the order above. The last asks for the dispute to be resolved in the "
        "merchant's favor and the "
        + (one.amount or "disputed amount")
        + " restored, and then asks for the cardholder's written statement "
        "of what they say was wrong.\n\n"
        "Rules. Cite only what is above - never a fact, date or sum that is "
        "not written there. Cite exhibits by letter, and only ones that "
        "exist. Where the money needs explaining, show the arithmetic. Quote "
        "the cardholder's own words wherever they exist, because their own "
        "words are the strongest thing here. Say less rather than padding. "
        "Never leave two different counts of the same thing standing in the "
        "same document. If the order says 25 leads and the sheet holds 35, "
        "say which is which and that more were delivered than were bought - "
        "an unexplained pair of numbers reads as carelessness in a document "
        "whose whole claim is that our records are exact. "
        "Put words in the cardholder's mouth only where the evidence shows "
        "the cardholder wrote them. A name sitting in a delivered row is our "
        "data, not their handwriting, and one misattributed line lets them "
        "contradict the paragraph it is in and take the rest of it down with "
        "it. Where you cannot tell which is which, quote only what is "
        "unmistakably theirs - 'my daughter', 'Beneficiary' - and leave the "
        "rest out. "
        "Say what our records contain, never how much of it there is. \"Our "
        "record of that delivery is the word delivered alongside the sheet "
        "link\" tells the acquirer our record is thin, which is an opinion "
        "rather than evidence and not one that helps. "
        "Never call the cardholder he, she, him, her, his or hers - nothing "
        "in the record says which, and a wrong one is an error the issuer "
        "reads. Use their name or 'the cardholder'. "
        "Write it as the merchant: 'we', 'our records'. The only markup is "
        "**bold** for the sentence that opens each summary paragraph and "
        "{{italic}} for a document's or a field's own wording - no other "
        "asterisks, no hashes, no placeholders: a document with a gap in it "
        "does not go out. The only labels are SUMMARY:, ARGUMENT:, TABLE:, "
        "QUOTE:, ELEMENTS:, KEY MESSAGES: and CONCLUSION:, each on a line of "
        "its own."
    )


def opens_with(one: Dispute) -> str:
    """What the summary must open with, for this code. "" when unknown."""
    lead = OPENS.get(one.code)
    return f"\n\nWHAT TO OPEN WITH\nFor reason code {one.code}, the summary opens with {lead}." if lead else ""


def aimed_at(one: Dispute) -> str:
    """What this reason code asserts and what answers it, for the prompt.

    The difference between a rebuttal that wins and one that is merely true.
    Code 37 says the cardholder never authorised the payment; answering it
    with how good the leads were concedes the point without arguing it. "Not
    as described" says the opposite - that they did pay, and got the wrong
    thing - where the authorisation data is beside the point and the terms of
    the agreement are everything.

    Nothing at all when the code is unknown, which is honest: the document
    then argues the whole record rather than being aimed by a guess.
    """
    found = what_the_code_means(one.code)
    if found is None:
        return (
            "\n\nNO REASON CODE WAS GIVEN. Argue the whole record - what was "
            "bought, that the cardholder bought it, that it was delivered as "
            "described, and what they did with it afterwards - rather than "
            "aiming at one question."
        )
    name, asserts, answered = found
    return (
        f"\n\nTHE REASON CODE IS {one.code} - {name}.\n"
        f"This code asserts {asserts}.\n"
        f"What answers it is {answered}.\n"
        "Aim every argument at that question. An argument that answers a "
        "different question, however true, reads to the issuer as not having "
        "answered this one."
    )


#: What each column of the tracker wants, by what its heading sounds like.
#: The sheet is somebody's and its columns are in their order with their
#: wording, so the row is built against the headings that are actually there
#: rather than against a shape assumed here.
TRACKS = (
    # Before the name: "Closer" is nobody's customer.
    ("closer", r"^\s*(?:the\s+)?(?:closer|sales\s*rep)s?(?:\s*name)?\s*$"),
    ("logged", r"date\s*(?:logged|added|filed|entered)|^date$|log\s*date"),
    ("customer_name", r"customer|client|cardholder|\bname\b|agent"),
    ("customer_email", r"e-?mail"),
    ("amount", r"amount|disputed|\bsum\b|\btotal\b|\$"),
    ("arn", r"\barn\b|acquirer|reference"),
    ("card", r"card\s*(?:number|no|ending)|last\s*4|\bcard\b"),
    ("transaction_date", r"transaction|sale\s*date|charge\s*date|paid"),
    ("dispute_date", r"dispute\s*date|chargeback\s*date|case\s*date|received"),
    ("code", r"\bcode\b|reason"),
    ("product", r"product|package|lead\s*type|what\s*(?:they|was)"),
    ("status", r"status|stage|progress"),
    ("rebuttal", r"rebuttal|response|document|evidence|submitted"),
)


#: What a new dispute's Status says. "new dispute is always pending".
#:
#: The tracker's Status column is a dropdown - Win, Pending, and whatever the
#: third one is - so this is not a label to be invented. A value outside the
#: list fails the sheet's own validation, and a row that reads "Rebuttal
#: drafted" where every other row reads one of three words is a row nobody's
#: filter counts.
NEW_DISPUTE = "Pending"


#: How the tracker's tabs are named - "Aug 2026", "Sept 2026", "Oct 2026".
#: One tab a month, so a chargeback belongs in the month it was logged and
#: writing every one into whichever tab happens to be first would pile the
#: year into August.
_MONTH_TAB = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\b"
    r"[^0-9]{0,4}(\d{2,4})?",
    re.IGNORECASE,
)

#: The whole month word, however it is spelled out. `_MONTH_TAB` keeps the
#: `[a-z]*` outside its group and so only ever hands back three letters, which
#: is right for deciding which month a tab is and wrong for writing a new tab's
#: name in the same words as the ones beside it.
_MONTH_WORD = re.compile(
    r"\b((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\.?",
    re.IGNORECASE,
)

_MONTHS_SHORT = (
    "jan", "feb", "mar", "apr", "may", "jun",
    "jul", "aug", "sep", "oct", "nov", "dec",
)


def looks_monthly(title: str) -> bool:
    """Whether this tab is named for a month at all.

    The question "is this sheet kept by month" is not the same as "is this
    September", and answering the first with a January date says no to every
    tab in the year.
    """
    found = _MONTH_TAB.search(str(title or ""))
    return bool(found) and found.group(1).casefold()[:3] in _MONTHS_SHORT


def month_of(title: str) -> tuple | None:
    """(year, month) out of a tab's name, or None. A tab with no year is None.

    Used to find the newest month on a sheet, which needs both numbers: "Dec
    2026" is later than "Jan 2027" by month and earlier by year, and sorting
    on the month alone puts the new year at the bottom of the pile.
    """
    found = _MONTH_TAB.search(str(title or ""))
    if not found:
        return None
    month = found.group(1).casefold()[:3]
    said = found.group(2)
    if month not in _MONTHS_SHORT or not said:
        return None
    year = int(said) + (2000 if len(said) == 2 else 0)
    return (year, _MONTHS_SHORT.index(month) + 1)


def latest_month(titles) -> str:
    """The newest month-shaped tab, to copy a new month's from.

    The newest rather than the first: a sheet's oldest tab is last year's
    shape, and whatever was learned since - a column added, a dropdown
    widened - is on the newest one.
    """
    dated = [(month_of(one), str(one)) for one in titles or []]
    found = [one for one in dated if one[0] is not None]
    return max(found)[1] if found else ""


def month_tab_name(when: date, like=()) -> str:
    """What to call a new month's tab, in the words the sheet already uses.

    "Sept 2026" rather than "Sep 2026" when that is how the sheet says it.
    Both are read back the same way, and a tab that does not match the five
    beside it looks like somebody else made it - which somebody else did.
    """
    wanted = _MONTHS_SHORT[when.month - 1]
    for title in like or []:
        found = _MONTH_WORD.search(str(title or ""))
        if found and found.group(1).casefold()[:3] == wanted:
            return f"{found.group(1)} {when:%Y}"
    return f"{when:%b} {when:%Y}"


def monthly_tab(titles, when: date) -> str:
    """The tab for this month, out of a sheet that has one per month, or "".

    "Sept 2026" and "Sep 2026" and "September 2026" are the same month written
    three ways, so the first three letters decide it and the year has to agree
    when the tab says one.

    "" when nothing matches, which is the honest answer: a chargeback written
    into the wrong month is worse than one nobody wrote down, because the
    second gets noticed.
    """
    wanted = _MONTHS_SHORT[when.month - 1]
    loose = ""
    for title in titles or []:
        found = _MONTH_TAB.search(str(title or ""))
        if not found or found.group(1).casefold()[:3] != wanted:
            continue
        said = found.group(2)
        if not said:
            loose = loose or str(title)
            continue
        year = int(said) + (2000 if len(said) == 2 else 0)
        if year == when.year:
            return str(title)
    return loose


def sheet_date(said) -> str:
    """A date written so a spreadsheet stores it as a date, not as text.

    "August 28, 2026" is prose. Typed into a cell it stays a string: it sorts
    alphabetically, no date filter sees it, and it sits in a column of real
    dates in a different shape from all of them. "8/28/2026" is parsed and
    stored as the day itself.

    Anything unreadable comes back as it was written rather than as nothing -
    a date RYTE cannot parse is still a date somebody can read.
    """
    found = said if isinstance(said, date) else as_date(said)
    if found is None:
        return " ".join(str(said or "").split())
    return f"{found.month}/{found.day}/{found.year}"


def row_for_tracker(headings, one: Dispute, found: "Gathered", *, when,
                    status: str = NEW_DISPUTE) -> list[str]:
    """One row, laid out to match the tracker's own columns.

    A heading this does not recognise gets an empty cell. Guessing which
    column an unknown heading wants is how an outcome column - the one filled
    in weeks later when the bank decides - gets written over on the day the
    dispute lands.
    """
    code = one.code
    named = what_the_code_means(code)
    have = {
        "logged": sheet_date(when),
        "customer_name": one.customer_name,
        "customer_email": one.customer_email,
        "amount": one.amount,
        "arn": one.arn,
        "card": one.card,
        "transaction_date": sheet_date(one.transaction_date),
        "dispute_date": sheet_date(one.dispute_date),
        "code": f"{code} — {named[0]}" if named else (code or one.reason),
        "product": found.product,
        "status": status,
        "rebuttal": found.rebuttal_name,
        "closer": getattr(found, "closer", ""),
    }
    row = []
    for heading in headings:
        said = " ".join(str(heading or "").split()).casefold()
        row.append(next(
            (have.get(name, "") for name, pattern in TRACKS
             if said and re.search(pattern, said, re.IGNORECASE)),
            "",
        ))
    return row


def _cents(said: str) -> int | None:
    found = re.search(r"\$?\s*([\d,]+)(?:\.(\d{1,2}))?", str(said or ""))
    if not found or not found.group(1).replace(",", ""):
        return None
    return int(found.group(1).replace(",", "")) * 100 + int((found.group(2) or "0").ljust(2, "0"))


def on_the_tracker(one: "Dispute", tabs: dict) -> str:
    """The tab this dispute is already on - by the whole name in a cell of a
    row with the same amount, in any month's tab - or ""."""
    wanted = " ".join(str(one.customer_name or "").split()).casefold()
    cents = _cents(one.amount)
    if not wanted:
        return ""
    for tab, rows in (tabs or {}).items():
        for row in rows[1:]:
            cells = [" ".join(str(cell).split()) for cell in row]
            if not any(cell.casefold() == wanted for cell in cells):
                continue
            if cents is None or any(_cents(cell) == cents for cell in cells if re.search(r"\d", cell)):
                return tab
    return ""


def column_of(headings, field: str) -> int | None:
    """Which of the headings is `field` ("arn", "closer", ...) - by the same
    patterns a new row is laid out with. "Closer" never counts as anything
    else."""
    pattern = dict(TRACKS)[field]
    closer = dict(TRACKS)["closer"]
    for at, one in enumerate(headings or []):
        said = " ".join(str(one or "").split()).casefold()
        if field != "closer" and re.search(closer, said, re.IGNORECASE):
            continue
        if said and re.search(pattern, said, re.IGNORECASE):
            return at
    return None


def arns_for_tracker(notices: list, rows: list, *, name_at: int, amount_at: int | None,
                     arn_at: int | None) -> list[tuple[int, str, str]]:
    """[(row number, ARN, who)] for the tracker rows with no ARN yet, each off
    the dispute notice with the same whole name and the same amount. Each
    notice's ARN goes on one row only; a row two notices fit equally well
    takes the first, oldest."""
    used, out = set(), []

    def cell(row, at):
        return " ".join(str(row[at]).split()) if at is not None and at < len(row) else ""

    for number, row in enumerate(rows[1:], start=2):
        name = cell(row, name_at).casefold()
        if not name or cell(row, arn_at):
            continue
        cents = _cents(cell(row, amount_at))
        for one in notices:
            if not one.arn or one.arn in used:
                continue
            if " ".join(one.customer_name.split()).casefold() != name:
                continue
            if cents is not None and _cents(one.amount) != cents:
                continue
            used.add(one.arn)
            out.append((number, one.arn, f"{cell(row, name_at)} — {cell(row, amount_at) or '?'}"))
            break
    return out


def notices_untracked(notices: list, tabs: dict) -> list:
    """[(Dispute, posted date)] off the dispute channel's notices - each
    dispute once (its ARN, or name + amount + transaction date) and only the
    ones on no tab of the tracker yet. Oldest first. `notices` is
    [(text, posted date)]."""
    seen, out = set(), []
    for text, posted in notices:
        one = read_facts(text)
        if not one.customer_name or not one.amount:
            continue
        key = one.arn or (one.customer_name.casefold(), _cents(one.amount), as_date(one.transaction_date))
        if key in seen:
            continue
        seen.add(key)
        if not on_the_tracker(one, tabs):
            out.append((one, posted))
    return sorted(out, key=lambda pair: (as_date(pair[0].dispute_date) or pair[1] or date.min))


def columns_known(headings) -> tuple[list[str], list[str]]:
    """(the headings RYTE fills, the ones it leaves alone).

    Which columns are *recognised*, not which happen to carry a value. A
    dispute with no dispute date leaves that cell empty, and reporting that as
    a column RYTE cannot fill sends somebody looking for a bug that is not
    there.
    """
    knows, leaves = [], []
    for heading in headings or []:
        said = " ".join(str(heading or "").split())
        matched = said and any(
            re.search(pattern, said, re.IGNORECASE) for _, pattern in TRACKS
        )
        (knows if matched else leaves).append(said or "(unnamed)")
    return knows, leaves


def describe_row(headings, row) -> str:
    """The row as a person would check it, heading by heading."""
    lines = []
    for heading, cell in zip(headings, row):
        said = " ".join(str(heading or "").split())
        lines.append(f"• **{said or '(unnamed)'}** — {cell or '_(blank)_'}")
    return "\n".join(lines)


def demand(one: Dispute) -> str:
    """The closing paragraph. The amount is the only thing that varies."""
    return (
        "Based on the documentary evidence above, Agent Lead Lab demands the "
        f"immediate reversal of this chargeback and the full restoration of "
        f"{one.amount or 'the disputed amount'} to our merchant account "
        "without further delay."
    )


def what_is_missing(
    found: Gathered, exhibits: list, dispute: "Dispute | None" = None
) -> list[str]:
    """What a person still has to supply, said plainly at the top of the file.

    A gap named is a gap somebody fills. A gap written around is one that
    reaches the acquirer.
    """
    kinds = {one.kind for one in exhibits}
    holes = list(found.holes)
    code = dispute.code if dispute is not None else ""
    # On a code that asks who paid, the gateway's authorisation record is the
    # exhibit that answers it. Juliana Hernandez's rebuttal argued who paid
    # from the invoice alone and named one gap, which was about texts - the
    # acquirer was being asked to take our word for the AVS match and the
    # billing name, neither of which was in front of them.
    if code in WHO_PAID and "payment" not in kinds and not found.payment:
        holes.append(
            "The payment gateway's own authorisation record — AVS result, "
            "billing name captured at payment, whether the charge was "
            "customer-initiated, the issuer's approval. Paste it under a "
            f"PAYMENT: line or attach a screenshot of the portal. On code "
            f"{code} this is the exhibit that answers the dispute."
        )
    if dispute is not None and not dispute.dispute_date:
        holes.append(
            "The date the chargeback was filed. Without it the timeline ends "
            "at the charge, and how long they waited before disputing is part "
            "of the answer."
        )
    if "contract" not in kinds and not found.contract and not found.aged:
        holes.append(
            "The signed contract. Download the completed PDF from PandaDoc and "
            "attach it — it carries the signing date, the reference and the "
            "no-chargeback clause."
        )
    if "invoice" not in kinds and not found.invoice:
        holes.append("The paid invoice.")
    if not found.texts:
        holes.append(
            "Any texts or messages from the cardholder after the dispute. "
            "Paste them into the command and they go in the addendum."
        )
    return holes


# ------------------------------------------------------------ the hub's pack

# The Lead Lab hub keeps a pack per chargeback (16 Dec 2026, "i want ryte to
# learn how to do this from fetching all information to actually creating the
# right thing"). What the Loom walkthrough did by hand and RYTE didn't yet:
#
#   * the client's own texts - "look for his conversation... since we don't
#     have any" - are in Rook's thread on the Lead Lab number, and the hub
#     lifts their "yes that's correct" / "just paid" / "got them" lines out;
#   * a contract signed on the hub's own page (pay-link orders) never went
#     through PandaDoc, so _signed_contract can't find it - the hub has it,
#     with the signer's IP, browser and the time, which on a fraud code is
#     exactly the "who paid" proof;
#   * the delivery: the Trello order and setup cards stopped being made on
#     16 Dec, so for new orders the card RYTE read delivery off is not there.
#     The hub counted every lead it sent, and when.
#
# Each only fills what is still empty: something found the usual way, or
# attached by a person, wins.

def _day(said) -> str:
    when = str(said or "")[:10]
    try:
        return f"{date.fromisoformat(when):%B %-d, %Y}"
    except ValueError:
        return when


def hub_texts(pack: dict) -> str:
    """The client's own words off the hub's Rook thread, each with the message
    of ours it answered, so "yes" reads as a yes to something."""
    texts = (pack or {}).get("texts") or {}
    messages = texts.get("messages") or []
    quotes = texts.get("client_quotes") or []
    if not quotes:
        return ""
    lines = []
    for quote in quotes[-6:]:
        asked = ""
        for one in messages:
            if one.get("at") and quote.get("at") and one["at"] >= quote["at"]:
                break
            if one.get("from_me"):
                asked = str(one.get("body") or "")
        if asked:
            lines.append(f"{_day(quote.get('at'))} — we wrote: “{asked.strip()}”")
        lines.append(f"{_day(quote.get('at'))} — the cardholder replied: “{str(quote.get('text') or '').strip()}”")
    return ("Text messages on the Agent Lead Lab number, from the cardholder's own phone:\n"
            + "\n".join(lines))


def hub_contract(pack: dict) -> dict | None:
    """The hub's signed contract, or None."""
    for one in (pack or {}).get("contract") or []:
        if one.get("status") == "signed" and one.get("signed_at"):
            return one
    return None


def hub_contract_said(one: dict) -> str:
    said = [f"Signed electronically on {_day(one.get('signed_at'))} at {str(one.get('signed_at'))[11:16]} UTC"
            + (f" by {one['signer_name']}" if one.get("signer_name") else "")
            + (f" ({one['signed_email']})" if one.get("signed_email") else "") + "."]
    if one.get("ip"):
        said.append(f"Signed from IP address {one['ip']}"
                    + (f" on {one['browser']}" if one.get("browser") else "") + ".")
    if one.get("viewed_at"):
        said.append(f"The contract was opened on {_day(one['viewed_at'])} before it was signed.")
    if one.get("doc_sha256"):
        said.append(f"Document fingerprint (SHA-256) of the signed copy: {one['doc_sha256']}.")
    return " ".join(said)


def hub_delivery(pack: dict) -> str:
    """Leads the hub sent them, counted, with the first and last time; aged
    sheets filled. "" when the hub sent them nothing."""
    lines = []
    for row in (pack or {}).get("hub_rows") or []:
        for sent in row.get("sent") or []:
            if sent.get("leads"):
                lines.append(f"{sent['leads']} {row.get('lead_type') or ''} leads delivered by {sent.get('channel')}"
                             f" between {_day(sent.get('first'))} and {_day(sent.get('last'))}"
                             f" (order of {row.get('ordered') or '?'}, {row.get('delivered') or 0} counted delivered).")
    for order in (pack or {}).get("orders") or []:
        pull = order.get("aged_pull") or {}
        if pull.get("status") == "filled":
            lines.append(f"{pull.get('count') or order.get('qty')} {order.get('lead_type') or ''} aged leads "
                         f"delivered to their sheet on {_day(pull.get('at') or order.get('paid_at'))}"
                         f" ({order.get('order')}).")
    return ("The hub's delivery record:\n" + "\n".join(" ".join(one.split()) for one in lines)) if lines else ""


def from_hub(found: "Gathered", pack: dict | None) -> list[str]:
    """Fill what is still empty in `found` from the hub's pack. Returns what
    was used, for the reply. The contract's PDF is fetched by the caller (it
    is a network read; this stays pure) from `hub_contract(pack)["pdf"]`."""
    used = []
    if not pack:
        return used
    if not found.texts:
        found.texts = hub_texts(pack)
        if found.texts:
            used.append("their texts")
    one = hub_contract(pack)
    if one is not None and not found.contract and not found.contract_pdf:
        found.contract = hub_contract_said(one)
        found.aged = False
        used.append("the contract signed on the hub (IP and time)")
    delivered = hub_delivery(pack)
    if delivered and not found.delivery:
        found.delivery = delivered
        used.append("the hub's delivery record")
    elif delivered:
        found.delivery = found.delivery + "\n\n---\n" + delivered
    return used


# -------------------------------------------------------------- ElevateQS

def elevate_steps(one: Dispute, exhibits: list, found: "Gathered") -> list[str]:
    """What the person submitting does in the ElevateQS portal, in the order
    the Loom did it - the part no file can do for them."""
    kinds = {e.kind for e in exhibits}
    order = ["invoice"]
    if one.code in WHO_PAID:
        order.append("the bank's dispute form, signed")
    order += ["contract" if ("contract" in kinds or found.contract) else None,
              "screenshots (their sheet's Share box with only their email, their texts)",
              "this rebuttal (save it as PDF)"]
    steps = ["**In ElevateQS** (a person — the login code goes to the Lead Lab Gmail):"]
    if one.code in WHO_PAID:
        steps.append(f"• Code {one.code} is fraud: download the bank's dispute form from the case, sign and date "
                     "it in PandaDoc, download it, archive the PandaDoc copy.")
        steps.append("• Evidence question: “Yes, I have photographic or email evidence / documentation to prove "
                     "the cardholder is in possession.”")
    elif not one.code:
        steps.append("• No reason code on the alert — read it on the case and reply with it, I'll aim the letter at it.")
    steps.append("• Why it's invalid: paste the rebuttal's summary paragraph.")
    steps.append("• Next step, then upload in this order: " + " → ".join(o for o in order if o) + ". Next step.")
    steps.append("• Then say “answered” in this thread.")
    return steps
