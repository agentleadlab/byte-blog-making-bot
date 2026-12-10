"""Which copy of the code is actually running.

A bot answering out of a stale checkout is indistinguishable from a fix that
didn't work - the same wrong behaviour, the same clean logs. So RYTE says its
commit out loud, and the question stops being a guess.
"""

from __future__ import annotations

import subprocess

from .config import REPO_ROOT


def code_version() -> str:
    """`8e976d4 Aug 17 14:32` for a checkout, or a plain note when it isn't one."""
    fields = _git("log", "-1", "--format=%h %ad", "--date=format:%b %d %H:%M")
    if not fields:
        # Railway builds without .git, and says which commit it built.
        import os

        built = (os.getenv("RAILWAY_GIT_COMMIT_SHA") or "").strip()
        return f"{built[:7]} (Railway)" if built else "unknown (not a git checkout)"
    return f"{fields}{' +local edits' if _git('status', '--porcelain') else ''}"


def update_waiting() -> str:
    """The one-line summary of a newer commit on the remote, or "".

    Only ever reports a *fast-forward*: local commits or a diverged history
    mean someone is working in this checkout, and pulling out from under them
    would be rude at best.
    """
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    if not branch or branch == "HEAD":
        return ""
    # A network round trip, so it gets longer than the local commands do. A
    # failed fetch is said, not taken for "no news": it read as "Already on
    # the latest" while RYTE sat seven commits behind.
    trouble = fetch_trouble(branch)
    if trouble:
        raise RuntimeError(trouble)
    behind = _git("rev-list", "--count", f"HEAD..origin/{branch}")
    ahead = _git("rev-list", "--count", f"origin/{branch}..HEAD")
    if not behind.isdigit() or int(behind) == 0:
        return ""
    if ahead.isdigit() and int(ahead) > 0:
        return ""
    return _git("log", "-1", "--format=%h %s", f"origin/{branch}")


def head_sha() -> str:
    """The full commit this checkout is on, or ""."""
    return _git("rev-parse", "HEAD")


def changes_between(old: str, new: str = "HEAD", *, most: int = 200) -> list[dict] | None:
    """The commits from `old` to `new`, oldest first: [{short, subject, session}].
    Merge commits are left out - each change underneath is listed on its own.
    None when `old` isn't in this checkout's history (a rewritten branch)."""
    try:
        known = subprocess.run(["git", "-C", str(REPO_ROOT), "cat-file", "-e", f"{old}^{{commit}}"],
                               capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        known = False
    if not old or not known:
        return None
    raw = _git("log", "--no-merges", "--reverse", f"-{most}", "--format=%h%x1f%s%x1f%b%x1e", f"{old}..{new}")
    out = []
    for one in raw.split("\x1e"):
        parts = one.strip().split("\x1f")
        if len(parts) < 2 or not parts[0]:
            continue
        body = parts[2] if len(parts) > 2 else ""
        import re

        session = re.search(r"https://claude\.ai/code/session_[A-Za-z0-9]+", body)
        out.append({"short": parts[0], "subject": parts[1].strip(), "session": session.group(0) if session else ""})
    return out


def stuck() -> str:
    """Why there's newer code on GitHub this copy won't take by itself, or "".
    `update_waiting` says nothing when this checkout has commits of its own -
    which is right, it mustn't pull over someone's work - but then nobody knew."""
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    if not branch or branch == "HEAD":
        return ""
    behind = _git("rev-list", "--count", f"HEAD..origin/{branch}")
    ahead = _git("rev-list", "--count", f"origin/{branch}..HEAD")
    if behind.isdigit() and int(behind) > 0 and ahead.isdigit() and int(ahead) > 0:
        return (f"there are {behind} new change(s) on GitHub, but my copy on the Mac has {ahead} change(s) of its "
                f"own that aren't on GitHub, so I won't pull over them")
    return ""


def _icloud_copies() -> list:
    """iCloud's "<name> 2" copies inside .git, removed - the folder on a
    synced Desktop made "refs/heads/<branch> 2", and every fetch failed on it.
    Git never puts a space in its own names, so these are only iCloud's."""
    import re
    from pathlib import Path

    gone = []
    root = Path(REPO_ROOT) / ".git"
    if not root.is_dir():
        return gone
    for one in root.rglob("* *"):
        if re.search(r" [2-9]$", one.name) and one.is_file():
            try:
                one.unlink()
                gone.append(str(one.relative_to(REPO_ROOT)))
            except OSError:
                pass
    return gone


def fetch_trouble(branch: str) -> str:
    """"" when `git fetch origin <branch>` works, else what went wrong."""
    _icloud_copies()
    try:
        result = subprocess.run(["git", "-C", str(REPO_ROOT), "fetch", "--quiet", "origin", branch],
                                capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return "GitHub didn't answer in 30 seconds"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"couldn't run git: {exc}"
    if result.returncode == 0:
        return ""
    said = " ".join((result.stderr or result.stdout or "").split())
    return f"couldn't fetch from GitHub ({branch}): {said[:300] or f'git exited {result.returncode}'}"


def where_from() -> str:
    """`origin/main` - where updates come from, to say with the version."""
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    return f"origin/{branch}" if branch and branch != "HEAD" else ""


def _git(*args: str, check: bool = True, timeout: float = 5) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(REPO_ROOT), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if result.returncode != 0:
        return "" if check else "ok"
    return result.stdout.strip() or ("" if check else "ok")
