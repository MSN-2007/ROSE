"""The small core install, and the large parts that are added later."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from core import extras

ROOT = Path(__file__).resolve().parent.parent
CORE_ONLY = """
import sys, importlib, pkgutil
BIG = {big!r}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in BIG:
            raise ModuleNotFoundError(f"No module named {{name!r}}", name=name)
sys.meta_path.insert(0, Block())
from core.tool_dispatcher import _ACTIONS
import main, dashboard.server, core.stt, core.wake_word, core.tts, core.meeting
needs = set()
for module in sorted({{m for m, _ in _ACTIONS.values()}}):
    try:
        importlib.import_module(module)
    except ModuleNotFoundError as e:
        needs.add((module, e.name.split('.')[0]))
print(sorted(needs))
"""


def test_rose_loads_without_the_large_parts(tmp_path):
    big = {m for e in extras.EXTRAS.values() for m in e.modules}
    done = subprocess.run([sys.executable, "-c", CORE_ONLY.format(big=big)], cwd=ROOT, capture_output=True, text=True, timeout=90)
    assert done.returncode == 0, done.stderr[-800:]
    assert done.stdout.strip().splitlines()[-1] == "[('actions.browser_control', 'playwright')]"


def test_a_missing_part_is_named_in_words(dispatcher, monkeypatch):
    import core.tool_dispatcher as td
    real = td.import_module

    def gone(name):
        if name == "actions.browser_control":
            raise ModuleNotFoundError("No module named 'playwright'", name="playwright")
        return real(name)
    monkeypatch.setattr(td, "import_module", gone)
    said = dispatcher.run("browser_control", {"action": "go_to", "url": "example.com"})
    assert "Browser control isn't added yet" in said and "Settings" in said and dispatcher.last_status == "error"


def test_other_missing_packages_are_not_blamed_on_a_part():
    assert extras.explain(ModuleNotFoundError("No module named 'zzz'", name="zzz")) == "No module named 'zzz'"


def test_a_meeting_is_not_recorded_when_it_could_not_be_written_down(monkeypatch):
    from core.meeting import Recorder
    monkeypatch.setattr(extras, "have", lambda name: False)
    r = Recorder()
    with pytest.raises(RuntimeError, match="Voice isn't added"):
        r.start("x")
    assert not r.recording


def test_adding_a_part(local, monkeypatch):
    asked = []
    monkeypatch.setattr(extras, "install", lambda name: asked.append(name) or name in extras.EXTRAS or extras_error(name))
    assert local.post("/api/extras/voice", headers={"Authorization": "Bearer nobody"}).status_code == 401
    assert "Start ROSE again" in local.post("/api/extras/voice").json()["message"] and asked == ["voice"]


def extras_error(name):
    raise ValueError("There is no such part.")


def test_only_known_parts_can_be_added(local, monkeypatch):
    monkeypatch.setattr(extras.subprocess, "run", lambda *a, **k: pytest.fail("nothing may run"))
    assert local.post("/api/extras/evil-package").status_code == 404


def test_a_failed_download_says_why_and_can_be_tried_again(local, monkeypatch):
    monkeypatch.setattr(extras.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "x\nNo space left on device"))
    for _ in range(2):
        r = local.post("/api/extras/camera").json()
        assert not r["ok"] and "No space left" in r["error"]


def test_every_part_has_its_file_and_developers_get_all():
    dev = (ROOT / "requirements-dev.txt").read_text()
    core = (ROOT / "requirements.txt").read_text().lower()
    for name in extras.EXTRAS:
        package = (ROOT / "requirements" / f"{name}.txt").read_text().strip()
        assert package and package.lower() not in core and f"requirements/{name}.txt" in dev


def test_pip_gets_somewhere_to_print_without_a_console(monkeypatch):
    asked = []
    monkeypatch.setattr(extras.subprocess, "run", lambda command, **k: asked.append(k) or subprocess.CompletedProcess(command, int("uv" in command), "", ""))
    monkeypatch.setattr(sys, "__stdout__", None)
    extras.pip_install(sys.executable, ROOT / "requirements" / "camera.txt")
    assert asked[-1]["stdout"] == subprocess.DEVNULL
