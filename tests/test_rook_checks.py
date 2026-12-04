""""i want ryte to notice rooks mistake and correct him on the discord channel
and ask him why he did that" - and never interfere with Rook."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from wilbyte import rookwatch, rytevoice
from wilbyte.bot import client

GOAT = SimpleNamespace(id=4, name="The Goat & The Best")
ROOK = SimpleNamespace(id=777, bot=True, name="Rook", display_name="Rook", global_name=None)
PERSON = SimpleNamespace(id=5, bot=False, name="faith", display_name="Faith")
CONFIG = SimpleNamespace(secrets=SimpleNamespace(discord_talk_guild_id=""))


class Channel:
    def __init__(self, id, name, history=()):
        self.id, self.name, self._history, self.sent = id, name, list(history), []
        self.parent = None

    def history(self, **kw):
        async def gen():
            for one in reversed(self._history):
                yield one
        return gen()

    async def send(self, text, **kw):
        self.sent.append(text)
        return SimpleNamespace(id=9000 + len(self.sent))


def test_names():
    assert rookwatch.is_rook(ROOK) and not rookwatch.is_rook(PERSON)
    assert not rookwatch.is_rook(SimpleNamespace(bot=False, name="Rook fan"))
    assert rookwatch.is_checks_channel(SimpleNamespace(name="💬│ʀᴏᴏᴋ-ǫᴄ", parent=None))
    assert not rookwatch.is_checks_channel(SimpleNamespace(name="rook-sms", parent=None))


def _setup(monkeypatch, verdict):
    checks = Channel(50, "💬│ʀᴏᴏᴋ-ǫᴄ")
    earlier = SimpleNamespace(author=PERSON, content="Hub header: Orders 2 active. Joseph: my trucker leads are missing")
    work = Channel(60, "rook-work", [earlier])
    guild = SimpleNamespace(id=4, name="The Goat & The Best", text_channels=[work, checks])
    monkeypatch.setattr(client, "_all_text", lambda m: m.content)
    monkeypatch.setattr(rytevoice, "_ask_claude", lambda *a, **k: verdict)
    bot = SimpleNamespace(config=CONFIG)
    return bot, guild, work, checks


class Post(SimpleNamespace):
    """A message; replying to it lands in its channel, like Discord."""
    async def reply(self, text, **kw):
        return await self.channel.send(text, **kw)


def _post(guild, channel, text, *, author=ROOK, ref=None, id=1):
    return Post(author=author, guild=guild, channel=channel, content=text, id=id,
                jump_url="https://discord.com/channels/4/60/1", reference=ref, attachments=[])


def _talking(monkeypatch, replies):
    """Judging gets the verdict; talking gets the next reply in line."""
    replies = list(replies)

    def ask(config, system, user, tool):
        if tool is rookwatch.TOOL:
            return VERDICT
        if tool is rookwatch.ADVICE_TOOL:
            return {"reply": "Check the hub's orders first, then send the profile link."}
        return replies.pop(0)
    monkeypatch.setattr(rytevoice, "_ask_claude", ask)


VERDICT = {"mistake": True, "kind": "asked_what_hub_knows", "client": "Joseph Grezmak",
           "what_happened": "Asked Joseph which email he used.",
           "why_wrong": "The header showed 2 active orders, so the hub already had both.",
           "better": "Look up both orders on the hub, then send him the right profile link.", "confidence": 0.9}


def test_a_mistake_is_asked_about_once(monkeypatch):
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    post = _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")
    assert client._is_rook_post(post, CONFIG)
    asyncio.run(client.rook_post(bot, post))
    assert len(checks.sent) == 1
    said = checks.sent[0]
    assert said.startswith("<@777>") and "What were you thinking here?" in said and "🤔" in said and "Joseph Grezmak" in said
    assert work.sent == []                       # never in Rook's channel
    # The same kind in the same place isn't said again for 6 hours.
    asyncio.run(client.rook_post(bot, _post(guild, work, "what email did you use for the trucker order joseph?", id=2)))
    assert len(checks.sent) == 1

    held = rookwatch.load()
    assert held["posted"][0]["rook_said"] == ""


def test_ryte_and_rook_talk_it_through(monkeypatch):
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    asyncio.run(client.rook_post(bot, _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")))
    _talking(monkeypatch, [
        {"reply": "The header already said 2 active orders. Why ask him?", "settled": False, "lesson": ""},
        {"reply": "Agreed.", "settled": True, "lesson": "Read the hub header before asking a client anything."},
    ])
    # Rook answers the correction: Ryte answers back, in #rook-qc.
    asyncio.run(client.rook_post(bot, _post(guild, checks, "I thought the second order might be under another email.",
                                            ref=SimpleNamespace(message_id=9001), id=3)))
    assert len(checks.sent) == 2 and "Why ask him?" in checks.sent[1]
    # Rook answers Ryte's reply: settled, with a lesson.
    asyncio.run(client.rook_post(bot, _post(guild, checks, "Fair. I'll check the orders first next time.",
                                            ref=SimpleNamespace(message_id=9002), id=4)))
    assert len(checks.sent) == 3 and "✅ **Lesson:** Read the hub header" in checks.sent[2]
    # Settled: Rook saying more gets nothing back.
    asyncio.run(client.rook_post(bot, _post(guild, checks, "thanks!", ref=SimpleNamespace(message_id=9003), id=5)))
    assert len(checks.sent) == 3
    held = rookwatch.load()
    one = held["posted"][0]
    assert one["settled"] and one["ryte_turns"] == 2
    assert [t["who"] for t in one["turns"]] == ["Ryte", "Rook", "Ryte", "Rook", "Ryte", "Rook"]
    assert "Lesson: Read the hub header" in rookwatch.summary(held)
    assert work.sent == []


def test_the_talk_always_ends(monkeypatch):
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    asyncio.run(client.rook_post(bot, _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")))
    _talking(monkeypatch, [{"reply": f"Not quite, try again ({n}).", "settled": False, "lesson": ""} for n in range(10)])
    last = 9001
    for n in range(8):
        asyncio.run(client.rook_post(bot, _post(guild, checks, f"but I still think I was right ({n})",
                                                ref=SimpleNamespace(message_id=last), id=100 + n)))
        last = 9000 + len(checks.sent)
    assert len(checks.sent) == 1 + rookwatch.MOST_RYTE_TURNS
    assert "last word" in checks.sent[-1]


def test_only_in_rook_qc(monkeypatch):
    """Rook replying or tagging Ryte anywhere but #rook-qc gets nothing back there."""
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    bot.user = SimpleNamespace(id=42)
    asyncio.run(client.rook_post(bot, _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")))
    _talking(monkeypatch, [{"reply": "should never be sent", "settled": False, "lesson": ""}])
    monkeypatch.setattr(rytevoice, "_ask_claude", lambda *a, **k: None)   # nothing new to correct either
    asyncio.run(client.rook_post(bot, _post(guild, work, "<@42> replying to you from my own channel, what now?",
                                            ref=SimpleNamespace(message_id=9001), id=7)))
    assert work.sent == [] and len(checks.sent) == 1


def test_rook_can_ask_ryte(monkeypatch):
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    bot.user = SimpleNamespace(id=42)
    _talking(monkeypatch, [])
    asyncio.run(client.rook_post(bot, _post(guild, checks, "<@42> a client says leads stopped, what do I check first?", id=8)))
    assert checks.sent == ["Check the hub's orders first, then send the profile link."]
    # Not tagged: nothing.
    asyncio.run(client.rook_post(bot, _post(guild, checks, "just thinking out loud about the leads here", id=9)))
    assert len(checks.sent) == 1
    rookwatch.switch(True)
    asyncio.run(client.rook_post(bot, _post(guild, checks, "<@42> another question about leads please", id=10)))
    assert len(checks.sent) == 1


def test_not_sure_or_not_a_mistake_says_nothing(monkeypatch):
    for verdict in ({**VERDICT, "confidence": 0.5}, {**VERDICT, "mistake": False}, None):
        bot, guild, work, checks = _setup(monkeypatch, verdict)
        asyncio.run(client.rook_post(bot, _post(guild, work, "your last lead came in at 2:14 pm, 18 of 25 so far")))
        assert checks.sent == []


def test_switched_off_and_short_posts(monkeypatch):
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    asyncio.run(client.rook_post(bot, _post(guild, work, "ok ✅")))
    rookwatch.switch(True)
    asyncio.run(client.rook_post(bot, _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")))
    assert checks.sent == []
    rookwatch.switch(False)
    assert not rookwatch.switched_off()


def test_only_in_the_goat_and_the_best():
    growth = SimpleNamespace(id=2, name="Agent Lead Lab Growth Team")
    post = _post(growth, Channel(1, "rook-qc"), "anything at all from rook here")
    assert not client._is_rook_post(post, CONFIG)


def test_hourly_cap():
    now = datetime.now(timezone.utc)
    held = {"judged": [], "posted": []}
    for at in range(rookwatch.MOST_POSTED_PER_HOUR):
        rookwatch.posted(held, now, kind="wrong_fact", place=str(at), rook_post="x", correction_id=str(at), verdict={})
    assert not rookwatch.room_to_post(held, now, kind="tone", place="new")


def test_rook_test_command():
    from wilbyte.bot.mentions import parse as parse_mention
    for said in ("rook test", "rook checks test", "rook qc test"):
        request = parse_mention(said)
        assert request.action == "rookchecks" and request.brief == "test", said
    assert parse_mention("rook checks").brief == "" and parse_mention("rook checks off").brief == "off"


def test_practice_run_is_a_real_conversation(monkeypatch):
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    guild.members = [PERSON, ROOK]
    bot.config = SimpleNamespace(secrets=SimpleNamespace(discord_talk_guild_id="4"))
    here = Channel(70, "ryte-chat")
    asyncio.run(client._rook_practice(bot, here, _post(guild, here, "rook test", author=PERSON)))
    assert checks.sent[0].startswith("🧪 <@777>") and "Practice run" in checks.sent[0]
    assert "Practice correction posted" in here.sent[0]
    _talking(monkeypatch, [{"reply": "Right, and next time?", "settled": False, "lesson": ""}])
    asyncio.run(client.rook_post(bot, _post(guild, checks, "<@42> I didn't look at the header first.",
                                            ref=SimpleNamespace(message_id=9001), id=11)))
    assert checks.sent[-1] == "Right, and next time?"


def test_no_ping_pong_on_answers(monkeypatch):
    """Rook tags Ryte in every reply - a reply to Ryte's plain answer gets nothing."""
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    bot.user = SimpleNamespace(id=42)
    _talking(monkeypatch, [])
    asyncio.run(client.rook_post(bot, _post(guild, checks, "<@42> a client says leads stopped, what do I check first?", id=8)))
    assert len(checks.sent) == 1
    asyncio.run(client.rook_post(bot, _post(guild, checks, "<@42> thanks, and what if the hub shows nothing?",
                                            ref=SimpleNamespace(message_id=9001), id=12)))
    assert len(checks.sent) == 1


def test_finds_rook_from_the_channel():
    checks = Channel(50, "💬│ʀᴏᴏᴋ-ǫᴄ", [SimpleNamespace(author=PERSON), SimpleNamespace(author=ROOK)])
    guild = SimpleNamespace(members=[])
    assert asyncio.run(client._rook_in(guild, checks)) is ROOK


def test_says_nothing_when_rook_could_be_right(monkeypatch):
    """"i dont want ryte correcting rook when rook is right all along"."""
    maybe = {**VERDICT, "confidence": 0.95, "rook_could_be_right": True,
             "rooks_reason": "The header may have shown two orders under different emails."}
    bot, guild, work, checks = _setup(monkeypatch, maybe)
    asyncio.run(client.rook_post(bot, _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")))
    assert checks.sent == []
    assert not rookwatch.worth_asking({**VERDICT, "confidence": 0.8})        # not sure enough
    assert rookwatch.worth_asking({**VERDICT, "rook_could_be_right": False})


def test_when_rook_was_right_ryte_learns_it(monkeypatch):
    """"i want them to both learn and exchange why they think the way they did"."""
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    asyncio.run(client.rook_post(bot, _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")))
    _talking(monkeypatch, [{"reply": "You're right, I missed that.", "settled": True, "who_was_right": "rook",
                            "lesson": "When the header shows orders under two emails, ask which one they log in with.",
                            "ryte_learned": "Two orders under different emails is a real reason to ask for the email."}])
    asyncio.run(client.rook_post(bot, _post(guild, checks, "The header showed two orders under different emails.",
                                            ref=SimpleNamespace(message_id=9001), id=3)))
    said = checks.sent[-1]
    assert "You're right" in said and "📝 **What I learned:**" in said and "✅ **Lesson:**" in said
    held = rookwatch.load()
    assert held["posted"][0]["who_was_right"] == "rook"
    assert "Two orders under different emails" in rookwatch.rules(held)
    assert "Rook was right" in rookwatch.summary(held)


def test_the_teams_rules_for_rook_are_checked():
    """"yes add them to ryte" - the rules given to Rook, and a short name for each kind."""
    for rule in ("Repeat a change back", "closest yes", "cheapest if wrong", "\"Approved\" is not \"done\"",
                 "drop that explanation", "Honor STOP", "Plain words", "A hand-off to the team"):
        assert rule in rookwatch.RULES, rule
    assert "Tre's rule, on purpose" in rookwatch.RULES                   # the AI label is never a mistake
    assert set(rookwatch.SHORT) == set(rookwatch.KINDS)
    assert rookwatch.TOOL["input_schema"]["properties"]["kind"]["enum"] == list(rookwatch.KINDS)
    held = {"posted": [{"at": datetime.now(timezone.utc).isoformat(), "kind": "broken_link", "what": "x"},
                       {"at": datetime.now(timezone.utc).isoformat(), "kind": "broken_link", "what": "y"}]}
    assert "wrong or broken link 2" in rookwatch.summary(held)


def test_rook_is_not_swayed_by_what_ryte_cannot_see():
    """"i dont want rook being swayed by ryte if ryte is wrong and rook is right" - Justin Bailey's
    Fearless Shepherds page is a claude.ai page on purpose (rook/partner_hub.py, Tre 2 Dec)."""
    assert "never call a link wrong, dead or \"not ours\" because of its address" in rookwatch.RULES
    assert "claude.ai/artifact" in rookwatch.RULES and "Tre's rule" in rookwatch.RULES
    assert "Rook agreeing is not proof you were right" in rookwatch.TALK
    assert "never one that would break a team rule" in rookwatch.TALK


def test_stop_talking_to_rook_in_plain_words():
    """"create a stop prompt for Ryte to stop talking to rook"."""
    from wilbyte.bot.mentions import parse
    for said in ("stop talking to rook", "please stop talking to Rook.", "leave rook alone", "pause checking rook",
                 "rook checks off", "rook qc off"):
        request = parse(said)
        assert (request.action, request.brief) == ("rookchecks", "off"), said
    for said in ("start talking to rook again", "resume checking rook", "talk to rook again", "rook checks on"):
        request = parse(said)
        assert (request.action, request.brief) == ("rookchecks", "on"), said
    assert parse("rook is talking too much to clients").action != "rookchecks"


def test_off_stops_every_way_ryte_talks_to_rook(monkeypatch):
    """Off: no question, no reply in a conversation already going, no answer when Rook tags Ryte."""
    bot, guild, work, checks = _setup(monkeypatch, VERDICT)
    bot.user = SimpleNamespace(id=42)
    asyncio.run(client.rook_post(bot, _post(guild, work, "gotcha joseph, what email did you use for your trucker iul order?")))
    assert len(checks.sent) == 1
    _talking(monkeypatch, [{"reply": "should never be sent", "settled": False, "who_was_right": "unclear"}])
    rookwatch.switch(True)
    asyncio.run(client.rook_post(bot, _post(guild, checks, "I thought the second order was under another email.",
                                            ref=SimpleNamespace(message_id=9001), id=3)))
    asyncio.run(client.rook_post(bot, _post(guild, checks, "<@42> quick question about a client here", id=4)))
    asyncio.run(client.rook_post(bot, _post(guild, work, "what email did you use for the trucker order joseph?", id=5)))
    assert len(checks.sent) == 1
    rookwatch.switch(False)
