"""Jobs that wait until nobody is using the computer, and tools that say so when something didn't work."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest


@pytest.fixture
def scheduler():
    from actions.task_scheduler import TaskScheduler
    ran: list[str] = []
    s = TaskScheduler(lambda prompt, task: ran.append(prompt))
    s.ran = ran
    return s


def test_idle_jobs_wait_run_once_and_one_at_a_time(scheduler, monkeypatch):
    import actions.task_scheduler as ts
    clock = [1_000_000.0]
    monkeypatch.setattr(ts.time, "time", lambda: clock[0])
    away = [False]
    scheduler.set_idle_check(lambda: away[0])
    scheduler.add_task("index my papers", "idle", "")
    scheduler.add_task("research batteries", "idle", "")
    scheduler._tick()
    assert scheduler.ran == []
    away[0] = True
    clock[0] += 60
    scheduler._tick()
    scheduler._tick()
    assert scheduler.ran == ["index my papers"]
    clock[0] += 120
    scheduler._tick()
    clock[0] += 120
    scheduler._tick()
    assert scheduler.ran == ["index my papers", "research batteries"]
    assert not any(t["enabled"] for t in scheduler.list_tasks())
    assert scheduler.toggle_task(scheduler.list_tasks()[0]["id"], True)   # switching it on queues it again
    clock[0] += 120
    scheduler._tick()
    assert scheduler.ran[-1] == "index my papers"


def test_the_idle_check_is_only_made_when_a_job_waits(scheduler):
    scheduler.set_idle_check(lambda: pytest.fail("nothing is waiting"))
    scheduler._tick()


@pytest.mark.parametrize("seconds,cpu,plugged,expected", [
    (900, 5, True, True), (900, 5, None, True), (None, 5, True, True),
    (60, 5, True, False), (900, 95, True, False), (900, 5, False, False)])
def test_when_the_computer_counts_as_idle(monkeypatch, seconds, cpu, plugged, expected):
    from actions import idle
    monkeypatch.setattr(idle, "seconds_since_input", lambda: seconds)
    monkeypatch.setattr(idle.psutil, "cpu_percent", lambda interval=None: cpu)
    monkeypatch.setattr(idle.psutil, "sensors_battery", lambda: None if plugged is None else SimpleNamespace(power_plugged=plugged), raising=False)
    assert idle.computer_is_idle() is expected


def test_reading_the_last_input_never_fails():
    from actions.idle import seconds_since_input
    value = seconds_since_input()
    assert value is None or value >= 0


def test_the_model_can_queue_a_job_for_idle_time(dispatcher):
    assert "away" in dispatcher.run("schedule_task", {"action": "add", "prompt": "index my papers", "schedule_type": "idle"})
    assert "away" in dispatcher.run("schedule_task", {"action": "list"})


def test_nothing_to_approve_when_details_are_missing(dispatcher, broker):
    for name, args in (("dev_agent", {}), ("run_command", {"command": None}), ("send_message", {"receiver": "Sam"}), ("file_controller", {})):
        reply = dispatcher.run(name, args)
        assert dispatcher.last_status == "error" and "missing" in reply, name
    assert not broker.get_pending_approvals()
    dispatcher.run("edit_code", {"path": "a.py", "old": "x", "new": ""})   # deleting text is a real edit
    assert "missing" not in dispatcher.run("code_helper", {"description": "a clock"})   # its action has a default


def test_skill_without_its_details_says_what_it_needs():
    from skills.manager import execute_skill
    reply = execute_skill("calculator")
    assert "expression" in reply and "Traceback" not in reply
    assert "Traceback" not in execute_skill("calculator", expression="2+2", colour="red")
    assert "4" in execute_skill("calculator", expression="2+2")


def test_speed_test_is_honest_without_internet(monkeypatch):
    import urllib.request

    from skills.catalog import speedtest_runner

    def offline(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(urllib.request, "urlopen", offline)
    report = speedtest_runner.run()
    assert "Operational" not in report and "No internet" in report


def test_screen_reading_does_not_need_sound(monkeypatch):
    import importlib
    import sys
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    monkeypatch.delitem(sys.modules, "actions.screen_processor", raising=False)
    assert importlib.import_module("actions.screen_processor")._capture_screen


def test_disk_space_without_a_desktop_folder(tmp_path):
    from actions.file_controller import get_disk_usage
    assert "Free" in get_disk_usage(str(tmp_path / "gone" / "Desktop"))


@pytest.fixture
def linux_settings(monkeypatch):
    from actions import computer_settings as cs
    commands: list = []
    monkeypatch.setattr(cs, "_OS", "Linux")
    monkeypatch.setattr(cs, "_PYAUTOGUI", False)
    cs.code = 0

    def fake(cmd, *a, **k):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0 if cmd[0] == "which" else cs.code, "", "Connection refused")
    monkeypatch.setattr(cs.subprocess, "run", fake)
    return cs, commands


@pytest.mark.parametrize("value", [0, "0", 0.0, "0%"])
def test_volume_zero_means_zero(linux_settings, value):
    cs, commands = linux_settings
    assert "0%" in cs.computer_settings({"action": "volume_set", "value": value})
    assert commands[-1][-1] == "0%"


def test_mute_and_unmute_are_different(linux_settings):
    from core.fast_intents import match_fast_intent
    cs, commands = linux_settings
    for said, state in (("mute", "1"), ("unmute", "0")):
        cs.computer_settings(match_fast_intent(said)[1])
        assert commands[-1][-1] == state


def test_volume_that_did_not_change_is_not_reported_as_done(linux_settings, dispatcher):
    cs, _ = linux_settings
    cs.code = 1
    for args in ({"action": "volume_set", "value": 30}, {"action": "volume_up"}, {"action": "mute"},
                 {"action": "brightness_set", "value": 30}, {"action": "brightness_down"}):
        assert "Connection refused" in dispatcher.run("computer_settings", args), args
        assert dispatcher.last_status == "error"   # so an instant command doesn't answer "Volume's at 30%"
