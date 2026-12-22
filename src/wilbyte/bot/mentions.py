"""Turn an @mention into a pipeline action.

    @RYTE https://youtube.com/playlist?list=PL... 3          -> run, limit 3
    @RYTE draft https://youtu.be/abc                         -> run as draft
    @RYTE plan https://youtube.com/playlist?list=PL...       -> plan
    @RYTE status                                             -> status
    @RYTE cover Aged, Fresh, Premium | Why Agents Stall      -> cover

Deliberately forgiving about word order - a link plus a number in any
arrangement is the common case, and it should just work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MENTION_RE = re.compile(r"<@!?\d+>")
ROLE_MENTION_RE = re.compile(r"<@&\d+>")
URL_RE = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/\S+", re.IGNORECASE)
BARE_PLAYLIST_RE = re.compile(r"\b((?:PL|UU|OL|FL|RD)[A-Za-z0-9_-]{10,})\b")
# "3", "3 posts", "x3", "limit 3", "next 3". The x-prefixed form needs its own
# branch because there is no word boundary between the "x" and the digit.
COUNT_RE = re.compile(
    r"\bx(\d{1,2})\b"
    r"|(?:\blimit\s+|\bnext\s+)(\d{1,2})\b"
    r"|\b(\d{1,2})\b(?:\s*(?:posts?|videos?|vids?))?"
)

ACTION_WORDS = {
    "plan": "plan",
    "preview": "plan",
    "queue": "plan",
    "status": "status",
    "state": "status",
    "ledger": "status",
    # What is actually on the calendar, as opposed to how many days are taken.
    "schedule": "schedule",
    "scheduled": "schedule",
    "calendar": "schedule",
    "upcoming": "schedule",
    "cover": "cover",
    "thumbnail": "cover",
    "thumb": "cover",
    "learn": "learn",
    "train": "learn",
    "remember": "learn",
    "ingest": "learn",
    "study": "learn",
    "corpus": "corpus",
    "library": "corpus",
    "memory": "corpus",
    "knowledge": "corpus",
    # What GHL is really storing on each post, for when it accepts a schedule
    # date and then doesn't keep it.
    "fields": "fields",
    "raw": "fields",
    "inspect": "fields",
    # One controlled experiment: does a future date alone schedule a post?
    "datetest": "datetest",
    # Which posts were written but never made it to GHL.
    "missed": "missed",
    "missing": "missed",
    "leftover": "missed",
    "leftovers": "missed",
    "unposted": "missed",
    # Drop calendar days held by posts that were deleted in GHL.
    "cleanup": "reconcile",
    "reconcile": "reconcile",
    "tidy": "reconcile",
    "sync": "reconcile",
    # What Zoom and Fathom will actually hand over. A call that can't be found
    # looks the same whether the app is misconfigured or the recording simply
    # belongs to someone else's account - this is what tells the two apart.
    "calls": "calls",
    "zoom": "calls",
    "visible": "calls",
    # The monthly report for the Levinson agency: which of the agents they
    # sent us actually paid, and for how much.
    "levinson": "levinson",
    "levison": "levinson",
    # Sweep Zoom and Fathom now rather than waiting for the next check.
    "sweep": "sweep",
    "catchup": "sweep",
    # Read the SOP channel's history and file what was posted before RYTE
    # was watching it.
    "backfill": "backfill",
    "history": "backfill",
    # Read the SOP page that existed before RYTE did.
    "index": "index",
    "reindex": "index",
    # Which days the blog goes out on, and re-laying what is already booked
    # when that changes.
    "weekends": "weekends",
    "weekend": "weekends",
    "everyday": "weekends",
    "rearrange": "rearrange",
    "reschedule": "rearrange",
    "reshuffle": "rearrange",
    "relay": "rearrange",
    "compact": "rearrange",
    # The daily Trello board. Everything that touches it is said with the word
    # "trello" in front - `trello board`, `trello rollover` - so the board's
    # commands read as one set rather than as loose words that happen to exist.
    # The bare words still work, because breaking what already worked to
    # rename it would be its own small betrayal.
    "board": "board",
    "rollover": "rollover",
    "carryover": "rollover",
    "move": "move",
    "agents": "agents",
    "agent": "agents",
    # The New Agent cards sitting in Done that nobody ticked. RYTE looks twice
    # an afternoon on his own; this is for looking now.
    "unticked": "unticked",
    "unchecked": "unticked",
    # The nightly clear-out of the aged-leads list.
    "archive": "archive",
    # Today's setup-card agents onto today's Lead Order card, filed by what
    # they bought rather than by who set them up.
    "spread": "spread",
    "leadorder": "spread",
    # Taking a spread back off a card it should not have gone on.
    "unspread": "unspread",
    # Closing an agent down: sheet kept, conversation kept, then gone.
    "clearout": "clearout",
    "clear": "clearout",
    "closedown": "clearout",
    # Which of the clients server's channels nobody has used lately - the
    # other end of the clear-out, and the part that only ever reports.
    "quiet": "quiet",
    "inactive": "quiet",
    "unused": "quiet",
    # Tag a client blacklisted in GHL, after a chargeback.
    "blacklist": "blacklist",
    "blacklisted": "blacklist",
    # What RYTE is allowed to do, in every server he is in.
    "access": "access",
    "permissions": "access",
    # Every Lead Order line sitting on a day its agent is not live on.
    "daycheck": "daycheck",
    "wrongday": "daycheck",
    "days": "daycheck",
    # A chargeback rebuttal, from the dispute notice and what the board and
    # the delivered sheet remember. Command-position only is not needed: no
    # copy brief says "rebuttal".
    "rebuttal": "rebuttal",
    "chargeback": "rebuttal",
    "chargebacks": "rebuttal",
    "dispute": "rebuttal",
    # What he has noticed while working, as suggestions. He never acts on
    # these - the message is the start of a conversation, not a report of one.
    "noticed": "noticed",
    "notice": "noticed",
    "suggest": "noticed",
    "suggestions": "noticed",
    "ideas": "noticed",
    # Comments that tagged somebody and never made it onto a checklist.
    "tags": "tags",
    "tagged": "tags",
    "tasks": "tags",
    # Lead-type words RYTE was taught rather than shipped with.
    "words": "words",
    "word": "words",
    "vocab": "words",
    # Agents set up on leads they did not order.
    "setups": "setups",
    "setup": "setups",
    "mismatch": "setups",
    # Find out what GHL's update endpoint actually accepts, on a throwaway
    # draft rather than on fifteen live articles.
    "probe": "probe",
    # Note: "test" stays a MODE word (preview), not a check alias.
    "check": "check",
    "diagnose": "check",
    "doctor": "check",
    "checkup": "check",
    "help": "help",
    "commands": "help",
    "hi": "help",
    "hello": "help",
    "hey": "help",
}

# The commands that take a person's name, and every word that reaches them.
# Built from ACTION_WORDS so an alias added there cannot be forgotten here.
NAMES_SOMEBODY = {
    action: sorted(
        word for word, maps_to in ACTION_WORDS.items() if maps_to == action
    )
    for action in ("blacklist", "clearout")
}


# Words that introduce a brief and shouldn't survive into it.
_BRIEF_LEAD_INS = re.compile(
    r"^(?:write|make|draft|give|create|do|need|want)\s+(?:me\s+)?(?:an?\s+|some\s+)?",
    re.IGNORECASE,
)
_BRIEF_CONNECTORS = re.compile(r"^(?:copy|about|for|on|re|that|to)\b[:,]?\s*", re.IGNORECASE)

MODE_WORDS = {
    "draft": "draft",
    "drafts": "draft",
    "dry": "preview",
    "dryrun": "preview",
    "local": "preview",
    "test": "preview",
}

FORCE_WORDS = {"force", "again", "redo", "rerun", "anyway"}

# "post this today". Today's 10:00 slot has almost always gone by the time
# anybody says it, so the day would be skipped and the answer to "can we get
# this out this afternoon" would be "no, Monday". These words say otherwise.
TODAY_WORDS = {"today", "now", "asap", "tonight", "immediately"}


# "how about today", "what about friday?", "and tomorrow" - the last question
# again, for another day.
FOLLOW_UP = re.compile(
    r"^\s*(?:(?:and\s+)?(?:how|what)\s+about|and|same\s+(?:for|with))\s+(?P<what>.+?)\s*[?.!]*\s*$",
    re.IGNORECASE,
)
DAY_WORDS = re.compile(
    r"\b(?:today|tonight|tomorrow|tmrw?|yesterday|(?:this|next)\s+week"
    r"|(?:(?:this|next)\s+)?(?:mon|tue|tues|wed|wednes|thu|thur|thurs|fri|sat|satur|sun)(?:day)?"
    r"|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b",
    re.IGNORECASE,
)


def follow_up(content: str, previous: str) -> str | None:
    """The last question asked again for another day - "how about today"
    after "how many agent going live tomorrow" - or None when this isn't one.

    Only a day is swapped. "how about Ana" after a question about Jay is a
    different question, and guessing which word Ana replaces is how the wrong
    one gets answered.
    """
    text = ROLE_MENTION_RE.sub(" ", MENTION_RE.sub(" ", content or "")).strip()
    found = FOLLOW_UP.match(text)
    if not found or not previous:
        return None
    what = found.group("what").strip()
    if not DAY_WORDS.fullmatch(what):
        return None
    before = ROLE_MENTION_RE.sub(" ", MENTION_RE.sub(" ", previous)).strip()
    if not DAY_WORDS.search(before):
        return None
    return DAY_WORDS.sub(what, before, count=1)


# "@RYTE commands" - the one way to get the menu now. Anything else that
# isn't a command gets talked to: "when i @ryte can it not show command,
# unless it was prompt @ryte command".
_MENU = re.compile(
    r"^\s*(?:help|commands?|menu|what\s+can\s+you\s+do|what\s+do\s+you\s+do"
    r"|how\s+do\s+i\s+use\s+you|list\s+(?:of\s+)?commands?)\s*[?.!]*\s*$",
    re.IGNORECASE,
)


def wants_the_menu(content: str) -> bool:
    text = ROLE_MENTION_RE.sub(" ", MENTION_RE.sub(" ", content or ""))
    return bool(_MENU.match(text))


def said_anything(content: str) -> bool:
    """Whether a message says anything besides the mention itself.

    "@RYTE" on its own is somebody with nothing to say, or - when it is a
    reply - somebody saying "that one again". Telling those two apart is
    where the difference gets made, and neither is a word RYTE knows.
    """
    text = ROLE_MENTION_RE.sub(" ", MENTION_RE.sub(" ", content or ""))
    return bool(re.sub(r"[^A-Za-z0-9]+", "", text))


def wants_today(text: str) -> bool:
    """Whether the message asks for today, links ignored.

    A URL with "now" in it is not somebody asking for today, and neither is
    a video called "Start Now" - only a word they actually typed counts.
    """
    return bool(TODAY_WORDS & set(re.findall(r"[a-z]+", _without_links(text).lower())))


# Command-position only - see the note at the call site.
START_WORDS = ("start", "starting", "resume", "from", "schedulefrom")

# Also command-position only, and for a sharper reason than START_WORDS: a
# YouTube link already means "write a blog post", so filing a recording has to
# be asked for explicitly or the two are indistinguishable.
RECORDING_WORDS = ("recording", "recordings", "salescall", "callrecording")

# Attach an image and get a permanent public URL back. Command-position only:
# "host" and "upload" turn up in ordinary copy briefs.
HOST_WORDS = ("host", "upload", "imageurl")

# Cut an interview into clips. Command-position only for the same reason as
# HOST_WORDS, and a sharper one: "segment your audience" and "clips for the
# reel" are things somebody asks a copywriter for, and reading either as a
# command would answer a copy brief with a transcript.
SEGMENT_WORDS = ("segment", "segments", "clips", "chapters", "cut")

# Make a Stripe payment link. Command-position only, and it has to say what it
# is: "payment", "invoice" and "checkout" all turn up in copy briefs, and the
# one thing that must never happen by accident is a price quote reaching a
# client. Klarna is in here because that is what the team calls these.
PAYMENT_WORDS = (
    "payment", "paymentlink", "paylink", "checkout", "klarna", "stripe", "invoice",
)

# Say something on one of the day's cards. Command-position only, and for the
# obvious reason: "comment" and "note" are ordinary words in a copy brief, and
# "write an ad and note the price" must not post on the board. "post" is
# deliberately not here - it is what the blog pipeline does.
COMMENT_WORDS = ("comment", "note")


def _names_a_day_card(text: str) -> bool:
    """Whether a sentence says which of the four day cards it means.

    Asked of `dailyops`, which is what actually finds the card afterwards, so
    the two cannot come to different answers about the same sentence.
    """
    from datetime import date

    from .. import dailyops

    return dailyops.comment_target(text, today=date.today())[1] is not None

# The same thing said the other way round: "add on trello", "remind on trello".
# Naming the board is what makes these safe to read as a command - "add the
# price" and "remind them about the webinar" are ordinary copy briefs, and
# neither of them says trello.
TRELLO_ASK = re.compile(
    r"^\s*(?:add|remind|put|note|log|say|write|leave)\s+(?:me\s+|this\s+|it\s+|that\s+)?"
    r"(?:on|to|in|onto|into)\s+(?:the\s+)?trello\b[\s:,\-–—]*",
    re.IGNORECASE,
)

# Somebody telling the room to put what was just said on the board, without
# telling RYTE. "Put on trello" and "CC on trello" are how the two of them
# already write it, and the message they mean is the one above.
#
# The whole message and nothing else, so "I'll put it on trello later" and
# "did you put that on trello" go by. An instruction is short and is the only
# thing in the message; anything with a sentence around it is conversation.
PUT_ON_BOARD = re.compile(
    r"^\s*(?:pls\s+|please\s+)?"
    r"(?:cc|add|put|note|log|copy|drop)\s+"
    r"(?:it\s+|this\s+|that\s+|these\s+|them\s+)?"
    r"(?:on|to|in|onto|into)\s+(?:the\s+)?trello"
    r"(?:\s+(?:card|board))?"
    r"(?P<where>(?:\s+(?:on\s+)?(?:general|ops|ads|lead\s*order)(?:\s+card)?)?)"
    r"(?:\s+(?:please|pls|thanks|thank\s+you|ty))?"
    r"\s*[.!]*\s*$",
    re.IGNORECASE,
)


def put_on_board(text: str):
    """Which card somebody meant, for a message telling the room to file it.

    Returns "" when they named no card, and None when the message is not that
    instruction at all - which is most messages.
    """
    found = PUT_ON_BOARD.match(text or "")
    if not found:
        return None
    return " ".join((found.group("where") or "").split())


# After the word "trello" the verb no longer has to name the board, because the
# message already did.
TRELLO_COMMENT_WORDS = COMMENT_WORDS + ("add", "remind", "put", "log", "say")

# Send a held post out now instead of on the day it was booked for. Command
# position only, and for the plainest reason of all: "publish" and "post" are
# what the blog pipeline is *about*. "write me a post about X" must not push
# Monday's article live.
PUBLISH_WORDS = ("publish", "publishnow", "release", "golive")

WEEKEND_WORDS = ("weekends", "weekend", "everyday")

# Handing an SOP over from somewhere that isn't the SOP channel. Posting in
# #sop files it silently; saying so anywhere else has to work too, because the
# link is usually already in the conversation that produced it.
FILE_SOP_RE = re.compile(
    r"\b(?:add(?:\s+(?:this|it|that))?\s+(?:to|in|into)\s+(?:the\s+)?sops?"
    r"|(?:file|save|put|log)\s+(?:this|it|that)?\s*(?:as|in|into|under)\s+(?:an?\s+|the\s+)?sops?"
    r"|sop\s+this)\b",
    re.IGNORECASE,
)

# Switching the weekend on or off. The word has to come *after* "weekends",
# because "do we post on weekends?" is a question and the "on" in it means
# nothing - answering it by silently changing the schedule would be the worst
# kind of helpful.
ON_WORDS = {"on", "yes", "enable", "enabled", "include", "included", "true", "daily"}
OFF_WORDS = {"off", "no", "disable", "disabled", "exclude", "excluded", "false", "stop"}

# Said before the word instead: "turn on weekends", "include weekends".
_TURNS_ON = {"enable", "include", "add", "allow", "start"}
_TURNS_OFF = {"disable", "exclude", "remove", "drop", "stop", "skip"}


def weekend_switch(text: str) -> bool | None:
    """True for on, False for off, None when it's a question rather than a change."""
    words = [word.lower() for word in re.findall(r"[a-z]+", text or "")]
    if "everyday" in words or "daily" in words:
        return True

    where = next((i for i, word in enumerate(words) if word in ("weekend", "weekends")), None)
    if where is None:
        return None
    after = set(words[where + 1:])
    before = words[:where]
    turning = {word for word in before if word in _TURNS_ON | _TURNS_OFF}
    # "turn on" / "turn off", which reads as neither word alone.
    for first, second in zip(before, before[1:]):
        if first in ("turn", "switch", "set"):
            turning.add("enable" if second == "on" else "disable" if second == "off" else "")

    if after & ON_WORDS or turning & _TURNS_ON:
        return True
    if after & OFF_WORDS or turning & _TURNS_OFF:
        return False
    return None

# A Zoom or Fathom link has exactly one meaning here, so it doesn't need the
# verb the way a YouTube link does - that one already means "write a blog
# post", which is why `recording` exists at all. Posting a call link and
# getting the help text back is a trap with no upside.
RECORDING_URL_RE = re.compile(
    r"https?://[\w.-]*(?:zoom\.us|fathom\.video)/\S+", re.IGNORECASE
)


# Any link at all, not just the ones we act on - the point is to stop a URL's
# insides being read as instructions, whatever it points at.
ANY_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _without_links(text: str) -> str:
    return ANY_URL_RE.sub(" ", text or "")


# Asking for a filed recording back. Both halves are required: "recording"
# alone is the filing command, and "send me the link" alone is about anything
# at all.
_WANTS = ("need", "find", "send", "share", "get", "where", "which", "show", "pull", "give", "want")

_THE_THING = ("recording", "recordings", "sales call", "call link", "notion", "video", "videos")

# Words that mean somebody wants copy written. "video" is an alias for the
# script format, so "need the video of Derrick Robison" came back as a written
# script about him - these are what tell the two apart.
_WRITING = {
    "write", "make", "draft", "create", "script", "copy", "hook", "vsl", "ad",
    "email", "sms", "post", "landing", "caption", "about",
}


# The formats RYTE can write. Naming one is what separates "how to write an
# sms" from "how to set up a blog" - the verb doesn't, because procedures are
# written and created too.
_COPY_FORMATS = {
    "sms", "email", "ad", "ads", "vsl", "script", "landing", "social",
    "caption", "hook", "copy",
}


# Asking the SOP library. "sop" is unambiguous enough to stand on its own -
# nobody says it by accident - so unlike a recording this needs no second half.
# Nobody says these by accident, so they settle it on their own.
_SOP_WORDS = ("sop", "sops", "standard operating", "procedure", "process for")

# How people actually ask when they don't use the word. "how do we" was
# recognised and "how to" was not, so "how to set up a blog" fell through to
# the help text. These are less certain, so a named format outranks them.
_ASKING_HOW = (
    "how do we", "how do i", "how to", "how can i", "how does", "where do i",
    "walk me through", "steps for", "steps to", "guide for", "guide to",
)


def _asks_for_an_sop(lowered: str) -> bool:
    without_links = _without_links(lowered)
    # "sop for the new hires <link>" with a link in it is somebody filing one.
    if ANY_URL_RE.search(lowered):
        return False

    if any(phrase in without_links for phrase in _SOP_WORDS):
        return True

    if not any(phrase in without_links for phrase in _ASKING_HOW):
        return False
    # "how to write an sms" wants copy. Only a named format decides it -
    # "create" and "make" are ordinary words in a procedure question, and
    # "how do we create a lead form" is asking for the SOP.
    return not set(re.findall(r"[a-z]+", without_links)) & _COPY_FORMATS


def _asks_for_a_card(lowered: str) -> bool:
    without_links = _without_links(lowered)
    words = set(re.findall(r"[a-z]+", without_links))
    if words & _WRITING:
        return False
    return bool(words & set(_WANTS)) and any(
        phrase in without_links for phrase in _THE_THING
    )


_LINK_KIND = re.compile(r"\b(?:stripe|klarna|payment|pay|checkout)\s*links?\b", re.IGNORECASE)


def asks_for_a_payment_link(text: str) -> bool:
    """A payment link asked for the way people ask - "can you make a stripe
    link for 25 VET leads $1125", "make a link 30 trucker iul 1350" - not
    only with "payment" first. Saying which kind of link is enough; a plain
    "link" needs a package and an amount with it. Nothing is made before the
    confirm either way, so a wrong guess is a question, never a quote."""
    from .. import products

    said = str(text or "")
    if re.search(r"https?://", said):
        return False
    if _LINK_KIND.search(said):
        return True
    return bool(re.search(r"\blinks?\b", said, re.IGNORECASE) and re.search(r"\$\s*\d|\b\d{3,}\b", said)
                and products.find(said) is not None)


def _opens_with(text: str, words: tuple[str, ...]) -> bool:
    first = re.match(r"\s*([a-zA-Z]+)", text)
    return bool(first) and first.group(1).lower() in words


@dataclass
class MentionRequest:
    action: str  # run | plan | status | schedule | cover | write | learn | corpus | help
    source: str | None = None
    limit: int = 1
    mode: str = "scheduled"
    force: bool = False
    # Give up the 10:00 rule for today only. Ten in the morning has gone by
    # the time anybody decides they want something out today.
    today: bool = False
    kicker: str | None = None
    headline: str | None = None
    format_key: str | None = None  # write: which format; learn: which label
    brief: str | None = None
    # Every link in the message, in the order they were typed. `source` is the
    # first of them, kept because plan and check only ever act on one.
    sources: tuple[str, ...] = ()


# "when did Faith go live", "when is Faith's live date", "Faith live date".
# A question rather than a command, so it is recognised by its shape: a name
# with going-live language on one side of it or the other.
# "how many people are going live on thursday", "who is going live tomorrow",
# "how many go live 09/18", "who's live monday". Asked about a day and answered
# with names, where WHEN_LIVE is asked about a name and answered with a day.
#
# A day has to be in it. "who is going live" with nothing after it is a
# question about today and reads fine, but "when did Faith go live" would
# otherwise be caught here and answered about the wrong thing entirely.
LIVE_ON_DAY = re.compile(
    r"\b(?:how\s+many|who(?:'?s|\s+is|\s+are)?)\b"
    r"[^?]{0,60}?\b(?:go(?:es|ing)?\s+live|live|launch(?:es|ing)?)\b",
    re.IGNORECASE,
)


WHEN_LIVE = re.compile(
    r"\bwhen\b.{0,60}?\b(?:go(?:es|ing)?|went|gone|will|launch\w*|live)\b"
    r"|\blive\s+date\b|\blaunch\s+date\b",
    re.IGNORECASE | re.DOTALL,
)


# "sheet for Faith", "Faith's sheet". Two shapes only, because the bare word
# turns up in ordinary copy: "email about the new lead sheet we published" is a
# brief, not a lookup. So the word has to be followed by "for"/"of", or be the
# last thing in the message.
#: "did we create a card for Fransisco Pedemonte payment October 16?",
#: "does Tyler Diaz have a card", "is there a card for Remi".
_CARD_ASKED = re.compile(
    r"\b(?:did\s+(?:we|you|ryte|anyone|somebody)\s+(?:create|make|do|add|file)|is\s+there|was\s+there|"
    r"do\s+we\s+have|have\s+we\s+got|find(?:\s+me)?|any|look\s+up)\s+(?:a|an|the|any)?\s*"
    r"(?:new\s+agent\s+|aged\s+leads?\s+|trello\s+)?cards?\s+(?:for|of|on)\s+(?P<who>.+)"
    r"|\b(?:does|did|has)\s+(?P<who2>.+?)\s+(?:have|got|get|has)\s+(?:a|an|any|their|his|her)?\s*"
    r"(?:new\s+agent\s+|aged\s+leads?\s+|trello\s+)?cards?\b"
    r"|^\s*(?:card|cards)\s+(?:for\s+)?(?P<who3>.+)",
    re.IGNORECASE,
)
_CARD_NAME_END = re.compile(
    r"\s*(?:'s|’s)?\s*(?:\b(?:payment|paid|order|invoice|purchase)s?\b.*|\b(?:on|from|for|in)\s+"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|mon|tue|wed|thu|fri|sat|sun|\d).*|"
    r"\b(?:yesterday|today|last\s+week)\b.*)?[\s.?!]*$", re.IGNORECASE)


def card_asked_for(text: str) -> str:
    """Whose card was asked about - "Fransisco Pedemonte" out of "did we
    create a card for Fransisco Pedemonte payment October 16?" - or ""."""
    found = _CARD_ASKED.search(" ".join(str(text or "").split()))
    if not found:
        return ""
    who = found.group("who") or found.group("who2") or found.group("who3") or ""
    who = _CARD_NAME_END.sub("", who).strip(" -–—:,")
    return "" if who.casefold() in ("it", "this", "that", "them", "him", "her", "") else who


SHEET_ASKED = re.compile(
    r"\b(?:sheets?|spreadsheets?)\s+(?:links?\s+)?(?:for|of)\b"
    r"|\b(?:sheets?|spreadsheets?)(?:\s+links?)?\s*[.?!]*\s*$"
    # Opening the message, the way "live date Connor Tuttle" opens one.
    r"|^\s*(?:google\s+)?(?:sheets?|spreadsheets?)\b",
    re.IGNORECASE,
)


# "contract of David Pereira". Built like SHEET_ASKED and for the same
# reason: "contract" is a word a copy brief can easily contain - "email about
# the new contract terms" - so this only counts when nothing else, and no
# format word, has claimed the message first.
CONTRACT_ASKED = re.compile(
    r"\b(?:contracts?|agreements?)\s+(?:pdf\s+)?(?:for|of)\b"
    r"|\b(?:contracts?|agreements?)\s*\??\s*$"
    r"|^\s*(?:the\s+)?(?:signed\s+|completed\s+)?(?:contracts?|agreements?|pandadoc)\b",
    re.IGNORECASE,
)


# "invoice of David Pereira", "send me a copy of Max Wilson's paid invoice" -
# their paid invoices from Payra, as a PDF. Built like CONTRACT_ASKED.
INVOICE_ASKED = re.compile(
    r"\b(?:paid\s+)?invoices?\s+(?:pdf\s+|copy\s+)?(?:for|of)\b"
    r"|\b(?:paid\s+)?invoices?(?:\s+(?:pdf|copy))?\s*\??\s*$"
    r"|^\s*(?:(?:please\s+)?(?:send|get|give)\s+(?:me\s+)?)?(?:a\s+|the\s+)?"
    r"(?:copy\s+of\s+)?(?:the\s+)?(?:paid\s+)?invoices?\b",
    re.IGNORECASE,
)
# "testimonial <YouTube link>", "add to website <link>" - a full interview for
# the video section of leadlabcrm.com. Optional "name: ..." and "quote: ..."
# after the link set them instead of RYTE picking.
TESTIMONIAL = re.compile(
    r"^\s*(?:add\s+(?:a\s+|this\s+)?)?(?:video\s+)?(?:testimonials?|testimon(?:y|ies)|website\s+videos?|to\s+(?:the\s+)?website)\b[:\s]*(.*)$",
    re.IGNORECASE | re.DOTALL,
)
# "testimonial remove Raymond", "remove testimonial <link>", "delete ... from
# the website" - one interview off the site, after the button.
#: "post segments Karyn Giles" - her tab's segments onto the Success Stories page.
POST_SEGMENTS = re.compile(
    r"^\s*post\s+(?:the\s+)?(?:segments?|videos?|interviews?|clips?)(?:\s+(?:for|of))?\s+(.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)
#: "success remove https://youtu.be/..." - one off the Success Stories page.
SUCCESS_REMOVE = re.compile(
    r"^\s*(?:success(?:\s+stor(?:y|ies))?|training\s+videos?)\s+(?:remove|delete|take\s+down)\s+(.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)

#: "fix the doc", "redo old segments", "fix doc Crystal Clark" - the posting
#: doc's old tabs, put into the layout new interviews get.
DOC_RELAYOUT = re.compile(
    r"^\s*(?:fix|redo|re-do|tidy|clean\s*up|update|format)\s+(?:the\s+)?(?:old\s+)?"
    r"(?:segments?\s+doc|posting\s+doc|segments?|docs?|doc\s+tabs?)\b(?:\s+(?:for|of))?\s*(.*?)\s*$",
    re.IGNORECASE | re.DOTALL,
)

TESTIMONIAL_REMOVE = re.compile(
    r"^\s*(?:(?:testimonials?|website\s+videos?)\s+(?:remove|delete|take\s+down)"
    r"|(?:remove|delete|take\s+down)\s+(?:the\s+)?(?:testimonials?|website\s+videos?))\b[:\s]*(.+?)"
    r"(?:\s+from\s+(?:the\s+)?website)?\s*$",
    re.IGNORECASE | re.DOTALL,
)
_TESTIMONIAL_LINK = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/\S+", re.IGNORECASE)


_TESTIMONIAL_KEY = re.compile(r"\b(name|quote|about)\s*:", re.IGNORECASE)


#: Who hasn't signed: "no contract", "unsigned", "not signed", "missing
#: contracts", "hasn't signed", "without a contract".
CONTRACTS_ASKED = re.compile(
    r"\b(?:no|without(?:\s+a)?|missing|any|unsigned|un-signed)\s+(?:signed\s+)?contracts?\b"
    r"|\bcontracts?\s+(?:missing|unsigned|not\s+signed|isn'?t\s+signed|aren'?t\s+signed)\b"
    r"|\bcontracts?\b.{0,60}\b(?:unsigned|not\s+(?:yet\s+)?signed|hasn'?t\s+(?:been\s+)?signed|"
    r"haven'?t\s+(?:been\s+)?signed|didn'?t\s+sign)\b"
    r"|\b(?:unsigned|not\s+(?:yet\s+)?signed|hasn'?t\s+signed|haven'?t\s+signed|didn'?t\s+sign)\b.{0,60}\bcontracts?\b"
    r"|\bwho\b.{0,40}\b(?:hasn'?t|haven'?t|didn'?t|not)\s+(?:yet\s+)?sign(?:ed)?\b",
    re.IGNORECASE | re.DOTALL)


def _testimonial_fields(said: str) -> dict:
    """{"name": ..., "quote": ..., "about": ...} - each runs to the next one,
    in whatever order they were written."""
    text = str(said or "")
    keys = list(_TESTIMONIAL_KEY.finditer(text))
    got = {}
    for at, key in enumerate(keys):
        end = keys[at + 1].start() if at + 1 < len(keys) else len(text)
        got.setdefault(key.group(1).casefold(), " ".join(text[key.end():end].split()))
    return got


def testimonial_parts(said: str) -> tuple[str, str, str]:
    """(the YouTube link, a name given, a quote given) off the message."""
    text = str(said or "")
    link = _TESTIMONIAL_LINK.search(text)
    fields = _testimonial_fields(text)
    return (link.group(0).rstrip(">)") if link else "", fields.get("name", ""), fields.get("quote", ""))


def testimonial_about(said: str) -> str:
    """The Full Interviews page's paragraph, when given as `about: ...`."""
    return _testimonial_fields(said).get("about", "")


# The same asked plainly enough to go before the action words: "paid" is a
# format ("a paid ad") and "copy" is a writing word, and both are in the
# natural way of asking - "send me a copy of David Pereira's paid invoice".
# Only the whole message being the ask counts, so a brief that mentions an
# invoice is still a brief.
_NAME = r"[\w.@'’#-]+(?:\s+[\w.@'’#-]+){0,3}"
INVOICE_PLAINLY = re.compile(
    r"^\s*(?:(?:please\s+)?(?:send|get|give)\s+(?:me\s+)?)?(?:a\s+|the\s+)?(?:copy\s+of\s+)?(?:the\s+)?"
    r"(?:paid\s+)?invoices?\s+(?:pdf\s+|copy\s+)?(?:for|of)\s+" + _NAME + r"\s*[?.!]*\s*$"
    r"|^\s*(?:(?:please\s+)?(?:send|get|give)\s+(?:me\s+)?)?(?:a\s+|the\s+)?(?:copy\s+of\s+)?"
    + _NAME + r"(?:'s|’s)?\s+(?:paid\s+)?invoices?(?:\s+(?:pdf|copy))?\s*[?.!]*\s*$",
    re.IGNORECASE,
)
_INVOICE_BEFORE = re.compile(
    r"^\s*(?:(?:please\s+)?(?:send|get|give)\s+(?:me\s+)?)?(?:a\s+|the\s+)?(?:copy\s+of\s+)?"
    r"(?:the\s+)?(?:(?:paid\s+)?invoices?\s*(?:pdf\s+|copy\s+)?(?:(?:for|of)\s+)?)?",
    re.IGNORECASE,
)
_INVOICE_AFTER = re.compile(
    r"(?:'s|’s|s')?\s*(?:paid\s+)?invoices?(?:\s+(?:pdf|copy))?\s*[?.!]*\s*$", re.IGNORECASE,
)


def who_wants_an_invoice(text: str) -> str:
    """The agent whose paid invoice was asked for, or ""."""
    said = " ".join(str(text or "").split())
    left = _INVOICE_AFTER.sub("", _INVOICE_BEFORE.sub("", said, count=1), count=1)
    left = " ".join(left.strip(" -–—:?.,!;").split())
    return "" if left.casefold() in ("", "invoice", "invoices", "paid", "pdf", "copy") else left


# "what does Faith send when agents ask where to submit a sale", "how does
# Faith answer refund requests", "what link does Faith use for…" - a question
# about how she texts agents, answered from RingCentral. A verb about talking
# has to follow her name, so "when did Faith go live" - an agent called
# Faith - is still the launch question.
FAITH_ASKED = re.compile(
    r"\b(?:what|which|how)\b[^?\n]{0,40}?\b(?P<who>faith|we|i)\b\s+"
    r"(?:usually\s+|normally\s+|always\s+)?"
    r"(?:send|sends|sending|sned|sneds|sneding|sedning|sendin|sendng|snding|sedn|"
    r"say|says|saying|tell|tells|telling|text|texts|texting|"
    r"reply|replies|replying|respond|responds|responding|answer|answers|answering|"
    r"use|uses|using|handle|handles|handling|give|gives|giving)\b"
    r"|^\s*ask\s+(?P<asked>faith)\b",
    re.IGNORECASE,
)

# "what am I sending…" is the same question as "what does Faith send…" -
# Franklin answers from her line too - but "how do we use the tracker" is
# not, so without her name it has to be about the agents.
_ABOUT_AGENTS = re.compile(r"\b(?:agents?|clients?)\b", re.IGNORECASE)


#: "can ryte change discord channel names? ... those need changing" - into
#: the "✉️│ᴀᴅᴍɪɴ-ᴀɢᴇɴᴛʟᴇᴀᴅʟᴀʙ-ᴄᴏᴍ" style.
CHANNEL_NAMES = re.compile(
    r"\b(?:rename|restyle|style|format|fix|change|update|redo)\b.{0,40}\bchannels?(?:\s*names?)?\b"
    r"|\bchannel\s*names?\b.{0,40}\b(?:rename|restyle|style|format|fix|chang\w*|updat\w*|redo)\b",
    re.IGNORECASE)


#: "can you pull up all FND payments?" - answered "FND isn't a word I know".
PAYMENTS_OF = re.compile(
    r"^\s*(?:(?:can|could)\s+(?:you|u)\s+)?(?:please\s+)?(?:pull\s*up|show(?:\s+me)?|list|find|get|give\s+me|"
    r"look\s*up|what\s+are)\s+(?:all\s+(?:of\s+)?)?(?:the\s+)?(?P<who>.+?)(?:['’]s)?\s+payments?"
    r"(?:\s+in\s+payra)?\s*[.?!]*\s*$"
    r"|^\s*(?:(?:all|every)\s+)?payments?\s+(?:from|for|of|by)\s+(?P<who2>.+?)\s*[.?!]*\s*$"
    r"|^\s*(?:how\s+much|what)\s+(?:has|did|have)\s+(?P<who3>.+?)\s+(?:paid|pay|been\s+paying)\b.*$",
    re.IGNORECASE)
_NOT_SOMEBODY = re.compile(r"^(?:the|all|my|our|new|today'?s?|yesterday'?s?|these|those|missing|paid|recent|"
                           r"latest|failed|aged|fresh|clearout|unmatched|every|any)$", re.IGNORECASE)


def payments_of(text: str) -> str:
    """Whose payments were asked for - "FND" - or ""."""
    found = PAYMENTS_OF.match(str(text or ""))
    if not found:
        return ""
    who = " ".join(next((one for one in found.groups() if one), "").split()).strip(" .,'’")
    who = re.sub(r"^(?:all\s+(?:of\s+)?)?(?:the\s+)?", "", who, flags=re.IGNORECASE)
    if not who or _NOT_SOMEBODY.match(who) or len(who.split()) > 5:
        return ""
    return who


#: "is robert allaraj still active" - answered by the chat as "Board says
#: he's live", with what the hub shows of today left out.
HUB_STATUS = re.compile(
    r"^\s*(?:is|are)\s+(?P<who>.+?)\s+(?:still\s+)?(?:active|live|running|on|turned\s+on|paused|off|"
    r"getting\s+(?:any\s+)?leads|receiving\s+leads)\s*(?:right\s+now|now|today|yet)?\s*[.?!]*\s*$"
    r"|^\s*(?:status\s+(?:of|for)\s+|where\s+is\s+|how\s+is\s+)(?P<who2>.+?)(?:\s+at)?\s*[.?!]*\s*$"
    r"|^\s*(?P<who3>.+?)['’]s\s+status\s*[.?!]*\s*$",
    re.IGNORECASE)


HUB_QUESTION = re.compile(
    r"\s*(?:"
    r"(?:is|was|has|have)\s+(.+?)\s+(?:been\s+)?(?:fulfilled|fulfill?ed)"
    r"|(?:did|has)\s+(.+?)\s+(?:got|get|gotten|receive[d]?)\s+(?:all\s+)?(?:of\s+)?(?:their|his|her|the)\s+leads"
    r"|how\s+many\s+leads\s+(?:did|has|have)\s+(.+?)\s+(?:got|get|gotten|receive[d]?)"
    r")\s*(?:yet|already)?\s*[.?!]*\s*$",
    re.IGNORECASE,
)


# A question about agents - "where does agent submit their sale", "how do
# clients pay" - or anything said to be about RingCentral. "agent" is also
# the word for filing new agents off In Que, and a question about how agents
# are answered used to come back as a list of cards with no launch date.
_QUESTION = re.compile(
    r"^\s*(?:on\s+ring\s*central\s*,?\s*)?(?:where|how|what|which|who|do|does|did|can|should|is|are)\b"
    r"|\?\s*$",
    re.IGNORECASE,
)
_RINGCENTRAL = re.compile(r"\bring\s*central\b", re.IGNORECASE)
_ABOUT_THE_BOARD = re.compile(
    r"\b(?:que|queue|in\s*que|unticked|ticked|set\s*ups?|setups?|live|launch\w*|"
    r"trello|cards?|board|done|archived?|onboard(?:ed)?\s+today)\b",
    re.IGNORECASE,
)


def asks_about_agents(text: str) -> bool:
    """A question about how agents are dealt with, to answer from the texts."""
    if re.search(r"\bsops?\b", text or "", re.IGNORECASE):
        return False
    if _RINGCENTRAL.search(text or ""):
        return True
    # "what agents are in que", "how many agents unticked" - the board's.
    if _ABOUT_THE_BOARD.search(text or ""):
        return False
    return bool(_QUESTION.search(text or "")) and bool(_ABOUT_AGENTS.search(text or ""))


def asks_about_faith(text: str) -> bool:
    """Whether a mention asks how Faith (or the team) answers agents."""
    found = FAITH_ASKED.search(text or "")
    if not found:
        return False
    if (found.group("who") or found.group("asked") or "").casefold() == "faith":
        return True
    return bool(_ABOUT_AGENTS.search(text))


_RESPONDER = re.compile(
    r"^\s*(?:the\s+)?(?:ryte\s+)?responder(?:\s+(?:is\s+)?(on|off|start|stop|pause|resume))?\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_FAITH_IS = re.compile(
    r"^\s*faith(?:\s+is|'s|s)?\s+(away|out|off|gone|back|here|in)\b[\w\s,.!']*$",
    re.IGNORECASE,
)


def _responder_switch(text: str) -> str | None:
    """"on", "off", or "" to ask which - None when it isn't about that.

    "responder on" and "responder off", and said the way it happens: "faith
    is away" turns it on, "faith is back" off."""
    said = " ".join(str(text or "").split())
    found = _RESPONDER.match(said)
    if found:
        word = (found.group(1) or "").lower()
        return "" if not word else "on" if word in ("on", "start", "resume") else "off"
    found = _FAITH_IS.match(said)
    if found:
        return "on" if found.group(1).lower() in ("away", "out", "off", "gone") else "off"
    return None


# "does this sound like faith?" with a draft under it - Franklin's own reply,
# checked against how Faith actually writes. It went to the ad writer: a long
# message with a question on top looked like a brief.
FAITH_VOICE = re.compile(
    r"^\s*(?:hey\s+|ryte,?\s+)?(?:"
    r"(?:does|do|would|will)\s+(?:this|that|it|my\s+(?:reply|text|message|draft))\s+(?:sound|read)\s+(?:like|as\s+if)\s+(?:faith|it\s+was\s+faith|faith\s+wrote\s+it)"
    r"|(?:is|was)\s+(?:this|that|it)\s+(?:how|what)\s+faith\s+(?:would\s+)?(?:say|says|write|writes|text|texts|send|sends|reply|replies|answer|answers)(?:\s+it)?"
    r"|would\s+faith\s+(?:say|write|text|send|reply\s+with|answer\s+with)\s+(?:this|that|it)(?:\s+like\s+(?:this|that))?"
    r"|how\s+would\s+faith\s+(?:say|write|text|send|word|put)\s+(?:this|that|it)"
    r"|(?:make|rewrite|reword|redo|fix)\s+(?:this|that|it|my\s+(?:reply|text|message|draft))\s+(?:to\s+)?(?:sound\s+)?(?:like|as|in)\s+faith(?:'s|s)?(?:\s+(?:voice|style|words))?"
    r"|in\s+faith(?:'s|s)\s+(?:voice|style|words)"
    r"|faith\s+(?:voice|tone)\s+check|sound\s+like\s+faith"
    r")\s*[?.!:,-]*\s*",
    re.IGNORECASE,
)


def faith_voice_draft(text: str) -> str | None:
    """The draft to check when the message asks whether it sounds like Faith
    - "" when the question came with nothing under it - else None."""
    found = FAITH_VOICE.match(str(text or ""))
    if not found:
        return None
    return str(text)[found.end():].strip()


def _ask_first(text: str) -> str:
    """"add to trello" on a line after what it's about, brought to the
    front with that underneath - Faith's webhook link, then "@Ryte add to
    trello tag therese", got "posting it to a card isn't something I do"."""
    lines = str(text or "").splitlines()
    if not lines or TRELLO_ASK.match(lines[0]):
        return text
    for at, line in enumerate(lines[1:], start=1):
        if TRELLO_ASK.match(line):
            above = "\n".join(one for one in lines[:at] if one.strip())
            return "\n".join([*lines[at:], above]).strip()
    return text


#: The day's payments list cleared as good to go - "clear them out", "clear
#: the list", "all good, clear these".
LIST_CLEAR = re.compile(r"\b(?:clear|clean)\s*(?:out\s+)?(?:(?:them|these|those|em|'em|it|everything|all(?:\s+of\s+(?:them|these))?)"
                        r"(?:\s+out)?|(?:out\s+)?(?:the|this|that|today'?s)\s+(?:payments?\s+)?list|the\s+eod|"
                        r"(?:the\s+)?payments?\s+list)\s*[.!]*\s*$"
                        # "these are all good to go so clear" - nobody's name after it.
                        r"|\b(?:good\s+to\s+go|all\s+good|all\s+set|good|fine|done|ok(?:ay)?)\b[^\n]{0,40}"
                        r"\bclear\s*(?:out\s*)?(?:\s+(?:them|these|those|em|'em|it|all|everything))?(?:\s+out)?\s*[.!]*\s*$"
                        r"|^\s*clear(?:\s+out)?\s*[.!]*\s*$"
                        # "clear yesterday", "clear out yesterday's payments", "clear the
                        # payments from yesterday" - "yesterday" isn't an agent to close.
                        r"|\bclear\s*(?:out)?\s+(?:all\s+(?:of\s+)?)?(?:the\s+)?(?:payments?\s+(?:from\s+|of\s+)?)?"
                        r"yesterday(?:['’]?s)?(?:\s+(?:payments?|list|ones))?\s*[.!]*\s*$"
                        r"|\bclear\s*(?:out)?\s+(?:the\s+)?(?:payments?|list)\s*[.!]*\s*$", re.IGNORECASE)
AGED_CLEAR = re.compile(r"(?:^|[\s,.])(?:all\s+(?:of\s+)?(?:the\s+)?(?:\d+\s+)?|^\s*the\s+(?:\d+\s+)?|^\s*\d+\s+)aged\b[^\n]{0,30}?"
                        r"\b(?:are\s+|is\s+)?(?:all\s+)?(?:good\s+to\s+go|good|fine|done|ok(?:ay)?|pulled|clear(?:ed)?)\b"
                        r"|\bclear\s+(?:out\s+)?(?:all\s+)?(?:the\s+)?aged\b", re.IGNORECASE)
LIST_UNCLEAR = re.compile(r"\b(?:undo|unclear|un-clear|reverse|bring\s+back)\b[^\n]{0,20}\b(?:clear(?:ed|ing)?|list)\b"
                          r"|\bunclear\s*$", re.IGNORECASE)


#: An invoice number given - "Invoice number : 21537", "INV-21537".
ORDER_GIVEN = re.compile(r"\binvoice\s*(?:number|no\.?|num|#)\s*[:#-]?\s*(?:inv-?)?\d{4,6}\b|\binv-?\d{4,6}\b",
                         re.IGNORECASE)
#: And what was bought: "He bought 50 aged IUL", "ordered 25 vets", "states are".
ORDER_BOUGHT = re.compile(r"\b(?:bought|ordered|purchased|paid\s+for|got)\s+(?:\w+\s+){0,2}\d+\b|\bstates?\s+(?:are|is)\b",
                          re.IGNORECASE)

#: "are these people setup?", "is Elvis Farina set up?", "are they all set up".
SETUP_ASKED = re.compile(r"^\s*(?:are|is)\s+(?:these|this|they|those|the\s+following|[A-Za-z][\w'’.-]*(?:\s+[A-Za-z][\w'’.-]*)"
                         r"{1,3})\s+(?:people\s+|agents?\s+|clients?\s+|guys\s+|ones\s+)?(?:all\s+)?(?:been\s+)?"
                         r"set\s*-?\s*up\b", re.IGNORECASE)

#: "did we miss anything", "what did rook and nova miss", "who's not set up or
#: set up wrong".
MISSED_ASK = re.compile(
    r"\b(?:did|have|has)\s+(?:we|they|you|anyone|anybody|rook|nova|rook\s+(?:and|&)\s+nova)\s+miss(?:ed)?\s+"
    r"(?:any(?:thing|one|body)?|someone|somebody)\b"
    r"|\bwhat\s+(?:did|have)\s+(?:we|they|rook|nova|rook\s+(?:and|&)\s+nova)\s+miss(?:ed)?\b"
    r"|\b(?:any(?:thing|one|body))\s+(?:we|they|rook|nova|rook\s+(?:and|&)\s+nova)\s+missed\b"
    r"|\bmissed\s+(?:any(?:thing|one|body)|someone|somebody)\b"
    r"|\bnot\s+set\s*-?\s*up\s+(?:or|and|&)\s+(?:set\s*-?\s*up\s+)?wrong\b"
    r"|\bwrong\s+set\s*-?\s*ups?\s+(?:or|and|&)\s+not\s+set\s*-?\s*up\b", re.IGNORECASE)

#: Somebody telling Ryte a payment needs no setup: "Shea ordered overflow",
#: "Shea's is overflow", "Shea Scotty - no setup needed on hub", "this one's
#: overflow" (a reply to the card).
TEAM_SAYS = re.compile(
    r"^\s*(?P<name>(?:this(?:\s+one)?|that(?:\s+one)?|it)|(?!(?:ordered|bought|paid|got|is|was|wants?|went|no|doesn|does|an?|the|over)\b)[A-Z][\w’.-]*?(?:\s+(?!(?:ordered|bought|paid|got|is|was|wants?|went|no|doesn|does|an?|the|over)\b)[A-Z][\w’.-]*?){0,3}?)(?:['’]s)?\s*"
    r"(?:(?:ordered|bought|paid\s+for|got|is|was|wants?|went)\s+(?:an?\s+|the\s+)?over\s*flow\b"
    r"|(?:is\s+|was\s+)?(?:an?\s+)?over\s*flow(?:\s+order)?\b"
    r"|[-:,.]?\s*no\s+set\s*-?\s*up\s+(?:is\s+)?needed\b|\s+(?:doesn['’]?t|does\s+not)\s+need\s+(?:a\s+)?set\s*-?\s*up\b)",
    re.IGNORECASE)


SALE_PRICES = re.compile(r"^\s*sale\s+prices?\b\W*(?P<what>test|go|new|again|reset|cancel|status|on\s+now|off\s+now)?\b"
                         r"(?P<rest>.*)$", re.IGNORECASE | re.DOTALL)


#: "stop talking to rook" / "leave rook alone" - and back: "start talking to rook again".
ROOK_TALK = re.compile(
    r"^\s*(?:please\s+)?(?:(?P<stop>stop|pause|quit)\s+(?:talking\s+to|checking|correcting|messaging|qc'?ing)\s+rook"
    r"|(?P<stop2>leave)\s+rook\s+alone"
    r"|(?:start|resume)\s+(?:talking\s+to|checking)\s+rook(?:\s+again)?"
    r"|talk\s+to\s+rook\s+again)\s*[.!?]*\s*$", re.IGNORECASE)


#: Asking for a pasted schedule on a calendar: "calendar <list>", "put this on
#: my calendar <list>", "put on schedule please <list>", "add to calendar <list>".
SCHEDULE_ASK = re.compile(
    r"\s*(?:(?:make\s+(?:a\s+|me\s+a\s+)?)?calendar(?:\s+file)?(?:\s+for)?"
    r"|(?:please\s+)?(?:put|add)\s+(?:(?:this|these|them|it)\s+)?(?:on|to|in)(?:to)?\s+(?:the\s+|my\s+|a\s+)?"
    r"(?:calendar|schedule)(?:\s+please)?)\b[:,.!-]*(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL)


def parse(content: str, *, max_batch: int = 10) -> MentionRequest:
    """Read a mention's text into a request. Never raises - falls back to help."""
    from ..formats import find, find_label

    text = _ask_first(ROLE_MENTION_RE.sub(" ", MENTION_RE.sub(" ", content or "")).strip())
    lowered = text.lower()

    # "@Ryte respond" with a screenshot of a thread, or the agent's words
    # after it. Before anything else looks at the words, because they are an
    # agent's: "when do I go live" is the launch question everywhere else.
    if _opens_with(text, ("respond",)):
        return MentionRequest(action="respond", brief=_strip_word(text, ("respond",)))
    # "i want ryte to notice rooks mistake and correct him".
    checks = re.match(r"^\s*rook\s+(?:(?:checks?|qc)\b\W*(?P<how>on|off|test)?|(?P<test>test))\s*[.!?]*\s*$", text, re.IGNORECASE)
    if checks:
        return MentionRequest(action="rookchecks",
                              brief="test" if checks.group("test") else (checks.group("how") or "").casefold())
    # "create a stop prompt for Ryte to stop talking to rook" - in plain words too.
    talk = ROOK_TALK.match(text)
    if talk:
        return MentionRequest(action="rookchecks", brief="off" if (talk.group("stop") or talk.group("stop2")) else "on")
    # The sale: Lead Type | English's prices changed and put back.
    sale = SALE_PRICES.match(text)
    if sale:
        what = " ".join((sale.group("what") or "").casefold().split()).replace(" now", "")
        what = "new" if what in ("again", "reset") else what
        rest = " ".join((sale.group("rest") or "").split())
        return MentionRequest(action="saleprices", brief=f"{what}|{rest}" if rest else what)
    switch = _responder_switch(text)
    if switch is not None:
        return MentionRequest(action="responder", brief=switch)
    voice = faith_voice_draft(text)
    if voice is not None:
        return MentionRequest(action="faithvoice", brief=voice)
    if asks_about_faith(_without_links(text)):
        return MentionRequest(action="askfaith", brief=text)
    # "these are all good to go so clear them out" - the day's payments list
    # cleared, not a clear-out: "clear" is the agent clear-out's word, and
    # that read "them out" as somebody to close down.
    # Santiago's "Invoice number : 21537 / He bought 50 aged IUL (30-90) and
    # 50 aged vet (30-90) / States are ..." in Richard De Paula's thread -
    # answered "No Payra invoice for 'number : 21537 He bought...'". The
    # details of an order, given: kept on that payment.
    if ORDER_GIVEN.search(text) and ORDER_BOUGHT.search(text) and not re.search(
            r"\btrello\b|\bon\s+the\s+board\b|\b(?:comment|checklist)\b", text, re.IGNORECASE):
        return MentionRequest(action="ordergiven", brief=text)
    # "are these people setup?" and a list of them - answered with "every
    # agent going live today or tomorrow is set up". Each one checked.
    # "he's not learning and is going dumb everyday" - taught, told what he
    # missed, and scored.
    taught = re.match(r"\s*(?:lesson|teach(?:\s+(?:you|him|ryte))?|rule)\s*[:\-]\s*(.+?)\s*$", text,
                      re.IGNORECASE | re.S)
    if taught:
        return MentionRequest(action="lessonadd", brief=" ".join(taught.group(1).split()))
    miss = re.match(r"\s*(?:you|ryte|u)\s+missed\s*[:\-]?\s*(.+?)\s*$|\s*miss(?:ed)?\s*:\s*(.+?)\s*$", text,
                    re.IGNORECASE | re.S)
    if miss:
        return MentionRequest(action="lessonmiss", brief=" ".join((miss.group(1) or miss.group(2)).split()))
    gone = re.match(r"\s*forget\s+lesson\s*#?\s*(\d+)\s*[.!]*\s*$", text, re.IGNORECASE)
    if gone:
        return MentionRequest(action="lessonforget", brief=gone.group(1))
    if re.match(r"\s*(?:(?:show\s+(?:me\s+)?)?(?:your\s+|the\s+)?lessons|what\s+(?:have\s+you|did\s+you)\s+"
                r"(?:learned|learn)|what\s+do\s+you\s+know)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="lessonlist", brief=text)
    if re.match(r"\s*(?:(?:show\s+(?:me\s+)?)?(?:your\s+|the\s+)?(?:score\s*card|report\s+card|score)|how\s+(?:are|r)\s+"
                r"(?:you|u)\s+doing(?:\s+(?:at|on)\s+qc)?|how\s+good\s+(?:are|is)\s+(?:you|ryte))\s*[.?!]*\s*$",
                text, re.IGNORECASE):
        return MentionRequest(action="scorecard", brief=text)
    # "i want ryte to stop flagging that like a off button" - Google suspended.
    switch = re.match(r"\s*(?:turn\s+|switch\s+)?(?:the\s+)?(?:google\s+)?(?:sheets?|sheet\s+checks?|excel)\s+"
                      r"(?:checks?\s+)?(?P<how>off|on|pause[d]?|resume|back\s+on)\b"
                      r"|\s*(?:stop|don'?t|quit)\s+(?:checking|flagging|opening)\s+(?:the\s+)?(?:lead\s+)?"
                      r"(?:sheets?|excel)\b(?P<stop>)"
                      r"|\s*(?:turn|switch)\s+(?P<how2>off|on)\s+(?:the\s+)?(?:google\s+)?(?:sheets?|sheet\s+checks?|excel)\b",
                      text, re.IGNORECASE)
    if switch:
        how = (switch.group("how") or switch.group("how2") or "").casefold()
        off = switch.group("stop") is not None or how in ("off", "pause", "paused")
        return MentionRequest(action="sheetsswitch", brief="off" if off else "on")
    if SETUP_ASKED.search(text):
        return MentionRequest(action="setupask", brief=text)
    if payments_of(text):
        return MentionRequest(action="paymentsof", brief=payments_of(text))
    if CHANNEL_NAMES.search(text) and not re.search(r"\bclear\s*-?\s*out\b|\bquiet\b", text, re.IGNORECASE):
        return MentionRequest(action="stylechannels", brief=text)
    # "can i ask him did we miss anything and he'll just send me those not
    # setup and wrong setup?"
    if MISSED_ASK.search(text):
        return MentionRequest(action="missedsetup", brief=text)
    # "Shea ordered overflow. No setup needed on hub" - the team telling Ryte
    # about a payment, answered with "every agent going live today is set up".
    said = TEAM_SAYS.match(text)
    # Said of a payment - "Shea ordered / is / 's overflow" - not "trucker
    # overflow leads are low".
    if said and not re.search(r"(?:\b(?:ordered|bought|paid\s+for|got|is|was|wants?|went)|['’]s)\s+(?:an?\s+|the\s+)?"
                              r"over\s*flow\b|set\s*-?\s*up", said.group(0), re.IGNORECASE):
        said = None
    if said:
        kind = "overflow" if re.search(r"over\s*flow", text, re.IGNORECASE) else "nosetup"
        return MentionRequest(action="sqcsaid", brief=f"{kind}\n{(said.group('name') or '').strip()}\n{text}")
    if LIST_UNCLEAR.search(text):
        return MentionRequest(action="ledgerunclear", brief=text)
    # "all 104 aged leads are good to go" - only the Aged section, and no
    # reply to the list needed.
    if AGED_CLEAR.search(text):
        return MentionRequest(action="ledgerclear", brief="aged")
    if LIST_CLEAR.search(text):
        return MentionRequest(action="ledgerclear", brief=text)
    # Looking back over the clear-outs already done, and redrawing one
    # client's ring-da-bell picture from their own messages. Before the
    # action words: "clearout" in "check clearouts" is not a clear-out.
    # "testimonial https://youtu.be/..." - an interview for the website, not a
    # blog post, so before a bare YouTube link is taken as one.
    post = POST_SEGMENTS.match(text)
    if post:
        return MentionRequest(action="postsegments", brief=post.group(1).strip(" .!?:"))
    if re.match(r"\s*(?:success\s+)?(?:sync|update|refresh|fix)\s+(?:the\s+)?(?:full\s+)?interviews?\b"
                r"|\s*(?:success\s+)?(?:full\s+)?interviews?\s+(?:sync|update|refresh)\b", text, re.IGNORECASE):
        return MentionRequest(action="fullinterviews", brief=text)
    gone = SUCCESS_REMOVE.match(text)
    if gone:
        return MentionRequest(action="successremove", brief=gone.group(1).strip())
    tidy = DOC_RELAYOUT.match(text)
    if tidy:
        return MentionRequest(action="doclayout", brief=(tidy.group(1) or "").strip(" .!?:"))
    down = TESTIMONIAL_REMOVE.match(text)
    if down:
        return MentionRequest(action="testimonialremove", brief=down.group(1).strip(" .!?"))
    site = TESTIMONIAL.match(text)
    if site:
        return MentionRequest(action="testimonial", brief=site.group(1).strip())
    if re.match(r"\s*(?:(?:update|publish|push|check)\s+(?:the\s+)?)?(?:site|page)\s+(?:code|scripts?)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="sitecode", brief=text)
    if re.match(r"\s*(?:website|wordpress)\s+(?:check|test|status)\b", text, re.IGNORECASE):
        return MentionRequest(action="websitecheck", brief=text)
    if INVOICE_PLAINLY.match(_without_links(text)):
        return MentionRequest(action="invoice", brief=who_wants_an_invoice(_without_links(text)))
    # "hub check", "hub check Tavin Dougher" - the Distro Hub's fulfilled
    # orders against the sheets. Not "hub.agentleadlab.com/...", a link.
    if re.match(r"\s*(?:(?:update|check|run|do)\s+(?:the\s+)?)?(?:ryte\s+)?check\s*list\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="rytechecklist", brief=text)
    found = re.match(r"\s*(?:find\s+)?threads?\s+(?:for\s+)?([A-Za-z][\w'.\- ]{1,60}?)\s*[.?!]*\s*$", text, re.IGNORECASE)
    if found:
        return MentionRequest(action="setupthreads", brief=found.group(1))
    template = re.match(r"\s*(new\s*agent|fresh|aged(?:\s*leads?)?)\s+(?:card\s+)?(?:template|example)\s+(?:is\s+)?<?(https?://\S*trello\.com/c/\S+?)>?\s*$",
                        text, re.IGNORECASE)
    if template:
        kind = "aged" if template.group(1).casefold().startswith("aged") else "fresh"
        return MentionRequest(action="ordertemplate", brief=f"{kind} {template.group(2)}")
    # "remove duplicates" - the same line twice on one checklist, once left.
    # Said any short way: "can you remove duplicates", "remove duplicates
    # please", "remove the duplicate items on general" all went to chat.
    if len(text.split()) <= 14 and re.match(
            r"\s*(?:(?:hey\s+)?(?:ryte|please|pls|can\s+you|could\s+you|go(?:\s+and)?|now)[\s,]+)*"
            r"(?:remove|delete|clear|clean(?:\s+up)?|get\s+rid\s+of|take\s+(?:out|off))\s+"
            r"(?:(?:the|any|all|all\s+the|those|these)\s+)?(?:duplicates?|duplicated|dupes?|copies|repeats?|doubles?)\b"
            r"|\s*(?:please\s+)?de-?dupe\b", text, re.IGNORECASE):
        return MentionRequest(action="dedupe", brief=text)
    # "tag check" - every tagged comment on the day's cards onto the
    # checklists of everybody it tags, whatever it says.
    if re.match(r"\s*(?:(?:check\s+(?:the\s+)?)?tags?\s+check|check\s+(?:the\s+)?(?:tags|comments|checklists?)|"
                r"(?:tags?|comments?)\s+(?:to\s+)?checklists?)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="tagcheck", brief=text)
    # "aged lines ok <links>" - cards looked at and right; not named again.
    if re.match(r"\s*aged\s+(?:lines?|cards?)\s+(?:ok|okay|checked|fine|done|right)\b", text, re.IGNORECASE):
        return MentionRequest(action="agedlinesok", brief=text)
    # "check aged lines" - every recent Aged Leads card against its invoice,
    # line by line. "check aged lines 14 days" looks further back.
    aged_lines = re.match(r"\s*(?:check\s+(?:the\s+)?aged\s+(?:lines?|cards?|states)|aged\s+lines?\s+check)"
                          r"(?:\s+(?:for\s+)?(?:the\s+)?(?:last\s+)?(\d{1,2})\s*days?)?\s*[.?!]*\s*$", text, re.IGNORECASE)
    if aged_lines:
        return MentionRequest(action="agedlines", brief=aged_lines.group(1) or "")
    # "setup check" - the setup card's checklists against each other: who's
    # missing from whose ("the division of this card doesnt make sense").
    if re.match(r"\s*(?:(?:check\s+(?:the\s+)?)?setup\s+cards?(?:\s+check)?|setup\s+(?:card\s+)?(?:check|balance))"
                r"(?:\s+fix)?\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="setupbalance", brief=text)
    # "recheck Louis Mordecai" / "recheck <link>" - an order's thread read
    # again onto its card. Not "update": that's RYTE updating itself.
    recheck = re.match(r"\s*(?:re-?check|re-?read)\s+(?:the\s+)?(?:order\s+|card\s+)*(?:for\s+)?(.+?)\s*[.?!]*\s*$",
                       text, re.IGNORECASE)
    if recheck:
        return MentionRequest(action="orderrefresh", brief=recheck.group(1))
    if re.match(r"\s*(?:order|gavel|make\s+(?:the\s+)?card)\s+(?:for\s+)?<?https?://(?:\w+\.)?discord(?:app)?\.com/channels/\d+/\d+/\d+", text, re.IGNORECASE):
        return MentionRequest(action="orderlink", brief=text)
    # The people are tagged, and tags are gone from `text` - the handler
    # takes them from the message.
    if re.match(r"\s*gavel\s+(?:allow|add|let)\b|\s*let\s+.{0,60}?\bgavel\b", text, re.IGNORECASE):
        return MentionRequest(action="gavelallow", brief=text)
    if re.match(r"\s*gavel\s+(?:remove|stop|disallow|revoke)\b", text, re.IGNORECASE):
        return MentionRequest(action="gavelremove", brief=text)
    # "agency Heath McGalliard" - what #lead-lab says about their agency.
    agency = re.match(r"\s*agency\s+(?:for\s+|of\s+)?(.+?)\s*[.?!]*\s*$", text, re.IGNORECASE)
    if agency:
        return MentionRequest(action="agencylookup", brief=agency.group(1))
    note = re.match(r"\s*(?:invoice|payra)\s+notes?\s+(?:for\s+)?(.+?)\s*[.?!]*\s*$", text, re.IGNORECASE)
    if note:
        return MentionRequest(action="invoicenote", brief=note.group(1))
    # "did ryte created all of the cards that he can create already? did he
    # not miss anything?" - every payment, and the card it has or doesn't.
    if re.match(r"\s*(?:(?:order|card|payment)s?\s+(?:audit|check\s*up)|audit\s+(?:the\s+)?(?:orders?|cards?|payments?)|"
                r"(?:did\s+you|what\s+did\s+you)\s+miss|missed\s+(?:orders?|cards?))\b", text, re.IGNORECASE):
        return MentionRequest(action="orderaudit", brief=text)
    # "were losing moneyyyyyyyy because of this" - every order card's states
    # against what its thread says.
    if re.match(r"\s*(?:check\s+(?:the\s+)?(?:order\s+|card\s+)?states|(?:order\s+|card\s+)?states?\s+"
                r"(?:check|recheck|audit))\b", text, re.IGNORECASE):
        return MentionRequest(action="statescheck", brief=text)
    if re.match(r"\s*backfill\s+(?:the\s+)?(?:orders?|cards?|new\s*agents?)\b", text, re.IGNORECASE):
        return MentionRequest(action="orderbackfill", brief=text)
    if (re.match(r"\s*(?:live|going\s+live)\s+list\s*[.?!]*\s*$", text, re.IGNORECASE)
            or (re.search(r"\b(?:going|goes|go)\s+live\b", text, re.IGNORECASE)
                and re.search(r"\btoday\b", text, re.IGNORECASE) and re.search(r"\btomorrow\b", text, re.IGNORECASE))
            or re.match(r"\s*(?:who(?:'s| is)?\s+)?going\s+live\s*[.?!]*\s*$", text, re.IGNORECASE)):
        return MentionRequest(action="livelist", brief=text)
    if re.match(r"\s*(?:order|gavel)s?\s+(?:check|status|setup|test)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="ordercheck", brief=text)
    if re.match(r"\s*(?:order\s+)?(?:card\s+)?templates?\s*[.?!]*\s*$|\s*order\s+(?:cards?|examples?)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="ordertemplates", brief=text)
    if re.match(r"\s*(?:track|watch|add)\s+(?:this\s+)?(?:<)?https?://(?:\w+\.)?discord(?:app)?\.com/channels/\d+/\d+/\d+", text, re.IGNORECASE):
        return MentionRequest(action="teamtrack", brief=text)
    if re.match(r"\s*(?:hub\s+(?:tasks?|requests?|concerns?)|check\s+(?:the\s+)?(?:tasks?|requests?|concerns?|checklist)\s+(?:on|against|in)\s+(?:the\s+)?hub|check\s+(?:the\s+)?hub\s+(?:for|on)\s+(?:the\s+)?(?:tasks?|requests?|concerns?|checklist))\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="hubtasks", brief=text)
    if re.match(r"\s*(?:(?:the|open|what(?:'s| is)?)\s+)*(?:team\s+(?:tasks?|requests?)|open\s+(?:tasks?|requests?))(?:\s+open)?\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="teamtasks", brief=text)
    fields = re.match(r"\s*hub\s+(?:fields?|raw|record)\s+(?:for\s+|of\s+)?(.+?)\s*[.?!]*\s*$", text, re.IGNORECASE)
    if fields:
        return MentionRequest(action="hubfields", brief=fields.group(1))
    hubbed = re.match(r"\s*(?:distro\s+)?hub(?![.\w/])(?:\s+(?:check|fulfilled|status))?\b\s*(?:for\s+)?(.*?)\s*[.?!]*\s*$",
                      text, re.IGNORECASE | re.DOTALL)
    if hubbed:
        return MentionRequest(action="hubcheck", brief=hubbed.group(1))
    # The whole tab, asked for in words: "go thru fulfilled section on hub
    # and flag those marked as wrong" got the chat saying it couldn't.
    if re.search(r"\bfulfill?(?:ed|ment)?\b", text, re.IGNORECASE) and re.search(
        r"\b(?:go\s+(?:thru|through|over)|check|flag|look\s+(?:at|through|thru|over)|review|audit|scan|verify)\b",
        text, re.IGNORECASE,
    ) and not HUB_QUESTION.match(text):
        return MentionRequest(action="hubcheck", brief="")
    # Asked the way people ask: "is Alexander Manchester fulfilled?", "did
    # Ian Miller get all his leads", "how many leads did Tavin get". Nicole's
    # question went to the chat, which could only guess.
    status = HUB_STATUS.match(text)
    whose = " ".join(next((one for one in (status.group("who"), status.group("who2"), status.group("who3")) if one),
                          "").split()) if status else ""
    if whose and len(whose.split()) <= 4 and not re.match(
            r"(?:the|it|this|that|my|our|everyone|everybody|ryte|he|she|they)\b", whose, re.IGNORECASE):
        return MentionRequest(action="hubstatus", brief=whose)
    asked = HUB_QUESTION.match(text)
    who = " ".join(next((one for one in asked.groups() if one), "").split()) if asked else ""
    # A person's name - a word or four, not "it" or "the board".
    if who and len(who.split()) <= 4 and not re.match(r"(?:the|it|this|that|my|our|everyone|everybody)\b", who, re.IGNORECASE):
        return MentionRequest(action="hubcheck", brief=who)
    # "some of thse are live, and some of these are aged and delivered" -
    # what Ryte read for one person, to fix from what it saw.
    # One name, or a list of them - each its own line, "@Ryte why ..." again
    # or not: Franklin's six in one message got "fire them off separately".
    why = re.match(r"\s*(?:why|qc\s+why|explain)\s+(?!not\b)\S", text, re.IGNORECASE)
    if why:
        names = [" ".join(one.split()).strip(" ?,") for one in re.split(
            r"(?:<@!?\d+>|@\w+)?\s*\b(?:qc\s+)?(?:why|explain)\b|\n|,|;", text, flags=re.IGNORECASE)]
        names = [one for one in names if 2 <= len(one) <= 60]
        if names:
            return MentionRequest(action="sqcwhy", brief="\n".join(names))
    # "how can i make sure that people are setup for today's payment".
    if re.match(r"\s*(?:today'?s\s+payments?|payments?\s+today|who\s+paid\s+today|today)\s*\??\s*$", text,
                re.IGNORECASE):
        return MentionRequest(action="todays", brief=text)
    # "by the end of the day, hey, this is all the person you didn't set up":
    # the day's list of payments, asked for.
    if re.match(r"\s*(?:payments?\s+(?:list|report)|eod|end\s+of\s+(?:the\s+)?day|"
                r"who(?:'s|\s+is)?\s+not\s+set\s*up|morning\s+(?:list|report))\b", text, re.IGNORECASE):
        return MentionRequest(action="ledger", brief=text)
    # "i want ryte qc-ing all of rook channel for me".
    if re.match(r"\s*(?:setup|rook|payments?)\s+qc\b|qc\s+(?:the\s+)?(?:setups?|rook|payments?)\b", text,
                re.IGNORECASE):
        return MentionRequest(action="setupqc", brief=text)
    # "i want ryte qc-ing it instead" - Nova's aged pulls against the payments.
    if re.match(r"\s*(?:aged\s+(?:qc|check|pulls?)|qc\s+(?:the\s+)?aged)\b", text, re.IGNORECASE):
        return MentionRequest(action="agedqc", brief=text)
    # "were out tomorrow friday and we'll back monday" - the team's days out.
    if re.match(r"\s*(?:(?:the\s+)?team\s+(?:is\s+)?(?:off|out)|(?:we(?:'re|\s+are)\s+)?(?:off|out)\s+"
                r"(?:on\s+)?(?:tomorrow|today|mon|tue|wed|thu|fri|sat|sun|\d{1,2}/\d{1,2})|days?\s+off)\b",
                text, re.IGNORECASE):
        return MentionRequest(action="teamoff", brief=text)
    if re.match(r"\s*(?:back\s*up|backup)(?:\s+(?:now|yourself|your\s+memory))?\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="backupnow", brief=text)
    if re.match(r"\s*restore\s+(?:your\s+|the\s+|my\s+)?(?:state|memory)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="restorestate", brief=text)
    if re.match(r"\s*(?:update|update\s+(?:now|yourself)|restart|pull)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="update", brief=text)
    if re.match(r"\s*(?:cost|costs|spend|spending|claude\s+(?:cost|spend|usage))\s*\??\s*$", text, re.IGNORECASE):
        return MentionRequest(action="cost", brief=text)
    # "did we create a card for Fransisco Pedemonte payment October 16?" -
    # the board searched, archived cards too.
    if not re.search(r"\b(?:add|put)\s+(?:to|on)\s+(?:trello|the\s+board)\b", text, re.IGNORECASE) \
            and card_asked_for(_without_links(text)):
        return MentionRequest(action="cardfind", brief=card_asked_for(_without_links(text)))
    finding = re.match(r"\s*payra\s+(?:find|search|look\s*up|lookup)\s+(.+?)\s*$", text, re.IGNORECASE)
    if finding:
        return MentionRequest(action="payrafind", brief=finding.group(1))
    if re.match(r"\s*payra(?:\s+status)?\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="payrastatus", brief=text)
    if re.match(r"\s*payra\s+(?:test|check|probe)\b", text, re.IGNORECASE):
        return MentionRequest(action="payratest", brief=text)
    if re.match(r"\s*(?:health(?:\s*check)?|check\s+(?:my\s+|your\s+)?(?:health|connections)|connections)\s*[.?!]*\s*$",
                text, re.IGNORECASE):
        return MentionRequest(action="health", brief=text)
    if re.match(r"\s*(?:contracts|contract\s+check|check\s+contracts)\s*[.?!]*\s*$", text, re.IGNORECASE):
        return MentionRequest(action="contracts", brief=text)
    # "who are the people supposed to go live but cant because no
    # contract/unsigned" - asked the way people ask it.
    # Not something to put on the board that mentions one: "add to trello
    # tag nicole no contract signed for Ann" is a comment.
    if CONTRACTS_ASKED.search(text) and not re.match(r"\s*contracts?\s+(?:of|for)\b", text, re.IGNORECASE) \
            and not TRELLO_ASK.match(text) and not _opens_with(text, COMMENT_WORDS) \
            and not _opens_with(text, TRELLO_COMMENT_WORDS) and not re.search(r"\btrello\b", text, re.IGNORECASE):
        return MentionRequest(action="contracts", brief=text)
    if re.match(r"\s*(?:calendar|itinerary|ics)\b.*docs\.google\.com/spreadsheets", text,
                re.IGNORECASE | re.DOTALL):
        return MentionRequest(action="calendar", brief=text)
    # "put on schedule please" and a pasted list (22 Dec 2026) - a calendar file
    # from the words themselves, no sheet.
    pasted = SCHEDULE_ASK.match(text)
    if pasted and re.search(r"\d", pasted.group("rest") or ""):
        return MentionRequest(action="calendartext", brief=pasted.group("rest").strip())
    if re.match(r"\s*(?:live\s+(?:date\s+)?changes?|(?:live\s+)?dates?\s+(?:changed|changes|moved)|moved\s+(?:live\s+)?dates?)\s*[.?!]*\s*$",
                text, re.IGNORECASE):
        return MentionRequest(action="livemoved", brief=text)
    if re.match(r"\s*(?:paid\s+(?:but\s+)?not\s+set\s*up|not\s+set\s*up|unset|payra\s+(?:setup|set\s*up|cards?))\s*[.?!]*\s*$",
                text, re.IGNORECASE):
        return MentionRequest(action="notsetup", brief=text)
    # "we have few names that disputed, can ryte do those all for blacklist" -
    # every disputing client in the dispute channel, tagged on one button.
    disputed = re.match(
        r"\s*(?:black\s*list|blacklisted)\s+(?:all\s+(?:of\s+)?(?:the\s+)?|the\s+|every(?:one|body)\s+(?:who|that)\s+)?"
        r"(?:disputes?|disputed|disputers|chargebacks?|charged\s+back)\b(?:\s+(?:since|from)\s+(?P<since>.+?))?\s*[.?!]*\s*$",
        text, re.IGNORECASE)
    if disputed:
        return MentionRequest(action="blacklistdisputes", brief=(disputed.group("since") or "").strip())
    # "create a new column ARN, and back track the disputes and put the ARN
    # information of all the agents".
    if re.match(r"\s*(?:(?:fill|add|put|backfill|back\s*track|create)\s+(?:in\s+)?(?:the\s+|an?\s+)?(?:new\s+)?"
                r"arns?(?:\s+column)?\b(?:\s+(?:on|to|in(?:to)?)\s+(?:the\s+)?(?:chargebacks?\s+)?tracker)?"
                r"|(?:chargebacks?\s+)?tracker\s+arns?)\s*[.?!]*\s*$",
                text, re.IGNORECASE):
        return MentionRequest(action="fillarns", brief=text)
    # "can ryte add the closer here on the tracker" - the empty Closer cells,
    # from who made the invoice in Payra.
    if re.match(r"\s*(?:(?:fill|add|put)\s+(?:in\s+)?(?:the\s+)?closers?\b(?:\s+(?:on|to|in(?:to)?)\s+(?:the\s+)?"
                r"(?:chargebacks?\s+)?tracker)?|(?:chargebacks?\s+)?tracker\s+closers?)\s*[.?!]*\s*$",
                text, re.IGNORECASE):
        return MentionRequest(action="fillclosers", brief=text)
    # "can ryte backfill the chargback to add on the tracker? i havent added
    # them in a while" - every notice in the dispute channel not on it yet.
    backfill = re.match(r"\s*(?:backfill|catch\s*up|fill\s+in)\s+(?:the\s+)?(?:chargebacks?\s+|dispute\s+)?"
                        r"(?:tracker|chargebacks?)\b(?:\s+(?:since|from)\s+(?P<since>.+?))?\s*[.?!]*\s*$",
                        text, re.IGNORECASE)
    if backfill:
        return MentionRequest(action="trackerbackfill", brief=(backfill.group("since") or "").strip())
    # "@Ryte add to tracker", replying to the chargeback card - the row on its
    # own, without building a rebuttal first. Not the Levinson tracker: that
    # one is named.
    tracked = re.match(
        r"\s*(?:(?:add|put)\s+(?:(?:it|this|her|him|them)\s+)?(?:on|to|in(?:to)?)\s+(?:the\s+)?"
        r"(?:chargeback\s+|dispute\s+)?tracker|track\s+(?:it|this)|(?:chargeback\s+)?tracker\s+add)\b"
        r"\s*(?:for\s+)?(.*?)\s*[.?!]*\s*$",
        text, re.IGNORECASE | re.DOTALL,
    )
    if tracked:
        return MentionRequest(action="tracker", brief=tracked.group(1))
    # "delivered Jay Rodriguez" - ordered against what's on their sheet. At the
    # front only: "delivered" is a word a copy brief can easily contain.
    delivered = re.match(
        r"\s*(?:delivered|delivery|deliveries|proof\s+of\s+delivery)\b\s*(?:for|of|to)?\s*(.*?)\s*[.?!]*\s*$",
        text, re.IGNORECASE | re.DOTALL,
    )
    if delivered:
        return MentionRequest(action="delivered", brief=delivered.group(1))
    if re.match(r"\s*panda\s*doc\s+(?:test|check)\b", text, re.IGNORECASE):
        return MentionRequest(action="pandadoctest", brief=text)
    if re.match(r"\s*check\s+clear[\s-]*outs?\b", text, re.IGNORECASE):
        return MentionRequest(action="checkclearouts", brief=text)
    redo = re.match(r"\s*redo\s+(?:the\s+)?(?:ring[\s-]*da[\s-]*)?bell\b(?:\s+(?:for|of))?\s*", text, re.IGNORECASE)
    if redo:
        return MentionRequest(action="redobell", brief=text[redo.end():].strip())
    # Command words are looked for in what was *typed*, not in the links. A
    # Zoom share link contains "zoom" and a blog URL can contain "status" or
    # "check" - words inside a URL are addresses, not instructions.
    action = _first_action_word(_without_links(lowered))

    # A question about one agent's launch, before anything else looks at the
    # words: "when did Faith go live" carries no command word, and the name in
    # the middle of it must not be read as one.
    # "how many people are going live on thursday", "who goes live tomorrow",
    # "who's live 09/18". A question about the day rather than about a person,
    # which is what tells it apart from WHEN_LIVE below - that one is asked
    # about somebody by name and answers with a date, this one is asked about
    # a date and answers with names. Checked first because "how many are going
    # live" contains going-live language and no name at all, and used to fall
    # all the way through to the help text.
    if LIVE_ON_DAY.search(text):
        return MentionRequest(action="golive", brief=text)

    if WHEN_LIVE.search(text):
        return MentionRequest(action="whenlive", brief=text)

    # After the launch questions - "how many agents go live thursday" is a
    # question about agents that the board answers - and before "agent" is
    # read as the command to file new ones.
    if action in (None, "agents") and asks_about_agents(_without_links(text)):
        return MentionRequest(action="askfaith", brief=text)

    # "sheet for Faith". Only when nothing else claimed the message: "levinson
    # sheet" is the tracker, a format word means a copy brief, and all of those
    # said what they wanted first.
    # Not when it opens with "add to trello": Faith's "add to trello tag
    # therese new sheet for petar" is a job for Therese, and was read as
    # asking for Petar's sheet - "I can't find a New Agent card for ...".
    if (
        not action
        and not _first_format_word(text, find)
        and not TRELLO_ASK.match(text)
        and SHEET_ASKED.search(_without_links(text))
    ):
        return MentionRequest(action="agentsheet", brief=text)

    # "contract of David Pereira" - the signed PDF, out of the inbox PandaDoc
    # emails it to. Asked for plainly, it fell through to the help text.
    if (
        not action
        and not _first_format_word(text, find)
        and CONTRACT_ASKED.search(_without_links(text))
    ):
        return MentionRequest(action="contract", brief=text)

    # "invoice of David Pereira" - their paid Payra invoices, as a PDF.
    if (
        not action
        and not _first_format_word(text, find)
        and INVOICE_ASKED.search(_without_links(text))
    ):
        return MentionRequest(action="invoice", brief=who_wants_an_invoice(_without_links(text)))

    # `cover` takes free text, so handle it before the link/number extraction.
    # "trello" names the board and then says what to do with it. On its own it
    # means "show me the board", which is what somebody typing just that wants.
    if _opens_with(text, ("trello",)):
        rest = _strip_word(text, ("trello",))
        if _opens_with(rest, TRELLO_COMMENT_WORDS):
            return MentionRequest(
                action="comment", brief=_strip_word(rest, TRELLO_COMMENT_WORDS)
            )
        after = _first_action_word(rest.lower())
        return MentionRequest(
            action=after
            if after in ("board", "rollover", "move", "agents", "unticked", "words",
                         "archive", "setups", "spread", "unspread", "tags",
                         "noticed", "daycheck", "access", "clearout", "quiet",
                         "blacklist")
            else "board",
            brief=rest,
            today=wants_today(rest),
        )

    if action == "cover":
        return _parse_cover(text)

    if action == "learn":
        # The label is optional: "learn sms" with files attached.
        remainder = _strip_word(text, ("learn", "train", "remember", "ingest", "study"))
        return MentionRequest(
            action="learn",
            format_key=find_label(remainder.split()[0]) if remainder.split() else None,
        )

    if action == "corpus":
        return MentionRequest(action="corpus")

    if action == "datetest":
        # `datetest undo` puts the post back rather than running it again.
        return MentionRequest(action="datetest", brief=_strip_word(text, ("datetest",)))

    # "start" and "from" are ordinary words in a copy brief - "a script to start
    # the year strong" must not move the calendar. So they only count as the
    # command when they open the message, and everything after is the day.
    if _opens_with(text, START_WORDS):
        return MentionRequest(action="start", brief=_strip_word(text, START_WORDS))

    # Same rule, sharper reason: a blog post is the thing this bot makes, so
    # "publish" only means *send one out now* when it is the first word.
    if _opens_with(text, PUBLISH_WORDS) and not find_sources(text):
        return MentionRequest(action="publish", brief=_strip_word(text, PUBLISH_WORDS))

    # Asking *for* a recording, rather than handing one over. The difference is
    # a link: "recording <link>" files one, "need the recording for Derrick"
    # fetches one back out of the gallery.
    # Before the question, because "add to sop" contains the word that asks
    # one. Handing an SOP over and asking for one are opposite things.
    if FILE_SOP_RE.search(text):
        return MentionRequest(action="filesop", brief=FILE_SOP_RE.sub(" ", text, count=1).strip())

    if _asks_for_an_sop(lowered):
        return MentionRequest(action="findsop", brief=text)

    if _asks_for_a_card(lowered) and not RECORDING_URL_RE.search(text):
        return MentionRequest(action="findcall", brief=text)

    if _opens_with(text, RECORDING_WORDS):
        return MentionRequest(action="recording", brief=_strip_word(text, RECORDING_WORDS))

    asked = TRELLO_ASK.match(text)
    if asked:
        return MentionRequest(action="comment", brief=text[asked.end():].strip())

    if _opens_with(text, COMMENT_WORDS):
        return MentionRequest(action="comment", brief=_strip_word(text, COMMENT_WORDS))

    # "add to general card today and tag nicole: <three card links>". Naming
    # one of the four day cards is saying "trello" - the word "trello" itself
    # is how RYTE was told the board was meant, and nobody says it when they
    # have already said which card. Without this, "add" opened nothing and the
    # whole message came back as help.
    if _opens_with(text, TRELLO_COMMENT_WORDS) and _names_a_day_card(text):
        return MentionRequest(
            action="comment", brief=_strip_word(text, TRELLO_COMMENT_WORDS)
        )

    if _opens_with(text, HOST_WORDS):
        return MentionRequest(action="host", brief=_strip_word(text, HOST_WORDS))

    if _opens_with(text, PAYMENT_WORDS) or asks_for_a_payment_link(text):
        # The whole line is kept: the amount and the package are both in it.
        return MentionRequest(action="payment", brief=text)

    # Before the format check: a YouTube link already means "write a blog post"
    # and a Zoom link already means "file this call", so the verb is what says
    # to cut one up instead.
    if _opens_with(text, SEGMENT_WORDS):
        call = RECORDING_URL_RE.search(text)
        return MentionRequest(
            action="segments",
            source=_find_source(text) or (call.group(0).rstrip(".,;)>") if call else None),
            brief=_strip_word(text, SEGMENT_WORDS),
        )

    if action == "check":
        # A link is optional, but with one the check can prove YouTube works.
        return MentionRequest(action="check", source=_find_source(text))

    # Before the format check, and this one is not a nicety: the dispute block
    # a rebuttal is pasted from ends "Customer Email: ...", and "email" is a
    # format word, so every rebuttal ever asked for came back as a marketing
    # email about a chargeback.
    if action == "rebuttal":
        return MentionRequest(action="rebuttal", brief=text)
    # The same trap for "blacklist these people" with "Customer Email: ..."
    # under it, which came back as three options for an email. When the
    # command is the first thing typed, it is the command.
    if action in NAMES_SOMEBODY and _opens_with(text, tuple(NAMES_SOMEBODY[action])):
        return MentionRequest(
            action=action, brief=_strip_word(text, tuple(NAMES_SOMEBODY[action])),
        )

    # A format word means "write me one of these", and wins over a link so that
    # "email about the new playlist <link>" writes an email, not a blog post.
    fmt = _first_format_word(text, find)
    if fmt:
        return MentionRequest(
            action="write",
            format_key=fmt.key,
            brief=_extract_brief(text, fmt),
        )

    sources = find_sources(text)

    if action == "calls":
        # With a link it answers the sharper question: not "what can you see"
        # but "why don't you recognise this one".
        found = RECORDING_URL_RE.search(text)
        link = found.group(0).rstrip(".,;)>") if found else ""
        # "calls fields <link>" asks a third question: not what RYTE can see,
        # nor why it doesn't recognise this one, but what the service hands
        # back about it - which is how we found out whether a recording can be
        # fetched at all. The word has to be carried deliberately, because the
        # link is lifted out of the sentence and every other word is dropped.
        if link and re.search(r"(?i)\b(fields|raw)\b", text):
            link = f"fields {link}"
        return MentionRequest(action="calls", brief=link)

    # After the format check on purpose: "an email about our weekend sale"
    # writes copy, it doesn't change which days the blog goes out on.
    if action == "weekends":
        # The whole message, not the remainder: whether this is a change or a
        # question turns on where the words sit relative to each other.
        return MentionRequest(action="weekends", brief=text)

    # Commands whose brief is somebody's name. Everywhere else the whole
    # message travels on purpose - "rollover general" names which card - but a
    # name is matched against a channel or a contact, and "clearout Jay
    # Rodriguez" matches neither a channel called jay-rodriguez nor a contact
    # called Jay Rodriguez. The word that chose the command is not part of who
    # is being asked about.
    if action in NAMES_SOMEBODY:
        return MentionRequest(
            action=action,
            brief=_strip_word(text, tuple(NAMES_SOMEBODY[action])),
        )

    if action in (
        "status", "schedule", "help", "fields", "reconcile", "missed", "sweep",
        "board", "rollover", "backfill", "index", "rearrange", "probe", "agents",
        "unticked", "archive", "setups", "spread", "unspread", "levinson",
        "words", "tags", "noticed", "daycheck", "access", "clearout", "quiet",
        "blacklist",
    ):
        # The whole message travels: "rollover general" names which card, and
        # deciding that here would mean teaching this module the board's
        # vocabulary as well.
        return MentionRequest(action=action, brief=text, today=wants_today(text))

    # No YouTube link, but a call link: file it. Checked after the blog sources
    # so that a message carrying both still writes the post.
    if not sources and RECORDING_URL_RE.search(text):
        return MentionRequest(action="recording", brief=text)

    if not sources:
        # A mention with no link and no recognised verb is a greeting or a mistake.
        return MentionRequest(action="help")

    return MentionRequest(
        action="plan" if action == "plan" else "run",
        source=sources[0],
        sources=sources,
        limit=_parse_limit(text, sources, max_batch=max_batch),
        mode=_parse_mode(lowered),
        force=any(word in lowered.split() for word in FORCE_WORDS),
        today=wants_today(text),
    )


def _find_source(text: str) -> str | None:
    """The first YouTube link or playlist id in a message, if there is one."""
    found = find_sources(text)
    return found[0] if found else None


def find_sources(text: str) -> tuple[str, ...]:
    """Every link in the message, in order, without repeats.

    Pasting a dozen links at once is how a week of posts actually arrives -
    they come out of a spreadsheet, not a playlist. Duplicates are dropped
    because a list copied twice should still mean one post per video.
    """
    found: list[str] = []
    for match in URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;)>")
        if url not in found:
            found.append(url)
    if not found:
        for match in BARE_PLAYLIST_RE.finditer(text):
            if match.group(1) not in found:
                found.append(match.group(1))
    return tuple(found)


_ANY_URL = re.compile(r"https?://\S+", re.IGNORECASE)


def _first_format_word(text: str, find) -> object | None:
    """The first word that names a copy format, e.g. sms / email / fb / vsl.

    Links are stripped first. `fathom.video` contains "video", which is an
    alias for the script format, so a bare Fathom link was being read as a
    request to write one - and any URL with "ad" or "social" in it would have
    done the same. A word only counts when someone actually typed it.
    """
    for word in re.findall(r"[a-zA-Z]+", _ANY_URL.sub(" ", text)):
        fmt = find(word)
        if fmt:
            return fmt
    return None


def _extract_brief(text: str, fmt) -> str:
    """Everything the user said minus the format word and any lead-in verb."""
    pattern = re.compile(
        r"\b(?:" + "|".join(re.escape(w) for w in (fmt.key, *fmt.aliases)) + r")\b",
        re.IGNORECASE,
    )
    brief = re.sub(r"\s+", " ", pattern.sub(" ", text, count=1)).strip()
    brief = _BRIEF_LEAD_INS.sub("", brief).strip()
    brief = _BRIEF_CONNECTORS.sub("", brief).strip()
    return brief.strip(" -–—:,")


def _strip_word(text: str, words: tuple[str, ...]) -> str:
    pattern = re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE)
    return re.sub(r"\s+", " ", pattern.sub(" ", text, count=1)).strip()


def _first_action_word(lowered: str) -> str | None:
    for word in re.findall(r"[a-z]+", lowered):
        if word in ACTION_WORDS:
            return ACTION_WORDS[word]
    return None


def _parse_mode(lowered: str) -> str:
    for word in re.findall(r"[a-z]+", lowered):
        if word in MODE_WORDS:
            return MODE_WORDS[word]
    return "scheduled"


def _parse_limit(text: str, sources: tuple[str, ...], *, max_batch: int) -> int:
    """Find a count, ignoring digits that are part of the links themselves.

    With several links and no number, the count *is* the number of links -
    pasting twelve of them and getting one post back would be absurd. A number
    still wins when one is given, so "<12 links> 3" builds three.
    """
    haystack = text
    for source in sources:
        haystack = haystack.replace(source, " ")

    match = COUNT_RE.search(haystack)
    if match:
        found = next(group for group in match.groups() if group is not None)
        return max(1, min(int(found), max_batch))
    return max(1, min(len(sources) or 1, max_batch))


def _parse_cover(text: str) -> MentionRequest:
    """`cover <kicker> | <headline>`, or a single line split at the last colon."""
    body = re.sub(r"\b(cover|thumbnail|thumb)\b", " ", text, count=1, flags=re.IGNORECASE).strip()

    if "|" in body:
        kicker, _, headline = body.partition("|")
    elif ":" in body:
        kicker, _, headline = body.rpartition(":")
    else:
        return MentionRequest(action="cover", kicker=None, headline=body.strip() or None)

    return MentionRequest(
        action="cover",
        kicker=kicker.strip() or None,
        headline=headline.strip() or None,
    )


HELP_TEXT = """**Hi, I'm RYTE** 🤖 — I write copy in Agent Lead Lab's voice.

**Write me something**
> @RYTE **sms** about the OTP leads going live Monday
> @RYTE **email** we're raising aged lead prices next month
> @RYTE **ad** for agents stuck at 20 leads a week
> @RYTE **script** hook for a reel on cost per booked appointment
> Also: **landing**, **social**

**Teach me your voice** — attach files and say
> @RYTE **learn** — .txt, .md, .csv, .json; add a word like `sms` to label them
> @RYTE **corpus** — what I've learned so far

**Blog posts from YouTube**
> @RYTE `<playlist link>` **3** — write the next 3 posts
> @RYTE `<link>` `<link>` `<link>` — paste as many as you like, one post each
> @RYTE **draft** `<link>` — save to GHL as drafts instead
> @RYTE **preview** `<link>` — build locally, send nothing
> @RYTE **plan** `<link>` — what's queued and when
> @RYTE **schedule** — every post still to go out, and the day it lands
> @RYTE **status** — what's posted, what's next
> @RYTE **cover** Aged, Fresh, Premium | Why Agents Stall
> @RYTE **check** `<link>` — test my GHL and YouTube connections
> @RYTE **segment** `<link>` — cut an interview into clips with timestamps,
> YT titles, website sections and both descriptions (nothing under 4 minutes).
> Works on a Zoom, Fathom or YouTube link, or reply to the message with it
> @RYTE **segment Antonio Bohorquez** — by who's on it. Zoom hands out a
> different share token than its API returns, so the name is what matches
> Each one also gets a card in **Marketing Department** with a comment asking
> Faith for the thumbnail — the client's name,
> every stamp and title, and the recording link with its passcode
> @RYTE **calls** — which Zoom and Fathom recordings I can actually read
> @RYTE **fields** — what GHL is really storing on each post
> @RYTE **start** Aug 18 — don't schedule anything before that day
> @RYTE **weekends** on / off — whether Saturday and Sunday are posting days
> @RYTE **rearrange** — pull everything booked onto the earliest days free
> Add **today** to any of those — `@RYTE <link> today` — to use today's
> remaining hours instead of waiting for tomorrow's 10am
> @RYTE **publish** monday — send that day's post out now instead
> @RYTE **cleanup** — free up days held by posts you deleted in GHL
> @RYTE **probe** — ask GHL what it accepts on an update, on a throwaway draft

**Sales call recordings**
> Paste a Zoom or Fathom link — I'll file it in Notion
> @RYTE **recording** `<link>` — same thing, said out loud
> Or reply to the message with the link and just say @RYTE **recording**
> @RYTE **Sales: Derrick Robison** `<link>` — names the card and finds the call
> @RYTE **need the recording for Derrick Robison** — I'll send the card back
> New calls file themselves every 15 minutes — @RYTE **sweep** does it now

**SOPs**\n> Post a link in the SOP channel and I'll file it with a summary
> @RYTE **add to sop** `<link>` — file one from anywhere else\n> @RYTE **do we have an SOP for lead forms?** — I'll find it\n> @RYTE **backfill** — file everything already posted in the channel\n> @RYTE **index** — read the old SOP page so I can answer on it too\n\n**The daily board**
> @RYTE **trello board** — what's on the board today, and what's missing
> @RYTE **trello move today** / **move quality check** / **move done**
> @RYTE **trello agents** — file the new agents waiting in In Que
> @RYTE **trello unticked** — New Agent cards in Done nobody has marked complete
> @RYTE **trello archive** — archive the ticked cards in Aged Leads Order Done
> @RYTE **rebuttal** + the dispute block, with the contract, invoice and any
> screenshots attached — a chargeback rebuttal as a .docx. I read the board,
> the setup confirmations and the delivered lead sheet, work out what each
> attachment is, and put them under the proof each belongs to
> @RYTE **hub check** — the orders the Distro Hub marked fulfilled lately,
> counted against each agent's sheet; **hub check Tavin Dougher** for one.
> New ones are checked by themselves and only the short ones said
> @RYTE **update** — take a newly pushed version now instead of at the next
> check (every 2 minutes). Never with a run open
> @RYTE **why <name>** — what I read for their payment: the names I looked for on the hub, every hub row by those names and their last name, the row and the setup I used, and the problems - so a wrong card is fixed from what I saw.
> @RYTE **today's payments** — every payment of today, a line each: not on the hub yet, can't set up, set up but not as paid for, waiting on Rook & Nova, waiting on a signature, starting later, live - and today's aged pulls.
> @RYTE **who's not set up** (or **eod**) — the payments list now: paid and not set up, set up wrong, should be live and isn't, going live next and not ready, waiting on an answer, and Payra payments never posted. Only when asked (PAYMENTS_LISTS_AUTO=true posts it by itself at 9 AM and 5, 6 and 7 PM Eastern).\n> @RYTE **clear them out** (reply to the list) — everything on it is good to go: off the list, not asked or flagged again unless something new goes wrong. **undo clear** puts them back.\n> Reply **@RYTE** to the team's answers, one a line — *Juan Serna - has a setup card for Sunday*, *Dylan Walker - aged lead delivered* — and each is kept on that payment: aged, overflow, no setup needed, or with the team in their words.\n> @RYTE **did we miss anything** — only what's paid and not set up, can't be set up, or set up wrong.\n> @RYTE **Shea ordered overflow** (or **Shea - no setup needed on hub**, or either as a reply to the card) — kept on that payment: overflow goes to the team's overflow list; no setup needed takes it off the list, not asked about again.
> @RYTE **setup qc** (or **setup qc 3 days**) — every payment's setup by Rook and Nova held up against the payment, the hub and the sheet, with a button to ask them about what doesn't match. I do each one by myself once they've answered, and say it 15 minutes after a payment nobody has picked up.
> @RYTE **aged qc** (or **aged qc 3 days**) — every aged payment's pull by Nova checked against what was paid for: counts, states, the email it's shared with and the sheet itself. I check each one by myself when Nova says it's done.
> @RYTE **team off friday** (or **team off 10/30 and 11/02**, **team off clear**) — the team is out those days: the setup cards those days would have worked come into Today now, and the reminders cover through the day you're back.
> @RYTE **backup now** — my memory into iCloud Drive › Ryte Backups this minute. It
> happens by itself every night from 3am too; the last 14 nights are kept
> @RYTE **backfill tracker** — every dispute in #disputed-payments that isn't on the chargeback tracker
> yet, in its own month, shown first and added with a button. **backfill tracker since 9/1/2026** to start later
> @RYTE **add to tracker**, replying to the ⚖️ Chargeback card — its row in the
> chargeback tracker on its own, shown with a button first. Or **add to tracker
> Megan Lucas** to find her notice above. Never twice for the same person
> @RYTE **noticed** — what I've picked up while working, as suggestions. I
> never act on them; `noticed all` for the raw list, `noticed forget <thing>`
> to stop me raising one
> @RYTE **trello tags** — comments that tagged somebody and never made it onto
> a checklist. Therese's work goes on Ops wherever it was said; `@card` goes to
> everybody on that card. Shown for confirmation first
> @RYTE **trello spread** — put the setup card's agents on the Lead Order card
> for the day they go live, each under the lead type they bought
> @RYTE **trello spread 08/28** — a day that was missed. The date is the day
> the agents **go live**, the one on both cards
> @RYTE **trello unspread 08/28** — list what a spread put on that day's Lead
> Order card; add **confirm** to take those lines back off
> @RYTE **clearout Jay Rodriguez** — close an agent down: their sheet into ALL
> CLIENTS, a picture of the conversation into Drive, then a second button to
> ban them and delete the channel. Nothing goes until both are kept. A list,
> one name a line, is matched and shown once - one press clears them all.
> **clear her out still, she disputed** goes ahead under a month quiet
> @RYTE **lesson: aged orders never have a hub row** — teach me; I read every
> lesson before asking Rook or Nova. **lessons** lists them, **forget lesson 2**
> @RYTE **you missed Bryce Evans - paid, nobody set it up** — a miss, counted
> @RYTE **scorecard** — my last 7 days: real catches, false alarms, misses
> @RYTE **rook checks** — the mistakes I've asked Rook about in #rook-qc and what he said · **rook checks off** / **on** · **rook test** — a practice correction in #rook-qc, to watch Ryte and Rook talk it through · **stop talking to rook** / **start talking to rook** — the same as rook checks off / on
> @RYTE **sale prices** — Lead Type | English: the saved list and the sale prices. **new** starts another round, **go 11/30 1am to 12/2 11:59pm** sets it (Eastern), **cancel**, **on now** / **off now**
> @RYTE **sheets off** — stop opening and flagging lead sheets (Google
> suspended or down); **sheets on** to start again
> @RYTE **pull up all FND payments** — every Payra payment with that word in
> the name or email (a business, an email domain, a person), with the total
> @RYTE **rename channels** — this server's channels into the "✉️│ᴀᴅᴍɪɴ-ᴄᴏᴍ"
> style, shown first, one press. Or **rename channels in Gabi & Ryte**, or
> name them: **rename channels #one #two**. Never the clients server
> @RYTE **how many are going live thursday** — who the board says goes live
> on a day, with what they bought and whether their card is ticked. Any day:
> tomorrow, monday, 09/18
> @RYTE **blacklist Juliana Hernandez** — tag a client blacklisted in GHL · **fill arns** — an ARN column on the chargeback tracker, each row's ARN off its dispute notice · **fill closers** — the chargeback tracker's empty Closer cells, from who made the invoice in Payra, checked against #sales · **blacklist disputes** — the dispute notices since its last run, on one button (**since 11/1** reads further back)
> after a chargeback. Shows every contact that matches before anything is
> written, and never tags on a name it only half-matched
> @RYTE **quiet auto** — just the next 10 quiet channels, the same way as **quiet**. **quiet retry**
> offers the ones I left for you again, instead of waiting the week
> @RYTE **delivered Jay Rodriguez** — proof of delivery: what their card says they
> ordered against the leads on their sheet, with the line a dispute needs. **delivered**
> on its own lists every order a week or more live that's short. I also say so on my own
> each morning, once per order
> @RYTE **calendar** and a pasted schedule — a calendar file to import (dates, times, places as written)
> @RYTE **calendar <sheet link>** — a trip itinerary sheet as a calendar file in Philippine
> time; import it into Google Calendar and it shows in your own time
> @RYTE **live changes** — agents on the coming week's setup cards whose card now says a
> different go-live day (a comment like "go live same day", or the description). I also say
> so on my own, once each
> @RYTE **not set up** — everybody who paid in Payra in the last three days with no card
> on the board, or a New Agent card with no launch date
> @RYTE **quiet keep Mujeeb** — never clear this person's channels, by hand or on my own.
> **quiet unkeep <name>** takes them off; **quiet kept** shows the list
> @RYTE **quiet** — goes through every channel nobody has used in two months, RYTE
> pressing the buttons: each kept, checked, and deleted only if every check passes.
> Never someone on the keep list, with two channels, or with an order in the last 60
> days - those are left and listed. **Stop the run** on any card stops it. Add
> **3 months** for a tighter list; **quiet list** shows the list to pick one by hand
> @RYTE **access** — every server I'm in, what I'm allowed to do in each, and
> which privileged intents are switched on
> @RYTE **trello daycheck** — every line on a Lead Order card for a day its
> agent is not live on, read off the agents' own cards. Reads only; nothing
> is moved
> **Put on trello** — on its own line, with no @RYTE at all. He offers to put
> the message above it on the board and waits for the button. Also **CC on
> trello**; add `on ops` for a different card
> 📌 **on any message** in the Growth server — the same as `@RYTE add to trello` on it: its
> words, its screenshots and whoever it tags, on the day's card. Once per message. The
> 🔨 gavel stays for orders only
> @RYTE **put on trello** — as a *reply* to somebody's message, puts that
> message on the board with their name in front of it. `on ops`, `on ads` or
> `on lead order` picks the card; otherwise it's General
> @RYTE **comment on general card** Spanish lead discount 15% off
> — or **add on trello**, **remind on trello**, or the card said last:
> **comment** leads went out late **on monday general**. All the same thing.
> Also `on ads`, `on ops`, `on lead order`; a weekday or 09/01 picks the day
> @RYTE **checklist** — everybody scheduled on the hub, held up against Nova's “setup is done” in
> #new-agent-setup, their thread if there is one, and their payment, on the Ryte Checklist card: ticked when it all matches, under
> Concerns when it doesn't. I do it every half hour, and list tomorrow's not-ready ones at 6pm.
> When somebody in the Growth server tags a teammate with an agent's job, it goes under Concerns
> on the card, ticked when they react to it or say it's done; still open after 4 hours, I ping
> Franklin here. **track <message link>** adds one
> I missed; **team tasks** lists what's still open. **threads <name>** — the threads I take as
> somebody's. Paid is Payra, and Zelle once it's posted in #new-payment.
> 🔨 **Orders** — anyone's :leadlab_hammertime: on an order in the Growth server makes its Trello card:
> a new agent's card into the Queue, an aged order's into Aged Leads Order Done, straight away - Name, Email,
> Phone Number, States, Lead Type, Number of Leads, Launch Date, Agency, Additional Notes. New notes in
> its thread update the card.
> **order <message link>** — the gavel by asking; **order check** — is the gavel set up right?
> **gavel allow @someone** / **gavel remove @someone** — whose gavel makes cards.
> **backfill orders** — today's new agents paid with no card, made on one button.
> **states check** (or **states check 60 days**) — every order card made in the last 30 days, its states held up against its thread: states the order said to leave out, and aged orders in packets sent as one list.
> **order audit** (or **order audit yesterday** / **order audit 3 days**) — every payment in #new-payment and whether it has its card; what's missing first.
> **remove duplicates** — the same line twice on one person's checklist, on the day cards: the copies off, the first kept.
> **tag check** — every comment on today's cards that tags somebody, onto their checklist if it isn't there yet - all of them, reports included, no button.
> **check aged lines** — every Aged Leads card from the last 7 days (`check aged lines 14 days` for more) against its Payra invoice: lines with their own states that the card has as one list or wrong. Reads only.
> **setup check** — each upcoming setup card's Therese / Kathleen / Nicole lists against each other: who's missing from whose, who's on twice. **setup check fix** copies the missing lines over.
> **agency <name>** — the New Lead Request in #lead-lab I'd take their Agency from, or why there isn't one.
> **invoice note <name>** — the note fields on their Payra invoices, as an aged card reads them.
> **going live today and tomorrow** (or **live list**) — names, lead type and states.
> **hub tasks** — every open request on the card checked on the hub (reading only); done there, ticked.
> **hub fields <name>** — everything the hub has for one client
> @RYTE **trello setups** — agents set up on leads they didn't order
> @RYTE **when did Faith go live?** — an agent's launch date, past or future.
> Also **when is Faith's live date**, or just **Faith live date**. Archived
> cards too, so agents from months ago still answer
> @RYTE **sheet for Faith** — the Google Sheet her setup was built on, off
> her card. Also **Faith's sheet**. The newest one when a setup was redone
> @RYTE **respond** + a screenshot of a RingCentral thread — Faith's reply to
> it, drafted for you and never sent. Or paste the agent's words after it
> @RYTE **does this sound like Faith?** with your reply under it — what's off next to how she
> actually writes, and the same reply in her voice. Nothing is sent
> @RYTE **what does Faith send when agents ask where to submit a sale?** —
> how she answers anything, from her RingCentral texts: her words, and the
> links she sends counted. Also **how does Faith handle refund requests**
> @RYTE **responder off** when Faith is around (I keep learning from her), **responder
> on** when she's away. Or say **faith is away** / **faith is back**
> @RYTE **cost** — what I've spent on Claude today, this week and this month,
> and which of my jobs it went on
> @RYTE **payra find INV-18089** — look through Payra itself for an invoice my copy
> doesn't have (a number, whole name or email), keeping what it reads
> @RYTE **payra status** — whether RYTE is reading Payra, how much it has, when it last read
> @RYTE **payra test** — read Payra's API docs and try the token on what they
> name, read-only; posts the docs as a file and what the token could see
> @RYTE **check clearouts** — the clear-outs already done whose ring-da-bell
> picture came from somebody else, and whose Drive folder is misnamed
> @RYTE **redo bell Dylan Rankin** — draw their ring-da-bell picture again from
> their own messages, into a folder named for them
> @RYTE **testimonial https://youtu.be/…** — a full interview for the website's video
> section and the Full Interviews page, with `quote: …` after the link (and `name: …` if the
> video doesn't say, `about: …` to write its Full Interviews paragraph yourself), then Add.
> @RYTE **testimonial remove Raymond** — take one off the website (and Full Interviews), after a button.
> **website check** — whether I can reach the site. **site code** — the page scripts the GHL
> training pages load from leadlabcrm.com, brought up to date (I do it myself whenever I start)
> @RYTE **health** — every connection I use, tried once (Trello, Payra, Claude, the hub, Google,
> PandaDoc, Notion, RingCentral, Zoom, Fathom, YouTube, GHL, the website, Stripe), read only
> @RYTE **pandadoc test** — whether the PandaDoc key works, and the latest signed documents
> @RYTE **contracts** — today's and tomorrow's go-lives, and whether each order has its own signed contract
> @RYTE **post segments Karyn Giles** — her segments that have a YouTube link, onto the
> Success Stories page, each first in its section, after a button. **success remove <link>** — take one off
> @RYTE **sync full interviews** — Agent Success Full Interviews put in the same order as the
> website's interview list, newest first, after a button. A new **testimonial** goes there by itself
> @RYTE **fix doc Crystal Clark** — put one old tab of the segments doc into the new
> layout, after a button. Only if every word survives, YouTube links included
> @RYTE **invoice of David Pereira** — their paid Payra invoices as a PDF, with every
> payment on each (date, amount, card ending, transaction)
> @RYTE **contract of David Pereira** — the signed PDF, when one reaches an
> inbox RYTE reads. PandaDoc's own are downloaded from PandaDoc for now
> @RYTE **words** — the lead-type words you've taught me
> @RYTE **words STNDRD = standard** — teach me one. A word can mean a family
> (iul, fex, mtg, vet, widows, phnx), a tier (standard, plus) or a qualifier
> (spanish, blue collar, trucker). **words forget STNDRD** drops it
> Each one shows which cards would move and waits for the button
> @RYTE **trello rollover** — carry General and Ops onto the next day's cards.
> **rollover late** does Ads and Lead Order (the ten o'clock pair);
> **rollover all** does all four\n> @RYTE **trello rollover general** — one card only, to try it on\n> @RYTE **trello rollover yesterday** — carry a day you held back
> @RYTE **trello rollover late yesterday nicole** — only Nicole's checklist; anybody's first name works
> @RYTE **trello rollover skip ads** — keep that card's items off tomorrow tonight
> @RYTE **trello rollover unskip ads** — carry it after all\n> On its own it walks itself: 6am setup card, 9am to Today, 6pm to Quality Check, 8:30pm carry General and Ops over then Done, 10pm carry Ads and Lead Order over then Done, 10pm archive
> **spread** is not in that list — it only runs when you ask for it\n> Unticked agents in Done get chased at 3:30, 5:30, 6:30 and 7:30
> @RYTE **levinson** — who Levinson sent us that paid this month, shown for
> confirmation before it goes on the tracker. Also **levinson last month**,
> **levinson august**, **levinson june and july**. Each month lands on its
> own tab
> @RYTE **payment link $621 for 40 basic spanish leads** — a Stripe link,
> shown for confirmation first. Reuses one that already exists
> @RYTE **host** — attach an image, get a permanent public link back
> @RYTE **missed** — posts I wrote but never got an answer on

If YouTube won't give me a transcript, paste it out of the video yourself and \
attach it (`.txt` or `.vtt`) along with the link — I'll write from that.

The more past copy you give me, the more it'll sound like you. Nothing reaches \
the blog until you click **Schedule it**."""
