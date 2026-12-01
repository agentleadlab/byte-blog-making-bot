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


def _post(guild, channel, text, *, author=ROOK, ref=None, id=1):
    return SimpleNamespace(author=author, guild=guild, channel=channel, content=text, id=id,
                           jump_url="https://discord.com/channels/4/60/1", reference=ref, attachments=[])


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
    assert said.startswith("<@777>") and "Why did you do that?" in said and "Joseph Grezmak" in said
    assert work.sent == []                       # never in Rook's channel
    # The same kind in the same place isn't said again for 6 hours.
    asyncio.run(client.rook_post(bot, _post(guild, work, "what email did you use for the trucker order joseph?", id=2)))
    assert len(checks.sent) == 1

    # Rook answers the correction: kept, and Ryte says nothing back.
    answer = _post(guild, checks, "I didn't check the orders before asking.",
                   ref=SimpleNamespace(message_id=9001), id=3)
    asyncio.run(client.rook_post(bot, answer))
    assert len(checks.sent) == 1
    held = rookwatch.load()
    assert held["posted"][0]["rook_said"] == "I didn't check the orders before asking."
    assert "I didn't check" in rookwatch.summary(held)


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
