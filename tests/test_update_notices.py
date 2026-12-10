""""can you make it that way that ryte message me in announcement ... on what had happened and what
changes were applied? so if i work on another session will it work" (10 Dec 2026)."""

import asyncio
import subprocess
from types import SimpleNamespace

from wilbyte import version
from wilbyte.bot import client


def _repo(tmp_path, monkeypatch):
    """A throwaway git repo for version's commands."""
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=True).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    monkeypatch.setattr(version, "REPO_ROOT", tmp_path)

    def commit(subject, body=""):
        (tmp_path / "f.txt").write_text(subject)
        git("add", "f.txt")
        git("commit", "-q", "-m", subject + ("\n\n" + body if body else ""))
        return git("rev-parse", "HEAD")
    return git, commit


def test_the_changes_between_two_versions(tmp_path, monkeypatch):
    git, commit = _repo(tmp_path, monkeypatch)
    old = commit("start")
    commit("Chargebacks: tag Nova to pause the disputer", "Claude-Session: https://claude.ai/code/session_ABC123")
    commit("Say hello once in The Goat & The Best")
    new = git("rev-parse", "HEAD")
    changes = version.changes_between(old, new)
    assert [one["subject"] for one in changes] == ["Chargebacks: tag Nova to pause the disputer",
                                                  "Say hello once in The Goat & The Best"]
    assert changes[0]["session"] == "https://claude.ai/code/session_ABC123" and changes[1]["session"] == ""
    assert version.changes_between("0" * 40, new) is None                     # not in this history


def test_the_notice_says_what_changed():
    changes = [{"short": "a1", "subject": "Chargebacks: tag Nova to pause the disputer",
                "session": "https://claude.ai/code/session_ABC123"},
               {"short": "b2", "subject": "Say hello once in The Goat & The Best", "session": ""}]
    said = client.update_notice("old" * 10, "c7d42201a5", changes, when="Dec 10, 3:41 PM CST", ping="<@1>")
    assert said.startswith("<@1> 🔄 **Ryte updated** - now running `c7d4220` (Dec 10, 3:41 PM CST)")
    assert "1. Chargebacks: tag Nova to pause the disputer ([session](<https://claude.ai/code/session_ABC123>))" in said
    assert "2. Say hello once in The Goat & The Best\n" in said and said.endswith("Live now.")
    first = client.update_notice("", "c7d42201a5", [], when="now")
    assert first.startswith("🔄 **Ryte update notices are on.**")
    many = client.update_notice("x", "y" * 7, [{"subject": f"change {n}", "session": ""} for n in range(20)], when="now")
    assert "12. change 11" in many and "…and 8 more" in many and len(many) <= 1990


class Channel:
    def __init__(self, name, category):
        self.id, self.name, self.category, self.sent = hash(name) % 1000, name, SimpleNamespace(name=category), []

    async def send(self, text, **kw):
        self.sent.append(text)


def _bot(channels):
    guild = SimpleNamespace(id=4, name="The Goat & The Best", text_channels=channels)
    return SimpleNamespace(guilds=[guild], get_channel=lambda i: None,
                           config=SimpleNamespace(secrets=SimpleNamespace(discord_talk_guild_id="",
                                                                          discord_notify_user_id="1"),
                                                  schedule=SimpleNamespace(timezone="America/Chicago")))


def test_said_once_in_rytes_announcements_not_gabis(monkeypatch):
    gabis, rytes = Channel("📢│announcements", "Gabi The Best"), Channel("📢│ᴀɴɴᴏᴜɴᴄᴇᴍᴇɴᴛꜱ", "Ryte The Goat")
    bot = _bot([gabis, rytes])
    monkeypatch.setattr(client, "UPDATE_NOTICES", True)
    monkeypatch.setattr(client.mirror, "ANNOUNCE_INTO", None)
    shas = iter(["aaaaaaa1", "aaaaaaa1", "bbbbbbb2"])
    monkeypatch.setattr(version, "head_sha", lambda: next(shas))
    monkeypatch.setattr(version, "changes_between", lambda old, new: [{"subject": "Say hello once", "session": ""}])
    asyncio.run(client.announce_update(bot))                   # first ever: notices are on
    asyncio.run(client.announce_update(bot))                   # same version again: nothing
    asyncio.run(client.announce_update(bot))                   # new code: what changed
    assert gabis.sent == []
    assert len(rytes.sent) == 2 and "notices are on" in rytes.sent[0]
    assert "🔄 **Ryte updated** - now running `bbbbbbb`" in rytes.sent[1] and "1. Say hello once" in rytes.sent[1]


def test_an_update_ryte_cant_take_is_said_once(monkeypatch):
    rytes = Channel("announcements", "Ryte The Goat")
    bot = _bot([rytes])
    monkeypatch.setattr(client, "UPDATE_NOTICES", True)
    monkeypatch.setattr(client.mirror, "ANNOUNCE_INTO", None)
    why = "there are 2 new change(s) on GitHub, but my copy on the Mac has 1 change(s) of its own"
    asyncio.run(client._update_trouble(bot, why))
    asyncio.run(client._update_trouble(bot, why))              # the same reason again soon: not repeated
    assert len(rytes.sent) == 1 and rytes.sent[0].startswith("<@1> ⚠ **Ryte isn't updating:** there are 2 new")
