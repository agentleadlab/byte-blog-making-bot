""""Chromium failed to render the cover image: [Errno 35] Resource temporarily
unavailable" - the Mac busy for a moment, tried again rather than given up."""

import errno

import pytest

from wilbyte import cover


def test_busy_is_tried_again():
    calls = []

    def work():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("spawn failed") from OSError(errno.EAGAIN, "Resource temporarily unavailable")
        return "done"

    waited = []
    assert cover.retrying(work, sleep=waited.append) == "done"
    assert len(calls) == 3 and waited == [3.0, 10.0]


def test_errno_35_in_words_counts():
    assert cover.transient(Exception("[Errno 35] Resource temporarily unavailable"))
    assert not cover.transient(Exception("Executable doesn't exist at /opt/chrome"))


def test_anything_else_fails_at_once():
    calls = []

    def work():
        calls.append(1)
        raise ValueError("bad page")

    with pytest.raises(ValueError):
        cover.retrying(work, sleep=lambda pause: None)
    assert len(calls) == 1


def test_gives_up_after_the_last_try(monkeypatch, tmp_path):
    def busy(*args):
        raise OSError(errno.EAGAIN, "Resource temporarily unavailable")

    monkeypatch.setattr(cover, "_screenshot_once", busy)
    monkeypatch.setattr(cover.time if hasattr(cover, "time") else __import__("time"), "sleep", lambda pause: None)
    with pytest.raises(cover.CoverError, match="Restarting Ryte"):
        cover._screenshot(tmp_path / "a.html", tmp_path / "a.png", 10, 10)
