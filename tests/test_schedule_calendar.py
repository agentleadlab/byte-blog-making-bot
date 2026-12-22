""""how will ryte put this on calendar ... put on schedule please" (22 Dec 2026): a pasted schedule as a
calendar file. Claude reads the list; these check what's built from it."""

import asyncio
from datetime import date
from types import SimpleNamespace

from wilbyte import rytevoice, schedulecal
from wilbyte.bot import client, mentions

PASTED = """WV= Wellville
3401 University Dr Ste 9, Durham, NC 27707
BU= Body Unfold
1415 W North Carolina 54 Ste 208, Durham, NC 27707
Jan
16th- 12:30p-2:30p ( BU)
Mar
20th- 2:30p-4:30p (WV)"""

BU = "1415 W North Carolina 54 Ste 208, Durham, NC 27707"
WV = "3401 University Dr Ste 9, Durham, NC 27707"
CLAUDE = {"timezone": "America/New_York", "notes": [], "events": [
    {"date": "2027-03-20", "start": "14:30", "end": "16:30", "title": "Wellville (WV)", "location": WV},
    {"date": "2027-01-16", "start": "12:30", "end": "14:30", "title": "Body Unfold (BU)", "location": BU},
]}


def test_asked_the_ways_people_ask():
    for said in ("calendar " + PASTED, "put on schedule please\n" + PASTED, "put this on my calendar: " + PASTED,
                 "add these to my calendar " + PASTED):
        request = mentions.parse("<@1> " + said)
        assert request.action == "calendartext" and "Wellville" in request.brief, said[:30]
    assert mentions.parse("<@1> calendar https://docs.google.com/spreadsheets/d/abc").action == "calendar"
    assert mentions.parse("<@1> calendar").action != "calendartext"           # nothing pasted


def test_the_events_are_checked_and_in_order():
    events, zone, problems = schedulecal.read(CLAUDE, default_zone="America/Chicago")
    assert zone == "America/New_York" and problems == []
    assert [one.title for one in events] == ["Body Unfold (BU)", "Wellville (WV)"]
    assert events[0].starts.hour == 12 and events[0].ends.hour == 14 and events[0].location == BU


def test_the_file_is_in_utc_across_daylight_saving():
    events, _, _ = schedulecal.read(CLAUDE, default_zone="America/Chicago")
    text = schedulecal.ics(events, name="Durham")
    assert "DTSTART:20270116T173000Z" in text and "DTEND:20270116T193000Z" in text     # EST, UTC-5
    assert "DTSTART:20270320T183000Z" in text                                        # EDT after Mar 14, UTC-4
    assert "LOCATION:1415 W North Carolina 54 Ste 208\\, Durham\\, NC 27707" in text
    assert text.count("BEGIN:VEVENT") == 2 and text.endswith("END:VCALENDAR\r\n")
    ids = lambda t: [line for line in t.split("\r\n") if line.startswith("UID:")]  # noqa: E731
    assert ids(text) == ids(schedulecal.ics(events, name="Again")) and len(set(ids(text))) == 2   # same ids each time


def test_what_cant_be_read_is_said_not_guessed():
    got = {"timezone": "Not/AZone", "notes": ["Year assumed 2027"], "events": [
        {"date": "Jan 16", "start": "12:30", "title": "No date"},
        {"date": "2027-01-23", "start": "soon", "title": "No time"},
        {"date": "2027-01-30", "start": "14:00", "end": "", "title": "No end"},
        {"date": "2027-02-06", "start": "02:30", "end": "16:30", "title": "AM slip"},
    ]}
    events, zone, problems = schedulecal.read(got, default_zone="America/Chicago")
    assert zone == "America/Chicago"                                                    # unknown zone -> default
    assert [one.title for one in events] == ["No end", "AM slip"]
    assert (events[0].ends - events[0].starts).seconds == 3600                          # no end: an hour
    said = "\n".join(problems)
    assert "Note: Year assumed 2027" in said and "Left out “No date”" in said and "Left out “No time”" in said
    assert "Check “AM slip”" in said
    assert schedulecal.read(None, default_zone="America/Chicago")[2][0].startswith("I couldn't read")


def test_ryte_sends_the_file(monkeypatch):
    asked = {}

    def ask(config, system, user, tool, *, max_tokens=900):
        asked.update(user=user, max_tokens=max_tokens)
        return CLAUDE
    monkeypatch.setattr(rytevoice, "_ask_claude", ask)
    sent = []

    async def send(content=None, *, embed=None, file=None, view=None):
        sent.append((content, file))
    config = SimpleNamespace(schedule=SimpleNamespace(timezone="America/Chicago"))
    asyncio.run(client._schedule_calendar(SimpleNamespace(send=send, requester_id=1), config, PASTED))
    content, file = sent[0]
    assert content.startswith("📅 **2 event(s)**, Jan 16 to Mar 20 2027:")
    assert "• Sat Jan 16  12:30 PM–2:30 PM  **Body Unfold (BU)**" in content
    assert "America/New York" in content and file.filename.endswith(".ics")
    assert "THE SCHEDULE:\nWV= Wellville" in asked["user"] and asked["max_tokens"] == 8000
    assert f"TODAY: {date.today().year}" in asked["user"] or "TODAY: " in asked["user"]


def test_nothing_pasted_says_how():
    sent = []

    async def send(content=None, **kw):
        sent.append(content)
    asyncio.run(client._schedule_calendar(SimpleNamespace(send=send, requester_id=1),
                                          SimpleNamespace(schedule=SimpleNamespace(timezone="America/Chicago")), "pls"))
    assert sent[0].startswith("Paste the schedule after it")
