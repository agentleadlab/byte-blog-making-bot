"""Ryte reads Rook's texts from the hub's read-only doors and asks about real
mistakes in #rook-qc. It never sends anything to the hub or to a client."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx

from wilbyte import hub, rookwatch, rytevoice
from wilbyte.bot import client

ROOK = SimpleNamespace(id=777, bot=True, name="Rook", display_name="Rook", global_name=None)
SECRETS = SimpleNamespace(hub_api_token="t" * 20, hub_api_url="", discord_talk_guild_id="4")
NOW = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)

JOSEPH = {"convo": {"key": "+13365550100", "name": "Joseph Grezmak", "phone": "+13365550100", "is_group": False},
          "messages": [
              {"id": 10, "at": "2026-12-01T19:58:00+00:00", "from_me": False, "by": "",
               "body": "can you send me the link to login to my Trucker IUL leads", "files": 0},
              {"id": 11, "at": "2026-12-01T19:59:00+00:00", "from_me": True, "by": "",
               "body": "gotcha joseph, what email did you use for your trucker iul order?", "files": 0},
          ]}


def test_who_sent_it():
    """"its not only rook responding ... Sent by hub admin means it came from faith"."""
    assert rookwatch.by_rook({"from_me": True, "by": ""})
    assert rookwatch.by_rook({"from_me": True, "by": "Rook"})
    for someone_else in ("Hub admin", "Faith", "pipeline nudge", "Nova | Re-Order", "Lead Lab profile (setup done)",
                         "Lead Lab profile login (Santiago)", "Rook chase", "invoice sweep"):
        assert not rookwatch.by_rook({"from_me": True, "by": someone_else}), someone_else
    assert not rookwatch.by_rook({"from_me": False, "by": ""})
    assert rookwatch.sender({"by": "Hub admin"}).startswith("Faith (a person")
    assert rookwatch.sender({"by": "pipeline nudge"}) == 'Automatic text "pipeline nudge"'
    assert rookwatch.sender({"by": "Nova | Re-Order"}).startswith("Automatic text")
    assert "not Rook" in rookwatch.sender({"by": "Santiago"})


def test_faiths_texts_are_never_judged():
    tanner = {"convo": {"key": "+1555", "name": "Tanner"}, "messages": [
        {"id": 1, "at": "2026-12-01T21:50:00+00:00", "from_me": False, "by": "", "body": "can you lift my cap?"},
        {"id": 2, "at": "2026-12-01T21:52:00+00:00", "from_me": True, "by": "Hub admin",
         "body": "Got it, your cap has been removed on our end"},
        {"id": 3, "at": "2026-12-01T22:24:00+00:00", "from_me": True, "by": "Hub admin",
         "body": "Awesome, thank you Tanner!! I'll let the team know you signed so they can get your 75 vets set up"},
    ]}
    assert rookwatch.new_rook_text(tanner, seen=None, since="2026-12-01T00:00:00Z") is None
    # When Rook does answer after Faith, Faith's texts are there - as Faith's.
    tanner["messages"].append({"id": 4, "at": "2026-12-01T22:30:00+00:00", "from_me": True, "by": "",
                               "body": "your 75 vets order is waiting on your contract, here's the link"})
    text, before = rookwatch.new_rook_text(tanner, seen=None, since="2026-12-01T00:00:00Z")
    assert text.startswith("your 75 vets") and before[-1][0].startswith("Faith (a person")


def test_new_rook_text():
    since = "2026-12-01T19:00:00+00:00"
    text, before = rookwatch.new_rook_text(JOSEPH, seen=None, since=since)
    assert text.startswith("gotcha joseph") and before[0][0] == "Joseph Grezmak (client)"
    assert rookwatch.new_rook_text(JOSEPH, seen=11, since=since) is None          # already read
    assert rookwatch.new_rook_text(JOSEPH, seen=None, since="2026-12-01T19:59:30Z") is None   # before Ryte started
    # A teammate's text isn't Rook's.
    team = {**JOSEPH, "messages": [JOSEPH["messages"][0], {**JOSEPH["messages"][1], "by": "Faith (Rook app)"}]}
    assert rookwatch.new_rook_text(team, seen=None, since=since) is None


def test_reads_with_the_key_in_a_header_and_by_key(monkeypatch):
    seen = {}

    def get(url, params=None, headers=None, timeout=None):
        seen.update(url=url, params=params, headers=headers)
        return httpx.Response(200, json={"ok": True, **JOSEPH}, request=httpx.Request("GET", url))
    monkeypatch.setattr(hub.httpx, "get", get)
    assert hub.rook_convo(SECRETS, "+13365550100")["convo"]["name"] == "Joseph Grezmak"
    assert seen["url"] == "https://hub.agentleadlab.com/distro/api/readonly/rook/convo"
    assert seen["params"]["key"] == "+13365550100" and "t" * 20 not in seen["url"]
    assert seen["headers"]["Authorization"] == "Bearer " + "t" * 20
    assert hub.rook_page(SECRETS, "+13365550100") == "https://hub.agentleadlab.com/distro/rook/?c=%2B13365550100"


class Channel:
    def __init__(self):
        self.id, self.name, self.parent, self.sent = 50, "💬│ʀᴏᴏᴋ-ǫᴄ", None, []

    def history(self, **kw):
        async def gen():
            if False:
                yield None
        return gen()

    async def send(self, text, **kw):
        self.sent.append(text)
        return SimpleNamespace(id=9000 + len(self.sent))


def _bot(checks):
    guild = SimpleNamespace(id=4, name="The Goat & The Best", text_channels=[checks], members=[ROOK])
    return SimpleNamespace(config=SimpleNamespace(secrets=SECRETS), guilds=[guild])


VERDICT = {"mistake": True, "kind": "asked_what_hub_knows", "client": "",
           "what_happened": "Asked Joseph which email he used.", "why_wrong": "The hub already had it.",
           "better": "Look it up, then send the link.", "confidence": 0.9}


def test_a_pass_asks_about_a_real_mistake(monkeypatch):
    checks = Channel()
    bot = _bot(checks)
    asked = []
    monkeypatch.setattr(hub, "rook_changed", lambda s, since: {
        "as_of": "2026-12-01T20:00:00+00:00", "convos": [{"key": "+13365550100", "last_from_me": True}]})
    monkeypatch.setattr(hub, "rook_convo", lambda s, key, limit=20: JOSEPH)
    monkeypatch.setattr(rytevoice, "_ask_claude", lambda *a, **k: asked.append(a[2]) or VERDICT)

    asyncio.run(client.rook_hub_pass(bot, now=NOW))          # first pass: only notes where to start
    assert checks.sent == [] and rookwatch.load()["hub"]["since"]
    held = rookwatch.load()
    held["hub"]["since"] = "2026-12-01T19:00:00+00:00"
    rookwatch.save(held)

    asyncio.run(client.rook_hub_pass(bot, now=NOW))
    assert len(checks.sent) == 1
    said = checks.sent[0]
    assert said.startswith("<@777>") and "Joseph Grezmak" in said and "[Your text](<https://hub.agentleadlab.com" in said
    assert "ROOK TEXTING A CLIENT" in asked[0] and "Joseph Grezmak (client)" in asked[0]
    held = rookwatch.load()
    assert held["hub"]["seen"]["+13365550100"] == 11 and held["hub"]["since"] == "2026-12-01T20:00:00+00:00"
    assert "last read" in rookwatch.summary(held)

    # The same texts again: already read, nothing new.
    asyncio.run(client.rook_hub_pass(bot, now=NOW))
    assert len(checks.sent) == 1 and len(asked) == 1


def test_a_refused_key_is_said_in_the_summary(monkeypatch):
    checks = Channel()
    bot = _bot(checks)
    held = rookwatch.load()
    held.setdefault("hub", {})["since"] = "2026-12-01T19:00:00+00:00"
    rookwatch.save(held)

    def refused(s, since):
        raise hub.HubError("The hub refused RYTE's key for Rook's conversations.")
    monkeypatch.setattr(hub, "rook_changed", refused)
    asyncio.run(client.rook_hub_pass(bot, now=NOW))
    assert checks.sent == []
    assert "isn't working" in rookwatch.summary(rookwatch.load())


def test_switched_off_reads_nothing(monkeypatch):
    checks = Channel()
    rookwatch.switch(True)
    monkeypatch.setattr(hub, "rook_changed", lambda *a: (_ for _ in ()).throw(AssertionError("read while off")))
    asyncio.run(client.rook_hub_pass(_bot(checks), now=NOW))
    rookwatch.switch(False)


BAYLEE = {"convo": {"key": "+13365550199", "name": "Baylee Broderick"}, "messages": [
    {"id": 20, "at": "2026-12-01T21:31:00+00:00", "from_me": False, "by": "",
     "body": "for a replacement lead but where would I find it ?"},
    {"id": 21, "at": "2026-12-01T21:32:00+00:00", "from_me": True, "by": "",
     "body": "you can request a replacement right on your page and see where it is: https://my.agentleadlab.com/replace"},
    {"id": 22, "at": "2026-12-01T21:44:00+00:00", "from_me": False, "by": "",
     "body": "When I click on that link it says page not found 😭"},
]}


def test_a_client_saying_it_went_wrong_is_noticed():
    """"When I click on that link it says page not found" - Rook's text, looked at again."""
    assert rookwatch.pushback(BAYLEE, seen=21, since="2026-12-01T21:40:00Z") == 22
    story = rookwatch.pushback_story(BAYLEE, 22)
    assert "my.agentleadlab.com/replace" in story["text"] and story["rook_id"] == 21
    assert "page not found" in rookwatch.asked_after(story["text"], story["before"], story["after"])
    # Already read, or a happy answer: nothing.
    assert rookwatch.pushback(BAYLEE, seen=22, since="2026-12-01T21:40:00Z") is None
    happy = {**BAYLEE, "messages": BAYLEE["messages"][:2] + [{**BAYLEE["messages"][2], "body": "found it, thanks!"}]}
    assert rookwatch.pushback(happy, seen=21, since="2026-12-01T21:40:00Z") is None
    # After Faith's text, not Rook's: not Rook's to answer for.
    faiths = {**BAYLEE, "messages": [BAYLEE["messages"][0], {**BAYLEE["messages"][1], "by": "Hub admin"},
                                     BAYLEE["messages"][2]]}
    assert rookwatch.pushback(faiths, seen=21, since="2026-12-01T21:40:00Z") is None


def test_rook_gets_five_minutes_then_ryte_asks(monkeypatch):
    checks = Channel()
    bot = _bot(checks)
    asked = []
    held = rookwatch.load()
    held.setdefault("hub", {}).update(since="2026-12-01T21:40:00+00:00", seen={"+13365550199": 21})
    rookwatch.save(held)
    monkeypatch.setattr(hub, "rook_changed", lambda s, since: {
        "as_of": "2026-12-01T21:45:00+00:00", "convos": [{"key": "+13365550199"}]})
    monkeypatch.setattr(hub, "rook_convo", lambda s, key, limit=20: BAYLEE)
    monkeypatch.setattr(rytevoice, "_ask_claude", lambda *a, **k: asked.append(a[2]) or {
        **VERDICT, "kind": "wrong_fact", "what_happened": "Sent Baylee a replacement link that doesn't open."})

    at = datetime(2026, 12, 1, 21, 45, tzinfo=timezone.utc)
    asyncio.run(client.rook_hub_pass(bot, now=at))
    assert checks.sent == [] and asked == []                       # Rook's five minutes
    assert rookwatch.load()["hub"]["pending"]["+13365550199"]["client_id"] == 22

    monkeypatch.setattr(hub, "rook_changed", lambda s, since: {"as_of": "2026-12-01T21:51:00+00:00", "convos": []})
    asyncio.run(client.rook_hub_pass(bot, now=at.replace(minute=51)))
    assert len(checks.sent) == 1 and "Baylee Broderick" in checks.sent[0]
    assert "WHAT CAME AFTER" in asked[0] and "page not found" in asked[0]
    assert rookwatch.load()["hub"]["pending"] == {}
    # Asked about once: the same text of Rook's isn't asked about again.
    assert rookwatch.already_asked(rookwatch.load(), 21)


def test_once_the_hub_labels_rook_an_unlabelled_text_is_a_person():
    """"An unlabelled text means a person typed it on the phone" (lead-lab-ai #4484)."""
    mixed = {"convo": {"key": "+1555", "name": "Griffin Myers"}, "labelled": True, "messages": [
        {"id": 1, "at": "2026-12-01T22:00:00+00:00", "from_me": True, "by": "Rook", "body": "hi griffin, your leads are on the new tab"},
        {"id": 2, "at": "2026-12-01T22:01:00+00:00", "from_me": False, "by": "", "body": "where?"},
        {"id": 3, "at": "2026-12-01T22:02:00+00:00", "from_me": True, "by": "",
         "body": "on the second tab at the bottom of your sheet, it's called replacements"},
    ]}
    assert rookwatch.labels_rook(mixed)
    assert not rookwatch.by_rook(mixed["messages"][2], labelled=True)
    assert rookwatch.by_rook(mixed["messages"][2])                     # before the label: still Rook's
    text, before = rookwatch.new_rook_text(mixed, seen=None, since="2026-12-01T21:00:00Z")
    assert text.startswith("hi griffin")                                # the person's text isn't judged
    after = {**mixed, "messages": mixed["messages"] + [
        {"id": 4, "at": "2026-12-01T22:03:00+00:00", "from_me": False, "by": "", "body": "i can't find it"}]}
    assert rookwatch.pushback(after, seen=3, since="2026-12-01T21:00:00Z") is None     # the person's, not Rook's
    assert rookwatch.newest_rook_id(mixed) == 1


def test_the_switch_is_remembered(monkeypatch):
    checks = Channel()
    held = rookwatch.load()
    held.setdefault("hub", {})["since"] = "2026-12-01T19:00:00+00:00"
    rookwatch.save(held)
    labelled = {**JOSEPH, "messages": [JOSEPH["messages"][0], {**JOSEPH["messages"][1], "by": "Rook"}]}
    monkeypatch.setattr(hub, "rook_changed", lambda s, since: {"as_of": "2026-12-01T20:00:00+00:00",
                                                                "convos": [{"key": "+13365550100"}]})
    monkeypatch.setattr(hub, "rook_convo", lambda s, key, limit=20: labelled)
    monkeypatch.setattr(rytevoice, "_ask_claude", lambda *a, **k: None)
    asyncio.run(client.rook_hub_pass(_bot(checks), now=NOW))
    assert rookwatch.load()["hub"]["rook_labelled"] is True


def test_the_question_quotes_the_texts():
    """Rook: "I can't see Joseph's thread from here ... Could you paste my text and Joseph's message just
    before it?" - so the question carries them."""
    checks = Channel()
    bot = _bot(checks)
    words = rookwatch.quotes("you can change your hours right on your page: https://my.agentleadlab.com",
                             [("Faith (a person on our team, as \"Hub admin\")", "it's active on our end"),
                              ("Joseph Grezmak (client)", "it still says not active [1 file(s)]")])
    assert words["client_before"] == "it still says not active [1 file(s)]"
    said = rookwatch.correction({**VERDICT, **words, "client": "Joseph Grezmak"}, rook_id=777, link="")
    assert "> **Joseph Grezmak:** it still says not active" in said
    assert "> **You:** you can change your hours right on your page" in said
    # And the talk has them too.
    held = {"posted": []}
    rookwatch.posted(held, NOW, kind="brush_off", place="x", rook_post="11", correction_id="9001",
                     verdict={**VERDICT, **words, "client": "Joseph Grezmak"})
    prompt = rookwatch.talk_prompt(held["posted"][0])
    assert "ROOK'S TEXT: you can change your hours" in prompt and "THE CLIENT'S TEXT BEFORE: it still says" in prompt


def test_a_pass_quotes_the_texts(monkeypatch):
    checks = Channel()
    held = rookwatch.load()
    held.setdefault("hub", {})["since"] = "2026-12-01T19:00:00+00:00"
    rookwatch.save(held)
    monkeypatch.setattr(hub, "rook_changed", lambda s, since: {
        "as_of": "2026-12-01T20:00:00+00:00", "convos": [{"key": "+13365550100"}]})
    monkeypatch.setattr(hub, "rook_convo", lambda s, key, limit=20: JOSEPH)
    monkeypatch.setattr(rytevoice, "_ask_claude", lambda *a, **k: VERDICT)
    asyncio.run(client.rook_hub_pass(_bot(checks), now=NOW))
    assert "> **Joseph Grezmak:** can you send me the link to login" in checks.sent[0]
    assert "> **You:** gotcha joseph, what email did you use" in checks.sent[0]


def test_never_describes_a_picture():
    assert "never what's in them" in rookwatch.RULES


def test_asking_for_a_person_after_rooks_text_is_noticed():
    """Justin Bailey, 2 Dec: a billing question, Rook's price page, then "I would like to speak with Faith"."""
    justin = {"convo": {"key": "+18125550000", "name": "Justin Bailey"}, "messages": [
        {"id": 1, "at": "2026-12-02T19:47:00+00:00", "from_me": False, "by": "",
         "body": "Faith when I ordered leads last Friday I ordered the same amount as I did the week before but "
                 "they were $56.25 more. Is there a reason why they were more?"},
        {"id": 2, "at": "2026-12-02T19:48:00+00:00", "from_me": True, "by": "Rook",
         "body": "Rook (AI Agent): hey justin, since you're with Fearless Shepherds, here's your partnership hub "
                 "with your prices and how to order: https://claude.ai/artifact/7YHLY2YeJWW9mSiSP16MKx"},
        {"id": 3, "at": "2026-12-02T19:49:00+00:00", "from_me": False, "by": "", "body": "I would like to speak with Faith"},
    ]}
    assert rookwatch.pushback(justin, seen=2, since="2026-12-02T19:00:00Z") == 3
    story = rookwatch.pushback_story(justin, 3)
    assert "partnership hub" in story["text"] and story["after"][0][1] == "I would like to speak with Faith"
    for fine in ("thanks faith!", "i'll talk to my wife about it", "ok sounds good"):
        assert not rookwatch.TROUBLE.search(fine), fine


def test_the_question_says_who_sent_the_text_before():
    """Ivan Garcia, 2 Dec: a text to "cynthia" reached him, he asked what it was, and Rook: "On the
    'cynthia' text, I can't see who sent it." The question now says."""
    before = [("Automatic text \"pipeline nudge\"", "hey cynthia, saw you started your lead lab order"),
              ("Ivan Garcia (client)", "I'm not sure what the purpose of this communication is. Can you, please, explain?")]
    words = rookwatch.quotes("Rook (AI Agent): got it, we'll get back to you once it's all set", before)
    assert words["team_before"].startswith('Automatic text "pipeline nudge": hey cynthia')
    said = rookwatch.correction({**VERDICT, **words, "client": "Ivan Garcia"}, rook_id=777, link="")
    assert said.index("hey cynthia") < said.index("> **Ivan Garcia:**") < said.index("> **You:**")
    # Rook's own earlier text isn't quoted as someone else's.
    assert rookwatch.quotes("x", [("Rook", "hi"), ("Ivan Garcia (client)", "?")])["team_before"] == ""
    assert "Tre's fixed hand-off text" in rookwatch.RULES


def test_the_question_quotes_the_last_few_texts():
    """Gabriel Alnajjar (3 Dec): "Gabriel said three times he already paid" with one of his texts quoted,
    and Rook: "I can't see Gabriel's thread from here". The last few texts before Rook's are all quoted."""
    before = [("Gabriel Alnajjar (client)", "I paid with zelle"),
              ("Gabriel Alnajjar (client)", "[1 file(s)]"),
              ("Gabriel Alnajjar (client)", "how long till it comes in"),
              ("Tre (a person on our team or an automatic text - not Rook)", "Hi Gabriel yes can place order on profile"),
              ("Gabriel Alnajjar (client)", "Is that right ?")]
    words = rookwatch.quotes("Rook (AI Agent): On your pay page pick Zelle and send the exact amount", before,
                             [("Gabriel Alnajjar (client)", "Yea I did it")])
    said = rookwatch.correction({**VERDICT, **words, "client": "Gabriel Alnajjar"}, rook_id=777, link="x")
    order = ["> **Gabriel Alnajjar:** I paid with zelle", "how long till it comes in", "> *Tre:* Hi Gabriel",
             "> **Gabriel Alnajjar:** Is that right ?", "> **You:** Rook (AI Agent): On your pay page",
             "> **Then Gabriel Alnajjar:** Yea I did it", "What were you thinking here?"]
    assert [said.index(part) for part in order] == sorted(said.index(part) for part in order)
    held = {"posted": []}
    rookwatch.posted(held, NOW, kind="brush_off", place="x", rook_post="1", correction_id="2",
                     verdict={**VERDICT, **words})
    assert "Gabriel Alnajjar (client): how long till it comes in" in rookwatch.talk_prompt(held["posted"][0])


def test_a_long_question_still_fits_and_keeps_its_question():
    words = rookwatch.quotes("y" * 400, [("Ann (client)", "x" * 400)] * 6)
    said = rookwatch.correction({**VERDICT, **words, "what_happened": "w" * 300, "why_wrong": "v" * 300,
                                 "better": "b" * 300}, rook_id=777, link="https://hub.example/c")
    assert len(said) <= 1990 and said.endswith("I'll learn it too.") and "> **You:**" in said


def test_ryte_isnt_the_policy_authority():
    """Brendan Young / Crystal Rodgers (3 Dec): Ryte gave policy wording as fact, and suggested a process
    ("text us and we'll file it") nobody set up."""
    assert "never present yourself as the authority" in rookwatch.TALK
    assert "Never invent a process, policy, permission or promise" in \
        rookwatch.TOOL["input_schema"]["properties"]["better"]["description"]


def test_an_unlabelled_ai_text_isnt_a_person():
    """Hayden Graham (4 Dec): the pipeline nudge, "Rook (AI Agent): hey hayden, saw you started your lead lab
    order...", lost its label and was quoted as "a person on our team, typing on Rook's phone"."""
    nudge = {"from_me": True, "by": "", "body": "Rook (AI Agent): hey hayden, saw you started your lead lab order"}
    typed = {"from_me": True, "by": "", "body": "hey hayden, call you in 5"}
    assert rookwatch._who(nudge, "Hayden Graham", labelled=True) == "Rook or an automatic text, label lost"
    assert not rookwatch.by_rook(nudge, labelled=True)                    # not judged as Rook's either
    assert rookwatch._who(typed, "Hayden Graham", labelled=True).startswith("A person on our team")
    line = rookwatch._quoted_line("Rook or an automatic text, label lost", nudge["body"], "Hayden Graham")
    assert line.startswith("> *Rook or an automatic text, label lost:*")


def test_lead_lab_team_is_faith():
    """"ryte know how faith works right - lead lab team is from her" (4 Dec)."""
    raj = {"from_me": True, "by": "Hub admin", "body": "Hi Raj, your leads are live now\n- lead lab team"}
    lost = {"from_me": True, "by": "", "body": "Yes you can\n- lead lab team"}
    assert rookwatch._who(raj, "Raj Gill").startswith("Faith (")
    assert rookwatch._who(lost, "Michelle Nava", labelled=True).startswith("Faith (")
    assert not rookwatch.by_rook(lost, labelled=True) and not rookwatch.by_rook(lost)
    # Not someone else's text that happens to mention the team.
    assert not rookwatch._who({"from_me": True, "by": "pipeline nudge", "body": "the lead lab team says hi"},
                              "x").startswith("Faith")
    assert "signed \"- lead lab team\" is Faith's" in rookwatch.RULES
