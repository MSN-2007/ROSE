"""Sorting files, meetings, money, study cards, spotted tasks, notices and reporting."""
from __future__ import annotations

import asyncio
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest


# ── Sorting files ────────────────────────────────────────────────────────────

@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "Downloads"
    d.mkdir()
    for name, text in {"scan0001.txt": "TAX INVOICE\nGSTIN 22AAAAA", "doc(3).txt": "Boarding pass PNR X1Y2Z3", "holiday.jpg": "x",
                       "setup.exe": "x", "notes.txt": "hello", "film.crdownload": "x", ".hidden": "x"}.items():
        (d / name).write_text(text)
        os.utime(d / name, (time.time() - 999,) * 2)
    (d / "arriving.zip").write_text("x")   # just written: may still be downloading
    (d / "My project").mkdir()
    return d


def names(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def approve(broker) -> None:
    broker.answer_pending("approve", "test")


def test_plan_moves_nothing_then_apply_and_undo(folder, dispatcher, broker):
    before = names(folder)
    plan = dispatcher.run("sort_files", {"action": "plan", "folder": str(folder)})
    assert dispatcher.last_status == "ok" and names(folder) == before
    assert "Invoices and receipts/" in plan and "Tickets and travel/" in plan
    dispatcher.run("sort_files", {"action": "apply"})
    assert dispatcher.last_status == "pending" and names(folder) == before
    assert "scan0001.txt" in broker.get_pending_approvals()[0]["preview"]["diff"]
    approve(broker)
    assert names(folder) == {"Invoices and receipts/scan0001.txt", "Tickets and travel/doc(3).txt", "Pictures/holiday.jpg",
                             "Installers/setup.exe", "Documents/notes.txt", "film.crdownload", "arriving.zip", ".hidden"}
    dispatcher.run("sort_files", {"action": "undo"})
    approve(broker)
    assert names(folder) == before and {p.name for p in folder.iterdir() if p.is_dir()} == {"My project"}


def test_an_approval_never_runs_a_newer_plan(folder, dispatcher, broker, tmp_path):
    dispatcher.run("sort_files", {"action": "plan", "folder": str(folder)})
    dispatcher.run("sort_files", {"action": "apply"})
    other = tmp_path / "Other"
    other.mkdir()
    (other / "a.jpg").write_text("x")
    os.utime(other / "a.jpg", (1, 1))
    dispatcher.run("sort_files", {"action": "plan", "folder": str(other)})
    approve(broker)
    assert names(other) == {"a.jpg"} and "scan0001.txt" in names(folder)


def test_sorting_never_overwrites(folder):
    from actions.sort_files import sort_files
    (folder / "Pictures").mkdir()
    (folder / "Pictures" / "holiday.jpg").write_text("older photo")
    sort_files({"action": "plan", "folder": str(folder)})
    sort_files({"action": "apply"})
    assert (folder / "Pictures" / "holiday.jpg").read_text() == "older photo" and (folder / "Pictures" / "holiday (2).jpg").exists()


def test_whole_drives_and_home_are_off_limits():
    from actions.sort_files import _root
    for bad in ("home", Path.home().anchor):
        with pytest.raises(ValueError):
            _root(bad)


def test_nothing_to_apply_is_refused_before_it_reaches_the_user(dispatcher, broker):
    assert "failed" in dispatcher.run("sort_files", {"action": "apply"}) and not broker.get_pending_approvals()


# ── Money ────────────────────────────────────────────────────────────────────

EXPORT = """Account Name,Mr Example
Account Number,000012345678901

Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance
01/09/2026,01/09/2026,SALARY SEP ACME,1,,"50,000.00","60,000.00"
05/09/2026,05/09/2026,NETFLIX 123456789012,2,649.00,,"59,351.00"
25/09/2026,25/09/2026,SWIGGY ORDER,3,"1,250.50",,"58,100.50"
05/10/2026,05/10/2026,NETFLIX 123456789013,4,649.00,,"57,451.50"
05/11/2026,05/11/2026,NETFLIX 123456789014,5,649.00,,"56,802.50"
"""


@pytest.fixture
def export(tmp_path):
    def write(text=EXPORT):
        f = tmp_path / "s.csv"
        f.write_text(text, encoding="utf-8")
        return f
    return write


def test_bank_export_with_a_heading_and_two_columns(export):
    from actions.money import money
    out = money({"path": str(export())})
    assert "Money in: 50,000.00. Money out: 3,197.50" in out
    assert "Subscriptions: 1,947.00" in out and "Eating out: 1,250.50" in out
    assert "Netflix: about 649.00" in out and "01 Sep 2026 to 05 Nov 2026" in out
    assert "123456789" not in out and "Mr Example" not in out


def test_signed_amounts_semicolons_and_decimal_commas(export):
    from actions.money import read_statement
    t, unsure = read_statement(export("Date;Payee;Amount\n2026-01-31;Aldi;-1.234,56\n2026-02-01;Refund;10,00\n"))
    assert list(t["amount"]) == [-1234.56, 10.0] and not unsure and t["date"][0].month == 1


def test_american_dates_and_brackets(export):
    from actions.money import read_statement
    t, _ = read_statement(export("Date,Description,Amount\n01/02/2026,Shop,($5.00)\n01/31/2026,Shop,$7\n"))
    assert list(t["amount"]) == [-5.0, 7.0] and set(t["date"].dt.month) == {1}


def test_totals_need_approval_before_they_reach_a_cloud_model(export, dispatcher):
    from memory.config_manager import update_config
    call = {"path": str(export())}
    dispatcher.run("money", call)
    assert dispatcher.last_status == "ok"
    for cloud in ({"mode": "gemini"}, {"mode": "local", "llm_provider": "openai", "llm_url": "https://api.example.com"}):
        update_config(cloud)
        assert "50,000" not in dispatcher.run("money", call) and dispatcher.last_status == "pending"


# ── Study ────────────────────────────────────────────────────────────────────

@pytest.fixture
def cards(monkeypatch, tmp_path):
    import core.ai
    monkeypatch.setattr(core.ai, "generate_text", lambda *a, **k:
                        "**Q:** What do plants take in?\n**A:** Carbon dioxide\n\n2. Q: Where does it happen?\nA: In the\nchloroplast")
    notes = tmp_path / "bio.md"
    notes.write_text("Photosynthesis happens in the chloroplast.")
    from actions.study import make_cards
    assert make_cards("Biology", str(notes)) == ("Biology", 2, True)
    return notes


def test_cards_come_back_later_when_known_and_soon_when_not(cards, monkeypatch):
    import actions.study as study
    card = study.next_card()
    assert card["question"] == "What do plants take in?"
    clock = [time.time()]
    monkeypatch.setattr(study.time, "time", lambda: clock[0])
    waits = []
    for _ in range(4):
        waits.append(study.answer_card(card["id"], "good"))
        clock[0] += waits[-1] * study.DAY
    assert waits == sorted(waits) and waits[0] == 1 and waits[-1] > 10
    assert study.answer_card(card["id"], "again") < 0.01
    assert study.next_card()["question"] == "Where does it happen?"


def test_making_cards_twice_adds_no_copies(cards):
    from actions.study import make_cards
    with pytest.raises(RuntimeError):
        make_cards("Biology", str(cards))


def test_cards_on_a_topic_without_notes_say_where_they_come_from(cards, monkeypatch):
    import core.ai
    from actions import study
    asked = []
    monkeypatch.setattr(study, "_material", lambda topic, path: "")
    monkeypatch.setattr(core.ai, "generate_text", lambda prompt, **k: asked.append(prompt) or "Q: What is a volcano?\nA: An opening in the crust")
    assert "not from your notes" in study.study({"action": "make", "topic": "Volcanoes", "count": 1})
    assert "NOTES" not in asked[0] and {d["deck"] for d in study.decks()} == {"Biology", "Volcanoes"}
    with pytest.raises(ValueError):   # an empty file is a mistake, not a reason to make things up
        study.make_cards("Volcanoes", str(cards))


def test_deleting_cards_through_the_model_needs_approval(cards, dispatcher):
    from actions.study import decks
    dispatcher.run("study", {"action": "remove", "topic": "Biology"})
    assert dispatcher.last_status == "pending" and decks()[0]["cards"] == 2


def test_study_page(cards, local):
    d = local.get("/api/study").json()
    assert d["decks"][0]["due"] == 2
    assert local.post("/api/study/answer", json={"card": d["card"]["id"], "grade": "good"}).json()["days"] == 1
    assert local.post("/api/study/answer", json={"card": 999, "grade": "good"}).status_code == 400
    assert local.delete("/api/study?deck=Biology").json()["ok"] and not local.get("/api/study").json()["decks"]


# ── Spotted tasks ────────────────────────────────────────────────────────────

NOW = datetime(2026, 12, 24, 12, 0)


def test_flight_becomes_a_dated_event():
    from actions.spot_tasks import find
    got = find("Booking confirmed\nPNR: QX12Z\nFlight 6E 2045 DEL - BOM\nDeparture: 14 Jan 2027, 18:35\nSeat 12A", NOW)
    assert got["events"] == [{"title": "Flight 6E2045", "start": "2027-01-14T18:35"}]


@pytest.mark.parametrize("text, start", [
    ("Dentist on 3 January at 9:30 am", "2027-01-03T09:30"), ("Dentist 03/02/2027 4 pm", "2027-02-03T16:00"),
    ("Parents evening\nJanuary 5th, 2027\n6:15 PM", "2027-01-05T18:15"), ("Rent due 2027-01-01", "2027-01-01"),
])
def test_dates_as_people_write_them(text, start):
    from actions.spot_tasks import find
    assert [e["start"] for e in find(text, NOW)["events"]] == [start]


def test_past_dates_versions_and_prices_are_not_events():
    from actions.spot_tasks import find
    assert find("Paid on 3 March 2024. Version 1.2.3. Total 12.50. Call 555-1234. Chapter 4", NOW) == {"events": [], "ingredients": []}


def test_recipe_goes_on_the_list_only_when_asked(dispatcher):
    found = dispatcher.run("spot_tasks", {"action": "find", "text": "Pancakes\n200 g flour\n2 large eggs\n300 ml milk\nMix and fry."})
    assert "3 ingredients" in found and "empty" in dispatcher.run("spot_tasks", {"action": "groceries"})
    dispatcher.run("spot_tasks", {"action": "add_groceries", "text": "200 g flour; 2 large eggs; 200 g flour"})
    dispatcher.run("spot_tasks", {"action": "add_groceries", "text": "2 Large eggs"})
    assert dispatcher.run("spot_tasks", {"action": "groceries"}).count("- ") == 2


def test_calendar_file_is_valid_and_never_replaces_one(tmp_path, monkeypatch):
    import actions.file_controller
    from actions.spot_tasks import calendar_file
    monkeypatch.setattr(actions.file_controller, "_get_documents", lambda: tmp_path)
    a, b = (calendar_file("Lunch, with: Zoë/Max", "2027-01-31T18:30", 90, "Café; 2nd floor") for _ in range(2))
    raw = a.read_bytes()
    assert a != b and b"DTSTART:20270131T183000\r\nDTEND:20270131T200000\r\n" in raw and b"\r\r\n" not in raw
    assert "SUMMARY:Lunch\\, with: Zoë/Max" in raw.decode() and "LOCATION:Café\\; 2nd floor" in raw.decode()


# ── Meetings ─────────────────────────────────────────────────────────────────

class FakeMic:
    def __init__(self, callback):
        self.callback, self.closed = callback, False

    def start(self):
        for _ in range(8):
            self.callback(np.full(4000, 900, dtype="<i2").tobytes(), 4000, None, None)

    def stop(self): ...

    def close(self):
        self.closed = True


@pytest.fixture
def recorder(monkeypatch):
    import core.ai
    import core.meeting
    import core.stt
    r = core.meeting.get_recorder()
    r.mics = []

    def mic(callback):
        r.mics.append(FakeMic(callback))
        return r.mics[-1]
    monkeypatch.setattr(r, "_open", mic)
    monkeypatch.setattr(core.stt, "transcribe", lambda audio, cfg: f"heard {len(audio) / 16000:.0f} seconds")
    monkeypatch.setattr(core.ai, "generate_text", lambda *a, **k: "Summary: we ship on Friday.")
    return r


def test_recording_starts_only_after_approval_and_is_shown(recorder, broker, local):
    import core.meeting
    seen = []
    recorder.on_change = seen.append
    assert local.post("/api/meetings/start", json={"title": "Plan"}).json()["status"] == "pending"
    assert not recorder.recording and not recorder.mics
    approve(broker)
    assert recorder.recording and local.get("/api/overview").json()["meeting"]["recording"] and seen[-1]["recording"]
    res = local.post("/api/meetings/stop", json={}).json()
    assert res["ok"] and "ship on Friday" in res["message"] and recorder.mics[0].closed
    assert not any(s["recording"] for s in seen[1:]) and not seen[-1]["busy"]
    assert not list(core.meeting.FOLDER.glob("*.pcm"))
    note = local.get("/api/meetings").json()["meetings"][0]["name"]
    assert "[00:00] heard 2 seconds" in local.get("/api/meetings/text", params={"name": note}).json()["text"]
    assert local.get("/api/meetings/text", params={"name": "../api_keys"}).status_code == 404
    assert local.delete("/api/meetings", params={"name": note}).json()["ok"] and not local.get("/api/meetings").json()["meetings"]


def test_sound_survives_a_failed_transcription(recorder, monkeypatch):
    import core.meeting
    import core.stt

    def broken(*_):
        raise RuntimeError("no model")
    recorder.start("A")
    monkeypatch.setattr(core.stt, "transcribe", broken)
    with pytest.raises(RuntimeError):
        recorder.finish()
    assert not recorder.busy and not recorder.recording and len(list(core.meeting.FOLDER.glob("*.pcm"))) == 1
    monkeypatch.setattr(core.stt, "transcribe", lambda *a: "found again")
    assert "ship on Friday" in recorder.finish()


def test_rose_does_not_answer_what_people_say_in_a_meeting(recorder, dispatcher):
    from core.local_orchestrator import LocalOrchestrator
    orch = LocalOrchestrator({"tts_engine": "off"}, dispatcher)
    fed = []
    orch._mic.feed = fed.append
    sound = np.zeros((512, 1), dtype=np.float32)
    recorder.start()
    orch._mic_callback(sound, 512, None, None)
    assert not fed
    recorder.halt()
    orch._mic_callback(sound, 512, None, None)
    assert len(fed) == 1


# ── Notices ──────────────────────────────────────────────────────────────────

def test_headlines_wait_and_come_together(monkeypatch):
    import core.notices as n
    clock = [1_000_000.0]
    monkeypatch.setattr(n.time, "time", lambda: clock[0])
    notices = n.Notices()
    for text in ("a", "b", "a"):
        notices.add(text)
    assert notices.take() == ["a", "b"] and notices.take() == []
    notices.add("c")
    clock[0] += 3700
    assert notices.take() == []   # nobody reacted to the last round, so this one waits longer
    clock[0] += 3700
    assert notices.take() == ["c"]
    notices.heard_user()          # a quick reaction
    notices.add("d")
    clock[0] += 3700
    assert n.Notices().take() == ["d"]   # and it survives a restart


def test_quiet_hours_cross_midnight():
    from core.notices import in_quiet_hours
    from memory.config_manager import update_config
    assert not in_quiet_hours(datetime(2026, 1, 1, 3))
    update_config({"quiet_from": "22:00", "quiet_to": "07:00"})
    assert [in_quiet_hours(datetime(2026, 1, 1, h, 30)) for h in (21, 22, 3, 6, 7, 12)] == [False, True, True, True, False, False]


def test_quiet_hours_hold_headlines(monkeypatch):
    import core.notices as n
    notices = n.Notices()
    notices.add("a")
    monkeypatch.setattr(n, "in_quiet_hours", lambda: True)
    assert notices.take() == []
    monkeypatch.setattr(n, "in_quiet_hours", lambda: False)
    assert notices.take() == ["a"]


def test_quiet_hours_are_checked_when_saved(local):
    assert local.post("/api/settings", json={"quiet_from": "25:00"}).status_code == 400
    assert local.post("/api/settings", json={"quiet_from": "22:30", "quiet_to": ""}).status_code == 200


# ── Reporting and handoff ────────────────────────────────────────────────────

def test_report_says_what_ran_where_and_how_long(dispatcher, local):
    from actions.trace_logger import get_trace_logger
    log = get_trace_logger()
    for source, status, seconds in (("user", "done", 2.0), ("user", "failed", 3.0), ("schedule", "done", 60.0)):
        log.finish_run(log.start_run("sum it up", source), status, seconds=seconds)
    jobs = local.get("/api/activity").json()["report"]["jobs"]
    assert [(j["source"], j["requests"], j["failed"], j["seconds"]) for j in jobs] == [("schedule", 1, 0, 60.0), ("user", 2, 1, 5.0)]
    assert "this computer" in jobs[0]["engine"]
    assert "Asked by you" in dispatcher.run("activity_report", {})


def test_a_phone_that_joins_mid_answer_sees_the_chat_and_that_rose_is_working(server, local):
    asyncio.run(server.broadcast({"type": "log", "speaker": "user", "text": "started on the desktop"}))
    asyncio.run(server.broadcast({"type": "thinking", "on": True}))
    with local.websocket_connect("/ws") as ws:
        ws.send_json({"token": server._local_token})
        assert ws.receive_json()["items"][0]["text"] == "started on the desktop"
        assert ws.receive_json() == {"type": "thinking", "on": True}


def test_older_databases_gain_the_new_tables(tmp_path):
    import memory.db as db
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    for n, script in enumerate(db._MIGRATIONS[:3], 1):
        conn.executescript(f"BEGIN;{script};PRAGMA user_version={n};COMMIT;")
    conn.execute("INSERT INTO runs(id, started, source, request, status) VALUES ('a', 1, 'user', 'kept', 'done')")
    conn.commit()
    conn.close()
    new = db.Database(path)
    assert new.one("SELECT request, engine FROM runs")["request"] == "kept" and new.all("SELECT * FROM cards") == []
