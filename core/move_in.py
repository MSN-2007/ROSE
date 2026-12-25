"""
core/move_in.py — bring chats, memory and settings over from another ROSE folder.

The dashboard only notes the wish. The copying is done by finish() at the next start, before
anything opens the database. Everything is copied to one side first, then swapped in, and what
was here before is kept in backups/. The other folder is only read.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WISH = Path("memory") / "move_in.json"
# Folders and files that hold personal data. In memory/ it is everything except the program.
_PLACES = ("config/api_keys.json", "config/certs", "obsidian_vault", "skills/learned", "skills/skills_state.json", "uploads", "sandboxes")
_NOT_DATA = {"move_in.json", "__pycache__", ".gitkeep"}
_result: dict[str, Any] = {}


def last_result() -> dict[str, Any]:
    """What finish() did when ROSE started, for the dashboard. Empty when there was nothing to do."""
    return _result


def is_rose(folder: Path) -> bool:
    return (folder / "main.py").is_file() and (folder / "memory" / "db.py").is_file()


def _describe(folder: Path) -> dict[str, Any] | None:
    """The folder and its number of chats, or None when it holds no database that can be read."""
    file = folder / "memory" / "rose.db"
    if not file.is_file():
        return None
    try:
        with contextlib.closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, timeout=5)) as db:
            chats, used = db.execute("SELECT COUNT(*), MAX(updated) FROM conversations").fetchone()
    except sqlite3.Error:
        return None
    return {"folder": str(folder), "chats": chats, "used": used or 0}


def find_copies() -> list[dict[str, Any]]:
    """Other ROSE folders in the usual places, the last used first."""
    home = Path.home()
    places = [home, *(home / n for n in ("Desktop", "Documents", "Downloads", "OneDrive/Desktop", "OneDrive/Documents", "Projects", "GitHub", "Documents/GitHub", "source/repos")),
              Path(os.environ.get("LOCALAPPDATA") or home) / "Programs", Path(home.anchor)]
    found: dict[Path, dict[str, Any]] = {}
    for place in places:
        try:
            children = [c for c in place.iterdir() if c.name.lower().startswith("rose") and c.is_dir()]
        except OSError:
            continue
        for folder in children:
            folder = folder.resolve()
            if folder != ROOT and folder not in found and is_rose(folder) and (about := _describe(folder)):
                found[folder] = about
    return sorted(found.values(), key=lambda a: -a["used"])


def ask(folder: str) -> None:
    """Note that `folder` should be moved in at the next start."""
    text = folder.strip().strip('"')
    source = Path(text).expanduser()
    if not text or not source.is_absolute() or not is_rose(source):
        raise ValueError("That isn't a ROSE folder. Choose the one that holds main.py.")
    source = source.resolve()
    if source == ROOT:
        raise ValueError("That is the ROSE you are using now.")
    if not _describe(source):
        raise ValueError("That ROSE has no chats that can be read.")
    from memory.db import _MIGRATIONS
    with contextlib.closing(sqlite3.connect(f"{(source / 'memory' / 'rose.db').as_uri()}?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] > len(_MIGRATIONS):
            raise ValueError("That ROSE is newer than this one. Update this one first.")
    size = sum(f.stat().st_size for place in _data(source) for f in ([place] if place.is_file() else place.rglob("*")) if f.is_file())
    if shutil.disk_usage(ROOT).free < size + 500_000_000:
        raise ValueError(f"There isn't enough free space. It needs {size / 1e9 + 0.5:.1f} GB.")
    (ROOT / WISH).write_text(json.dumps({"from": str(source)}), encoding="utf-8")


def _data(folder: Path) -> list[Path]:
    memory = [p for p in sorted((folder / "memory").iterdir())
              if p.name not in _NOT_DATA and p.suffix not in (".py", ".tmp") and not p.name.endswith(("-wal", "-shm"))]
    return memory + [folder / p for p in _PLACES if (folder / p).exists()]


def finish() -> None:
    """Do what ask() noted. A failure leaves everything here as it was."""
    global _result
    wish = ROOT / WISH
    if not wish.exists():
        return
    try:
        source = Path(json.loads(wish.read_text(encoding="utf-8"))["from"])
    except (OSError, ValueError, KeyError):
        source = Path("-")
    wish.unlink(missing_ok=True)   # tried once; a failure must not stop every start
    now = time.strftime("%Y-%m-%d-%H%M%S")
    stage, kept = ROOT / "backups" / f"moving-{now}", ROOT / "backups" / f"before-move-{now}"
    try:
        if not is_rose(source):
            raise RuntimeError("the other folder is gone")
        names = [p.relative_to(source) for p in _data(source)]
        for name in names:
            _copy(source / name, stage / name)
        _repoint(stage / "config" / "api_keys.json", source)
        _swap(names, stage, kept)
        _result = {"ok": True, "message": f"Your chats, memory and settings came over from {source}. What was here before is in {kept}." if kept.exists()
                   else f"Your chats, memory and settings came over from {source}."}
        _own_startup()
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as e:
        _result = {"ok": False, "message": f"Nothing was brought over: {e}. Everything here is as it was."}
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(f"[Move] {_result['message']}")


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target)
    elif source.suffix == ".db":   # includes what is still in the -wal file, and stays whole if it is in use
        with contextlib.closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as old, contextlib.closing(sqlite3.connect(target)) as new:
            old.backup(new)
            if new.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError(f"{source.name} is damaged")
        os.chmod(target, 0o600)
    else:
        shutil.copy2(source, target)


def _repoint(config: Path, source: Path) -> None:
    """Settings that name a place inside the old folder, such as the vault, now name it here."""
    if not config.exists():
        return

    def fix(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: fix(v) for k, v in value.items()}
        if isinstance(value, list):
            return [fix(v) for v in value]
        if isinstance(value, str) and Path(value).is_absolute() and Path(value).is_relative_to(source):
            inside = Path(value).relative_to(source)
            return str(ROOT / inside) if any(inside.is_relative_to(p) for p in ("memory", *_PLACES)) else value
        return value
    config.write_text(json.dumps(fix(json.loads(config.read_text(encoding="utf-8"))), indent=4, ensure_ascii=False), encoding="utf-8")


def _swap(names: list[Path], stage: Path, kept: Path) -> None:
    """Put the copies in place and what they replace in `kept`. Undoes itself when a step fails."""
    old = [n.with_name(n.name + end) for n in names for end in (("", "-wal", "-shm") if n.suffix == ".db" else ("",))]
    done: list[tuple[Path, Path]] = []
    try:
        for pairs in ([(ROOT / n, kept / n) for n in old], [(stage / n, ROOT / n) for n in names]):
            for a, b in pairs:
                if a.exists():
                    b.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(a, b)
                    done.append((a, b))
    except OSError:
        for a, b in reversed(done):
            os.replace(b, a)
        shutil.rmtree(kept, ignore_errors=True)
        raise


def _own_startup() -> None:
    """If the old copy started with the computer, this one does now."""
    try:
        from actions.startup_manager import get_startup_manager
        if (startup := get_startup_manager()).is_autostart_enabled():
            startup.enable_autostart()
    except Exception as e:   # the data is here already
        print(f"[Move] Starting with this computer wasn't changed: {e}")
