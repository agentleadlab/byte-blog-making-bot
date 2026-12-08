"""An agent leaving the clients server is said in The Goat & The Best."""

import asyncio
from types import SimpleNamespace

from wilbyte.bot import client

CLIENTS, ANNOUNCE, ME, NOTIFY = 111, 1552802072330772611, "222", "333"


class Channel:
    def __init__(self):
        self.sent = []

    async def send(self, text, **kw):
        self.sent.append((text, kw))


def _bot(channel, tag=ME, notify=NOTIFY):
    secrets = SimpleNamespace(discord_clients_guild_id=str(CLIENTS),
                              discord_left_channel_id=str(ANNOUNCE),
                              discord_left_tag_user_id=tag,
                              discord_notify_user_id=notify)
    return SimpleNamespace(config=SimpleNamespace(secrets=secrets),
                           get_channel=lambda cid: channel if cid == ANNOUNCE else None)


def _left(guild=CLIENTS, bot=False):
    user = SimpleNamespace(id=444, name="janedoe", global_name="Jane Doe", bot=bot)
    return SimpleNamespace(guild_id=guild, user=user)


def test_said_and_tagged():
    channel = Channel()
    asyncio.run(client._say_member_left(_bot(channel), _left()))
    [(text, kw)] = channel.sent
    assert text.startswith(f"<@{ME}> 👋 **Jane Doe** (@janedoe) left")
    pinged = kw["allowed_mentions"].users
    assert [one.id for one in pinged] == [int(ME)]


def test_falls_back_to_notify_contact():
    channel = Channel()
    asyncio.run(client._say_member_left(_bot(channel, tag=None), _left()))
    assert channel.sent[0][0].startswith(f"<@{NOTIFY}>")


def test_other_servers_and_bots_are_quiet():
    channel = Channel()
    asyncio.run(client._say_member_left(_bot(channel), _left(guild=999)))
    asyncio.run(client._say_member_left(_bot(channel), _left(bot=True)))
    assert channel.sent == []
