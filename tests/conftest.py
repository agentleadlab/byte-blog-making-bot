import pytest

from wilbyte.config import load_config
from wilbyte.models import CopyPackage, Headline


@pytest.fixture(autouse=True)
def _said_nothing_yet(tmp_path, monkeypatch):
    """Each test starts having said nothing, and writes nowhere real."""
    from wilbyte import hub
    monkeypatch.setattr(hub, "SEEN_PATH", tmp_path / "hub-checked.json")
    monkeypatch.setattr(hub, "CHANNEL_PATH", tmp_path / "hub-channel.json")
    from wilbyte import setupcheck
    monkeypatch.setattr(setupcheck, "SAID_PATH", tmp_path / "setup-said.json")
    monkeypatch.setattr(setupcheck, "READ_PATH", tmp_path / "setup-read.json")
    from wilbyte import teamtasks
    monkeypatch.setattr(teamtasks, "PATH", tmp_path / "team-tasks.json")
    monkeypatch.setattr(teamtasks, "SAID_PATH", tmp_path / "team-tasks-evening.txt")
    from wilbyte import ordercards
    monkeypatch.setattr(ordercards, "PATH", tmp_path / "order-cards.json")
    monkeypatch.setattr(ordercards, "TEMPLATES_PATH", tmp_path / "order-templates.json")
    monkeypatch.setattr(ordercards, "GAVELLERS_PATH", tmp_path / "order-gavellers.json")
    from wilbyte import alive, alreadysaid, delivery, paidsetup, mentionseen, pandadoc, payra, payraapi, keeplist, prefs, quietauto, quietrun, ringtexts, tagreads, usage, watchedseen

    monkeypatch.setattr(alreadysaid, "SAID_PATH", tmp_path / "already-said.json")
    # Payra's requests are spaced a second apart for real; not in tests.
    monkeypatch.setattr(payraapi, "PACE_SECONDS", 0.0)
    # And read nothing yet. A reading kept by one test and reused by the next
    # would make the second pass or fail on the order they ran in.
    monkeypatch.setattr(tagreads, "READS_PATH", tmp_path / "tag-reads.json")
    # Nor any agent's texts, which are real people's words.
    monkeypatch.setattr(ringtexts, "TEXTS_PATH", tmp_path / "ring-texts.json")
    # Nor a quiet run half done, which a real start would offer to carry on.
    monkeypatch.setattr(quietrun, "RUN_PATH", tmp_path / "quiet-run.json")
    # Nor the automatic run's switch, or which channels it left for a person.
    monkeypatch.setattr(quietauto, "AUTO_PATH", tmp_path / "quiet-auto.json")
    monkeypatch.setattr(keeplist, "KEEP_PATH", tmp_path / "quiet-keep.json")
    from wilbyte import failedwatch
    monkeypatch.setattr(failedwatch, "WARNED_PATH", tmp_path / "failed-payments.json")
    # The states logic stays tested; Ryte runs with it off (rookqc.CHECK_STATES).
    from wilbyte import rookqc as _rookqc
    monkeypatch.setattr(_rookqc, "CHECK_STATES", True)
    # Building a rebuttal as an alert lands is tested on its own; elsewhere a
    # chargeback alert is only flagged.
    from wilbyte.bot import client as _client
    monkeypatch.setattr(_client, "CHARGEBACK_AUTO", False)
    # Nor tags anyone blacklisted in GHL on its own; tests that want it switch it on.
    monkeypatch.setattr(_client, "DISPUTE_BLACKLIST_AUTO", False)
    monkeypatch.setattr(_client, "DISPUTE_TELL_TEAM", False)
    monkeypatch.setattr(_client, "_TOLD_PATH", tmp_path / "disputes-told.json")
    monkeypatch.setattr(_client, "_BUILT_PATH", tmp_path / "rebuttals-built.json")
    # Update notices: off in tests, which switch them on, and never the real marker.
    monkeypatch.setattr(_client, "UPDATE_NOTICES", False)
    monkeypatch.setattr(_client, "_ANNOUNCED_PATH", tmp_path / "announced-version")
    monkeypatch.setattr(_client, "_TROUBLE_PATH", tmp_path / "update-trouble")
    from wilbyte import rookwatch as _rookwatch
    monkeypatch.setattr(_rookwatch, "PATH", tmp_path / "rook-checks.json")
    from wilbyte import saleprices as _saleprices
    monkeypatch.setattr(_saleprices, "PATH", tmp_path / "sale-prices.json")
    from wilbyte import lessons as _lessons
    monkeypatch.setattr(_lessons, "LESSONS_PATH", tmp_path / "lessons.json")
    from wilbyte import sheetsdown as _sheetsdown
    _sheetsdown.reset()
    from wilbyte import stalls as _stalls
    monkeypatch.setattr(_stalls, "STALLS_PATH", tmp_path / "hub-stalls.json")
    from wilbyte.bot import client as _client
    # Nor a clear-out kept and checked, nor the one-time "ayoko nga".
    monkeypatch.setattr(_client, "_kept_and_checked_path", lambda: tmp_path / "clearout-kept.json")
    monkeypatch.setattr(_client, "_ayoko_nga_path", lambda: tmp_path / "ayoko-nga.json")
    monkeypatch.setattr(_client, "_spark_unread_path", lambda: tmp_path / "spark-unread.json")
    from wilbyte.bot import jobs as _jobs
    monkeypatch.setattr(_jobs, "TAG_CHECKS_PATH", tmp_path / "tag-checks.json")
    monkeypatch.setattr(_jobs, "AGED_OK_PATH", tmp_path / "aged-lines-ok.json")
    monkeypatch.setattr(_jobs, "UPDATE_TICKS_PATH", tmp_path / "update-ticks.json")
    from wilbyte import agedqc
    monkeypatch.setattr(agedqc, "PATH", tmp_path / "aged-qc.json")
    from wilbyte import rookqc
    monkeypatch.setattr(rookqc, "PATH", tmp_path / "rook-qc.json")
    monkeypatch.setattr(delivery, "SEEN_PATH", tmp_path / "delivery-flagged.json")
    monkeypatch.setattr(paidsetup, "SEEN_PATH", tmp_path / "paid-not-set-up.json")
    monkeypatch.setattr(alive, "ALIVE_PATH", tmp_path / "alive.json")
    # Nor anybody's payments.
    monkeypatch.setattr(payra, "PAYRA_PATH", tmp_path / "payra-payments.json")
    monkeypatch.setattr(payraapi, "API_PATH", tmp_path / "payra-api.json")
    monkeypatch.setattr(usage, "USAGE_PATH", tmp_path / "usage.json")
    # Nor switch anything of the real RYTE's - the responder off, say.
    monkeypatch.setattr(prefs, "PREFS_PATH", tmp_path / "preferences.json")
    monkeypatch.setattr(watchedseen, "SEEN_PATH", tmp_path / "watched-seen.json")
    monkeypatch.setattr(mentionseen, "SEEN_PATH", tmp_path / "mentions-seen.json")
    monkeypatch.setattr(pandadoc, "CONTRACTS_PATH", tmp_path / "pandadoc-contracts.json")
    # And no real waiting between PandaDoc reads.
    monkeypatch.setattr(pandadoc, "DETAILS_PAUSE", 0)
    monkeypatch.setattr(pandadoc, "RATE_PAUSES", (0, 0, 0))
    # Nor a card read by another test, kept as if it were this one's.
    from wilbyte.bot import jobs

    monkeypatch.setattr(jobs, "_CARD_READS", {})
    monkeypatch.setattr(jobs, "_BOARD_READ", {})
    monkeypatch.setattr(jobs, "_LAUNCH_READS", {})


@pytest.fixture
def config():
    # load_env=False so a developer's real .env never leaks into a test run.
    return load_config(load_env=False)


@pytest.fixture
def copy_package():
    """Modelled on the real output shown in the walkthrough video."""
    return CopyPackage(
        article_h1="The Lead Progression Roadmap: Aged to Fresh to Premium",
        article_html=(
            "<h1>The Lead Progression Roadmap: Aged to Fresh to Premium</h1>"
            "<p>Most agents never move up a lead tier.</p>"
            "<h2>Stage 1: Aged Leads</h2><p>Aged leads exist for one reason: cheap reps.</p>"
        ),
        headline_options=[
            Headline("The Lead Progression Roadmap: Aged to Fresh to Premium"),
            Headline("Aged, Fresh, Premium: The Roadmap to $40K Months"),
            Headline("Why Most Agents Never Move Up a Lead Tier (And Stay Stuck)"),
        ],
        meta_title="Insurance Lead Progression: Aged to Fresh to Premium",
        meta_description=(
            "Aged leads buy skill. Fresh leads buy speed. Premium leads buy time. "
            "See the three-stage lead progression that moves agents from beginner to $40K months."
        ),
        url_slug="insurance-lead-progression-roadmap",
    )


@pytest.fixture(autouse=True)
def _shipped_words_only():
    """Every test reads the shipped vocabulary unless it says otherwise.

    The learned words live in module state so a lead type can be read without
    twenty call sites knowing the vocabulary is extensible — which means one
    test teaching a word would otherwise change what the next one reads.
    """
    from wilbyte import agents

    agents.taught({})
    yield
    agents.taught({})


@pytest.fixture(autouse=True)
def _payra_read_afresh():
    """No test sees another's Payra read, or its throttling."""
    from wilbyte.bot import jobs

    from wilbyte.bot import client

    jobs._PAYRA_RECENT.clear()
    client._LEAD_REQUESTS[:] = [0.0, []]
    client._LEAD_TROUBLE[0] = ""
    client._LEAD_READING[0] = None
    client._LEAD_THREADS.clear()
    client._LEAD_POSTS.clear()
    yield
    jobs._PAYRA_RECENT.clear()
    client._LEAD_REQUESTS[:] = [0.0, []]
    client._LEAD_TROUBLE[0] = ""


@pytest.fixture(autouse=True)
def _midday_on_the_board(monkeypatch):
    """Midday on the board's clock, so a test run after 8 PM doesn't put its
    "add to trello" on tomorrow's card."""
    from wilbyte.bot import client

    monkeypatch.setattr(client, "_board_hour", lambda config: 12)


@pytest.fixture(autouse=True)
def _team_in_every_day(tmp_path, monkeypatch):
    """No days out unless a test says so, and none written anywhere real."""
    from wilbyte import dailyops

    monkeypatch.setattr(dailyops, "_off_path", lambda: tmp_path / "team-off.json")


@pytest.fixture(autouse=True)
def _rook_nova_read_afresh(tmp_path, monkeypatch):
    """No #rook-nova held over from another test."""
    from wilbyte.bot import client

    monkeypatch.setattr(client, "_RN", {"at": 0.0, "since": None, "messages": [], "threads": None, "inside": {},
                                        "hold": 0})
    monkeypatch.setattr(client, "_SHEETS_READ", {})
    monkeypatch.setattr(client, "_ROOKQC", {"at": 0.0, "since": None, "messages": [], "threads": None,
                                            "inside": {}, "hold": 0})
    # No board read for a card made by hand, unless a test gives one.
    monkeypatch.setattr(client, "_BOARD_CARDS", [float("inf"), []])
    monkeypatch.setattr(client, "_LAUNCHING", {"at": 0.0, "since": None, "messages": [], "threads": None,
                                               "inside": {}, "hold": 0})
    from wilbyte import paycards

    monkeypatch.setattr(paycards, "PATH", tmp_path / "payment-cards.json")
    from wilbyte import ledger

    monkeypatch.setattr(ledger, "SAID_PATH", tmp_path / "ledger-said.json")
    monkeypatch.setattr(ledger, "CLEARED_PATH", tmp_path / "ledger-cleared.json")
    monkeypatch.setattr(client, "_ASKED_TIMES", [])
    # Asking held back for a second check is tested on its own.
    from datetime import timedelta as _td

    monkeypatch.setattr(client, "SETUP_QC_CONFIRM", _td(0))
    monkeypatch.setattr(client, "_ESCALATED_TIMES", [])
    monkeypatch.setattr(client, "_CARD_LOCKS", {})
