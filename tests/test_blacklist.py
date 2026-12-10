"""Tagging a client blacklisted in GHL, after a chargeback.

"after that, ryte we'll go to GHL and find their contact information and put a
tag as blacklisted" — the last step of the chargeback run.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from wilbyte import ghl
from wilbyte.bot import client as bot_client, jobs


JULIANA = {
    "id": "c1", "firstName": "Juliana", "lastName": "Hernandez",
    "email": "hjuliana650@gmail.com", "phone": "+1 (430) 230-2708", "tags": [],
}
OTHER_JAY = {
    "id": "c2", "firstName": "Jay", "lastName": "Sanderson",
    "email": "jay.s@example.com", "phone": "", "tags": [],
}
JAY = {
    "id": "c3", "firstName": "Jay", "lastName": "Rodriguez",
    "email": "jay@example.com", "phone": "", "tags": ["client"],
}


# ------------------------------------------------- who is this person


def test_an_email_is_the_identifier_that_means_it():
    assert ghl._is_them(JULIANA, "hjuliana650@gmail.com", "", "") is True


def test_an_email_matches_however_it_was_capitalised():
    assert ghl._is_them(
        {"email": "HJuliana650@Gmail.COM"}, "hjuliana650@gmail.com", "", ""
    ) is True


def test_a_phone_matches_past_its_punctuation():
    """+1 (430) 230-2708 and 14302302708 are one number written twice."""
    assert ghl._is_them(JULIANA, "", "14302302708", "") is True


def test_a_first_name_alone_does_not_match_anybody():
    """"Jay" would otherwise blacklist every Jay in the account."""
    assert ghl._is_them(JAY, "", "", "jay") is False


def test_the_whole_name_matches():
    assert ghl._is_them(JAY, "", "", "jay rodriguez") is True


def test_somebody_else_entirely_is_not_them():
    assert ghl._is_them(OTHER_JAY, "", "", "jay rodriguez") is False


def test_nothing_asked_matches_nobody():
    assert ghl._is_them(JULIANA, "", "", "") is False


# ------------------------------------------- what the command does with it


class Crm:
    """A stubbed GHL client that remembers what it was told to tag."""

    def __init__(self, contacts=(), refuses=()):
        self.contacts, self.refuses = list(contacts), set(refuses)
        self.tagged = []

    def find_contacts(self, *, email="", phone="", name="", cap=20000):
        return [
            one for one in self.contacts
            if ghl._is_them(one, email.casefold(), phone, name.casefold())
        ]

    def add_tags(self, contact_id, tags):
        if contact_id in self.refuses:
            raise ghl.GHLError("HTTP 403")
        self.tagged.append((contact_id, list(tags)))
        return list(tags)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Button:
    press = True

    def __init__(self, **kw):
        self.confirmed = type(self).press
        self.answered = True
        self.label = kw.get("label", "")
        self.danger = kw.get("danger", False)

    async def wait(self):
        return None


def _run(monkeypatch, asked, *, contacts, press=True, refuses=(), tag="blacklisted"):
    crm = Crm(contacts, refuses=refuses)
    monkeypatch.setattr(ghl, "GHLClient", lambda token, location, **kw: crm)

    class Pressed(Button):
        pass

    Pressed.press = press
    buttons = []

    class Watched(Pressed):
        def __init__(self, **kw):
            super().__init__(**kw)
            buttons.append(self)

    monkeypatch.setattr(bot_client.views, "ConfirmView", Watched)

    said = []

    async def send(content=None, *, embed=None, file=None, view=None):
        said.append(content or getattr(embed, "description", "") or "")

    config = SimpleNamespace(
        secrets=SimpleNamespace(
            ghl_api_token="t", ghl_location_id="l", ghl_blacklist_tag=tag,
        ),
        discord=SimpleNamespace(approval_timeout_seconds=1),
    )
    asyncio.run(bot_client._blacklist_them(
        SimpleNamespace(send=send, requester_id=1), config, asked,
    ))
    return crm, said, buttons


def test_pressing_it_tags_them(monkeypatch):
    crm, said, _ = _run(monkeypatch, "Juliana Hernandez", contacts=[JULIANA, JAY])

    assert crm.tagged == [("c1", ["blacklisted"])]
    assert "Tagged **Juliana Hernandez" in said[-1]


def test_nothing_is_tagged_without_the_press(monkeypatch):
    crm, said, _ = _run(
        monkeypatch, "Juliana Hernandez", contacts=[JULIANA], press=False,
    )

    assert crm.tagged == []


def test_the_button_is_red(monkeypatch):
    """A paying client who stops getting leads and is never told why."""
    _, _, buttons = _run(monkeypatch, "Juliana Hernandez", contacts=[JULIANA])

    assert buttons[-1].danger is True


def test_everyone_matching_is_shown_before_anything_is_written(monkeypatch):
    _, said, _ = _run(monkeypatch, "jay@example.com", contacts=[JULIANA, JAY])

    assert "Jay Rodriguez" in said[0]
    assert "hjuliana650" not in said[0]


def test_two_matches_are_both_named_and_flagged(monkeypatch):
    """More than one is something for a person to look at, not a coin to
    flip."""
    twin = {**JAY, "id": "c4", "email": "jay2@example.com"}
    _, said, _ = _run(monkeypatch, "Jay Rodriguez", contacts=[JAY, twin])

    assert "More than one contact matches" in said[0]
    assert "jay@example.com" in said[0] and "jay2@example.com" in said[0]


def test_nobody_matching_is_said_rather_than_passed_over(monkeypatch):
    crm, said, buttons = _run(monkeypatch, "Nobody At All", contacts=[JULIANA])

    assert crm.tagged == []
    assert buttons == []
    assert "No contact in GHL matches" in said[0]


def test_somebody_already_tagged_is_not_tagged_again(monkeypatch):
    done = {**JULIANA, "tags": ["client", "Blacklisted"]}
    crm, said, buttons = _run(monkeypatch, "Juliana Hernandez", contacts=[done])

    assert crm.tagged == []
    assert buttons == [], "it offered to do something already done"
    assert "already carry" in said[0]


def test_a_contact_ghl_refuses_is_named_rather_than_lost(monkeypatch):
    twin = {**JAY, "id": "c4", "email": "jay2@example.com", "tags": []}
    crm, said, _ = _run(
        monkeypatch, "Jay Rodriguez", contacts=[{**JAY, "tags": []}, twin],
        refuses={"c3"},
    )

    assert crm.tagged == [("c4", ["blacklisted"])]
    assert any("Couldn't tag" in one for one in said[-1].split("\n"))


def test_the_tag_spelling_is_configurable(monkeypatch):
    """A tag that differs by a capital is a second tag nobody's filters watch."""
    crm, _, buttons = _run(
        monkeypatch, "Juliana Hernandez", contacts=[JULIANA], tag="Blacklisted",
    )

    assert crm.tagged == [("c1", ["Blacklisted"])]
    assert "Blacklisted" in buttons[-1].label


def test_ghl_not_configured_says_so(monkeypatch):
    found, tag, problems = jobs.who_to_blacklist(
        SimpleNamespace(secrets=SimpleNamespace(
            ghl_api_token=None, ghl_location_id=None, ghl_blacklist_tag="blacklisted",
        )),
        "Juliana Hernandez",
    )

    assert found == []
    assert "GHL_API_TOKEN" in problems[0]


def test_asking_about_nobody_asks_who(monkeypatch):
    found, _, problems = jobs.who_to_blacklist(
        SimpleNamespace(secrets=SimpleNamespace(
            ghl_api_token="t", ghl_location_id="l", ghl_blacklist_tag="blacklisted",
        )),
        "   ",
    )

    assert found == []
    assert "Who?" in problems[0]


def test_blacklist_is_a_word_ryte_knows():
    from wilbyte.bot import mentions

    for typed in ("blacklist Juliana Hernandez", "blacklisted jay@example.com"):
        assert mentions.parse(f"<@1> {typed}").action == "blacklist"


# ------------------------------- finding one person among eleven thousand

# 11,431 contacts, fifty to a page, is 229 requests to tag one person. The
# account's own search does it in one — but what it hands back is checked here
# rather than trusted.


class Paged:
    """A GHL client with a real search and a real walk, both countable."""

    def __init__(self, everyone, *, search=None):
        self.everyone = list(everyone)
        self.search = everyone if search is None else list(search)
        self.location_id = "l"
        self.requests = []

    def _request(self, method, path, **kwargs):
        params = kwargs.get("params") or {}
        self.requests.append(params.get("query") or f"page:{params.get('startAfterId')}")
        if params.get("query") is not None:
            return {"contacts": list(self.search)}
        after = params.get("startAfterId")
        start = 0
        if after:
            start = next(
                (i + 1 for i, one in enumerate(self.everyone) if one["id"] == after), 0
            )
        return {"contacts": self.everyone[start:start + 50]}

    find_contacts = ghl.GHLClient.find_contacts
    _ask_for = ghl.GHLClient._ask_for


def test_the_search_answers_in_one_request_when_it_works():
    crm = Paged([JULIANA, JAY], search=[JULIANA])
    found = crm.find_contacts(email="hjuliana650@gmail.com")

    assert [one["id"] for one in found] == ["c1"]
    assert len(crm.requests) == 1, "it walked the whole account anyway"


def test_a_fuzzy_search_result_that_is_not_them_is_not_tagged():
    """Twenty near-misses come back and none of them is the person asked for."""
    crm = Paged([JULIANA], search=[OTHER_JAY, JAY])
    found = crm.find_contacts(email="hjuliana650@gmail.com")

    assert [one["id"] for one in found] == ["c1"]


def test_a_search_that_finds_nothing_falls_back_to_walking():
    """A rejected filter comes back empty rather than complaining, and "not in
    GHL" is the one answer that must not be guessed at."""
    crm = Paged([OTHER_JAY, JULIANA], search=[])
    found = crm.find_contacts(email="hjuliana650@gmail.com")

    assert [one["id"] for one in found] == ["c1"]
    assert len(crm.requests) > 1, "it gave up on the search's word"


def test_somebody_genuinely_absent_comes_back_empty():
    crm = Paged([OTHER_JAY, JAY], search=[])

    assert crm.find_contacts(email="nobody@example.com") == []


def test_the_wavv_blacklisted_tag_is_a_different_tag():
    """"blacklisted" and "wavv-blacklisted" both live in that account."""
    assert bot_client._carries({"tags": ["wavv-blacklisted"]}, "blacklisted") is False
    assert bot_client._carries({"tags": ["blacklisted"]}, "blacklisted") is True


# ------------------- the word that chose the command is not part of the name

# "@Ryte blacklist Juliana Hernandez" came back "No contact in GHL matches
# blacklist Juliana Hernandez" — the command word was searched for as though
# it were part of her name. `clearout` had it too, unnoticed because nobody
# had run the command that bans somebody and deletes a channel.


@pytest.mark.parametrize(
    "typed, action, brief",
    [
        ("blacklist Juliana Hernandez", "blacklist", "Juliana Hernandez"),
        ("blacklisted hjuliana650@gmail.com", "blacklist", "hjuliana650@gmail.com"),
        ("clearout Jay Rodriguez", "clearout", "Jay Rodriguez"),
        ("clear Jay Rodriguez", "clearout", "Jay Rodriguez"),
        ("closedown Jay Rodriguez", "clearout", "Jay Rodriguez"),
    ],
)
def test_the_command_word_does_not_reach_the_name(typed, action, brief):
    from wilbyte.bot import mentions

    said = mentions.parse(f"<@1> {typed}")

    assert (said.action, said.brief) == (action, brief)


def test_every_alias_is_stripped_not_just_the_obvious_one():
    """Built from ACTION_WORDS, so an alias added there cannot be forgotten."""
    from wilbyte.bot import mentions

    for action, words in mentions.NAMES_SOMEBODY.items():
        for word in words:
            assert mentions.ACTION_WORDS[word] == action
            assert mentions.parse(f"<@1> {word} Somebody Named").brief == "Somebody Named"


def test_the_command_on_its_own_still_asks_who():
    from wilbyte.bot import mentions

    assert mentions.parse("<@1> clearout").brief == ""
    assert mentions.parse("<@1> blacklist").brief == ""


def test_the_whole_message_still_travels_where_it_is_meant_to():
    """"rollover general" names which card, and that branch is untouched."""
    from wilbyte.bot import mentions

    assert mentions.parse("<@1> rollover general").brief == "rollover general"


def test_what_the_stray_word_cost_the_clear_out():
    """Not the channel — "jayrodriguez" is inside "clearoutjayrodriguez", so
    that still matched. It was their Trello card, which is matched word by
    word and needs every word to be in the name. No card means no sheet link,
    and the clear-out would have written a blank one into ALL CLIENTS and then
    offered to delete the channel the link was the only copy of."""
    from wilbyte import agents, clearout as rules

    channels = [rules.Channel(channel_id="1", name="jay-rodriguez")]
    cards = [{"name": "New Agent - Jay Rodriguez", "id": "c1"}]

    # Stricter now: a stray word in front of the name matches no channel at
    # all, rather than whichever one happens to be inside it.
    assert rules.channels_for("clearout Jay Rodriguez", channels) == []
    assert rules.channels_for("Jay Rodriguez", channels)
    assert agents.named_that("clearout Jay Rodriguez", cards) == []
    assert agents.named_that("Jay Rodriguez", cards) == cards


# ------------------------------------------- several people in one message

SEVERAL = """these people

Customer Name: Francisco Gonzalez
Customer Email: francisco@example.com

Customer Name: David Pereira
Customer Email: david@example.com

Customer Name: Art Daniyelyan
Customer Email: art@example.com"""

FRANCISCO = {"id": "f1", "firstName": "Francisco", "lastName": "Gonzalez",
             "email": "francisco@example.com", "tags": []}
DAVID = {"id": "d1", "firstName": "David", "lastName": "Pereira",
         "email": "david@example.com", "tags": []}
ART_ELSEWHERE = {"id": "a1", "firstName": "Arthur", "lastName": "D",
                 "email": "art@example.com", "tags": []}


def test_blacklist_these_people_is_not_an_email_to_write():
    """"Customer Email:" has the word email in it, and the three people came
    back as three options for an email about them."""
    from wilbyte.bot import mentions

    got = mentions.parse("<@1> blacklist " + SEVERAL, max_batch=5)
    assert got.action == "blacklist"
    assert "francisco@example.com" in got.brief


def test_an_email_about_the_blacklist_is_still_an_email():
    from wilbyte.bot import mentions

    assert mentions.parse("write an email about the blacklist", max_batch=5).action == "write"


def test_each_person_is_paired_with_their_own_name():
    assert jobs.blacklist_asks(SEVERAL) == [
        ("Francisco Gonzalez", "francisco@example.com"),
        ("David Pereira", "david@example.com"),
        ("Art Daniyelyan", "art@example.com"),
    ]
    # And the same once the message arrives as one line.
    assert jobs.blacklist_asks(" ".join(SEVERAL.split())) == jobs.blacklist_asks(SEVERAL)


def test_all_of_them_go_on_one_list_with_one_button(monkeypatch):
    crm, said, buttons = _run(monkeypatch, SEVERAL, contacts=[FRANCISCO, DAVID, ART_ELSEWHERE])

    assert len(buttons) == 1 and buttons[0].label == "Tag 3 as blacklisted"
    assert sorted(one[0] for one in crm.tagged) == ["a1", "d1", "f1"]


def test_a_name_that_doesnt_match_the_email_is_flagged(monkeypatch):
    _crm, said, _ = _run(monkeypatch, SEVERAL, contacts=[FRANCISCO, DAVID, ART_ELSEWHERE],
                         press=False)
    listing = [one for one in said if "Tagging" in one][0]
    assert "you wrote **Art Daniyelyan**, GHL has **Arthur D**" in listing
    assert "⚠" not in listing.split("David Pereira")[1].split("\n")[0]


def test_somebody_not_in_ghl_is_said_and_skipped(monkeypatch):
    crm, said, buttons = _run(monkeypatch, SEVERAL, contacts=[FRANCISCO, DAVID])

    listing = [one for one in said if "Tagging" in one][0]
    assert "Art Daniyelyan** (art@example.com) — ❌ not in GHL" in listing
    # And again after the press, which replaces the list.
    assert "Art Daniyelyan** (art@example.com) — not in GHL" in said[-1]
    assert buttons[0].label == "Tag 2 as blacklisted"
    assert sorted(one[0] for one in crm.tagged) == ["d1", "f1"]


def test_nothing_is_tagged_until_pressed_for_several_either(monkeypatch):
    crm, _said, _ = _run(monkeypatch, SEVERAL, contacts=[FRANCISCO, DAVID], press=False)
    assert crm.tagged == []


def test_one_email_in_the_message_looks_up_by_that_email(monkeypatch):
    crm, _said, _ = _run(
        monkeypatch, "Customer Name: David Pereira\nCustomer Email: david@example.com",
        contacts=[FRANCISCO, DAVID],
    )
    assert crm.tagged == [("d1", ["blacklisted"])]


def test_a_token_that_cant_edit_contacts_is_said_once_in_words(monkeypatch):
    class Refusing(Crm):
        def add_tags(self, contact_id, tags):
            self.tried = getattr(self, "tried", 0) + 1
            raise ghl.GHLError('HTTP 401: {"message":"The token is not authorized for this scope."}')

    crm = Refusing([FRANCISCO, DAVID])
    monkeypatch.setattr(ghl, "GHLClient", lambda token, location, **kw: crm)
    config = SimpleNamespace(secrets=SimpleNamespace(ghl_api_token="t", ghl_location_id="l"))
    done, problems = jobs.blacklist_them(config, [FRANCISCO, DAVID], "blacklisted")

    assert done == [] and len(problems) == 1 and crm.tried == 1
    assert "Edit Contacts" in problems[0]


# "when we receive dispute, just have ryte blacklist them immediately without waiting to finish the
# rebuttal" (7 Dec 2026) - the notice as it lands in #disputed-payments, tagged by its email, no button.

def _notice(name="Jacob Livetz", email="jacob.l@example.com"):
    return ("Disputed Payment | Elevateqs ❌\nARN: 24556406310810180838637\n"
            f"Customer Name: {name}\n" + (f"Customer Email: {email}\n" if email else "")
            + "Card Number (Last 4): 1436\nTransaction Date: 11/5/2026\nDispute Amount: $ 1,552.50")


def _dispute(monkeypatch, notice, *, contacts, on=True, press=True):
    """The blacklist question for one notice, answered (or not) on the button."""
    from wilbyte import rebuttal as rules_doc

    crm = Crm(contacts)
    monkeypatch.setattr(ghl, "GHLClient", lambda token, location, **kw: crm)
    monkeypatch.setattr(bot_client, "DISPUTE_BLACKLIST_AUTO", on)
    buttons = []

    class Asked(Button):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.kw = kw
            buttons.append(self)

    Asked.press = press
    monkeypatch.setattr(bot_client.views, "ConfirmView", Asked)
    said = []

    class Responder:
        async def send(self, content=None, **kw):
            said.append(content or "")

    config = SimpleNamespace(secrets=SimpleNamespace(ghl_api_token="t", ghl_location_id="l",
                                                     ghl_blacklist_tag="blacklisted",
                                                     discord_notify_user_id="822523319986290719"))
    asyncio.run(bot_client._blacklist_on_dispute(Responder(), config, rules_doc.read_facts(notice)))
    return crm, said, buttons


JACOB = {"id": "j1", "firstName": "Jacob", "lastName": "Livetz", "email": "jacob.l@example.com", "tags": []}


def test_a_dispute_asks_first_then_blacklists(monkeypatch):
    """"can it make sure it confirms to me first" - asked, with a ping, tagged on the button."""
    crm, said, buttons = _dispute(monkeypatch, _notice(), contacts=[JACOB, JAY])
    assert len(buttons) == 1 and buttons[0].kw["requester_id"] is None          # anyone on the team may press
    assert said[0].startswith("<@822523319986290719> 🚫 **Blacklist Jacob Livetz?**")
    assert crm.tagged == [("j1", ["blacklisted"])]                               # only that email
    assert any("Blacklisted" in one and "Jacob Livetz" in one for one in said)


def test_nothing_is_tagged_until_someone_presses(monkeypatch):
    # "Leave it": the button itself says "Left alone - nothing changed".
    crm, said, buttons = _dispute(monkeypatch, _notice(), contacts=[JACOB], press=False)
    assert crm.tagged == [] and len(buttons) == 1 and not any("Blacklisted" in one for one in said)
    # Nobody pressed anything before it ran out: said, with the command to do it.
    monkeypatch.setattr(Button, "__init__", lambda self, **kw: (setattr(self, "confirmed", False),
                                                               setattr(self, "answered", False), None)[-1])
    crm, said, _ = _dispute(monkeypatch, _notice(), contacts=[JACOB], press=False)
    assert crm.tagged == [] and any("Nobody pressed it" in one and "@RYTE blacklist jacob.l@example.com" in one
                                    for one in said)


def test_the_rebuttal_doesnt_wait_for_the_button(monkeypatch):
    started = []

    async def asked(responder, config, found):
        started.append(found.customer_email)
        await asyncio.sleep(3600)                                                 # nobody presses

    monkeypatch.setattr(bot_client, "_blacklist_on_dispute", asked)
    monkeypatch.setattr(bot_client, "_all_text", lambda message: message.content)

    class Responder:
        async def send(self, content=None, **kw):
            pass

    monkeypatch.setattr(bot_client, "_chargeback_responder", lambda bot: Responder())
    message = SimpleNamespace(content=_notice(), jump_url="")

    async def run():
        await asyncio.wait_for(bot_client.handle_dispute(SimpleNamespace(config=SimpleNamespace()), message), 2)
        await asyncio.sleep(0)

    asyncio.run(run())
    assert started == ["jacob.l@example.com"]


def test_the_second_dispute_on_the_same_email_is_already_done(monkeypatch):
    tagged = {**JACOB, "tags": ["blacklisted"]}
    crm, said, buttons = _dispute(monkeypatch, _notice("Logan livetz"), contacts=[tagged])
    assert crm.tagged == [] and buttons == [] and any("already **blacklisted**" in one for one in said)


def test_never_by_name_alone(monkeypatch):
    crm, said, buttons = _dispute(monkeypatch, _notice(email=""), contacts=[JACOB])
    assert crm.tagged == [] and buttons == [] and any("no email" in one for one in said)


def test_nobody_in_ghl_with_that_email(monkeypatch):
    crm, said, buttons = _dispute(monkeypatch, _notice(), contacts=[JAY])
    assert crm.tagged == [] and buttons == [] and any("isn't in GHL" in one for one in said)


def test_a_different_name_in_ghl_is_said(monkeypatch):
    crm, said, _ = _dispute(monkeypatch, _notice("Logan livetz"), contacts=[JACOB])
    assert crm.tagged == [("j1", ["blacklisted"])]
    assert "The notice says **Logan livetz**; GHL has that email as **Jacob Livetz**" in said[0]


def test_switched_off_asks_nothing(monkeypatch):
    crm, said, buttons = _dispute(monkeypatch, _notice(), contacts=[JACOB], on=False)
    assert crm.tagged == [] and buttons == [] and said == []


# "we have few names that disputed, can ryte do those all for blacklist" (7 Dec 2026).

def test_blacklist_disputes_is_understood():
    from wilbyte.bot import mentions

    for typed in ("blacklist disputes", "blacklist all disputes", "blacklist all the disputes",
                  "blacklist everyone who disputed", "blacklist chargebacks", "blacklist disputes since 11/1/2026"):
        request = mentions.parse(f"<@1> {typed}")
        assert request.action == "blacklistdisputes", typed
    assert mentions.parse("<@1> blacklist disputes since 11/1/2026").brief == "11/1/2026"
    assert mentions.parse("<@1> blacklist Juliana Hernandez").action == "blacklist"


def _past(monkeypatch, notices, *, contacts, press=True, since="", state=None):
    import tempfile
    from datetime import datetime, timezone
    from pathlib import Path

    # Where it got to is kept between runs - never in the real state folder.
    where = Path(state or tempfile.mkdtemp())
    monkeypatch.setattr(bot_client, "_state_dir", lambda: where)
    crm = Crm(contacts)
    monkeypatch.setattr(ghl, "GHLClient", lambda token, location, **kw: crm)
    monkeypatch.setattr(bot_client, "_all_text", lambda message: message.content)

    class Pressed(Button):
        pass

    Pressed.press = press
    monkeypatch.setattr(bot_client.views, "ConfirmView", Pressed)

    class Channel:
        def history(self, limit=None):
            async def gen():
                for at, text in notices:
                    yield SimpleNamespace(content=text, created_at=datetime(*at, tzinfo=timezone.utc))
            return gen()

    said = []

    async def send(content=None, *, embed=None, file=None, view=None):
        said.append(content or getattr(embed, "description", "") or "")

    config = SimpleNamespace(
        secrets=SimpleNamespace(ghl_api_token="t", ghl_location_id="l", ghl_blacklist_tag="blacklisted",
                                discord_dispute_channel_id="55"),
        discord=SimpleNamespace(approval_timeout_seconds=1))
    bot = SimpleNamespace(get_channel=lambda i: Channel())
    asyncio.run(bot_client._blacklist_disputes(bot, SimpleNamespace(send=send, requester_id=1), config, since))
    return crm, said


def test_every_past_dispute_on_one_button(monkeypatch):
    notices = [((2026, 12, 4), _notice("Jacob Livetz")),
               ((2026, 12, 4), _notice("Logan livetz")),                 # the same email twice: once
               ((2026, 11, 20), _notice("Juliana Hernandez", "hjuliana650@gmail.com")),
               ((2026, 11, 2), _notice("No Email Person", email="")),
               ((2026, 11, 1), "Ban him @here")]                         # a person talking, not a notice
    crm, said = _past(monkeypatch, notices, contacts=[JACOB, JULIANA, JAY])
    assert sorted(crm.tagged) == [("c1", ["blacklisted"]), ("j1", ["blacklisted"])]
    assert "**4 dispute notice(s)** - **2** client(s) with an email" in said[0]
    assert "**No Email Person**" in said[0]


def test_nothing_is_tagged_without_the_button(monkeypatch):
    crm, _ = _past(monkeypatch, [((2026, 12, 4), _notice())], contacts=[JACOB], press=False)
    assert crm.tagged == []


def test_since_a_date(monkeypatch):
    notices = [((2026, 12, 4), _notice()), ((2026, 10, 1), _notice("Juliana Hernandez", "hjuliana650@gmail.com"))]
    crm, said = _past(monkeypatch, notices, contacts=[JACOB, JULIANA], since="11/1/2026")
    assert crm.tagged == [("j1", ["blacklisted"])] and "since 11/1/2026" in said[0]


# "when i rerun the command it should not backtrack everything but new ones" (10 Dec 2026).

def test_a_second_run_reads_only_the_new_notices(monkeypatch, tmp_path):
    first = [((2026, 12, 4), _notice())]
    _past(monkeypatch, first, contacts=[JACOB], state=tmp_path)
    later = [((2026, 12, 9), _notice("Juliana Hernandez", "hjuliana650@gmail.com"))] + first
    crm, said = _past(monkeypatch, later, contacts=[JACOB, JULIANA], state=tmp_path)
    assert crm.tagged == [("c1", ["blacklisted"])]                   # Juliana only
    assert "**1 new dispute notice(s)** since my last run (Dec 4)" in said[0]
    _, said = _past(monkeypatch, later, contacts=[JACOB, JULIANA], state=tmp_path)
    assert said == ["No new dispute notices since my last run (Dec 9). "
                    "`blacklist disputes since 11/1/2026` reads further back."]


def test_leave_it_offers_the_same_ones_again(monkeypatch, tmp_path):
    notices = [((2026, 12, 4), _notice())]
    _past(monkeypatch, notices, contacts=[JACOB], press=False, state=tmp_path)
    crm, _ = _past(monkeypatch, notices, contacts=[JACOB], state=tmp_path)
    assert crm.tagged == [("j1", ["blacklisted"])]


def test_since_a_date_still_reads_back_past_the_last_run(monkeypatch, tmp_path):
    notices = [((2026, 12, 4), _notice())]
    _past(monkeypatch, notices, contacts=[JACOB], state=tmp_path)
    _, said = _past(monkeypatch, notices, contacts=[JACOB], since="11/1/2026", state=tmp_path)
    assert "**1 dispute notice(s)** since 11/1/2026" in said[0]


# "can you have ryte where we have disputes right, it message nicole dm her privately ... to pause that
# agent, then tag kharyl to kick them out on discord" (7 Dec 2026).

def _tell(monkeypatch, notice, *, fails=(), where="https://discord.com/channels/1/2/3"):
    from wilbyte import rebuttal as rules_doc

    monkeypatch.setattr(bot_client, "DISPUTE_TELL_TEAM", True)
    dms, said = {}, []

    class Person:
        def __init__(self, uid):
            self.uid = uid

        async def send(self, text, **kw):
            if self.uid in fails:
                raise RuntimeError("Cannot send messages to this user")
            dms.setdefault(self.uid, []).append(text)

    async def fetch_user(uid):
        return Person(uid)

    class Responder:
        async def send(self, content=None, **kw):
            said.append(content or "")

    bot = SimpleNamespace(get_user=lambda uid: None, fetch_user=fetch_user,
                          config=SimpleNamespace(secrets=SimpleNamespace(discord_notify_user_id="822523319986290719")))
    asyncio.run(bot_client._dispute_tell_team(bot, Responder(), rules_doc.read_facts(notice), where))
    return dms, said


NICOLE, KHARYL = 1413148328375619665, 1478905541001613444


def test_nicole_and_kharyl_are_each_messaged_privately(monkeypatch):
    """"he has to message kharyl privately as well" - no group DM for a bot, so one each."""
    dms, said = _tell(monkeypatch, _notice())
    assert "pause all their leads" in dms[NICOLE][0] and "Jacob Livetz" in dms[NICOLE][0]
    assert "kick them from Discord" in dms[KHARYL][0] and "Jacob Livetz" in dms[KHARYL][0]
    assert "[The dispute notice](https://discord.com/channels/1/2/3)" in dms[KHARYL][0]
    assert said[-1] == "-# Nicole and Kharyl messaged privately for **Jacob Livetz** (jacob.l@example.com)."
    assert not any(str(KHARYL) in one or str(NICOLE) in one for one in said)    # neither tagged in the channel
    assert "I've asked Nova to **pause all their leads**" in dms[NICOLE][0]


def test_nova_is_tagged_to_pause_them(monkeypatch):
    """"now on our server, i want ryte to tag nova to pause the diputer"."""
    _, said = _tell(monkeypatch, _notice())
    assert said[0].startswith("<@1529479205165858923> please **pause all leads** for **Jacob Livetz** "
                              "(jacob.l@example.com) - they disputed a payment")
    assert "Pause only" in said[0]


def test_the_same_client_again_isnt_asked_twice(monkeypatch):
    _tell(monkeypatch, _notice("Jacob Livetz"))
    dms, said = _tell(monkeypatch, _notice("Logan livetz"))         # same email, second notice
    assert dms == {} and said == []


def test_whoever_cant_be_messaged_is_said(monkeypatch):
    dms, said = _tell(monkeypatch, _notice(), fails=(KHARYL,))
    assert NICOLE in dms and KHARYL not in dms
    assert "Nicole messaged privately" in said[-1]
    assert "<@822523319986290719> ⚠ I couldn't message Kharyl privately - please ask Kharyl to kick them from Discord" in said[-1]


def test_nova_is_only_asked_when_it_can_act(monkeypatch):
    """Nova pauses only on its exact sentence (name, email, "$1,552.50"); without the email or the amount it
    would ignore the ask in silence, so Nicole is asked to pause them herself."""
    for notice in (_notice(email=""), _notice().replace("Dispute Amount: $ 1,552.50", "")):
        dms, said = _tell(monkeypatch, notice)
        monkeypatch.setattr(bot_client, "_TOLD_PATH", bot_client._TOLD_PATH.with_name(f"t{len(notice)}.json"))
        assert not any("1529479205165858923" in one for one in said)
        assert "Please **pause all their leads** on the hub. (Nova couldn't be asked" in dms[NICOLE][0]


def test_rytes_sentence_is_the_one_nova_takes(monkeypatch):
    """lead-lab-ai distro/nova_ryte_dispute.py's DISPUTE pattern, copied: Nova ignores a reworded ask, so
    Ryte's sentence must not drift from it."""
    import re

    dash = r"[-–—]"
    nova = re.compile(
        r"^\s*please\s+\*\*pause all leads\*\*\s+for\s+\*\*(?P<name>[^*\n]{1,80})\*\*\s+"
        r"\((?P<email>[^\s()<>]+@[^\s()<>]+)\)\s*" + dash + r"\s*"
        r"they disputed a payment for\s+\$(?P<amount>\d{1,3}(?:,\d{3})*(?:\.\d{2})?|\d+(?:\.\d{2})?)\.\s+"
        r"Pause only; leave everything else as it is\.\s*"
        r"(?:\[The dispute notice\]\(<?(?P<link>https?://[^\s()<>]+)>?\))?\s*$", re.I)
    for n, where in enumerate(("https://discord.com/channels/1/2/3", "")):
        monkeypatch.setattr(bot_client, "_TOLD_PATH", bot_client._TOLD_PATH.with_name(f"nova{n}.json"))
        _, said = _tell(monkeypatch, _notice(), where=where)
        asked = re.sub(r"<@!?\d+>", " ", said[0]).strip()
        got = nova.match(asked)
        assert got and got["email"] == "jacob.l@example.com" and got["amount"] == "1,552.50", said[0]
