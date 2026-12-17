"""The Agent Lead Lab daily board routine, as rules rather than clicks.

Four dated cards walk In Que -> Today -> Quality Check each day. By half past
eight every item still unticked has to land on tomorrow's card, on the *same
person's*
checklist and the *same card type*. Nicole's unfinished General items go to
Nicole's checklist on tomorrow's General card - not into Ops, not into a
general pile.

Everything here is pure: it takes the card and checklist dicts Trello returns
and works out what should happen. Nothing in this module writes to the board,
so the rules can be tested without an API key and a plan can be shown before
anything moves.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

# The four cards, by the words that identify them. Emoji are not part of the
# match: they get pasted inconsistently and a card is not a different card for
# having lost its gem.
CARD_KINDS = {
    "general": "💎 General",
    "ops": "💻 Ops",
    "ads": "📊 Ads",
    "lead_order": "Lead Order",
}

# Where a comment goes when nobody said which card. General is the one that
# holds "anything that is not ops or ads work", so it is the one that is wrong
# in the smallest way - and the card it landed on is named in the reply either
# way, so a wrong guess is one line away from being right.
FALLBACK_CARD = "general"

# The day, as three moves and a carry-over. From how it is actually run:
# "from In Que, by 9am the cards are moved to Today; Today by 6pm the cards are
# moved to Quality Check; by 8:30pm all checklist items that aren't checked are
# moved to next day's cards, which are on In Que."
IN_QUE = "In Que"
TODAY = "Today"
QUALITY_CHECK = "Quality Check"
DONE = "Done"

# The four looks at Done, named apart because the clock remembers what has run
# by name and each has to happen once. Two either side of the six o'clock
# move: the afternoon pair while there is still a working day to fix it in,
# and the evening pair once the cards have been through Quality Check. The names carry their times, so
# moving one means renaming it - which is the point: a step called 1530 that
# runs at half six is a lie somebody will read one day.
UNMARKED = (
    "unmarked_agents_1530",
    "unmarked_agents_1730",
    "unmarked_agents_1830",
    "unmarked_agents_1930",
)

# The spread, run four times rather than once. "we received new agent until
# 8pm so it has to spread every time after the 6pm and spread those
# remaining" - an agent whose card lands at ten to eight goes live tomorrow
# with no leads if the only sweep was at six. Each one places whoever is new
# and skips whoever is already on the card, so the later three are usually
# silent.
#
# The last is at half eight, immediately before the board rolls over, which is
# the last moment a line can reach today's Lead Order card.
SPREAD = (
    "spread_1800",
    "spread_1900",
    "spread_2000",
    "spread_2030",
)

# The one list the nightly archive is allowed to touch, by name. Nothing else
# on the board is read by it, let alone archived - see `jobs.aged_to_archive`.
AGED_DONE = "Aged Leads Order Done"

# Where a cut-up interview is filed, as a card naming the client with the
# segment stamps in its description.
MARKETING = "Marketing Department"

# The two rollovers, and which cards each one carries. Every kind belongs to
# exactly one of them, or a card is carried twice or not at all.
LATE_ROLLOVER = "late_rollover"
LATE_DONE = "late_done"
EVENING_KINDS = ("general", "ops")
LATE_KINDS = ("ads", "lead_order")

# (hour, minute, what happens). Local time on the board's own clock - the
# team's, not the server's.
#
# Six makes the setup card, two days out. Two days, not one: a setup card is
# worked the day before its agents go live, so the one made this morning has
# to be in In Que by this evening for tomorrow to work on it.
#
# Two things happen at half eight, in this order: "after you move those
# unchecked lists to their respective new list you move them to done". The
# carry has to read the cards while they are still the day's, so it goes
# first.
STEPS = (
    (6, 0, "make_setup"),
    (9, 0, "to_today"),
    # Half eleven, because "the in que cards comes in by 11am" - and the setup
    # card they belong to was made at six. Half an hour of margin, and a late
    # batch is reported rather than silently skipped.
    (11, 30, "link_setup"),
    (15, 30, UNMARKED[0]),
    (17, 30, UNMARKED[1]),
    (18, 0, "to_quality_check"),
    (18, 0, SPREAD[0]),
    (18, 30, UNMARKED[2]),
    (19, 0, SPREAD[1]),
    (19, 30, UNMARKED[3]),
    (20, 0, SPREAD[2]),
    # Before the rollover, which is the point of running it at half eight at
    # all: once the board has been carried, today's Lead Order card is not
    # where a new agent belongs any more.
    (20, 30, SPREAD[3]),
    (20, 30, "rollover"),
    (20, 30, "to_done"),
    # Ads and Lead Order are carried and finished at ten, not with the other
    # two at half eight: both are still being worked after the board has been
    # put to bed, and carrying them at half eight moves lines somebody is
    # about to tick. Ten is still the same day, so these read today's cards.
    (22, 0, LATE_ROLLOVER),
    # ...and then those two are finished, in that order: the carry has to read
    # them while they are still the day's.
    (22, 0, LATE_DONE),
    (22, 0, "archive_aged"),
)

STEP_NAMES = {
    "make_setup": "make the setup card for the day after tomorrow",
    "to_today": f"{IN_QUE} → {TODAY}",
    "link_setup": "put the setup card on tomorrow's Ads and Ops checklists",
    "to_quality_check": f"{TODAY} → {QUALITY_CHECK}",
    "to_done": f"{QUALITY_CHECK} → {DONE}",
    LATE_DONE: f"{QUALITY_CHECK} → {DONE} for Ads and Lead Order",
    "rollover": "carry the unfinished General and Ops items to tomorrow",
    LATE_ROLLOVER: "carry the unfinished Ads and Lead Order items to tomorrow",
    "to_lead_order": "put today's setup-card agents on today's Lead Order card",
    **{
        step: "put today's setup-card agents on today's Lead Order card"
        for step in SPREAD
    },
    **{
        step: f"the New Agent cards in {DONE} nobody has ticked"
        for step in UNMARKED
    },
    "archive_aged": f"archive the ticked cards in {AGED_DONE}",
}

# Where each move goes. The rollover and the 6am make move no cards, so
# neither is here.
STEP_LISTS = {
    "to_today": (IN_QUE, TODAY),
    "to_quality_check": (TODAY, QUALITY_CHECK),
    "to_done": (QUALITY_CHECK, DONE),
    LATE_DONE: (QUALITY_CHECK, DONE),
}

# The two steps that finish a card off. Which cards each one takes is in
# `walks_today`; they share a destination and differ only in what they carry.
DONE_STEPS = ("to_done", LATE_DONE)

# The end of a day, caught up the next morning when RYTE missed it - in the
# order they run. "why didnt ryte move these": restarted over ten o'clock, the
# Ads and Lead Order cards sat in Quality Check all the next day, because the
# catch-up only ever looked at today. The carry skips anything already on the
# next card and the move takes only cards dated that day or before, so running
# them late does what running them on time would have.
OVERNIGHT_CATCH_UP = ("rollover", "to_done", LATE_ROLLOVER, LATE_DONE, "archive_aged")

# Steps that must not be caught up hours after their time. Nothing needs it
# now that the late pair runs at ten on the same day; kept because the rule is
# what stopped a two-in-the-morning step running at dusk, and the next step
# somebody schedules overnight will want it.
NIGHT_STEPS: tuple[str, ...] = ()
CATCH_UP_UNTIL = 6

# Steps that only run Monday to Friday. The spread, because that is what was
# asked for - "every weekday at 6pm" - and because Friday's setup card is the
# one that covers Saturday, Sunday and Monday, so the weekend is already done
# by the time it arrives.
WEEKDAY_STEPS = frozenset(SPREAD)
SATURDAY = 5

# What somebody types to ask for a move, by where they want the cards to end
# up. Named for the destination because that is how anybody says it: "move
# them to Today", not "do the nine o'clock one".
MOVE_WORDS = (
    ("to_today", re.compile(r"\btoday\b", re.IGNORECASE)),
    ("to_quality_check", re.compile(r"\bquality\s*check\b|\bqc\b", re.IGNORECASE)),
    ("to_done", re.compile(r"\bdone\b", re.IGNORECASE)),
)


def time_of(step: str) -> tuple[int, int] | None:
    """When a step runs on its own, or None for one that only happens when asked."""
    return dict((name, (at, past)) for at, past, name in STEPS).get(step)


def clock(hour: int, minute: int = 0) -> str:
    """(15, 30) -> "3:30pm"; (6, 0) -> "6am". The way anybody says it."""
    told = f"{hour % 12 or 12}{'am' if hour < 12 else 'pm'}"
    return told if not minute else f"{hour % 12 or 12}:{minute:02d}{'am' if hour < 12 else 'pm'}"


def said_at(step: str) -> str:
    """The time a step runs, for the line it posts. "" if it has no hour."""
    when = time_of(step)
    return clock(*when) if when else ""


def move_named(text: str) -> str | None:
    """Which move somebody asked for, by the list they named."""
    said = " ".join((text or "").split())
    for step, pattern in MOVE_WORDS:
        if pattern.search(said):
            return step
    return None


#: Ryte making the "Agent Setup Going Live …" card at six each morning. Off
#: (17 Dec 2026): "make ryte stop doing that going forward". The rest of the
#: day still works with whatever setup card a person makes.
MAKE_SETUP_CARD = False


def steps_due(now, done_today: set[str]) -> list[str]:
    """Which of the day's steps should have happened by now and haven't.

    Catches up rather than skipping. RYTE is not always awake at nine, and a
    board still sitting in In Que at eleven is worse than one moved late - the
    team's cards are where they should be either way, just later.

    Catching up is right for a step that missed its hour by an hour or two.
    A step scheduled overnight is the exception - one that means "last night"
    has no business running at dusk - and NIGHT_STEPS is where those go.

    Ordered, because the 6pm move takes cards the 9am move put there.
    """
    weekend = now.weekday() >= SATURDAY
    return [
        step for hour, minute, step in STEPS
        if (now.hour, now.minute) >= (hour, minute) and step not in done_today
        and not (step in NIGHT_STEPS and now.hour >= CATCH_UP_UNTIL)
        and not (weekend and step in WEEKDAY_STEPS)
        and not (step == "make_setup" and not MAKE_SETUP_CARD)
    ]


_KIND_PATTERNS = (
    ("lead_order", re.compile(r"\blead\s*order\b", re.IGNORECASE)),
    ("general", re.compile(r"\bgeneral\b", re.IGNORECASE)),
    ("ops", re.compile(r"\bops\b", re.IGNORECASE)),
    ("ads", re.compile(r"\bads\b", re.IGNORECASE)),
)

# MM/DD/YY. The first date wins: one card is titled "Lead Order 08/14/26 -
# 8/16/26" and the day it belongs to is the one it starts on.
_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b")


_YESTERDAY = re.compile(r"\byesterday\b|\blast\s+night\b", re.IGNORECASE)
# A day typed into a command, where the year is usually left off.
_DAY_SAID = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")


WEEKDAYS = (
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
)
_TOMORROW = re.compile(r"\btomorrow\b", re.IGNORECASE)


_WEEKDAY_WORD = (r"(?:mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|"
                 r"sat(?:urday)?|sun(?:day)?)")
#: A schedule, not a day: Emanuel Cabanilla's "monday through saturday 8 am to
#: 8 pm" went looking for Monday's Ads card, 11/09, and said "No Ads card".
_WEEKDAY_RANGE = re.compile(rf"\b{_WEEKDAY_WORD}\.?\s*(?:through|thru|to|till|until|-|–|—|&|and)\s*"
                            rf"{_WEEKDAY_WORD}\b\.?", re.IGNORECASE)
_DAY_WORD = r"(today|tomorrow|yesterday|" + "|".join(WEEKDAYS) + r"|\d{1,2}/\d{1,2}(?:/\d{2,4})?)"
#: The day of the card itself, when no card's named - "for tomorrow's card",
#: "trello for monday". Not a day in what's being handed over.
_CARD_DAY = re.compile(rf"\b{_DAY_WORD}\s+(?:\w+\s+)?(?:card|cards|board|trello)\b"
                       rf"|\b(?:card|cards|board|trello)\s+(?:for\s+|on\s+)?{_DAY_WORD}\b", re.IGNORECASE)


def _weekday_named(said: str, *, today: date) -> date | None:
    """"monday" -> the next Monday on or after today.

    Forwards, because the cards somebody names by weekday are the ones still
    to come. Naming today's own weekday means today rather than a week away.
    """
    for number, name in enumerate(WEEKDAYS):
        if re.search(rf"\b{name}\b", said, re.IGNORECASE):
            return today + timedelta(days=(number - today.weekday()) % 7)
    return None


#: From this hour on the board's clock, a task for "today" is tomorrow's:
#: "if its after 8 and cards get moved on done, add this type on next day
#: aswell right? because we cant check the after 8 since we're out".
AFTER_HOURS = 20


def after_hours_day(text: str, *, today: date, hour: int) -> date | None:
    """The next day, when it's after hours and the words name no day - else
    None, and the day is the one they said."""
    if hour < AFTER_HOURS or comment_target(text, today=today)[2] != today or re.search(
            r"\btoday(?:['’]s)?\b", str(text or ""), re.IGNORECASE):
        return None
    return today + timedelta(days=1)


def day_named(text: str, *, today: date) -> date | None:
    """The day somebody asked about, or None when they meant today.

    "rollover yesterday" is how last night's skipped cards get carried in the
    morning: the rollover always works from a day to the day after it, so
    running it today would read today's cards and miss the ones held back.
    """
    said = _WEEKDAY_RANGE.sub(" ", " ".join((text or "").split()))
    if _YESTERDAY.search(said):
        return today - timedelta(days=1)
    if _TOMORROW.search(said):
        return today + timedelta(days=1)
    found = _DAY_SAID.search(said)
    if not found:
        # A date beats a weekday when both are written: "monday 08/31" is one
        # day said twice, and the numbers are the half that can't be off by a
        # week.
        return _weekday_named(said, today=today)
    month, day, year = found.groups()
    number = int(year) + (2000 if year and int(year) < 100 else 0) if year else today.year
    try:
        return date(number, int(month), int(day))
    except ValueError:
        return None


# "on the monday general card", and the two other words people reach for
# without thinking about it. Franklin wrote "comment to general card today"
# three times in a row and got the help text three times.
#
# Not "in" or "into": "we are behind in lead order" would be read as a comment
# on the lead order card, and the half of the sentence before it thrown away.
_ONTO = "on|onto|to"
_ON = re.compile(rf"\s+(?:{_ONTO})\s+", re.IGNORECASE)
_OPENERS = frozenset(_ONTO.split("|"))

# The words a card can be named with, and nothing else. Everything from "on"
# up to the first word that isn't one of these is the card; the rest is what
# to say. "card" ends the phrase itself, so "on monday general card general
# cleanup" doesn't swallow the first word of the comment.
_CARD_WORDS = {
    *_OPENERS, "the", "for", "general", "ops", "ads", "lead", "order",
    "orders", "today", "tomorrow", "yesterday", *WEEKDAYS,
}
_ENDS_IT = {"card", "cards"}
_PLAIN_DAYS = {"today", "tomorrow", "yesterday"}


def _leading_card(said: str) -> tuple[str, str] | None:
    """("on monday general card", "the rest"), when the card is named first."""
    words = said.split()
    if not words or words[0].lower() not in _OPENERS:
        return None

    taken = 0
    for word in words:
        plain = word.lower().strip(".,:;")
        if plain in _ENDS_IT:
            taken += 1
            break
        if plain in _CARD_WORDS or _DAY_SAID.fullmatch(plain):
            taken += 1
            continue
        break

    # "general card today" - the day said after the card instead of before it,
    # which is how Franklin says it. Only the three unambiguous ones and a
    # written date: a weekday here is far more likely to be the first word of
    # the comment ("on general card monday meeting went well") than the day
    # the card belongs to, and taking it costs the comment its subject.
    #
    # And never the last word, or "comment on general card today" would post
    # an empty comment instead of asking what to say.
    while taken < len(words) - 1:
        plain = words[taken].lower().strip(".,:;").removesuffix("'s").removesuffix("s'")
        if plain in _PLAIN_DAYS or _DAY_SAID.fullmatch(plain):
            taken += 1
            continue
        break

    head = " ".join(words[:taken])
    return (head, " ".join(words[taken:])) if kinds_named(head) else None


def comment_target(text: str, *, today: date) -> tuple[str, str | None, date]:
    """(what to say, which card, which day) out of one sentence.

    Both ways round, because both are how people say it:

        comment leads went out late on monday general
        comment on monday general card Spanish lead discount 15% off
        comment to general card today <links>

    Said last, the split is at the *rightmost* "on" whose tail actually names
    one of the four cards, so a comment carrying an "on" of its own survives -
    "check the numbers on the ads on monday general" keeps the first half.

    Said first, the card runs from "on" to the first word that isn't part of
    naming one, and everything after it is the comment.

    No named card comes back as None rather than a guess. Commenting on the
    wrong card is a message somebody reads as being about their work.
    """
    said = " ".join((text or "").split())
    # "on today's general card" - the day with an 's on it is still the day.
    said = re.sub(
        r"\b(today|tomorrow|yesterday|" + "|".join(WEEKDAYS) + r")['’]s\b", r"\1", said,
        flags=re.IGNORECASE,
    )

    first = _leading_card(said)
    if first is not None:
        head, rest = first
        return rest.strip(" -–—:,"), kinds_named(head)[0], day_named(head, today=today) or today

    for found in reversed(list(_ON.finditer(said))):
        tail = said[found.start():]
        kinds = kinds_named(tail)
        if kinds:
            return (
                said[:found.start()].strip(" -–—:,"),
                kinds[0],
                day_named(tail, today=today) or today,
            )
    # No card named: the day only when it's the card's - "start monday" or
    # "monday through saturday" is the client's, not the board's.
    card_day = _CARD_DAY.search(_WEEKDAY_RANGE.sub(" ", said))
    picked = next((one for one in (card_day.groups() if card_day else ()) if one), "")
    return said, None, (day_named(picked, today=today) if picked else None) or today


# "and tag nicole:", "tag nicole and therese", "please tag nic0l3". The names
# run to a colon or to the end of the line, because what comes after the colon
# is the thing being handed over.
_TAG_ASKED = re.compile(
    r"(?:\band\s+)?(?:\bplease\s+)?\btags?\s+"
    r"(?P<who>[A-Za-z0-9_. ]+?(?:\s*(?:,|&|\band\b)\s*[A-Za-z0-9_. ]+?)*)"
    # Not the colon of a link: "tag therese ... https://trello.com/c/..."
    # lost its "https:" and went on the board as "//trello.com/...".
    r"\s*(?::(?!//)|$)",
    re.IGNORECASE,
)
_AND_ALSO = re.compile(r"\s*(?:,|&|\band\b)\s*", re.IGNORECASE)


def who_is_known(members) -> dict:
    """{what somebody might be called: their Trello username}.

    Usernames, full names, and first names that belong to only one person on
    the board - two Nicoles and the first name is not a way of saying either.
    """
    found: dict[str, str] = {}
    firsts: dict[str, set] = {}
    for one in members or []:
        username = " ".join(str((one or {}).get("username") or "").split())
        if not username:
            continue
        full = " ".join(str((one or {}).get("fullName") or "").split())
        found[username.casefold()] = username
        if full:
            found[full.casefold()] = username
            firsts.setdefault(full.split()[0].casefold(), set()).add(username)
    for first, who in firsts.items():
        if len(who) == 1 and first not in found:
            found[first] = next(iter(who))
    # What the team calls each other, as Franklin wrote it down - these win
    # over anything read off the member list.
    # Only handles that are on the board: one that isn't can't be tagged.
    on_board = set(found.values())
    found.update({name: who for name, who in TEAM_HANDLES.items() if who in on_board})
    return found


#: Every name the team goes by, and whose Trello handle it is.
TEAM_HANDLES = {
    "kc": "kharylmayecanizares", "kharyl": "kharylmayecanizares",
    "kath": "kathleenmarie15", "kathleen": "kathleenmarie15",
    "therese": "thereseguba",
    "faith": "faithhannahcalla",
    "nicole": "nic0l3", "nics": "nic0l3",
    "arnold": "tretarpley", "tre": "tretarpley",
    "jen": "jenniferhashisaki2", "jenn": "jenniferhashisaki2", "jennifer": "jenniferhashisaki2",
    "kenneth": "kennethwalsh", "k2": "kennethwalsh",
}


_TAG_WORD = re.compile(r"(?:(?<=\s)|^)(?:and\s+|&\s+)?(?:please\s+|pls\s+)?tag\s+", re.IGNORECASE)


def tag_phrase_out(text: str, known) -> tuple[str, list[str]]:
    """"add to trello and tag Therese <the SID and token>" - the "and tag
    Therese" taken out of what's said, the names as handles. Names are read
    one, two or three words at a time against `known`, joined by "and" or a
    comma, and stop at the first word that isn't one: what follows on the
    same line is the thing being said. Nothing recognised, nothing changed."""
    said = str(text or "")
    handles: list[str] = []
    for found in reversed(list(_TAG_WORD.finditer(said))):
        rest = said[found.end():]
        words = list(re.finditer(r"[^\s,&]+|,|&", rest))
        at, end, names = 0, None, []
        while at < len(words):
            if names and words[at].group(0).casefold() in (",", "&", "and"):
                at += 1
                continue
            took = None
            for size in (3, 2, 1):
                if at + size > len(words):
                    continue
                name = " ".join(one.group(0).lstrip("@").strip(".:;!?") for one in words[at:at + size])
                if (known or {}).get(name.casefold()):
                    took = (size, known[name.casefold()])
                    break
            if took is None:
                break
            names.append(took[1])
            at += took[0]
            end = words[at - 1].end()
        if not names:
            continue
        tail = rest[end:]
        said = (said[:found.start()].rstrip(" ,") + (" " if tail[:1] not in ("\n", "") else "") + tail.lstrip(" :,-–—")).strip()
        for one in reversed(names):
            if one not in handles:
                handles.insert(0, one)
    return said, handles


def people_named(text: str, members) -> list[str]:
    """The Trello usernames of team members a sentence names - "Nicole needs
    to cap Michael Greff at 10/day" names Nicole. "if they mention any name,
    @ them on trello". Full names, or a first name only one member has; not
    a first name followed by a capitalised word that isn't their surname -
    "Michael Greff" is an agent, not Michael on the team."""
    said = " ".join(str(text or "").split())
    found: list[str] = []
    firsts: dict[str, list] = {}
    for one in members or []:
        username = str((one or {}).get("username") or "").strip()
        full = " ".join(str((one or {}).get("fullName") or "").split())
        if not username or not full:
            continue
        firsts.setdefault(full.split()[0].casefold(), []).append((username, full))
        if re.search(rf"(?<![\w@]){re.escape(full)}(?!\w)", said, re.IGNORECASE) and username not in found:
            found.append(username)
    on_board = {str((one or {}).get("username") or "").strip() for one in members or []}
    for first, who in firsts.items():
        # A first name on Franklin's list is that person's, and read below.
        if len(who) != 1 or who[0][0] in found or len(first) < 3 or TEAM_HANDLES.get(first) in on_board:
            continue
        username, full = who[0]
        surname = full.split()[1] if len(full.split()) > 1 else ""
        for hit in re.finditer(rf"(?<![\w@]){re.escape(first)}(?!\w)\s*(\S*)", said, re.IGNORECASE):
            after = hit.group(1)
            if after[:1].isupper() and after.casefold().strip(".,:;!?") != surname.casefold():
                continue
            found.append(username)
            break
    # The names the team goes by - "kath can you cap him", "ask KC". Not a
    # name followed by a capitalised word that isn't a surname: "Faith Smith"
    # is somebody else.
    lines = str(text or "")
    for name, username in TEAM_HANDLES.items():
        if username in found or username not in on_board:
            continue
        for hit in re.finditer(rf"(?<![\w@]){re.escape(name)}(?!\w)[ \t]*(\S*)", lines, re.IGNORECASE):
            if hit.group(1)[:1].isupper() and not _a_surname_of(username, hit.group(1), members):
                continue
            # "K2: @Franklin collate all logins" - who said it, not who it's for.
            at_line_start = lines[:hit.start()].rstrip(" \t")[-1:] in ("", "\n")
            if at_line_start and lines[hit.start() + len(name):][:1] == ":":
                continue
            found.append(username)
            break
    return sorted(found, key=lambda who: _first_said(who, said, members))


def _first_said(username: str, said: str, members) -> int:
    """Where in what's said this person is first named - tags go in the
    order the names were written."""
    names = [name for name, who in TEAM_HANDLES.items() if who == username]
    for one in members or []:
        if str((one or {}).get("username") or "").strip() == username:
            full = " ".join(str(one.get("fullName") or "").split())
            names += [full, *full.split()[:1]]
    at = [hit.start() for name in names if name
          for hit in [re.search(rf"(?<![\w@]){re.escape(name)}(?!\w)", said, re.IGNORECASE)] if hit]
    return min(at, default=len(said))


def _a_surname_of(username: str, word: str, members) -> bool:
    """Whether `word` is the surname the member with this handle goes by."""
    word = word.casefold().strip(".,:;!?")
    for one in members or []:
        if str((one or {}).get("username") or "").strip() == username:
            parts = " ".join(str(one.get("fullName") or "").split()).split()
            return len(parts) > 1 and word in {part.casefold() for part in parts[1:]}
    return False


def tag_asked(text: str, known) -> tuple[str, list[str], list[str]]:
    """(what is left to say, who to tag, who was not recognised).

    "add to general card today and tag nicole: <three card links>" is a
    comment carrying an instruction, and posting it whole puts the words "and
    tag nicole" on the board and tags nobody. The instruction comes out and
    the names become real mentions, which is the only thing that reaches her.

    `known` maps a name to a Trello username - usernames, full names and first
    names that belong to only one person. Checked against it rather than
    guessed at by shape, because "tag the card as done" is a comment with the
    word tag in it, and a shape rule read "the card as done" as somebody's
    name and posted an empty comment. Nothing recognised leaves the sentence
    exactly as it was: nobody should have to know this exists to write it.
    """
    said = " ".join((text or "").split())
    found = _TAG_ASKED.search(said)
    if not found:
        return text, [], []
    # "tag nicole, tag kath" - the second "tag" is the asking again, not
    # part of Kath's name.
    names = [
        re.sub(r"^(?:please\s+|pls\s+)?tags?\s+", "", " ".join(one.split()), flags=re.IGNORECASE)
        for one in _AND_ALSO.split(found.group("who"))
        if one and one.strip()
    ]
    handles, strangers, rest = [], [], []
    for at, one in enumerate(names):
        who = (known or {}).get(one.casefold())
        if who and who not in handles:
            handles.append(who)
        elif who:
            continue
        elif len(one.split()) >= 3:
            # "tag nicole, tag therese, can you take a look" - a sentence,
            # not somebody's name: it and what follows are the message. A
            # name at the front of it is still a tag - "tag therese new
            # sheet for petar".
            words = one.split()
            for size in (2, 1):
                lead = (known or {}).get(" ".join(words[:size]).casefold())
                if lead:
                    if lead not in handles:
                        handles.append(lead)
                    words = words[size:]
                    break
            rest = [" ".join(words), *names[at + 1:]]
            break
        else:
            strangers.append(one)
    if not handles:
        return text, [], []
    left = (said[:found.start()] + " " + ", ".join(rest) + " " + said[found.end():]).strip(" -–—:,")
    return " ".join(left.split()), handles, strangers


# "rollover all" - every card at once, which is not what a bare rollover does
# any more. "rollover late" is the ten o'clock pair on their own.
ALL_KINDS = re.compile(r"\ball\b|\beverything\b|\bfour\b", re.IGNORECASE)
LATE_ASKED = re.compile(r"\blate\b|\bten\b|\b10\s*pm\b", re.IGNORECASE)


def rollover_kinds(text: str) -> tuple[str, ...] | None:
    """Which cards a typed rollover covers. None means "whichever was named".

    A bare `trello rollover` used to mean all four, which does not match what
    the board does: General and Ops are carried at half eight and Ads and Lead
    Order at ten, because those two are still being worked after the others
    have been put to bed. Typing it at nine and having it carry Lead Order
    moves lines somebody is about to tick.

    So a bare one is the half-eight pair, `late` is the ten o'clock pair, and
    `all` is everything - said out loud rather than assumed either way.
    """
    said = " ".join((text or "").split())
    if ALL_KINDS.search(said):
        return EVENING_KINDS + LATE_KINDS
    if LATE_ASKED.search(said):
        return LATE_KINDS
    if kind_named(said):
        return None
    return EVENING_KINDS


def kind_named(text: str) -> str | None:
    """Which of the four somebody meant, or None for all of them.

    "rollover general" is how you try this on one card before trusting it with
    the board. The words are the same ones that identify the cards, so nobody
    has to learn a second vocabulary for it.
    """
    said = " ".join((text or "").split())
    for kind, pattern in _KIND_PATTERNS:
        if pattern.search(said):
            return kind
    return None


# "rollover skip ads" - hold one card back tonight. "unskip" and "skip none"
# take it off again, and both are checked before `skip` so that "unskip" is
# not read as somebody asking to skip.
UNSKIP = re.compile(r"\bunskip\b|\bskip\s+(?:none|nothing)\b|\bcarry\s+all\b", re.IGNORECASE)
SKIP = re.compile(r"\bskip\b|\bexcept\b|\bhold\s+back\b|\bdo\s*n[o']?t\s+carry\b", re.IGNORECASE)


def kinds_named(text: str) -> list[str]:
    """Every one of the four somebody named, in the order the table has them.

    More than one, unlike `kind_named` - "skip ads and ops" is two cards held
    back, and answering with the first would quietly carry the second.
    """
    said = " ".join((text or "").split())
    return [kind for kind, pattern in _KIND_PATTERNS if pattern.search(said)]


def skip_asked(text: str) -> tuple[str, list[str]] | None:
    """("hold"|"release", kinds) when somebody asked about skipping, else None.

    An empty kinds list on a release means all of them; on a hold it means
    somebody said "skip" and named no card, which is a question rather than an
    instruction and is answered as one.
    """
    said = " ".join((text or "").split())
    if UNSKIP.search(said):
        return "release", kinds_named(said)
    if SKIP.search(said):
        return "hold", kinds_named(said)
    return None


def parse_card_title(title: str) -> tuple[str, date] | None:
    """('general', date(2026, 8, 20)) for `💎 General 08/20/26`, else None.

    Returns None for everything that isn't one of the four - `Agent Setup Going
    Live Thursday 08/20` sits in the same lists and must not be picked up.
    """
    text = title or ""
    if re.search(r"agent\s+setup", text, re.IGNORECASE):
        return None

    found = _DATE.search(text)
    if not found:
        return None

    month, day, year = (int(part) for part in found.groups())
    if year < 100:
        year += 2000
    try:
        when = date(year, month, day)
    except ValueError:
        return None

    for kind, pattern in _KIND_PATTERNS:
        if pattern.search(text):
            return kind, when
    return None


def daily_cards(cards: list[dict]) -> dict[tuple[str, date], dict]:
    """Index the four daily cards in a list by (kind, date)."""
    found: dict[tuple[str, date], dict] = {}
    for card in cards:
        key = parse_card_title(str(card.get("name", "")))
        if key:
            found[key] = card
    return found


def cards_for(cards: list[dict], day: date) -> dict[str, dict]:
    """The four cards for one day, keyed by kind. Missing kinds are absent.

    A card with one date belongs to that day. A card spanning several - "Lead
    Order 08/29/26-8/31/26" - belongs to the *last* of them, because that is
    the night its unticked items have to move on: rolling it over on the
    Saturday would carry work nobody had started yet, and rolling it over
    every night would carry the same lines three times.

    To find the card an agent going live today belongs on, which is any day the
    range covers, see `cards_covering`.
    """
    found: dict[str, dict] = {}
    for (kind, first), card in daily_cards(cards).items():
        spans = card_days(str(card.get("name", "")))
        ends = spans[-1] if spans else first
        if ends != day:
            continue
        # A card whose own single day this is beats a range that ends on it.
        if kind not in found or first == day:
            found[kind] = card
    return found


# A card titled "Lead Order 08/29/26-8/31/26" covers three days. Further apart
# than this and the two dates are not a range, they are a typo - and spreading
# one card across a fortnight is worse than not finding it.
MOST_DAYS_SPANNED = 7


def card_days(title: str) -> list[date]:
    """Every day a card's title covers, in order.

    One date is one day. Two are the ends of a range and every day between them
    belongs to that card: "Lead Order 08/29/26-8/31/26" is the Lead Order card
    on the Saturday, the Sunday and the Monday.
    """
    days: list[date] = []
    for month, day, year in _DATE.findall(title or ""):
        month, day, year = int(month), int(day), int(year)
        try:
            days.append(date(year + 2000 if year < 100 else year, month, day))
        except ValueError:
            continue
    if len(days) < 2:
        return days[:1]

    first, last = min(days), max(days)
    span = (last - first).days
    if not 0 < span <= MOST_DAYS_SPANNED:
        return [first]
    return [first + timedelta(days=step) for step in range(span + 1)]


def cards_covering(cards: list[dict], day: date) -> dict[str, dict]:
    """The four cards covering a day, ranges included.

    What an agent going live today needs. All four cards existed for the 31st
    and RYTE reported the Lead Order one missing, because that card is titled
    "Lead Order 08/29/26-8/31/26" and only its first date was indexed - so
    Johan Castro, Brandon Nguyen, Connor Swartz and Luis Vergara sat in In Que
    on the morning they were meant to go live.
    """
    found: dict[str, dict] = {}
    for card in cards or []:
        title = str(card.get("name", ""))
        key = parse_card_title(title)
        if not key:
            continue
        kind, first = key
        if day != first and day not in card_days(title):
            continue
        # A card whose own day this is beats a range that merely includes it.
        if kind not in found or day == first:
            found[kind] = card
    return found


def why_missing(cards: list[dict], kind: str, wanted: date) -> str:
    """What to say about a card that should exist for a day and doesn't.

    Usually because the date on it is not the date it looks like. A card
    titled `General 08/26/25` reads as tomorrow's at a glance and sorts as
    last year's, so "there is no card for tomorrow" is true and useless -
    the card is right there with a typo in it.
    """
    dates = sorted(
        when for (found, when) in daily_cards(cards) if found == kind
    )
    same_look = [
        when for when in dates
        if (when.month, when.day) == (wanted.month, wanted.day) and when != wanted
    ]
    if same_look:
        return f"there's one dated {same_look[0]:%m/%d/%y} — the year on it is wrong"

    ahead = [when for when in dates if when > wanted]
    if ahead:
        return f"the next one I can see is {ahead[0]:%a %b %d}"
    return "nothing dated after today"


# How far forward to look for somewhere to put tonight's unfinished work. A
# week covers a weekend and a card Zapier missed; past that, the card is not
# late, it is gone.
LOOK_AHEAD = 7


def carry_onto(cards: list[dict], kind: str, tomorrow: date) -> tuple[dict, date] | None:
    """The card this kind's unfinished items should move onto, and its day.

    Tomorrow's when there is one, and otherwise the next one there is. On a
    Friday there is no Saturday General card and the next is Monday's - and
    refusing to carry because tomorrow is missing leaves the work on a card
    that goes to Done twenty minutes later, which loses it.
    """
    for ahead in range(LOOK_AHEAD):
        when = tomorrow + timedelta(days=ahead)
        found = cards_covering(cards, when).get(kind)
        if found is not None:
            return found, when
    return None


def missing_kinds(cards: list[dict], day: date) -> list[str]:
    """Which of the four didn't get generated - Lead Order has gone missing before.

    A card covering the day counts as present. The weekend Lead Order card is
    titled with the Saturday and worked through Monday; calling it missing on
    the Sunday sends somebody looking for a card that is already on the board.
    """
    present = cards_covering(cards, day)
    return [kind for kind in CARD_KINDS if kind not in present]


# ------------------------------------------------------------------ rollover


@dataclass
class Leftover:
    """One unticked item, and everything needed to decide what to do with it."""

    person: str
    name: str
    carries_link: bool = False
    # A linked card whose badge already reads Done while the box stays unticked.
    # The work looks finished and nobody ticked it, so it is not ours to decide.
    looks_done: bool = False
    # Already sitting on tomorrow's card. The write step has always skipped
    # these; the plan needs to know as well, or it offers to move thirteen
    # items and moves four, and somebody reasonably thinks it went wrong.
    already: bool = False
    times_rolled: int = 0

    @property
    def stuck(self) -> bool:
        """Rolled forward enough times that moving it again silently is wrong."""
        return self.times_rolled >= 3


@dataclass
class RolloverPlan:
    kind: str
    from_title: str
    to_title: str
    leftovers: list[Leftover] = field(default_factory=list)
    # Person checklists that tomorrow's card doesn't have yet. The generated
    # cards have arrived with no checklists at all, so this is the normal case
    # rather than an error.
    checklists_to_create: list[str] = field(default_factory=list)

    @property
    def needs_a_look(self) -> list[Leftover]:
        """Worth a line of its own. Every one of these is still carried.

        An item on the board unticked is work not done, and work not done goes
        onto tomorrow's card - "just carry unticked task for all card". What a
        line here buys is that a task on its sixth day is *said*, rather than
        moved quietly for a week while everyone assumes somebody is on it.
        """
        return [
            item for item in self.leftovers
            if not item.already and (item.looks_done or item.stuck)
        ]

    @property
    def carried(self) -> list[Leftover]:
        return [
            item for item in self.leftovers
            if not item.looks_done and not item.already
        ]


def unchecked(checklists: list[dict]) -> list[tuple[str, dict]]:
    """(person, item) for every item still unticked, in board order.

    Checklist names are people, so the name is the routing information: it
    decides whose list the item lands on tomorrow.
    """
    found = []
    for checklist in checklists or []:
        person = str(checklist.get("name") or "").strip()
        for item in checklist.get("checkItems") or []:
            if str(item.get("state")) != "complete":
                found.append((person, item))
    return found


def plan_rollover(
    kind: str,
    *,
    source_card: dict,
    source_checklists: list[dict],
    target_card: dict,
    target_checklists: list[dict],
    done_lookup=None,
    history: dict[str, int] | None = None,
) -> RolloverPlan:
    """Work out exactly what should move from today's card onto tomorrow's.

    `done_lookup` answers "is this linked card already in Done?" for the
    ambiguous case. `history` counts how many days each item has already been
    carried, so one that keeps reappearing gets raised rather than moved again.
    """
    from . import trello

    history = history or {}
    plan = RolloverPlan(
        kind=kind,
        from_title=str(source_card.get("name", "")),
        to_title=str(target_card.get("name", "")),
    )

    existing = {
        " ".join(str(c.get("name") or "").split()).casefold() for c in target_checklists or []
    }
    # Keyed the same way the write step keys it - person and item together, so
    # Nicole's line does not count as already there because Kath has one that
    # reads the same.
    on_target = {
        (
            " ".join(str(c.get("name") or "").split()).casefold(),
            " ".join(str(held.get("name") or "").split()),
        )
        for c in target_checklists or []
        for held in c.get("checkItems") or []
    }
    wanted: list[str] = []

    for person, item in unchecked(source_checklists):
        name = str(item.get("name") or "")
        carries_link = trello.item_is_link(name)
        looks_done = False
        if carries_link and done_lookup is not None:
            looks_done = bool(done_lookup(trello.linked_card_id(name)))

        plan.leftovers.append(
            Leftover(
                person=person,
                name=name,
                carries_link=carries_link,
                looks_done=looks_done,
                already=(
                    " ".join(person.split()).casefold(), " ".join(name.split())
                ) in on_target,
                times_rolled=history.get(item_key(kind, person, name), 0),
            )
        )

        key = " ".join(person.split()).casefold()
        if person and key not in existing and person not in wanted:
            wanted.append(person)

    plan.checklists_to_create = wanted
    return plan


def item_key(kind: str, person: str, name: str) -> str:
    """A stable identity for an item across days, for counting rollovers."""
    return f"{kind}|{' '.join(person.split()).casefold()}|{' '.join((name or '').split())}"


def day_before(day: date) -> date:
    """The day a two-in-the-morning step is actually working on."""
    return day - timedelta(days=1)


FRIDAY = 4


#: The days the team is out - "were out tomorrow friday and we'll back
#: monday so Therese or the team has to setup friday going live until monday
#: going live". Kept in state/team-off.json as ISO dates.
OFF_FILE = "team-off.json"


def _off_path():
    from .state import _state_dir

    return _state_dir() / OFF_FILE


def days_off() -> set[date]:
    import json

    try:
        said = json.loads(_off_path().read_text())
    except (OSError, ValueError):
        return set()
    found = set()
    for one in said if isinstance(said, list) else []:
        try:
            found.add(date.fromisoformat(str(one)))
        except ValueError:
            continue
    return found


def set_days_off(days, *, today: date, clear: bool = False) -> set[date]:
    """The team's days out, with `days` added (or all of them cleared) and
    any that have passed dropped. What's kept."""
    import json

    # The past two weeks' kept too: Monday's order audit reaches back over
    # Friday's day out.
    kept = set() if clear else {one for one in days_off() if one >= today - timedelta(days=14)}
    kept |= {one for one in days or () if one >= today}
    path = _off_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(one.isoformat() for one in kept)))
    return kept


def days_off_said(text: str, *, today: date) -> list[date]:
    """The days a "team off ..." names - "friday", "tomorrow", "10/30 and
    11/02", "friday and monday"."""
    found = []
    for bit in re.split(r"\s*(?:,|&|/(?!\d)|\band\b|\bthrough\b|\bto\b)\s*", str(text or ""), flags=re.IGNORECASE):
        day = day_named(bit, today=today)
        if day is not None and day not in found:
            found.append(day)
    return found


def _usual_through(day: date) -> date:
    return day + timedelta(days=3 if day.weekday() == FRIDAY else 1)


def chased_through(day: date) -> date:
    """The last launch day worth chasing about on `day`.

    Tomorrow, except on a Friday - and then Monday. Nobody is at the board on
    Saturday or Sunday, and the setup card that covers those two days covers
    the Monday with them: one card, "Saturday-Monday", worked on the Friday. So
    all three are set up before anybody goes home, and all three want ticking
    before anybody goes home. Asking on the Monday morning is asking after the
    leads have already started flowing.

    And through the team's days out: the day before them is the last day
    anybody sets up whatever those days would have.
    """
    through, off, at = _usual_through(day), days_off(), day
    # Each day out after this one, and a weekend straight after one: Friday
    # out is the Saturday-Monday card's setups as well.
    while next_day(at) in off or (next_day(at).weekday() >= 5 and (at in off or (at != day and at.weekday() >= 5))):
        at = next_day(at)
        through = max(through, _usual_through(at))
    return through


def days_chased(day: date) -> str:
    """"today or tomorrow", or "today through Monday" - what was looked at."""
    through = chased_through(day)
    if through == next_day(day):
        return "today or tomorrow"
    return f"today through {through:%A}"


def next_day(day: date) -> date:
    """The day a rollover targets. Deliberately the next calendar day.

    The cards are generated daily including weekends, so this does not skip
    them the way the blog scheduler does.
    """
    return day + timedelta(days=1)


def summarise(plans: list[RolloverPlan], *, missing=()) -> str:
    """A short report of a rollover, for reading before anything is written.

    No plans has two quite different causes and they were being reported as
    the same one. Everything ticked is a day finished; nowhere to put it is a
    card Zapier has not made yet, and saying the first when it is the second
    sends somebody looking at the wrong thing.
    """
    if not plans:
        return (
            "Nothing to roll over — there's no card for tomorrow to move it onto."
            if missing else
            "Nothing to roll over — every item is ticked."
        )

    lines = []
    for plan in plans:
        # Everything unticked, which is everything that moves. The heading and
        # the button have to agree: they disagreed once, and the only way to
        # find out which was true was counting ticks on the card by hand.
        carried = plan.carried
        label = CARD_KINDS.get(plan.kind, plan.kind)
        lines.append(f"**{label}** — {len(carried)} item(s) → `{plan.to_title}`")
        by_person: dict[str, int] = {}
        for item in carried:
            by_person[item.person] = by_person.get(item.person, 0) + 1
        for person, count in by_person.items():
            new = " (new checklist)" if person in plan.checklists_to_create else ""
            lines.append(f"  • {person}: {count}{new}")
        for item in plan.needs_a_look:
            # Moving either way. Four days on the same line is the card
            # telling somebody something.
            why = "already Done but unticked" if item.looks_done else (
                f"carried {item.times_rolled} days running"
            )
            lines.append(f"  ⚠ {item.person}: {_short(item.name)} — {why}")
    return "\n".join(lines)


def _short(name: str, limit: int = 60) -> str:
    text = " ".join((name or "").split())
    return text if len(text) <= limit else text[:limit] + "…"
