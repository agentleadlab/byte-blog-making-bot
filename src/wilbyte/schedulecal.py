"""A schedule pasted in Discord, as a calendar file.

"how will ryte put this on calendar ... put on schedule please" (22 Dec 2026),
with a list like "Jan 16th- 12:30p-2:30p (BU)" under "BU= Body Unfold
<address>". Ryte can't write into anyone's calendar, so it does what
`@RYTE calendar <sheet>` does for an itinerary: a .ics file to import.

Claude reads the free-form list (the abbreviations, "12:30p", which year);
this module checks every date and time it hands back and builds the file.
Nothing is invented: an event Claude can't place is named, not guessed.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

#: The longest an event may run before it's flagged as a likely AM/PM slip.
LONGEST = timedelta(hours=12)
#: When the list gives a start and no end.
DEFAULT_LENGTH = timedelta(hours=1)

SYSTEM = """You read a schedule someone pasted into Discord and list its events for a calendar file.

- One event per dated line. Never invent an event, a time or a place that isn't in the text.
- Abbreviations the text defines ("BU= Body Unfold", "WV= Wellville") are expanded: the title is the full name
  with the abbreviation after it, e.g. "Body Unfold (BU)", and the location is the address the text gives for it.
- Times as written: "12:30p" is 12:30, "2:30p" is 14:30. Write them in 24-hour HH:MM.
- A month and day with no year is the next one on or after TODAY.
- The time zone is the IANA name for where the places are (an address in Durham, NC is America/New_York). With no
  place to go by, use the DEFAULT TIME ZONE given.
- No end time given: leave end empty.
- Anything you couldn't read or had to assume goes in notes, one short line each."""

TOOL = {
    "name": "calendar_events",
    "description": "The events in the pasted schedule.",
    "input_schema": {
        "type": "object",
        "properties": {
            "timezone": {"type": "string", "description": "IANA time zone, e.g. America/New_York."},
            "events": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string", "description": "YYYY-MM-DD"},
                        "start": {"type": "string", "description": "HH:MM, 24-hour"},
                        "end": {"type": "string", "description": "HH:MM, 24-hour, or empty"},
                        "title": {"type": "string"},
                        "location": {"type": "string", "description": "Address or place, or empty"},
                    },
                    "required": ["date", "start", "title"],
                },
            },
            "notes": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["timezone", "events"],
    },
}


def prompt(text: str, *, today: date, zone: str) -> str:
    return f"TODAY: {today:%Y-%m-%d} ({today:%A})\nDEFAULT TIME ZONE: {zone}\n\nTHE SCHEDULE:\n{text}"


@dataclass
class Event:
    starts: datetime
    ends: datetime
    title: str
    location: str = ""


def _hhmm(said: str):
    found = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(said or ""))
    if not found or int(found.group(1)) > 23 or int(found.group(2)) > 59:
        return None
    return int(found.group(1)), int(found.group(2))


def read(got: dict | None, *, default_zone: str) -> tuple[list[Event], str, list[str]]:
    """Claude's answer, checked. (events in date order, the time zone, problems)."""
    if not got:
        return [], default_zone, ["I couldn't read the schedule just now - try again in a minute."]
    zone_name = str(got.get("timezone") or "").strip() or default_zone
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError):
        zone_name, zone = default_zone, ZoneInfo(default_zone)
    events, problems = [], [f"Note: {one}" for one in got.get("notes") or [] if str(one).strip()]
    for one in got.get("events") or []:
        title = " ".join(str(one.get("title") or "").split())
        try:
            day = date.fromisoformat(str(one.get("date") or "").strip())
        except ValueError:
            problems.append(f"Left out “{title or '?'}”: no date I could read ({one.get('date')!r}).")
            continue
        start = _hhmm(one.get("start"))
        if start is None:
            problems.append(f"Left out “{title}” on {day:%b %-d}: no start time I could read.")
            continue
        starts = datetime(day.year, day.month, day.day, *start, tzinfo=zone)
        end = _hhmm(one.get("end"))
        if end is None:
            ends = starts + DEFAULT_LENGTH
            if str(one.get("end") or "").strip():
                problems.append(f"“{title}” on {day:%b %-d}: couldn't read its end time, so it's an hour long.")
        else:
            ends = datetime(day.year, day.month, day.day, *end, tzinfo=zone)
            if ends <= starts:
                ends += timedelta(days=1)                  # runs past midnight
        if ends - starts > LONGEST:
            problems.append(f"Check “{title}” on {day:%b %-d}: {starts:%-I:%M %p}-{ends:%-I:%M %p} is very long "
                            "- an AM/PM mix-up?")
        events.append(Event(starts, ends, title or "Event", " ".join(str(one.get("location") or "").split())))
    events.sort(key=lambda one: one.starts)
    return events, zone_name, problems


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def ics(events: list[Event], *, name: str = "Schedule") -> str:
    """A calendar file. Times in UTC, so every calendar shows them in its own time."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Ryte//Schedule//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(name)}"]
    for one in events:
        utc = lambda moment: moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
        # The same event gets the same id every time, so importing the file again updates it.
        uid = hashlib.sha1(f"{utc(one.starts)}|{one.title}".encode()).hexdigest()[:16]
        lines += ["BEGIN:VEVENT", f"UID:{uid}@ryte",
                  f"DTSTAMP:{stamp}", f"DTSTART:{utc(one.starts)}", f"DTEND:{utc(one.ends)}",
                  f"SUMMARY:{_esc(one.title)}"] + ([f"LOCATION:{_esc(one.location)}"] if one.location else []) \
            + ["END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def said(events: list[Event], zone_name: str) -> list[str]:
    """One line per event, for Discord to show before the file."""
    lines = []
    for one in events:
        lines.append(f"• {one.starts:%a %b %-d}  {one.starts:%-I:%M %p}–{one.ends:%-I:%M %p}  **{one.title}**")
    short = datetime.now(ZoneInfo(zone_name)).strftime("%Z")
    return lines + [f"-# Times in {zone_name.replace('_', ' ')} ({short})."]
