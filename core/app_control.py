"""
core/app_control.py — start again, update, put a shortcut on the desktop, and run only once.
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RESTARTED = "ROSE_RESTARTED"
WINDOWS = platform.system() == "Windows"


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
                              timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except FileNotFoundError:
        raise RuntimeError("Git isn't installed, so ROSE can't update itself.") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError("GitHub didn't answer in time. Try again later.") from None
    if done.returncode:
        raise RuntimeError((done.stderr.strip().splitlines() or ["git failed"])[-1][:300])
    return done.stdout.strip()


def check_update() -> dict[str, Any]:
    """What is new on GitHub. Changes nothing except git's own copy of what is there."""
    if not (ROOT / ".git").exists():
        raise RuntimeError("This copy of ROSE wasn't made with git, so it can't update itself.")
    if (branch := _git("rev-parse", "--abbrev-ref", "HEAD")) != "main":
        raise RuntimeError(f"This copy is on the branch {branch}. Updates are for main.")
    _git("fetch", "--quiet", "origin", "main")
    news = _git("log", "--format=%s", "HEAD..origin/main").splitlines()
    return {"news": news[:20], "count": len(news)}


def update() -> str:
    """Take over what is new and the packages it needs. Never touches changes made on this computer."""
    from core import extras
    found = check_update()
    if not found["count"]:
        return "ROSE is up to date."
    if _git("status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("Files of ROSE were changed on this computer, so nothing was updated. Commit or undo those changes first.")
    if int(_git("rev-list", "--count", "origin/main..HEAD")):
        raise RuntimeError("This copy has commits that aren't on GitHub, so nothing was updated. Push them first.")
    changed = _git("diff", "--name-only", "HEAD", "origin/main").splitlines()
    _git("merge", "--quiet", "--ff-only", "origin/main")
    if "requirements.txt" in changed:
        extras.pip_install(sys.executable, ROOT / "requirements.txt")
    for name in extras.EXTRAS:
        if f"requirements/{name}.txt" in changed and extras.have(name):
            extras.pip_install(sys.executable, ROOT / "requirements" / f"{name}.txt")
    return f"Updated with {found['count']} change{'' if found['count'] == 1 else 's'}. Start ROSE again to use {'it' if found['count'] == 1 else 'them'}."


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
