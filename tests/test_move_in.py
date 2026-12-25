"""Bringing chats and settings over from another ROSE folder."""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
from pathlib import Path

import pytest

from core import move_in
from memory.db import Database


def make(folder: Path, chats: list[str], name: str) -> Path:
    (folder / "memory").mkdir(parents=True)
    (folder / "config").mkdir()
    (folder / "main.py").write_text("program")
    (folder / "memory" / "db.py").write_text(f"program of {folder.name}")
    (folder / "config" / "api_keys.json").write_text(json.dumps({"user_name": name, "vault": str(folder / "obsidian_vault"), "elsewhere": str(folder.parent)}))
    db = Database(folder / "memory" / "rose.db")
    with db.write() as c:
        for title in chats:
            c.execute("INSERT INTO conversations(started, updated, title) VALUES (1, 2, ?)", (title,))
    db.close()
    return folder


@pytest.fixture
def two(tmp_path, monkeypatch):
    here, old = make(tmp_path / "app", ["new chat"], "Here"), make(tmp_path / "ROSE-old", ["a", "b"], "Old")
    (old / "memory" / "long_term.json").write_text("facts")
    (old / "obsidian_vault").mkdir()
    (old / "obsidian_vault" / "note.md").write_text("note")
    (old / "skills" / "learned" / "x").mkdir(parents=True)
    (old / "skills" / "learned" / "x" / "SKILL.md").write_text("skill")
    monkeypatch.setattr(move_in, "ROOT", here)
    monkeypatch.setattr(move_in, "_result", {})
    monkeypatch.setattr(move_in, "_own_startup", lambda: None)
    return here, old


def titles(folder: Path) -> list[str]:
    with contextlib.closing(sqlite3.connect(folder / "memory" / "rose.db")) as db:   # Windows can't move an open file
        return [r[0] for r in db.execute("SELECT title FROM conversations ORDER BY id")]


def test_everything_comes_over_and_the_rest_is_kept(two):
    here, old = two
    still_open = sqlite3.connect(old / "memory" / "rose.db", isolation_level=None)   # its newest rows are only in the -wal file
    still_open.execute("INSERT INTO conversations(started, updated, title) VALUES (3, 3, 'latest')")
    move_in.ask(str(old))
    assert titles(here) == ["new chat"]   # nothing happens until the next start
    move_in.finish()
    still_open.close()
    assert move_in.last_result()["ok"], move_in.last_result()
    assert titles(here) == ["a", "b", "latest"] == titles(old)
    config = json.loads((here / "config" / "api_keys.json").read_text())
    assert config == {"user_name": "Old", "vault": str(here / "obsidian_vault"), "elsewhere": str(old.parent)}
    assert (here / "memory" / "long_term.json").read_text() == "facts" and (here / "obsidian_vault" / "note.md").exists() and (here / "skills" / "learned" / "x" / "SKILL.md").exists()
    assert (here / "memory" / "db.py").read_text() == "program of app"
    kept = next((here / "backups").glob("before-move-*"))
    assert titles(kept) == ["new chat"] and not list((here / "backups").glob("moving-*"))
    move_in._result = {}
    move_in.finish()   # only once
    assert not move_in.last_result()


@pytest.mark.parametrize("when", ["copying", "swapping"])
def test_a_failure_changes_nothing(two, monkeypatch, when):
    here, old = two
    move_in.ask(str(old))
    if when == "copying":
        monkeypatch.setattr(move_in, "_copy", lambda a, b: (_ for _ in ()).throw(OSError("disk full")))
    else:
        real, calls = os.replace, []

        def replace(a, b):
            calls.append(a)
            if len(calls) == 4:
                raise OSError("in use")
            real(a, b)
        monkeypatch.setattr(move_in.os, "replace", replace)
    move_in.finish()
    assert not move_in.last_result()["ok"] and titles(here) == ["new chat"]
    assert json.loads((here / "config" / "api_keys.json").read_text())["user_name"] == "Here" and not (here / "memory" / "long_term.json").exists()
    assert not (here / move_in.WISH).exists() and not list(here.glob("backups/*"))


def test_only_a_rose_folder_is_accepted(two, tmp_path):
    here, old = two
    for wrong in ("", "relative", str(tmp_path), str(here)):
        with pytest.raises(ValueError):
            move_in.ask(wrong)
    with contextlib.closing(sqlite3.connect(old / "memory" / "rose.db")) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(ValueError, match="newer"):
        move_in.ask(str(old))


def test_copies_are_found(two, monkeypatch):
    here, old = two
    monkeypatch.setattr(move_in.Path, "home", lambda: old.parent)
    found = [f for f in move_in.find_copies() if Path(f["folder"]).parent == old.parent.resolve()]
    assert [(Path(f["folder"]).name, f["chats"]) for f in found] == [("ROSE-old", 2)]


def test_moving_from_the_dashboard(two, server, local):
    _, old = two
    assert local.post("/api/app/move", json={"folder": "nope"}).json()["ok"] is False
    asked = []
    server.set_leave_callback(asked.append)
    assert local.post("/api/app/move", json={"folder": str(old)}).json()["ok"] and asked == [True]
    assert local.get("/api/app/move").json()["result"] == {}
    assert local.post("/api/app/move", json={"folder": str(old)}, headers={"x-forwarded-for": "1.2.3.4"}).status_code == 403
