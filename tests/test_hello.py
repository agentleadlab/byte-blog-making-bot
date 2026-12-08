"""The one-time hello in The Goat & The Best."""

import asyncio
from types import SimpleNamespace

from wilbyte.bot import client


class Channel:
    def __init__(self, name, cid):
        self.name, self.id, self.sent = name, cid, []

    def permissions_for(self, me):
        return SimpleNamespace(send_messages=True)

    async def send(self, text):
        self.sent.append(text)


def _bot(channels, guild_name="The Goat & The Best"):
    guild = SimpleNamespace(name=guild_name, id=1, me=object(),
                            text_channels=channels, system_channel=None)
    config = SimpleNamespace(secrets=SimpleNamespace(discord_talk_guild_id=""))
    return SimpleNamespace(guilds=[guild], config=config)


def test_hello_goes_to_general_once(tmp_path, monkeypatch):
    monkeypatch.setenv("WILBYTE_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(client, "_state_dir", lambda: tmp_path)
    rook, general = Channel("rook-qc", 2), Channel("💬・general", 3)
    bot = _bot([rook, general])
    asyncio.run(client._say_hello_once(bot))
    asyncio.run(client._say_hello_once(bot))
    assert general.sent == [client.HELLO_TEXT]
    assert rook.sent == []


def test_no_hello_outside_the_goat(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "_state_dir", lambda: tmp_path)
    general = Channel("general", 3)
    asyncio.run(client._say_hello_once(_bot([general], guild_name="Growth")))
    assert general.sent == []
    assert not (tmp_path / client.HELLO_MARKER).exists()
