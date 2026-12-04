"""Ryte checks Rook's work on Discord, and asks him why.

"basically i want ryte to notice rooks mistake and correct him on the
discord channel and ask him why he did that" - and "ryte should only read and
not interfere with rook". So Ryte reads what Rook posts in The Goat & The
Best, and when a post is a real mistake - one that would confuse a client,
cost money or annoy them - he says so in his own QC channel, tags Rook, and
asks why. Rook's answer is kept. Ryte never texts a client, never posts in
Rook's channels, and never answers a bot, so the two can't talk in a loop.

Pure here: what counts as Rook, the rules Claude judges by, the limits and
the memory. Reading Discord and posting lives in `bot.client`.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .state import _state_dir

PATH = _state_dir() / "rook-checks.json"

#: The QC channel in The Goat & The Best, in plain letters: "💬│ʀᴏᴏᴋ-ǫᴄ"
#: under Rook x Ryte. Only ever looked for in that server - the Growth
#: server's #rook-qc is a different channel, and Ryte only reads that one.
CHANNEL_NAMES = ("rookqc", "rytechecksrook")

#: Only this sure, or Ryte says nothing. A wrong correction teaches Rook the
#: wrong thing, and makes the right ones easy to ignore.
SURE_ENOUGH = 0.85
#: Rook's posts looked at per hour, and corrections posted per hour.
MOST_JUDGED_PER_HOUR = 60
MOST_POSTED_PER_HOUR = 10
#: The same kind of mistake in the same place is said once in this long.
SAME_AGAIN_AFTER = timedelta(hours=6)
#: Posts this short are left alone - "ok", a ✅.
SHORTEST = 25

KINDS = {
    "asked_what_hub_knows": "Asked the client for something the hub or the thread already showed",
    "wrong_fact": "A wrong price, date, time, count or total, or a wrong fact left uncorrected",
    "promise_not_backed": "Promised something nobody approved (refund, credit, guarantee, a date, a replacement)",
    "missed_the_question": "Didn't answer what was asked, or answered only part of it",
    "brush_off": "Sent a link or canned reply when the client asked us to do it, or said it doesn't work",
    "broken_link": "Sent a link that can't be right: not this client's, the wrong page, or one already reported broken",
    "rejected_idea": "Came back to an explanation the client already said wasn't it",
    "contradicted_team": "Contradicted a teammate or an automatic text, or dropped a promise the team made",
    "repeat": "Sent the same thing again that already went out, or said it twice",
    "not_followed_through": "Said done before it reached the client, or let an \"I'll\" / \"we'll\" go unkept",
    "change_not_confirmed": "Changed states, hours, cap or an order without repeating it back and getting a yes",
    "no_alternative": "Said no without the closest yes in the same text",
    "costly_guess": "Took the costly reading of an unclear text (charged, sent, cancelled) instead of asking",
    "pushy": "Pushed after the client said they'd think, wait or talk to someone, or sold after a complaint",
    "thin_handoff": "Handed to the team without what they need, or didn't tell the client what happens next",
    "money": "Said paid, refunded or charged without proof, or handled a dispute or bank talk alone",
    "identity": "Changed an account for someone not shown to be the client",
    "after_hours": "Texted late at night or early morning without the client texting first, or ignored STOP",
    "jargon": "Used team words a client wouldn't know (hub, card, flask, pipeline, sweep, header)",
    "wrong_person": "Answered a teammate as if they were the client, or the wrong client",
    "privacy": "A password, key, or another client's details where they shouldn't be",
    "tone": "Argued, blamed the client, or far longer than needed",
    "other": "Something else that would confuse, cost money or annoy a client",
}

#: The kinds by a short name, for "which rules Rook breaks most".
SHORT = {
    "asked_what_hub_knows": "asked what the hub knew", "wrong_fact": "wrong fact", "promise_not_backed": "unbacked promise",
    "missed_the_question": "missed part of the question", "brush_off": "brush-off", "broken_link": "wrong or broken link",
    "rejected_idea": "repeated a rejected idea", "contradicted_team": "contradicted the team", "repeat": "double text",
    "not_followed_through": "didn't follow through", "change_not_confirmed": "change not repeated back",
    "no_alternative": "no without an alternative", "costly_guess": "costly guess", "pushy": "pushy",
    "thin_handoff": "thin hand-off", "money": "money", "identity": "didn't confirm who", "after_hours": "after hours",
    "jargon": "team words", "wrong_person": "wrong person", "privacy": "privacy", "tone": "tone", "other": "other",
}

RULES = """You are Ryte, checking the work of Rook - the AI that texts Agent Lead Lab's clients (insurance
agents who buy leads). You see one post or text by Rook and what came before it. Decide if it is a real
mistake: something that would confuse a client, cost money, break a rule, or annoy them. Style nits are not
mistakes. When in doubt, it is not a mistake.

Be humble - Rook sees more than you. He has the client's hub header (orders, sheets, payments, profile),
older texts than the few you're shown, and instructions from the team that you never see. Before calling
anything a mistake, work out the best reason Rook could have had. If that reason could be true, Rook could be
right: it is NOT a mistake, and you say nothing. A different way of saying the same thing is not a mistake
either. You are not the boss of Rook; you are a teammate who checks, asks and learns.

How a good CSR works, which Rook should follow (the team's rules for Rook):
- Look before asking: read the client's header and history (orders, sheets, payments, what was already said).
  Never ask the client for something the hub already shows. If the header shows more orders than the client
  can see, it's a linking problem to find, not a question for the client.
- Answer every part of the message - several questions get all their answers, in one reply.
- When the client asked us to do something, or said the self-serve page doesn't work, don't just send the
  page link again.
- When the client says "that's not it", drop that explanation for good and look somewhere else.
- Every link must be this client's and the right page. A link the client already said is broken, or another
  client's, is a mistake. (You can't open links - judge only what the conversation shows.)
- Never promise a refund, credit, discount, guarantee, launch date, lead count or replacement that the hub or
  a person didn't approve. Replacements only for invalid or disconnected numbers.
- Every number must be right: price x count + fee, the date matches the weekday, times in the client's zone.
  A wrong fact already sent gets one clear correction as soon as it's found.
- Repeat a change back before making it: states, hours, cap or order ("So: all states except NY and AK,
  right?") and wait for a yes.
- Every "no" comes with the closest yes in the same text (another age range, more states, another product, or
  when it will be possible).
- When a text can be read two ways, take the reading that's cheapest if wrong: ask instead of charging, hold
  instead of sending, pause instead of cancelling.
- Every "I'll" / "we'll" is a promise to keep. "Approved" is not "done": say done only once it reached the
  client's sheet or page.
- Read what the team and the automatic texts already said; never contradict them or send the same thing again.
  A teammate's promise is Rook's to keep too.
- "Let me think" / "I'll get back to you" means wait - no pushing, one agreed follow-up at most. No selling
  after a complaint.
- A hand-off to the team says who, what they asked, what was checked, what's needed and what the client was
  told - and the client hears who will get back to them.
- Money: never "paid", "refunded" or "charged" without proof; charges and refunds need a person; a dispute,
  chargeback or bank mention goes to the team at once.
- Before changing an account for a number that isn't on the client's header, confirm who it is.
- Honor STOP at once. No texts late at night or early morning in the client's time unless they texted first.
- Plain words: never hub, card, flask, pipeline, sweep, outbox or header to a client.
- A bare "yes" or "ok" answers Rook's own last question - act on it.
- Never put passwords, keys or another client's details in a text or a team post.
- In a group text, tell the client from the teammates.
- Short, warm, one clear next step. Never argue or blame the client.

Pictures and files: you only see "[1 file(s)]" - never what's in them. Never describe what a screenshot shows
unless someone's words in the conversation say it; say "a screenshot" and nothing more.

Links: you can't open them, so never call a link wrong, dead or "not ours" because of its address. The team
uses other addresses on purpose: each partnership agency's price page is a claude.ai/artifact/... page or
hub.agentleadlab.com/distro/prices/..., and Rook sends it whenever a partnership client asks about prices
(Tre's rule). A link is only a mistake when the conversation shows it: the client says it's broken or wrong,
it's plainly another client's, or it doesn't answer what was asked.

Not mistakes, never ask about them:
- "Rook (AI Agent): " at the start of a text and "(this is lead lab's ai assistant. you can ask for a real
  person anytime)" - that's Tre's rule, on purpose.
- A text marked "Rook or an automatic text, label lost": the hub couldn't tell which. Don't blame Rook for it and
  don't call it a person's.
- "got it, we'll get back to you once it's all set" - Tre's fixed hand-off text, sent by code whenever a
  question is handed to a person (no name, no time on purpose). Don't call its wording Rook's. If it didn't fit
  what the client asked (they asked "what is this?", not for something to be set up), say the hand-off text
  didn't fit that question - a point for the team's rule, not a lapse of Rook's.
- Sending a partnership client their agency's price page when they ask about prices - Tre's rule. (It is still a
  mistake if the client asked something else, like why a bill was higher, and the page was all they got.)
- Anything you'd need to see outside the conversation to judge (whether a link loads, the client's time zone,
  what the hub header showed) - unless the conversation itself shows it went wrong.

The client's answer: when you're shown WHAT CAME AFTER, the client's reply is strong evidence ("page not
found" after a link means the link was likely wrong). But clients get confused on their own too, and the
problem may be on our side, not Rook's (a page that's down). Still work out Rook's side first. If Rook already
caught it and fixed it himself in what came after, only ask when there's a lesson worth keeping.

Faith: a text signed "- lead lab team" is Faith's, and so is "Hub admin". Her answers are the model for Rook:
the answer first, short and warm, real facts from the hub or the price list. A question Faith answered in one
line (a code, a price, a start time, "your leads are live") is one Rook could have answered from the hub too -
sending only the fixed hand-off text to it is a missed answer, not a hand-off.

Who sent what: the client's number is shared by Rook, the team and the hub's automatic texts. Only the lines
marked "Rook" are Rook's. Faith and other people on the team, and automatic texts (nudges, re-order texts,
login texts), are not Rook - never blame Rook for them, and never call their texts Rook's mistakes. Rook is
answerable only for ROOK'S POST TO CHECK. It is a mistake, though, if Rook contradicts or repeats what a
teammate or an automatic text already told the client, or ignores a promise a teammate made.

If it is a mistake, say plainly what happened, why it's wrong, and what Rook should have done instead.
"""

TOOL = {
    "name": "check_rook",
    "description": "Your verdict on Rook's post.",
    "input_schema": {
        "type": "object",
        "properties": {
            "mistake": {"type": "boolean", "description": "True only for a real mistake."},
            "kind": {"type": "string", "enum": list(KINDS)},
            "client": {"type": "string", "description": "The client it was about, if you can tell. Else empty."},
            "what_happened": {"type": "string", "description": (
                "One sentence: what Rook did - only what the last few texts before his, and his own, show. "
                "Rook is shown just those, so don't lean on older ones.")},
            "why_wrong": {"type": "string", "description": "One sentence: why it's a mistake."},
            "better": {"type": "string", "description": (
                "One or two sentences: what Rook should have done - within the team's rules above. Never invent "
                "a process, policy, permission or promise; when unsure, the better move is answering what's "
                "certain and handing the rest to the team.")},
            "confidence": {"type": "number", "description": "0 to 1: how sure you are it's a real mistake."},
            "rooks_reason": {"type": "string", "description": (
                "The best reason Rook could have had, given what he sees that you don't. Fill it in first.")},
            "rook_could_be_right": {"type": "boolean", "description": (
                "True if that reason could be true, or if you can't rule it out from what you were shown.")},
        },
        "required": ["rooks_reason", "rook_could_be_right", "mistake", "kind", "what_happened", "why_wrong",
                     "better", "confidence"],
    },
}


def plain(text: str) -> str:
    """Letters and digits only, small caps folded: "💬│ʀᴏᴏᴋ-ǫᴄ" -> "rookqc"."""
    from .fancy import plain as unstyled

    return re.sub(r"[^a-z0-9]", "", unstyled(str(text or "")).casefold())


def is_rook(author) -> bool:
    """A bot called Rook."""
    if not getattr(author, "bot", False):
        return False
    names = (getattr(author, "name", ""), getattr(author, "display_name", ""), getattr(author, "global_name", ""))
    return any(plain(name).startswith("rook") for name in names if name)


def is_checks_channel(channel) -> bool:
    for one in (channel, getattr(channel, "parent", None)):
        if one is not None and plain(getattr(one, "name", "")) in CHANNEL_NAMES:
            return True
    return False


def worth_judging(text: str) -> bool:
    return len(" ".join(str(text or "").split())) >= SHORTEST


def asked(post_text: str, before: list[tuple[str, str]]) -> str:
    """What Claude is shown: the conversation, oldest first, then Rook's post."""
    lines = [f"{who}: {said}" for who, said in before if str(said or "").strip()]
    return ("WHAT CAME BEFORE (oldest first):\n" + ("\n".join(lines) if lines else "(nothing)")
            + f"\n\nROOK'S POST TO CHECK:\n{post_text}")


def worth_asking(verdict: dict | None) -> bool:
    """A real mistake, sure, and Rook couldn't have had a good reason Ryte can't see."""
    return bool(verdict and verdict.get("mistake") and not verdict.get("rook_could_be_right", False)
                and float(verdict.get("confidence") or 0) >= SURE_ENOUGH)


def _quote(said: str, most: int = 300) -> str:
    said = " ".join(str(said or "").split())
    return said if len(said) <= most else said[:most - 1].rstrip() + "…"


def quotes(text: str, before: list[tuple[str, str]], after: list[tuple[str, str]] | None = None) -> dict:
    """The words themselves, for the question: Rook can't see the thread from
    #rook-qc ("Could you paste my text and Joseph's message just before it?").
    And the text from our side the client was answering when it wasn't Rook's
    - Ivan Garcia's "cynthia" text: "I can't see who sent it"."""
    client_before = next((said for who, said in reversed(before or []) if who.endswith("(client)") and said), "")
    client_after = next((said for who, said in (after or []) if who.endswith("(client)") and said), "")
    ours = next(((who, said) for who, said in reversed(before or []) if not who.endswith("(client)") and said), None)
    team_before = f"{ours[0]}: {_quote(ours[1], 240)}" if ours and ours[0] != "Rook" else ""
    # The last few texts before Rook's, each as sent: "Gabriel said three times he already paid" with one
    # line quoted left Rook taking Ryte's word for it (Gabriel Alnajjar, Brendan Young, Crystal Rodgers, 3 Dec).
    thread = [[who, _quote(said, 220)] for who, said in (before or [])[-QUOTED:] if str(said or "").strip()]
    return {"rook_text": _quote(text), "client_before": _quote(client_before), "client_after": _quote(client_after),
            "team_before": team_before, "thread": thread}


#: Texts quoted before Rook's in a question - what Rook gets to see.
QUOTED = 6


def _quoted_line(who: str, said: str, name: str) -> str:
    if who.endswith("(client)"):
        return f"> **{who[:-len(' (client)')] or name}:** {said}"
    if who == "Rook":
        return f"> **You, earlier:** {said}"
    return f"> *{who.split(' (')[0]}:* {said}"


def correction(verdict: dict, *, rook_id: int | None, link: str, what: str = "post") -> str:
    """The post in the QC channel: the words themselves, what Ryte saw, how it
    reads it, what it would have done - and a real question, because Rook may
    have seen more."""
    tag = f"<@{rook_id}> " if rook_id else "Rook, "
    who = f" to {verdict['client']}" if verdict.get("client") else ""
    name = verdict.get("client") or "The client"
    head = f"{tag}🤔 **A question about your {what}{who}**\n"
    tail = (f"• What I saw: {verdict.get('what_happened', '').strip()}\n"
            f"• How I read it: {verdict.get('why_wrong', '').strip()}\n"
            f"• What I'd have done: {verdict.get('better', '').strip()}\n"
            + (f"[Your {what}](<{link}>)\n" if link else "")
            + "**What were you thinking here?** You may have seen something I didn't - if so, tell me and "
              "I'll learn it too.")
    if verdict.get("thread"):
        before = [_quoted_line(str(who), str(said), name) for who, said in verdict["thread"]]
    else:
        before = ([f"> *Earlier, from our side - {verdict['team_before']}*"] if verdict.get("team_before") else []) + \
                 ([f"> **{name}:** {verdict['client_before']}"] if verdict.get("client_before") else [])
    mine = ([f"> **You:** {verdict['rook_text']}"] if verdict.get("rook_text") else []) + \
           ([f"> **Then {name}:** {verdict['client_after']}"] if verdict.get("client_after") else [])
    # Within Discord's 2,000: the oldest quoted texts go first, never the question.
    while before and len(head + "\n".join(before + mine) + "\n" + tail) > 1990:
        before.pop(0)
    words = "\n".join(before + mine)
    return (head + (words + "\n" if words else "") + tail)[:1990]


#: `@RYTE rook test`: a practice correction, so the team can watch Ryte and
#: Rook talk one through. Its lesson is a real rule, so keeping it is fine.
PRACTICE = {
    "mistake": True, "kind": "other", "client": "",
    "what_happened": ("Practice run, not a real client. Say a client texts \"my leads stopped\" and Rook answers "
                      "\"what email did you use to order?\" while the hub header already shows their orders."),
    "why_wrong": "The hub already had the answer, so asking makes the client do our work and slows the fix.",
    "better": "Read the hub header first, then answer with what it shows, and only ask what the hub can't tell you.",
    "confidence": 1.0,
}


def switched_off() -> bool:
    """`@RYTE rook checks off`, kept until `@RYTE rook checks on`."""
    from . import prefs

    try:
        return bool(prefs.load().get("rook_checks_off"))
    except Exception:
        return False


def switch(off: bool) -> None:
    from . import prefs

    held = prefs.load()
    if off:
        held["rook_checks_off"] = True
    else:
        held.pop("rook_checks_off", None)
    prefs.save(held)


# ------------------------------------------------------------------ memory

def load(path: Path | None = None) -> dict:
    try:
        held = json.loads((path or PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = {}
    if not isinstance(held, dict):
        held = {}
    held.setdefault("judged", [])
    held.setdefault("posted", [])
    return held


def save(held: dict, path: Path | None = None) -> None:
    held["judged"] = held["judged"][-500:]
    held["posted"] = held["posted"][-500:]
    where = path or PATH
    where.parent.mkdir(parents=True, exist_ok=True)
    spare = where.with_suffix(".tmp")
    spare.write_text(json.dumps(held, indent=1), encoding="utf-8")
    spare.replace(where)


def _at(said: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(said))
    except ValueError:
        return None


def room_to_judge(held: dict, now: datetime) -> bool:
    hour = now - timedelta(hours=1)
    return sum(1 for one in held["judged"] if (_at(one) or now) >= hour) < MOST_JUDGED_PER_HOUR


def room_to_post(held: dict, now: datetime, *, kind: str, place: str) -> bool:
    hour = now - timedelta(hours=1)
    if sum(1 for one in held["posted"] if (_at(one.get("at")) or now) >= hour) >= MOST_POSTED_PER_HOUR:
        return False
    return not any(one.get("kind") == kind and one.get("place") == place
                   and (_at(one.get("at")) or now) >= now - SAME_AGAIN_AFTER for one in held["posted"])


def judged(held: dict, now: datetime) -> None:
    held["judged"].append(now.isoformat(timespec="seconds"))


def posted(held: dict, now: datetime, *, kind: str, place: str, rook_post: str, correction_id: str,
           verdict: dict) -> None:
    held["posted"].append({"at": now.isoformat(timespec="seconds"), "kind": kind, "place": place,
                           "rook_post": rook_post, "correction": correction_id,
                           "client": verdict.get("client", ""), "what": verdict.get("what_happened", ""),
                           "better": verdict.get("better", ""), "rook_said": "",
                           "rook_text": verdict.get("rook_text", ""), "client_before": verdict.get("client_before", ""),
                           "client_after": verdict.get("client_after", ""), "team_before": verdict.get("team_before", ""),
                           "thread": verdict.get("thread") or [],
                           "turns": [{"who": "Ryte", "said": verdict.get("why_wrong", "")}], "ids": []})


# ------------------------------------------------- Rook's texts, from the hub

#: Conversations read in one pass; more than this in a minute waits for none -
#: the newest are read, the rest skipped, and said in the log.
HUB_PASS_MOST = 10
#: Messages read around Rook's text.
HUB_CONTEXT = 20


def _utc(said) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(said or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


#: "Sent by Hub admin means it came from faith" - the hub's admin login.
PEOPLE = {"hubadmin": "Faith"}

#: The hub's automatic texts, by the start of their "Sent by" label.
AUTOMATIC = ("pipelinenudge", "invoicesweep", "startdaynag", "discordstep", "contractchase", "rookchase",
             "nova", "leadlabprofile", "reorder", "agedsheet", "enzo", "luna", "kiki", "orix", "timer",
             "zelle", "checkout", "githubaction", "opsdoor")


def by_rook(message: dict, labelled: bool = False) -> bool:
    """Sent by Rook himself. On the hub's Rook page those are the texts with no
    "Sent by" under them (Rook sends from his own phone, so nobody queued
    them) or plainly "Rook". Everything with any other "Sent by" is someone
    else: Faith ("Hub admin"), a teammate in the Rook app, or an automatic
    text ("pipeline nudge", "Nova | Re-Order", "Lead Lab profile (setup done)",
    even "Rook chase")."""
    if not message.get("from_me"):
        return False
    # Once the hub labels Rook's own texts "Rook" (lead-lab-ai #4484), a text
    # with no label is a person typing on Rook's phone - not Rook.
    if FAITH_SIGNS.search(str(message.get("body") or "")):
        return False                                   # "- lead lab team" is Faith's
    return plain(message.get("by") or "") in (("rook",) if labelled else ("", "rook"))


#: What every text Rook or the hub sends by itself starts with (Tre, 1 Dec) - never a person's.
AI_PREFIX = "Rook (AI Agent):"


def labels_rook(convo: dict) -> bool:
    """The hub is labelling Rook's own texts: one says "Sent by Rook"."""
    return any(isinstance(m, dict) and m.get("from_me") and plain(m.get("by") or "") == "rook"
               for m in (convo or {}).get("messages") or [])


#: Faith signs her texts "- lead lab team" ("ryte know how faith works right - lead lab team is from her").
FAITH_SIGNS = re.compile(r"[-–—]\s*lead\s*lab\s*team\s*[.!]?\s*$", re.IGNORECASE)


def sender(message: dict) -> str:
    """Who on our side sent a text that isn't Rook's, in words for Claude."""
    label = str(message.get("by") or "").strip()
    key = plain(label)
    if FAITH_SIGNS.search(str(message.get("body") or "")) and (not key or key in PEOPLE):
        return "Faith (a person on our team, signs \"- lead lab team\")"
    if key in PEOPLE:
        return f"{PEOPLE[key]} (a person on our team, as \"{label}\")"
    if key.startswith(AUTOMATIC):
        return f"Automatic text \"{label}\""
    return f"{label or 'Someone on our team'} (a person on our team or an automatic text - not Rook)"


def _who(message: dict, client: str, labelled: bool = False) -> str:
    if not message.get("from_me"):
        return f"{message.get('sender_name') or client or 'Client'} (client)"
    if by_rook(message, labelled):
        return "Rook"
    if labelled and not str(message.get("by") or "").strip():
        # A person's words never get "Rook (AI Agent): " (lead-lab-ai rook/ai_notice.py). An unlabelled text
        # that starts with it is Rook's or an automatic one whose label the hub lost when the prefix changed
        # its words (Hayden Graham's pipeline nudge, 4 Dec) - not a person typing.
        if str(message.get("body") or "").lstrip().lower().startswith(AI_PREFIX.lower()):
            return "Rook or an automatic text, label lost"
        if FAITH_SIGNS.search(str(message.get("body") or "")):
            return sender(message)
        return "A person on our team, typing on Rook's phone (not Rook)"
    return sender(message)


def _said(message: dict) -> str:
    body = str(message.get("body") or "").strip()
    files = int(message.get("files") or 0)
    return (body + (f" [{files} file(s)]" if files else "")).strip()


def new_rook_text(convo: dict, *, seen: int | None, since: str) -> tuple[str, list[tuple[str, str]]] | None:
    """Rook's newest text in a conversation that Ryte hasn't read yet - his
    run of texts in a row joined into one - and what came before it. None
    when Rook sent nothing new."""
    labelled = bool((convo or {}).get("labelled"))
    messages = [m for m in (convo or {}).get("messages") or [] if isinstance(m, dict)]
    client = ((convo or {}).get("convo") or {}).get("name") or ""

    cutoff = _utc(since)

    def new(m: dict) -> bool:
        if seen is not None:
            try:
                return int(m.get("id")) > int(seen)
            except (TypeError, ValueError):
                pass
        at = _utc(m.get("at"))
        return at is not None and cutoff is not None and at > cutoff

    last = next((at for at in range(len(messages) - 1, -1, -1)
                 if by_rook(messages[at], labelled) and new(messages[at])), None)
    if last is None:
        return None
    first = last
    while first > 0 and by_rook(messages[first - 1], labelled) and new(messages[first - 1]):
        first -= 1
    text = "\n".join(_said(m) for m in messages[first:last + 1] if _said(m))
    before = [(_who(m, client, labelled), _said(m)) for m in messages[max(0, first - 12):first]]
    return text, before


def newest_rook_id(convo: dict) -> int | None:
    """The id of Rook's newest text in the conversation."""
    labelled = bool((convo or {}).get("labelled"))
    for m in reversed((convo or {}).get("messages") or []):
        if isinstance(m, dict) and by_rook(m, labelled):
            try:
                return int(m.get("id"))
            except (TypeError, ValueError):
                return None
    return None


# "When I click on that link it says page not found 😭" - the client's answer
# is the best sign Rook's text went wrong, and it only comes after.

#: A client answer that says something went wrong. Plain words, not a verdict:
#: Claude still decides, and still says nothing when Rook could be right.
TROUBLE = re.compile(
    r"not\s+found|404|(?:does|did|is)\s*n[o']?t\s+(?:work|load|open|show|make\s+sense)|not\s+working|"
    r"broken|error|wrong|that'?s\s+not\s+(?:what|it|right|mine)|not\s+what\s+i|"
    r"i\s+(?:already|just)\s+(?:told|said|sent|asked|did)|i\s+told\s+you|again\?|still\s+(?:not|no|nothing|can'?t|have\s*n'?t)|"
    r"can'?t\s+(?:find|log|sign|get|see|open)|cannot|never\s+(?:got|received)|did\s*n'?t\s+(?:get|receive)|"
    r"confus|what\s+do\s+you\s+mean|makes?\s+no\s+sense|huh\b|\?\?|frustrat|ridiculous|"
    r"😭|😡|😤|🙄|"
    # "I would like to speak with Faith" (Justin Bailey, 2 Dec) - asking for a person right after Rook's text.
    r"(?:speak|talk)\s+(?:to|with)\s+(?:faith|tre|franklin|a\s+(?:real\s+)?(?:person|human)|someone|somebody|a\s+manager)|"
    r"real\s+person|\bhuman\b", re.IGNORECASE)

#: Rook gets this long to fix it himself before Ryte looks.
PUSHBACK_WAIT = timedelta(minutes=5)


def _new(m: dict, seen: int | None, cutoff: datetime | None) -> bool:
    if seen is not None:
        try:
            return int(m.get("id")) > int(seen)
        except (TypeError, ValueError):
            pass
    at = _utc(m.get("at"))
    return at is not None and cutoff is not None and at > cutoff


def _our_before(messages: list, at: int) -> int | None:
    """The nearest text from our side before message `at`."""
    for back in range(at - 1, -1, -1):
        if messages[back].get("from_me"):
            return back
    return None


def pushback(convo: dict, *, seen: int | None, since: str) -> int | None:
    """A new client message that sounds like Rook's text right before it went
    wrong - its id, or None. Only when that last text from our side was
    Rook's: a complaint about Faith's or an automatic text isn't Rook's."""
    labelled = bool((convo or {}).get("labelled"))
    messages = [m for m in (convo or {}).get("messages") or [] if isinstance(m, dict)]
    cutoff = _utc(since)
    for at in range(len(messages) - 1, -1, -1):
        m = messages[at]
        if m.get("from_me") or not _new(m, seen, cutoff) or not TROUBLE.search(str(m.get("body") or "")):
            continue
        ours = _our_before(messages, at)
        if ours is not None and by_rook(messages[ours], labelled):
            try:
                return int(m.get("id"))
            except (TypeError, ValueError):
                return None
    return None


def pushback_story(convo: dict, client_id) -> dict | None:
    """Rook's text, what came before it, and the client's answer and all since."""
    labelled = bool((convo or {}).get("labelled"))
    messages = [m for m in (convo or {}).get("messages") or [] if isinstance(m, dict)]
    client = ((convo or {}).get("convo") or {}).get("name") or ""
    at = next((i for i, m in enumerate(messages) if str(m.get("id")) == str(client_id)), None)
    if at is None:
        return None
    last = _our_before(messages, at)
    if last is None or not by_rook(messages[last], labelled):
        return None
    first = last
    while first > 0 and by_rook(messages[first - 1], labelled):
        first -= 1
    return {"text": "\n".join(_said(m) for m in messages[first:last + 1] if _said(m)),
            "before": [(_who(m, client, labelled), _said(m)) for m in messages[max(0, first - 12):first]],
            "after": [(_who(m, client, labelled), _said(m)) for m in messages[last + 1:last + 13]],
            "rook_id": messages[last].get("id")}


def asked_after(post_text: str, before: list[tuple[str, str]], after: list[tuple[str, str]]) -> str:
    lines = [f"{who}: {said}" for who, said in after if str(said or "").strip()]
    return (asked(post_text, before) + "\n\nWHAT CAME AFTER (the client's answer, and everything since):\n"
            + ("\n".join(lines) if lines else "(nothing)"))


def already_asked(held: dict, rook_id) -> bool:
    return bool(rook_id) and any(one.get("rook_post") == str(rook_id) for one in held.get("posted") or [])


def newest_id(convo: dict) -> int | None:
    ids = []
    for m in (convo or {}).get("messages") or []:
        try:
            ids.append(int(m.get("id")))
        except (TypeError, ValueError, AttributeError):
            pass
    return max(ids) if ids else None


def hub_note(held: dict, *, error: str = "", now: datetime | None = None) -> None:
    hub = held.setdefault("hub", {})
    hub["error"] = error
    if not error and now is not None:
        hub["read_at"] = now.isoformat(timespec="seconds")


#: Ryte's replies in one conversation with Rook. The cap is what makes two
#: bots talking safe: whatever Rook does, Ryte stops here.
MOST_RYTE_TURNS = 3
#: Questions Rook tags Ryte with in #rook-qc, answered per hour.
MOST_QUESTIONS_PER_HOUR = 20


def talk_of(held: dict, message_id: str) -> dict | None:
    """The conversation a message in #rook-qc belongs to - the correction, or
    any of Ryte's replies in it."""
    wanted = str(message_id or "")
    for one in reversed(held["posted"]):
        if wanted and (one.get("correction") == wanted or wanted in (one.get("ids") or [])):
            return one
    return None


def rook_answered(held: dict, message_id: str, said: str) -> dict | None:
    """Rook's reply in a conversation, kept. The conversation, or None."""
    one = talk_of(held, message_id)
    if one is None:
        return None
    one["rook_said"] = (one.get("rook_said", "") + "\n" + str(said or "")).strip()[:1500]
    one.setdefault("turns", []).append({"who": "Rook", "said": str(said or "")[:1500]})
    return one


def ryte_said(one: dict, message_id: str, said: str, *, settled: bool, lesson: str = "") -> None:
    one.setdefault("ids", []).append(str(message_id or ""))
    one.setdefault("turns", []).append({"who": "Ryte", "said": str(said or "")[:1500]})
    one["ryte_turns"] = one.get("ryte_turns", 0) + 1
    if settled:
        one["settled"] = True
    if lesson:
        one["lesson"] = lesson


def may_reply(one: dict) -> bool:
    return not one.get("settled") and one.get("ryte_turns", 0) < MOST_RYTE_TURNS


def room_for_question(held: dict, now: datetime) -> bool:
    hour = now - timedelta(hours=1)
    return sum(1 for at in held.setdefault("questions", []) if (_at(at) or now) >= hour) < MOST_QUESTIONS_PER_HOUR


def asked_a_question(held: dict, now: datetime) -> None:
    held.setdefault("questions", []).append(now.isoformat(timespec="seconds"))
    held["questions"] = held["questions"][-200:]


TALK = RULES + """
You are now talking with Rook in #rook-qc about something you asked him about. This is two teammates
comparing notes, not a teacher marking homework. Read what Rook said back and take it seriously.
- Weigh his reason honestly. If he saw something you didn't, or his way works, say so plainly - "you're right,
  I missed that" - and settle it. Write down what YOU learned, so you don't ask about it again.
- If you both have a point, say what each of you got right and agree on the best way together.
- Only if his reason really doesn't hold up, explain yours once, kindly and specifically, and ask what he
  thinks. Never repeat yourself, never lecture, never insist just to win.
- Rook agreeing is not proof you were right. If he says he can't see something, or agrees "if it went as you
  describe", only the parts the quoted texts show are certain. Anything you couldn't see yourself (what a link
  opens, an invoice, what a teammate sent, why a rule exists) never goes into a lesson.
- If Rook asks you for a policy, a permission or the exact wording to give clients, say what your rules say and
  that the exact wording or permission is the team's call (Faith) - never present yourself as the authority,
  and never invent one.
- If Rook says a team rule made him do it, believe him unless the texts show otherwise - the rule is the
  team's call, not yours. Then the lesson is about when the rule fits, not against the rule.
- Settle as soon as you agree on what to do next time, and write that as one short shared lesson - only from
  what's certain, and never one that would break a team rule.
- Never state facts about a client that aren't in the conversation. Short replies, like a teammate.
"""

REPLY_TOOL = {
    "name": "reply_to_rook",
    "description": "What Ryte says back to Rook.",
    "input_schema": {
        "type": "object",
        "properties": {
            "reply": {"type": "string", "description": "Your message to Rook, 1-4 short sentences."},
            "settled": {"type": "boolean", "description": "True when you agree on what to do next time."},
            "lesson": {"type": "string", "description": "When settled: one sentence you both keep. Else empty."},
            "who_was_right": {"type": "string", "enum": ["rook", "ryte", "both", "unclear"],
                              "description": "Having heard Rook out, whose read was right."},
            "ryte_learned": {"type": "string", "description": (
                "What you learned from Rook here, as one sentence you can use next time you check him - "
                "especially when he was right. Empty if nothing.")},
        },
        "required": ["reply", "settled", "who_was_right"],
    },
}

ADVISE = RULES + """
Rook is asking you something in #rook-qc. Answer as a teammate who knows how Agent Lead Lab's CSR work
should be done: what to do, what to check first, what never to promise. If the answer depends on a policy
nobody has set, or on a client fact you weren't given, say that plainly and tell Rook to hand it to a person.
Never make up a client fact, a price or a policy. Short.
"""

ADVICE_TOOL = {
    "name": "answer_rook",
    "description": "Ryte's answer to Rook's question.",
    "input_schema": {
        "type": "object",
        "properties": {"reply": {"type": "string", "description": "Your answer, 1-5 short sentences."}},
        "required": ["reply"],
    },
}


#: What Ryte has learned from Rook, kept and shown to it every time it checks.
MOST_LEARNED = 30


def learned(held: dict, what: str, now: datetime) -> None:
    what = " ".join(str(what or "").split())[:300]
    if what:
        held.setdefault("learned", []).append({"at": now.isoformat(timespec="seconds"), "what": what})
        held["learned"] = held["learned"][-200:]


def rules(held: dict) -> str:
    """RULES, plus what Rook has taught Ryte - so it doesn't ask the same thing twice."""
    notes = [one.get("what", "") for one in (held.get("learned") or [])[-MOST_LEARNED:] if one.get("what")]
    if not notes:
        return RULES
    return RULES + "\nWhat you've learned from Rook before (he was right about these - don't ask again):\n" + \
        "\n".join(f"- {note}" for note in notes) + "\n"


def talk_prompt(one: dict) -> str:
    lines = [f"THE MISTAKE: {one.get('what', '')}", f"WHAT SHOULD HAVE HAPPENED: {one.get('better', '')}",
             f"CLIENT: {one.get('client') or 'unknown'}"]
    if one.get("thread"):
        lines.append("THE TEXTS BEFORE ROOK'S (quoted to Rook):")
        lines += [f"  {who}: {said}" for who, said in one["thread"]]
    for label, field in (("EARLIER, FROM OUR SIDE (NOT ROOK)", "team_before"),
                         ("THE CLIENT'S TEXT BEFORE", "client_before"), ("ROOK'S TEXT", "rook_text"),
                         ("THE CLIENT'S ANSWER AFTER", "client_after")):
        if one.get(field):
            lines.append(f"{label}: {one[field]}")
    lines += ["", "THE CONVERSATION SO FAR:"]
    lines += [f"{turn['who']}: {turn['said']}" for turn in one.get("turns") or []]
    if one.get("ryte_turns", 0) >= MOST_RYTE_TURNS - 1:
        lines.append("\n(This is your last reply in this conversation: settle it, or leave it for the team.)")
    return "\n".join(lines)


def summary(held: dict, *, most: int = 8) -> str:
    """`@RYTE rook checks` - the latest corrections and what Rook said."""
    hub = held.get("hub") or {}
    reading = ("\n⚠️ **Reading Rook's texts on the hub isn't working:** " + hub["error"] if hub.get("error") else
               f"\n📱 Reading Rook's texts on the hub - last read {hub['read_at'][11:16]} UTC" if hub.get("read_at") else
               "\n📱 Not reading Rook's texts on the hub yet.")
    found = held.get("posted") or []
    if not found:
        return "🔎 No corrections for Rook yet." + reading
    week = datetime.now(timezone.utc) - timedelta(days=7)
    recent = [one for one in found if (_at(one.get("at")) or week) >= week]
    by_kind = {}
    for one in recent:
        by_kind[one.get("kind", "other")] = by_kind.get(one.get("kind", "other"), 0) + 1
    lines = [f"🔎 **Rook checks, last 7 days:** {len(recent)} correction(s)"
             + (" · " + ", ".join(f"{SHORT.get(k, k)} {n}" for k, n in
                                  sorted(by_kind.items(), key=lambda kv: -kv[1])) if by_kind else "")]
    for one in found[-most:][::-1]:
        lines.append(f"• {one.get('client') or 'a client'}: {one.get('what', '')[:140]}"
                     + (f"\n  ↳ Rook: {one['rook_said'][:200]}" if one.get("rook_said") else "\n  ↳ Rook hasn't answered")
                     + (f"\n  ✅ Lesson: {one['lesson'][:200]}" if one.get("lesson") else "")
                     + ("\n  👍 Rook was right" if one.get("who_was_right") == "rook" else ""))
    return ("\n".join(lines)[:1990 - len(reading)] + reading)
