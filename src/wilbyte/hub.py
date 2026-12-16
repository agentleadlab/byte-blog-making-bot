"""The Distro Hub's fulfilled agents, against their own lead sheets.

"i want ryte to be able to double check the clients sheet when they are
tagged as fulfilled if they really received the right amount". The hub says
an order is done - 40/40 - when it marks it so or when its own count reaches
the order. The sheet is what the agent actually has. This reads both and says
where they disagree.

Read only, both ways. The hub's API is GET-only by design (Nova built it so),
and the sheets are only read. The token goes in a header, never in a URL and
never in anything RYTE says or logs.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from .state import _state_dir

#: Under /distro, where the hub itself lives - not /api/agents, which is what
#: was asked for and answers 404.
DEFAULT_URL = "https://hub.agentleadlab.com/distro/api/agents"

#: How far back a fulfilled order is checked on its own. "fulfilled_at" is the
#: row's last save, so an old order touched today comes back as fresh - the
#: id, start and order size are what make it the same one (see `key`).
LOOK_BACK = timedelta(days=3)

#: Sheets read in one pass. Each is a call to Google; the rest wait for the
#: next pass rather than all landing at once.
MOST_PER_PASS = 15

CONNECT_PAUSES = (2.0, 5.0, 10.0)


#: The hub's "Done" tab - orders already closed out and moved on from. Not
#: what's being checked: "joevanny is not even here" - the check is for the
#: hub's Fulfilled tab, the 52 waiting to be closed. The API's own
#: `fulfilled` flag is true for both.
DONE_WORDS = ("done", "complete", "completed", "archived")

#: The Fulfilled tab's status. The hub's own page for it is
#: /distro/agents?status=ended - "ended" underneath, "fulfilled" on the pill.
#: "Nobody is on the hub's Fulfilled tab right now" came of looking for the
#: pill's word.
FULFILLED_WORDS = ("fulfilled", "ended")


class HubError(RuntimeError):
    pass


@dataclass
class HubAgent:
    id: str
    name: str
    status: str = ""
    fulfilled: bool = False
    lead_type: str = ""
    start_date: date | None = None
    delivered: int | None = None
    ordered: int | None = None
    progress: str = ""
    daily_cap: int | None = None
    sheet_url: str = ""
    fulfilled_at: datetime | None = None
    updated_at: datetime | None = None
    #: The states they take leads from, as two-letter codes - empty when the
    #: hub didn't say.
    states: tuple = ()
    #: When the leads may arrive, as the hub writes it - "24/7", "Mon-Fri
    #: 9am-5pm". Empty when the hub didn't say.
    schedule: str = ""
    #: The record as it came, for `@RYTE hub fields`.
    raw: dict = field(default_factory=dict, repr=False, compare=False)


def _int(said) -> int | None:
    try:
        return int(str(said).strip())
    except (TypeError, ValueError):
        return None


def _day(said) -> date | None:
    """A day the hub gives as a date, or as the moment it starts. A moment
    is a midnight somewhere - Manila's is 4pm the day before in UTC, and
    Cross Lengsavath's Friday read as Thursday - so the nearest midnight's
    day: twelve hours on, in UTC."""
    moment = _moment(said)
    if moment is not None:
        return (moment.astimezone(timezone.utc) + timedelta(hours=12)).date()
    try:
        return date.fromisoformat(str(said or "").strip()[:10])
    except ValueError:
        return None


def _moment(said) -> datetime | None:
    text = str(said or "").strip()
    if not text or len(text) <= 10:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


_STATE = re.compile(r"\b[A-Z]{2}\b")


def _states(record: dict) -> tuple:
    """The states, from whichever field holds them: a list, or "AZ,IL,OH"."""
    for key in ("states", "state_list", "allowed_states", "licensed_states"):
        said = record.get(key)
        if isinstance(said, (list, tuple)):
            said = ",".join(str(one) for one in said)
        if said:
            found = _STATE.findall(str(said).upper())
            if found:
                return tuple(dict.fromkeys(found))
    return ()


def _schedule(record: dict) -> str:
    """When leads may arrive, from whichever field says it."""
    for key in ("schedule", "schedule_label", "delivery_window", "window", "hours", "delivery_hours"):
        said = record.get(key)
        if isinstance(said, dict):
            said = " ".join(f"{k} {v}" for k, v in said.items())
        if said:
            return " ".join(str(said).split())
    return ""


def read(record: dict) -> HubAgent:
    """One agent as the API gives it, every field optional."""
    delivered, ordered = _int(record.get("delivered")), _int(record.get("ordered"))
    progress = str(record.get("progress") or "")
    if (delivered is None or ordered is None) and "/" in progress:
        got, of = (part.strip() for part in progress.split("/", 1))
        delivered = delivered if delivered is not None else _int(got)
        ordered = ordered if ordered is not None else _int(of)
    return HubAgent(
        id=str(record.get("id") or ""),
        name=" ".join(str(record.get("name") or record.get("client_facing_name") or "").split()),
        status=str(record.get("status") or ""),
        # The hub's Fulfilled tab - the "fulfilled" status under the name.
        # Not the API's `fulfilled` flag: that's true for anybody who ever
        # reached their count, and brought back Joevanny Astorga, paused, and
        # a dozen others who aren't on that tab.
        fulfilled=str(record.get("status") or "").casefold() in FULFILLED_WORDS,
        lead_type=str(record.get("lead_type_label") or record.get("lead_type") or ""),
        start_date=_day(record.get("start_date")),
        delivered=delivered, ordered=ordered, progress=progress,
        daily_cap=_int(record.get("daily_cap")),
        sheet_url=str(record.get("sheet_url") or "").strip(),
        fulfilled_at=_moment(record.get("fulfilled_at")),
        updated_at=_moment(record.get("updated_at")),
        states=_states(record), schedule=_schedule(record), raw=dict(record),
    )


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")


def fields_of(agent: HubAgent) -> list[str]:
    """What the hub gives for one agent, a line a field - to see what there
    is to check against. Emails and phone numbers are blanked."""
    lines = []
    for key in sorted(agent.raw):
        said = agent.raw[key]
        shown = json.dumps(said, default=str) if isinstance(said, (dict, list)) else str(said)
        shown = _PHONE.sub("[phone]", _EMAIL.sub("[email]", shown))
        lines.append(f"`{key}`: {shown[:120]}")
    return lines


def _records(body) -> list[dict]:
    """The list of agents, wherever in the reply it is."""
    if isinstance(body, list):
        return [one for one in body if isinstance(one, dict)]
    if isinstance(body, dict):
        for name in ("agents", "data", "results", "items"):
            if isinstance(body.get(name), list):
                return [one for one in body[name] if isinstance(one, dict)]
    return []


def fulfilled_tab(secrets) -> list[HubAgent]:
    """Everybody on the hub's Fulfilled tab. Asked as "fulfilled", and as
    "ended" - the tab's own word - if that finds nobody on it."""
    found = [one for one in agents(secrets, status="fulfilled") if one.fulfilled]
    if not found:
        try:
            found = [one for one in agents(secrets, status="ended") if one.fulfilled]
        except HubError:
            pass
    return found


def agents(secrets, *, status: str = "fulfilled", timeout: float = 30.0) -> list[HubAgent]:
    """The hub's agents with that status. Raises HubError with a sentence
    about what to do - never with the token in it."""
    token = (getattr(secrets, "hub_api_token", "") or "").strip()
    if not token:
        raise HubError("No HUB_API_TOKEN in .env - the key Nova made for RYTE goes there.")
    url = (getattr(secrets, "hub_api_url", "") or "").strip() or DEFAULT_URL
    for pause in (*CONNECT_PAUSES, None):
        try:
            reply = httpx.get(
                url, params={"status": status}, timeout=timeout,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            )
            break
        except httpx.ConnectError as exc:
            if pause is None:
                raise HubError(f"Couldn't reach the hub: {type(exc).__name__}") from None
            time.sleep(pause)
        except httpx.HTTPError as exc:
            raise HubError(f"Couldn't reach the hub: {type(exc).__name__}") from None
    if reply.status_code in (401, 403):
        raise HubError("The hub refused RYTE's key - check HUB_API_TOKEN in .env against "
                       "the one Nova gave.")
    if reply.status_code == 404:
        raise HubError(f"The hub has nothing at {url} (404). Its API is at {DEFAULT_URL} - "
                       "fix HUB_API_URL in .env, or delete that line to use it.")
    if reply.status_code >= 400:
        raise HubError(f"The hub answered {reply.status_code}.")
    try:
        body = reply.json()
    except ValueError:
        raise HubError("The hub's answer wasn't JSON.") from None
    return [read(one) for one in _records(body)]


# --------------------------------------------------------------- the check

@dataclass
class Checked:
    """One fulfilled order against its sheet."""

    agent: HubAgent
    #: The sheet's rows, from `delivery.count_rows`.
    counted: object = None
    problems: list = field(default_factory=list)

    def counted_how(self) -> tuple[int | None, str]:
        """(this order's leads on the sheet, how they were picked out).

        Under the sheet's last "NEW LEAD ORDER 10/05" line when it has one -
        Ian Miller's 30 of the 87 on his sheet, said in so many words. Every
        lead on it otherwise.

        Never by the dates. The stamp is when the lead opted in, not when it
        was sent: Corbin Reed's 25 trucker leads, all on his sheet, were
        stamped before his order went live and came out "the sheet has 1".
        """
        counted = self.counted
        if counted is None:
            return None, ""
        if counted.this_order is not None:
            return counted.this_order, f"under “{counted.order_mark}”"
        return counted.rows, "all of it"

    @property
    def on_sheet(self) -> int | None:
        return self.counted_how()[0]

    def short_by(self) -> int:
        """The bigger of the two ways an agent comes up short."""
        return max(self.hub_short(), self.missing_from_sheet())

    def hub_short(self) -> int:
        """What the hub itself says it never sent - "19/21" marked done -
        unless the sheet holds the whole order anyway, which is the hub's
        count being off rather than the agent being short."""
        if self.agent.delivered is None or self.agent.ordered is None:
            return 0
        if self.counter_off():
            return 0
        return max(self.agent.ordered - self.agent.delivered, 0)

    def counter_off(self) -> bool:
        """Daniella Martinez: "hub says 0/25, the sheet has 26". The leads are
        there; it's the hub's count that never moved."""
        agent = self.agent
        return (self.on_sheet is not None and agent.delivered is not None and agent.ordered is not None
                and agent.delivered < agent.ordered <= self.on_sheet)

    def missing_from_sheet(self) -> int:
        """What the hub says it sent for this order that isn't on the sheet -
        up to the order's size: Cooper Feinen's "21/20" is one over the
        order, and a sheet holding the 20 bought isn't short."""
        sent, wanted = self.agent.delivered, self.agent.ordered
        if self.on_sheet is None or sent is None:
            return 0
        owed = min(sent, wanted) if wanted is not None else sent
        return max(owed - self.on_sheet, 0)


def describe(one: Checked) -> str:
    agent = one.agent
    hub = agent.progress or (
        f"{agent.delivered}/{agent.ordered}" if agent.delivered is not None and agent.ordered is not None
        else "?")
    got = one.on_sheet
    if got is None:
        mark, said = "•", "sheet not read" + (f" ({one.problems[0]})" if one.problems else "")
    elif one.counter_off():
        mark = "❔"
        said = (f"the sheet has **{got}** on “{getattr(one.counted, 'tab', '')}” — the whole order looks "
                "delivered; it's the hub's count that's behind")
    else:
        mark = "⚠" if one.short_by() else "✅"
        tab = getattr(one.counted, "tab", "")
        how = one.counted_how()[1]
        said = (f"the sheet has **{got}**" + (f" on “{tab}”" if tab else "")
                + (f" ({how})" if how and how != "all of it" else ""))
        # Which side it's on: the hub closing an order it never filled, or
        # leads the hub sent that never reached the sheet.
        if one.hub_short():
            said += f" — **marked fulfilled {one.hub_short()} short** ({agent.delivered} of {agent.ordered} sent)"
        if one.missing_from_sheet():
            said += f" — **{one.missing_from_sheet()} the hub sent aren't on the sheet**"
    line = (f"{mark} **{agent.name or agent.id}**" + (f" ({agent.lead_type})" if agent.lead_type else "")
            + f" — hub says {hub}, {said}")
    if agent.sheet_url:
        line += f" · [sheet](<{agent.sheet_url}>)"
    return line


def working(one: Checked) -> str:
    """How the number was arrived at, row by row, so it can be checked
    against the sheet by eye - "how can i trust him"."""
    from datetime import timedelta

    counted = one.counted
    if counted is None:
        return ""
    bits = [f"{counted.rows} lead row(s) on “{counted.tab or 'the sheet'}”"]
    if counted.left_out:
        bits.append(f"{counted.left_out} test/banner row(s) not counted")
    got, how = one.counted_how()
    if counted.this_order is not None:
        bits.append(f"counted the {counted.this_order} under “{counted.order_mark}”, "
                    f"{counted.rows - counted.this_order} above it are earlier orders")
    else:
        bits.append(f"counted all {got} - no “NEW LEAD ORDER” line to start this order from")
    return "-# How I counted: " + " · ".join(bits)


def key(agent: HubAgent) -> str:
    """Which order this is. Not `fulfilled_at`: that's the row's last save,
    and a later edit would make the same order look new."""
    # The start as it was always read here - UTC's day - so orders already
    # checked keep their key now `start_date` is the nearest midnight's.
    raw = (agent.raw or {}).get("start_date")
    moment = _moment(raw) if raw else None
    start = moment.date() if moment is not None else agent.start_date
    return f"{agent.id}|{start or ''}|{agent.ordered}"


def due(found: list[HubAgent], *, now: datetime, said: dict) -> list[HubAgent]:
    """Fulfilled lately, with a sheet, and not already checked."""
    fresh = []
    for one in found:
        when = one.fulfilled_at or one.updated_at
        if not one.fulfilled or not one.sheet_url or key(one) in said:
            continue
        if when is not None and when < now - LOOK_BACK:
            continue
        fresh.append(one)
    return fresh[:MOST_PER_PASS]


def named(found: list[HubAgent], who: str) -> list[HubAgent]:
    """The agents whose name has every word asked for."""
    words = [one for one in who.casefold().split() if one]
    return [one for one in found if words and all(word in one.name.casefold().split() for word in words)]


SEEN_PATH = _state_dir() / "hub-checked.json"
CHANNEL_PATH = _state_dir() / "hub-channel.json"


def remember_channel(channel_id, path: Path | None = None) -> None:
    """The channel `@RYTE hub check` was last asked in."""
    where = path or CHANNEL_PATH
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(json.dumps({"channel": int(channel_id)}), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        pass


def remembered_channel(path: Path | None = None) -> int | None:
    try:
        return int(json.loads((path or CHANNEL_PATH).read_text(encoding="utf-8")).get("channel"))
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def checked(path: Path | None = None) -> dict:
    """{order key: leads on the sheet when it was checked}."""
    try:
        held = json.loads((path or SEEN_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return held if isinstance(held, dict) else {}


def remember(keys: dict, path: Path | None = None) -> None:
    where = path or SEEN_PATH
    held = {**checked(where), **{str(k): v for k, v in keys.items()}}
    where.parent.mkdir(parents=True, exist_ok=True)
    spare = where.with_suffix(".tmp")
    spare.write_text(json.dumps(held, indent=1), encoding="utf-8")
    spare.replace(where)


# ------------------------------------------------- Rook's text conversations
#
# "how can ryte access this" - the hub's Rook page, as JSON: two GET-only
# doors (lead-lab-ai #4482) behind the same read-only key as /api/agents.
# Secrets in the texts arrive already hidden. Ryte only reads.

ROOK_DOORS = "/api/readonly/rook"


def _root(secrets) -> str:
    """https://hub.agentleadlab.com/distro - from HUB_API_URL when set."""
    url = (getattr(secrets, "hub_api_url", "") or "").strip() or DEFAULT_URL
    return url.split("/api/")[0].rstrip("/")


def rook_page(secrets, key: str) -> str:
    """The conversation on the hub's Rook page, for a person to open."""
    from urllib.parse import quote

    return f"{_root(secrets)}/rook/?c={quote(str(key or ''), safe='')}"


def _rook_get(secrets, door: str, params: dict, *, timeout: float = 20.0) -> dict | None:
    """One read. None for a 404 (no such conversation). HubError otherwise,
    never with the token in it."""
    token = (getattr(secrets, "hub_api_token", "") or "").strip()
    if not token:
        raise HubError("No HUB_API_TOKEN in .env - the hub's read-only key goes there.")
    try:
        reply = httpx.get(f"{_root(secrets)}{ROOK_DOORS}/{door}", params=params, timeout=timeout,
                          headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise HubError(f"Couldn't reach the hub: {type(exc).__name__}") from None
    if reply.status_code in (401, 403):
        raise HubError("The hub refused RYTE's key for Rook's conversations - check HUB_API_TOKEN "
                       "against the hub's READONLY_API_TOKEN.")
    if reply.status_code == 404:
        return None
    if reply.status_code >= 400:
        raise HubError(f"The hub answered {reply.status_code} for Rook's {door}.")
    try:
        body = reply.json()
    except ValueError:
        raise HubError("The hub's answer wasn't JSON.") from None
    return body if isinstance(body, dict) else None


def rook_changed(secrets, since: str) -> dict:
    """{as_of, convos: [{key, name, last_at, last_from_me, ...}]}, newest first."""
    return _rook_get(secrets, "changed", {"since": since}) or {"as_of": "", "convos": []}


def rook_convo(secrets, key: str, *, limit: int = 20) -> dict | None:
    """{convo: {key, name, ...}, messages: [{id, at, from_me, by, body, ...}]}, oldest first.
    By key, not phone, so no number sits in the hub's request log."""
    return _rook_get(secrets, "convo", {"key": key, "limit": limit})


#: The hub's dispute pack (Lead Lab hub, distro/dispute_pack.py, 16 Dec 2026).
DISPUTE_DOOR = "/api/readonly/dispute"


def dispute_pack(secrets, *, arn: str = "", email: str = "", timeout: float = 30.0) -> dict | None:
    """Everything the hub holds about one chargeback, in one read - or None when
    the hub has nothing for it (an ARN from before the hub saved cases, an
    email it has never seen).

    Asked by ARN first: the hub matched that payment to its customer when the
    red card posted. By email only when there is no ARN, and never by name -
    a name can't tell two clients apart.

    What comes back (the parts the rebuttal uses): `contract` (the hub's own
    e-sign: signed_at, signer_name, ip, browser, doc_sha256, a pdf link),
    `orders` (the disputed one marked), `hub_rows` (leads sent per channel,
    first and last time, the sheet), `texts.client_quotes` (the client's own
    "yes" / "just paid" / "got them" lines on the Lead Lab number, passwords
    already hidden) and `notes`. HubError on a refused key or a broken answer,
    never with the token in it."""
    token = (getattr(secrets, "hub_api_token", "") or "").strip()
    if not token:
        raise HubError("No HUB_API_TOKEN in .env - the hub's read-only key goes there.")
    params = {"arn": arn} if str(arn or "").strip() else {"email": email} if str(email or "").strip() else {}
    if not params:
        return None
    try:
        reply = httpx.get(f"{_root(secrets)}{DISPUTE_DOOR}", params=params, timeout=timeout,
                          headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise HubError(f"Couldn't reach the hub: {type(exc).__name__}") from None
    if reply.status_code in (401, 403):
        raise HubError("The hub refused RYTE's key for disputes - check HUB_API_TOKEN "
                       "against the hub's READONLY_API_TOKEN.")
    if reply.status_code in (400, 404):
        return None
    if reply.status_code >= 400:
        raise HubError(f"The hub answered {reply.status_code} for the dispute.")
    try:
        body = reply.json()
    except ValueError:
        raise HubError("The hub's answer wasn't JSON.") from None
    return body if isinstance(body, dict) and body.get("ok") else None


def contract_pdf(url: str, *, timeout: float = 30.0) -> bytes:
    """The signed contract's PDF from the hub's own link (its token is the key;
    no RYTE key goes with it). b"" when it can't be had."""
    if not str(url or "").startswith("https://"):
        return b""
    try:
        reply = httpx.get(url, timeout=timeout, follow_redirects=True)
    except httpx.HTTPError:
        return b""
    data = reply.content if reply.status_code == 200 else b""
    return data if data.startswith(b"%PDF") else b""
