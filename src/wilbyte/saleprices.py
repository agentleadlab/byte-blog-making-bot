"""The Thanksgiving sale: Lead Type | English's prices changed and put back.

"Tuesday 24 Nov, 1:00 AM ... edit each option's text to the sale price. Change
only the price, leave the wording exactly as it is ... Friday 27 Nov, 11:59 PM
- back to the list you screenshotted Monday." Franklin's out Wednesday to
Friday, and Friday is the one that can't be missed.

So Ryte keeps the field's options exactly as they were before it touches
anything, changes only the price in each, reads the field back after every
change, and puts the saved list back on Friday. Item by item, so an option
somebody adds in between is kept rather than wiped.

Prices - the New Year sale (22 Dec 2026 to 2 Jan 2027), Franklin's table as written:
- **fresh**: a true 30% off, Mortgage Protection 20%, to the cent - $32 -> $22.40,
  $40 -> $28.00, $43 -> $34.40, $45 -> $31.50, $60 -> $42.00.
- **aged**: a true 30% off every tier - $9 -> $6.30, $8 -> $5.60, $7 -> $4.90,
  $6 -> $4.20, $5 -> $3.50, $4 -> $2.80, $3 -> $2.10, $1 -> $0.70.
- **SPANISH**: only Spanish IUL, fresh and aged, at the same prices ("Spanish IUL
  Plus $40 -> $28, aged Spanish IUL same as Aged IUL"). Every other Spanish option
  - Spanish Final Expense - keeps its price: "the prices are just this, not more
  spanish fex or anything".
A price not in the table is left alone and said. (Black Friday's table - 25-30%
off fresh, half off aged, 10% off Spanish - is in git history before this.)
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from .state import _state_dir

PATH = _state_dir() / "sale-prices.json"

FIELD_NAME = "Lead Type | English"
ZONE = ZoneInfo("America/Chicago")  # Memphis, for saying the times
# The same moments as the Black Friday code on leadlabcrm.com, which runs
# 1:00 AM to 11:59:59 PM *Eastern* - so the page and the order form's
# dropdown change together rather than an hour apart.
EASTERN = ZoneInfo("America/New_York")
APPLY_AT = datetime(2026, 11, 24, 1, 0, tzinfo=EASTERN)
RESTORE_AT = datetime(2026, 11, 28, 0, 0, tzinfo=EASTERN)

#: Fresh, regular price -> sale price, as Franklin wrote it.
FRESH = {"32": "22.40", "40": "28.00", "43": "34.40", "45": "31.50", "60": "42.00"}
#: The Spanish products in the sale - the rest of the Spanish ones keep their price.
SPANISH_ON_SALE = ("iul",)
#: Aged, every tier, regular price -> sale price.
AGED = {"9": "6.30", "8": "5.60", "7": "4.90", "6": "4.20", "5": "3.50", "4": "2.80", "3": "2.10", "1": "0.70"}

_PRICE = re.compile(r"\$\s?(\d+(?:\.\d{1,2})?)")


def _money(value: Decimal, *, whole_if_even: bool) -> str:
    value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if whole_if_even and value == value.to_integral_value():
        return str(int(value))
    return f"{value:.2f}"


def sale_text(option: str) -> tuple[str | None, str]:
    """(the option with its sale price, "") or (None, why it's left alone)."""
    prices = _PRICE.findall(option or "")
    if len(prices) != 1:
        return None, ("no price in it" if not prices else "more than one price in it")
    was = prices[0]
    said = option.casefold()
    if _not_in_sale(option):
        return None, "this Spanish product isn't in the sale"
    kind, table = ("aged", AGED) if "aged" in said else ("fresh", FRESH)
    key = _key(was)
    if key not in table:
        return None, f"{kind} ${was} isn't in the sale table"
    now = table[key]
    match = _PRICE.search(option)
    return option[:match.start(1)] + now + option[match.end(1):], ""


def _not_in_sale(option: str) -> bool:
    """A product the sale leaves alone whatever its price - Spanish Final
    Expense keeps its $32 while Veteran Widows' $32 goes to $22.40."""
    said = (option or "").casefold()
    return "spanish" in said and not any(one in said for one in SPANISH_ON_SALE)


def _key(price: str) -> str:
    """"45", "45.00" and "45.0" are one price; "0.70" stays as it is."""
    try:
        value = Decimal(str(price))
    except Exception:
        return str(price)
    return str(int(value)) if value == value.to_integral_value() else f"{value:.2f}"


def plan(options: list[str]) -> tuple[list[str], list[str]]:
    """(the options at sale prices, in the same order; what was left alone and why)."""
    out, left = [], []
    for option in options:
        new, why = sale_text(option)
        out.append(new if new is not None else option)
        if new is None:
            left.append(f"{option} - {why}")
    return out, left


def _price(option: str) -> str:
    found = _PRICE.findall(option or "")
    return found[0] if len(found) == 1 else ""


def _words(option: str) -> set:
    return set(re.findall(r"[a-z]+", _PRICE.sub(" ", option or "").casefold()))


def renamed_from(option: str, at: int, before: list[str], used: set) -> int | None:
    """Which of `before` this option is, renamed - "Text-Verified IUL Leads"
    made "Text-Verified IUL Plus Leads" during the sale. Same price, and
    either the same place in the list or most of the same words. None if it
    isn't one of them (a new option)."""
    price = _price(option)
    if not price:
        return None
    if at < len(before) and at not in used and _price(before[at]) == price:
        return at
    mine = _words(option)
    best = None
    for index, one in enumerate(before):
        if index in used or _price(one) != price:
            continue
        theirs = _words(one)
        overlap = len(mine & theirs) / max(1, len(mine | theirs))
        if overlap >= 0.6 and (best is None or overlap > best[0]):
            best = (overlap, index)
    return best[1] if best else None


def swap(current: list[str], before: list[str], after: list[str]) -> list[str]:
    """`current` with each option that's in `before` turned into its `after`.
    An option renamed since keeps its new name and gets only its price
    changed; anything else - an option added since - is kept as it is."""
    turn = {one: two for one, two in zip(before, after)}
    used = {before.index(option) for option in current if option in turn}
    out = []
    for at, option in enumerate(current):
        if option in turn:
            out.append(turn[option])
            continue
        index = renamed_from(option, at, before, used)
        if index is None or not _price(after[index]):
            out.append(option)
            continue
        used.add(index)
        match = _PRICE.search(option)
        out.append(option[:match.start(1)] + _price(after[index]) + option[match.end(1):])
    return out


def renames(current: list[str], before: list[str]) -> list[tuple[str, str]]:
    """[(what it was, what it's called now)] - for saying so."""
    used = {before.index(option) for option in current if option in before}
    out = []
    for at, option in enumerate(current):
        if option in before:
            continue
        index = renamed_from(option, at, before, used)
        if index is not None:
            used.add(index)
            out.append((before[index], option))
    return out


# ------------------------------------------------------------------ memory

def load(path: Path | None = None) -> dict:
    try:
        held = json.loads((path or PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return held if isinstance(held, dict) else {}


def save(held: dict, path: Path | None = None) -> None:
    where = path or PATH
    where.parent.mkdir(parents=True, exist_ok=True)
    spare = where.with_suffix(".tmp")
    spare.write_text(json.dumps(held, indent=1), encoding="utf-8")
    spare.replace(where)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


#: Tries at a change before Ryte stops and leaves it to a person.
MOST_TRIES = 3


def window(held: dict) -> tuple[datetime, datetime]:
    """(prices on, prices back) for this round: the ones set with `go`, else
    the first Black Friday's."""
    try:
        on = datetime.fromisoformat(held["apply_at"]) if held.get("apply_at") else APPLY_AT
        back = datetime.fromisoformat(held["restore_at"]) if held.get("restore_at") else RESTORE_AT
    except ValueError:
        return APPLY_AT, RESTORE_AT
    return on, back


def due(held: dict, now: datetime) -> str:
    """"apply", "restore" or "" - what the clock says to do now."""
    if not held.get("original") or held.get("cancelled"):
        return ""
    on, back = window(held)
    if now >= back:
        if held.get("applied_at") and not held.get("restored_at") and held.get("tries_restore", 0) < MOST_TRIES:
            return "restore"
        return ""
    if now >= on and not held.get("applied_at") and held.get("tries_apply", 0) < MOST_TRIES:
        return "apply"
    return ""


_WHEN = re.compile(r"(?P<m>\d{1,2})/(?P<d>\d{1,2})(?:/(?P<y>\d{2,4}))?"
                   r"(?:\s*(?:at\s*)?(?P<h>\d{1,2})(?::(?P<min>\d{2}))?\s*(?P<ap>am|pm|a\.m\.|p\.m\.))?",
                   re.IGNORECASE)


def _moment(found, *, today, end: bool) -> datetime:
    year = int(found.group("y")) if found.group("y") else today.year
    year += 2000 if year < 100 else 0
    if not found.group("y") and (int(found.group("m")), int(found.group("d"))) < (today.month, today.day) \
            and today.month - int(found.group("m")) > 6:
        year += 1  # "1/3" said in November is January
    if found.group("h"):
        hour = int(found.group("h")) % 12 + (12 if found.group("ap").lower().startswith("p") else 0)
        minute = int(found.group("min") or 0)
    else:
        hour, minute = (23, 59) if end else (0, 0)
    return datetime(year, int(found.group("m")), int(found.group("d")), hour, minute, tzinfo=EASTERN)


def read_window(said: str, *, today) -> tuple[datetime | None, datetime | None, str]:
    """"11/30 1am to 12/1 11:59pm" -> (on, back, ""), Eastern like the
    website. A day with no time starts at 12:00 AM and ends at 11:59 PM.
    (None, None, why) when it can't be read."""
    found = list(_WHEN.finditer(said or ""))
    if len(found) != 2:
        return None, None, "Give me both: `@RYTE sale prices go 11/30 1am to 12/2 11:59pm` (Eastern time)."
    on, back = _moment(found[0], today=today, end=False), _moment(found[1], today=today, end=True)
    if back <= on:
        return None, None, "The end has to be after the start."
    return on, back, ""


def new_round(held: dict) -> dict:
    """A fresh round: the last one kept under "rounds", how GHL takes a
    change kept, everything else cleared - the restore list is read again
    from the field as it is now."""
    last = {key: value for key, value in held.items() if key not in ("rounds", "shape")}
    return {"rounds": (held.get("rounds") or []) + ([last] if last.get("original") else []),
            **({"shape": held["shape"]} if held.get("shape") else {})}


def looks_on_sale(options: list[str]) -> bool:
    """Already at sale prices - so not a list to restore to.

    By the fresh prices only, and only the ones that can't be both: $32 is
    Veteran Widows' normal price and Veteran's sale price, so it says nothing.
    On sale = a sale-only price ($22.40, $34.40 ...) and no regular-only one
    ($40, $45 ...)."""
    fresh = {_key(_price(one)) for one in options
             if _price(one) and "aged" not in one.casefold() and not _not_in_sale(one)}
    sale = {_key(one) for one in FRESH.values()}
    sale_only, regular_only = sale - set(FRESH), set(FRESH) - sale
    return bool(fresh & sale_only) and not (fresh & regular_only)


# ------------------------------------------------------------------- GHL

def options_of(field: dict) -> list[str]:
    raw = field.get("picklistOptions") or field.get("options") or []
    return [str(one.get("label") or one.get("value") or "") if isinstance(one, dict) else str(one) for one in raw]


def find_field(client, name: str = FIELD_NAME) -> tuple[dict | None, list[str]]:
    """(the field, []) or (None, the names that look close)."""
    got = client._request("GET", f"/locations/{client.location_id}/customFields", params={"model": "all"})
    fields = got.get("customFields") or got.get("data") or []
    wanted = " ".join(name.casefold().split())
    for field in fields:
        if " ".join(str(field.get("name") or "").casefold().split()) == wanted:
            return field, []
    close = [str(field.get("name") or "") for field in fields if "lead type" in str(field.get("name") or "").casefold()]
    return None, close


def read_field(client, field_id: str) -> dict:
    got = client._request("GET", f"/locations/{client.location_id}/customFields/{field_id}")
    return got.get("customField") or got


#: The shapes GHL might take new options in. Its documentation lists none for
#: a dropdown, so each is tried and the field read back.
SHAPES = ("options", "picklistOptions")


def write_options(client, field: dict, options: list[str], *, shape: str = "") -> str:
    """Set the field's options, read back. The shape that worked, or raises."""
    from .ghl import GHLError

    keep = {key: field[key] for key in ("name", "placeholder", "position", "model") if field.get(key) not in (None, "")}
    tried = []
    for one in ([shape] if shape else list(SHAPES)):
        try:
            client._request("PUT", f"/locations/{client.location_id}/customFields/{field['id']}",
                            json={**keep, one: options})
        except GHLError as exc:
            tried.append(f"{one}: {str(exc)[:160]}")
            continue
        if options_of(read_field(client, field["id"])) == options:
            return one
        tried.append(f"{one}: accepted, but the field didn't change")
    raise GHLError("GHL wouldn't take the new options - " + "; ".join(tried))


def test_run(client) -> tuple[str, list[str]]:
    """Make a throwaway dropdown, change one option, read it back, delete it.
    (the shape that worked or "", what happened)."""
    from .ghl import GHLError

    said = []
    start = ["RYTE TEST A [FRESH - $40/Lead]", "RYTE TEST B [AGED - $7/Lead]"]
    made = client._request("POST", f"/locations/{client.location_id}/customFields",
                           json={"name": "RYTE TEST - delete me", "dataType": "SINGLE_OPTIONS",
                                 "options": start, "model": "contact"})
    field = made.get("customField") or made
    field_id = str(field.get("id") or "")
    if not field_id:
        return "", ["GHL didn't give the test field back."]
    shape = ""
    try:
        field = read_field(client, field_id)
        said.append(f"Made a test dropdown with {len(options_of(field))} options.")
        new, _ = plan(options_of(field) or start)
        try:
            shape = write_options(client, field, new)
            said.append(f"✅ Changed its prices and read them back: {', '.join(new)}")
        except GHLError as exc:
            said.append(f"❌ {exc}")
    finally:
        try:
            client._request("DELETE", f"/locations/{client.location_id}/customFields/{field_id}")
            said.append("Deleted the test field.")
        except GHLError as exc:
            said.append(f"⚠️ Couldn't delete the test field \"RYTE TEST - delete me\" - delete it in Settings → "
                        f"Custom Fields. ({str(exc)[:120]})")
    return shape, said
