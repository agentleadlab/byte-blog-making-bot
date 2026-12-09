""""@Ryte Luke Gowan Sheet" with no New Agent card: the sheet out of his
channel in the clients server, rather than "I can't find a card"."""

import asyncio
from types import SimpleNamespace

from wilbyte.bot import client, jobs

SHEET = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit#gid=0"
NO_CARD = ("I can't find a New Agent card for “Luke Gowan” anywhere on the board - not in a "
           "card's title, what's written on one, Trello's search, or a close spelling.")


class Heard:
    def __init__(self):
        self.said = []

    async def send(self, text=None, **kw):
        self.said.append(text)


def _bot(channel_name):
    channel = SimpleNamespace(id=55, name=channel_name, category=None)
    guild = SimpleNamespace(text_channels=[channel], get_channel=lambda cid: channel)
    return SimpleNamespace(get_guild=lambda gid: guild)


def _config():
    return SimpleNamespace(secrets=SimpleNamespace(discord_clients_guild_id="111"))


def _run(monkeypatch, channel_name, said_there):
    monkeypatch.setattr(jobs, "agent_sheet", lambda config, asked: ([], [NO_CARD]))

    async def last_said(channel, **kw):
        return [SimpleNamespace(text=one) for one in said_there], []

    monkeypatch.setattr(client, "_last_said", last_said)
    heard = Heard()
    asyncio.run(client._send_sheet(heard, _config(), "Luke Gowan Sheet", bot=_bot(channel_name)))
    return heard.said


def test_the_sheet_comes_out_of_their_channel(monkeypatch):
    said = _run(monkeypatch, "luke-gowan", [f"5 new leads. Check it here: {SHEET}"])
    assert len(said) == 1 and SHEET in said[0] and "<#55>" in said[0]


def test_no_link_in_the_channel_says_what_it_said_before(monkeypatch):
    assert _run(monkeypatch, "luke-gowan", ["welcome!"]) == [NO_CARD]


def test_no_channel_says_what_it_said_before(monkeypatch):
    assert _run(monkeypatch, "faith-ortega", [f"Check it here: {SHEET}"]) == [NO_CARD]
