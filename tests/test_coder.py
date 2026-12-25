"""Coding tools: the workspace boundary, approvals, and a task that carries on after one."""
import os

import pytest

from actions import coder


@pytest.fixture
def ws(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / "app.py").write_text("def add(a, b):\n    return a - b\n")
    coder.set_workspace(str(folder))
    return folder


def approve(broker):
    pending = broker.get_pending_approvals()
    assert len(pending) == 1
    return pending[0], broker.approve_action(pending[0]["id"], "test")


def test_reading_needs_no_approval(ws, dispatcher):
    assert "app.py" in dispatcher.run("list_code")
    assert "return a - b" in dispatcher.run("read_code", {"path": "app.py"})
    assert "app.py:2" in dispatcher.run("search_code", {"query": "a - b"})


def test_new_file_is_written_but_overwriting_waits(ws, dispatcher, broker):
    dispatcher.run("write_code", {"path": "pkg/new.py", "content": "x = 1"})
    assert (ws / "pkg/new.py").read_text() == "x = 1\n"
    assert "NOT DONE YET" in dispatcher.run("write_code", {"path": "app.py", "content": "gone"})
    assert "def add" in (ws / "app.py").read_text()


def test_edit_shows_a_diff_and_waits(ws, dispatcher, broker):
    assert "NOT DONE YET" in dispatcher.run("edit_code", {"path": "app.py", "old": "a - b", "new": "a + b"})
    assert "a - b" in (ws / "app.py").read_text()
    entry, _ = approve(broker)
    assert "-    return a - b" in entry["preview"]["diff"]
    assert "+    return a + b" in entry["preview"]["diff"]
    assert "a + b" in (ws / "app.py").read_text()


def test_impossible_edit_never_reaches_the_user(ws, dispatcher, broker):
    assert "was not found" in dispatcher.run("edit_code", {"path": "app.py", "old": "nope", "new": "x"})
    assert not broker.get_pending_approvals()


def test_edit_keeps_windows_line_endings(ws, dispatcher, broker):
    (ws / "w.txt").write_bytes(b"one\r\ntwo\r\n")
    dispatcher.run("edit_code", {"path": "w.txt", "old": "two\n", "new": "three\n"})
    approve(broker)
    assert (ws / "w.txt").read_bytes() == b"one\r\nthree\r\n"


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell syntax")
def test_command_waits_then_runs_in_the_workspace(ws, dispatcher, broker):
    assert "NOT DONE YET" in dispatcher.run("run_command", {"command": "echo hi > made.txt; pwd; exit 3"})
    assert not (ws / "made.txt").exists()
    _, result = approve(broker)
    assert (ws / "made.txt").exists()
    assert "exit code 3" in str(result)
    assert str(ws) in str(result)


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell syntax")
def test_slow_command_is_stopped(ws):
    assert "was stopped after 5 seconds" in coder.run_command({"command": "sleep 60 & sleep 60", "timeout": 5})


def test_silence_is_not_reported_as_passing_tests(ws):
    (ws / "test_app.py").write_text("def test_add():\n    assert False\n")
    assert "No tests ran" in coder.run_command({"command": "python test_app.py"})
    (ws / "test_own.py").write_text("print('2 tests passed')\n")
    assert "No tests ran" not in coder.run_command({"command": "python test_own.py"})
    assert "No tests ran" not in coder.run_command({"command": "python app.py"})


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd", ".env", "config/api_keys.json", ".git/config"])
def test_paths_that_are_off_limits(ws, dispatcher, path):
    (ws.parent / "outside.txt").write_text("private")
    for tool in ("read_code", "write_code"):
        assert "failed" in dispatcher.run(tool, {"path": path, "content": "x"})
    assert (ws.parent / "outside.txt").read_text() == "private"


def test_link_out_of_the_workspace_is_refused(ws, dispatcher):
    (ws.parent / "outside.txt").write_text("top-secret-482913")
    try:
        (ws / "link").symlink_to(ws.parent / "outside.txt")
    except OSError:
        pytest.skip("links need extra rights here")
    assert "top-secret-482913" not in dispatcher.run("read_code", {"path": "link"})


@pytest.mark.parametrize("folder", ["/", "~", "relative", "/does/not/exist"])
def test_workspace_must_be_a_project_folder(folder):
    with pytest.raises(ValueError):
        coder.set_workspace(folder)


def test_task_carries_on_after_the_last_approval(dispatcher):
    from core.local_orchestrator import LocalOrchestrator
    o = LocalOrchestrator({"tts_engine": "off"}, dispatcher)
    o._waiting = {"a": ("", True), "b": ("", True)}
    assert not o.settle("other")
    assert not o.settle("a")
    assert o.settle("b")


def test_long_task_keeps_its_request_and_shortens_old_results(dispatcher):
    from core.local_orchestrator import MAX_HISTORY, LocalOrchestrator, _make_room
    o = LocalOrchestrator({"tts_engine": "off"}, dispatcher)
    turn = [{"role": "user", "content": "fix it"}] + [{"role": "tool", "content": "x" * 5000} for _ in range(MAX_HISTORY + 5)]
    o._remember({"role": "user", "content": "earlier"}, {"role": "assistant", "content": "ok"})
    o._remember(*turn)
    assert o._history[0]["content"] == "fix it"
    _make_room(o._history, 10**6)
    assert len(o._history[1]["content"]) == 5000   # nothing is cut while there is room
    _make_room(o._history, 1000)
    short = o._history
    assert len(short[1]["content"]) < 400
    assert len(short[-1]["content"]) == 5000


def test_coding_requests_offer_the_coding_tools():
    from core.prompting import select_tools
    names = {t["function"]["name"] for t in select_tools("fix the bug in my python program")}
    assert coder.TOOLS <= names


def test_cloud_key_stays_off_plain_http():
    from core.llm_client import llm_headers
    from memory.config_manager import update_config
    update_config({"llm_api_key": "k", "llm_url": "https://api.example.com"})
    assert llm_headers() == {"Authorization": "Bearer k"}
    update_config({"llm_url": "http://api.example.com"})
    assert not llm_headers()
