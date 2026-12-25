"""
core/app_control.py — start again, update, put a shortcut on the desktop, and run only once.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RESTARTED = "ROSE_RESTARTED"
WINDOWS = platform.system() == "Windows"
INSTALLED = "installed.json"   # written by packaging/build.py: the commit and the files of an installed copy
NOT_SHIPPED = (".git", "docs/", "evals/", "mobile/", "packaging/", "tests/", "training/")
GITHUB = "MSN-2007/ROSE"


def already_running(port: int = 8000) -> bool:
    """True when another ROSE answers on this computer. After a restart the old one is given time to leave."""
    end = time.monotonic() + (15 if os.environ.pop(RESTARTED, "") else 0)
    while True:
        try:
            # without the system's proxy, which can't reach this computer
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/", timeout=3) as r:
                running = b'name="rose-token"' in r.read(4000)
        except (OSError, ValueError):
            running = False
        if not running or time.monotonic() >= end:
            return running
        time.sleep(0.3)


def start_again() -> None:
    """Start a new ROSE the way this one was started. The caller ends this one."""
    subprocess.Popen([sys.executable, str(ROOT / "main.py"), *sys.argv[1:]], cwd=ROOT, stdin=subprocess.DEVNULL,
                     env={**os.environ, RESTARTED: "1"}, start_new_session=not WINDOWS)


# ── Updates ──────────────────────────────────────────────────────────────────

def _git(*args: str, timeout: int = 60) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                              creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
    except FileNotFoundError:
        raise RuntimeError("Git isn't installed, so ROSE can't update itself.") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError("GitHub didn't answer in time. Try again later.") from None
    if done.returncode:
        raise RuntimeError((done.stderr.strip().splitlines() or ["git failed"])[-1][:300])
    return done.stdout.strip()


def check_update() -> dict[str, Any]:
    """What is new on GitHub. Changes nothing except git's own copy of what is there."""
    if (ROOT / INSTALLED).exists():
        return _check_installed()
    if not (ROOT / ".git").exists():
        raise RuntimeError("This copy of ROSE came from neither git nor the installer, so it can't update itself.")
    if (branch := _git("rev-parse", "--abbrev-ref", "HEAD")) != "main":
        raise RuntimeError(f"This copy is on the branch {branch}. Updates are for main.")
    _git("fetch", "--quiet", "origin", "main")
    news = _git("log", "--format=%s", "HEAD..origin/main").splitlines()
    return {"news": news[:20], "count": len(news)}


def look_for_update() -> str:
    """The daily look. Keeps what it found for the dashboard, and returns a sentence for a version not mentioned yet."""
    return remember(check_update())


def remember(found: dict[str, Any]) -> str:
    from memory.db import keep_note, read_note
    version, before = found.get("version", ""), read_note("update", {})
    keep_note("update", {"count": found["count"], "version": version})
    if not found["count"] or not version or before.get("version") == version and before.get("count"):
        return ""
    return f"ROSE {version} is available. It can be installed in Settings, under ROSE itself."


def update() -> str:
    """Take over what is new and the packages it needs. Never touches changes made on this computer."""
    found = check_update()
    if not found["count"]:
        return "ROSE is up to date."
    if "commit" in found:
        changed = _update_files(found["commit"])
        return _after_update(changed, found["count"])
    if _git("status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("Files of ROSE were changed on this computer, so nothing was updated. Commit or undo those changes first.")
    if int(_git("rev-list", "--count", "origin/main..HEAD")):
        raise RuntimeError("This copy has commits that aren't on GitHub, so nothing was updated. Push them first.")
    changed = _git("diff", "--name-only", "HEAD", "origin/main").splitlines()
    _git("merge", "--quiet", "--ff-only", "origin/main")
    return _after_update(changed, found["count"])


def _after_update(changed: list[str], count: int) -> str:
    """Install the packages the new version needs."""
    from core import extras
    from memory.db import keep_note
    keep_note("update", {})
    if "requirements.txt" in changed:
        extras.pip_install(sys.executable, ROOT / "requirements.txt")
    for name in extras.EXTRAS:
        if f"requirements/{name}.txt" in changed and extras.have(name):
            extras.pip_install(sys.executable, ROOT / "requirements" / f"{name}.txt")
    return f"Updated with {count} change{'' if count == 1 else 's'}. Start ROSE again to use {'it' if count == 1 else 'them'}."


# An installed copy has no git. It asks GitHub what changed and takes the files from there.

def fingerprint(file: Path) -> str:
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _download(url: str, timeout: int = 60) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read()
    except (OSError, ValueError) as e:
        raise RuntimeError(f"GitHub can't be reached right now ({e}). Try again later.") from None


def _check_installed() -> dict[str, Any]:
    """Installed copies move from one published version to the next, not to every change on main."""
    have = json.loads((ROOT / INSTALLED).read_text(encoding="utf-8"))["commit"]
    version = json.loads(_download(f"https://api.github.com/repos/{GITHUB}/releases/latest"))["tag_name"]
    new = json.loads(_download(f"https://api.github.com/repos/{GITHUB}/compare/{have}...{version}"))
    news = [c["commit"]["message"].splitlines()[0] for c in reversed(new["commits"])]
    return {"news": news[:20], "count": new["ahead_by"], "version": version.removeprefix("v"), "commit": new["commits"][-1]["sha"] if new["commits"] else have}


def _update_files(commit: str) -> list[str]:
    """Replace ROSE's own files with those of `commit`. Returns the names that changed."""
    old: dict[str, str] = json.loads((ROOT / INSTALLED).read_text(encoding="utf-8"))["files"]
    if mine := [n for n, was in old.items() if (ROOT / n).exists() and fingerprint(ROOT / n) != was]:
        raise RuntimeError(f"Files of ROSE were changed on this computer ({', '.join(mine[:3])}), so nothing was updated. Installing ROSE again puts them back.")
    new: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(_download(f"https://codeload.github.com/{GITHUB}/zip/{commit}", 300))) as z:
        for item in z.infolist():
            name = item.filename.partition("/")[2]   # inside a folder named after the commit
            if not name or item.is_dir() or name.startswith(NOT_SHIPPED):
                continue
            if not (ROOT / name).resolve().is_relative_to(ROOT.resolve()):
                raise RuntimeError("The download holds a file outside ROSE's folder, so nothing was updated.")
            new[name] = z.read(item)
    if "main.py" not in new:
        raise RuntimeError("The download isn't complete, so nothing was updated. Try again.")
    # A file that isn't ours but is in the way was made on this computer
    if taken := [n for n in new if n not in old and (ROOT / n).exists()]:
        raise RuntimeError(f"{taken[0]} already exists on this computer, so nothing was updated. Rename it first.")
    prints = {n: hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() for n, data in new.items()}
    changed = [n for n in new if prints[n] != old.get(n)]
    for name in changed:
        (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
        part = ROOT / f"{name}.new"
        part.write_bytes(new[name])
        os.replace(part, ROOT / name)
    for name in old.keys() - new.keys():
        (ROOT / name).unlink(missing_ok=True)
    (ROOT / INSTALLED).write_text(json.dumps({"commit": commit, "files": prints}), encoding="utf-8")
    return changed


# ── Shortcut ─────────────────────────────────────────────────────────────────

def make_shortcut(folder: Path | None = None) -> Path:
    """A ROSE icon on the Windows desktop. It opens without a console window."""
    if not WINDOWS:
        raise RuntimeError("Shortcuts are only made on Windows.")
    import pythoncom
    pythoncom.CoInitialize()   # this may run on a worker thread
    try:
        return _write_shortcut(folder)
    finally:
        pythoncom.CoUninitialize()


def _write_shortcut(folder: Path | None) -> Path:
    """A function of its own, so its COM objects are gone before CoUninitialize. Otherwise Python can crash."""
    from win32com.client import Dispatch
    shell = Dispatch("WScript.Shell")
    path = Path(folder or shell.SpecialFolders("Desktop")) / "ROSE.lnk"
    quiet = Path(sys.executable).with_name("pythonw.exe")
    link = shell.CreateShortCut(str(path))
    link.TargetPath = str(quiet if quiet.exists() else sys.executable)
    link.Arguments = f'"{ROOT / "main.py"}"'
    link.WorkingDirectory = str(ROOT)
    link.Description = "ROSE, your assistant"
    link.IconLocation = str(ROOT / "config" / "rose.ico")
    link.save()
    return path
