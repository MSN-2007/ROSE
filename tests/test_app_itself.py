"""Getting a model, restarting, updating, the shortcut and running only once."""
from __future__ import annotations

import http.server
import io
import json
import subprocess
import sys
import threading
import time
import zipfile

import pytest

from core import app_control, extras, local_models


@pytest.fixture
def web():
    """A small local web server. Set `.answer` to the bytes it returns."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): ...

        def _reply(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.server.answer)
        do_GET = do_POST = _reply
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.answer = b""
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


@pytest.fixture
def download(web, monkeypatch):
    monkeypatch.setattr(local_models, "_url", lambda: f"http://127.0.0.1:{web.server_port}")

    def run(*parts, model="tiny:1b"):
        web.answer = b"\n".join(json.dumps(p).encode() for p in parts)
        d = local_models.Download()
        d.start(model)
        end = time.monotonic() + 10
        while d.active and time.monotonic() < end:
            time.sleep(0.02)
        return d.state()
    return run


def test_a_finished_download_is_used(download, isolated):
    from memory.config_manager import load_api_keys
    s = download({"status": "pulling manifest"}, {"status": "pulling a", "digest": "a", "total": 100, "completed": 100},
                 {"status": "pulling b", "digest": "b", "total": 50, "completed": 50}, {"status": "success"})
    assert (s["step"], s["done"], s["total"], s["error"], s["active"]) == ("Ready", 150, 150, "", False)
    assert load_api_keys()["llm_model"] == "tiny:1b" and load_api_keys()["mode"] == "local"


@pytest.mark.parametrize("parts,says", [
    ([{"error": "file does not exist"}], "file does not exist"),
    ([{"status": "pulling a", "digest": "a", "total": 100, "completed": 10}], "ended early"),
    ([{"status": "pulling a", "digest": "a", "total": 10**16, "completed": 0}], "free space")])
def test_a_download_that_fails_changes_nothing(download, isolated, parts, says):
    from memory.config_manager import load_api_keys
    before = load_api_keys().get("llm_model")
    s = download(*parts)
    assert says in s["error"] and s["step"] != "Ready" and load_api_keys().get("llm_model") == before


def test_only_model_names_are_downloaded(local):
    for name in ("", "../x", "a b", "--help", "x;y"):
        assert not local.post("/api/models/download", json={"model": name}).json()["ok"]


def test_only_one_rose_at_a_time(web, monkeypatch):
    monkeypatch.delenv(app_control.RESTARTED, raising=False)
    web.answer = b"<html>something else</html>"
    assert not app_control.already_running(web.server_port)
    web.answer = b'<meta name="rose-token" content="">'
    assert app_control.already_running(web.server_port)


def test_restart_and_close(server, local):
    assert local.post("/api/app/restart").status_code == 409
    asked = []
    server.set_leave_callback(asked.append)
    assert local.post("/api/app/restart").json()["ok"] and local.post("/api/app/close").json()["ok"] and asked == [True, False]
    assert local.post("/api/app/close", headers={"x-forwarded-for": "1.2.3.4"}).status_code == 403
    assert local.post("/api/app/update", headers={"x-forwarded-for": "1.2.3.4"}).status_code == 403
    assert local.post("/api/app/nonsense").status_code == 404


@pytest.fixture
def copies(tmp_path, monkeypatch):
    """A stand-in for GitHub and a copy of it that app_control works on."""
    def git(where, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=where, check=True, capture_output=True)
    source, copy = tmp_path / "source", tmp_path / "copy"
    source.mkdir()
    git(source, "init", "-b", "main")

    def publish(name, text, say):
        (source / name).write_text(text)
        git(source, "add", "-A")
        git(source, "commit", "-m", say)
    publish("a.txt", "one", "first")
    git(tmp_path, "clone", str(source), str(copy))
    monkeypatch.setattr(app_control, "ROOT", copy)
    installed = []
    monkeypatch.setattr(extras, "pip_install", lambda python, file: installed.append(file.name))
    return copy, publish, installed


def test_update(copies):
    copy, publish, installed = copies
    assert app_control.update() == "ROSE is up to date."
    publish("a.txt", "two", "feat: better")
    assert app_control.check_update() == {"news": ["feat: better"], "count": 1} and (copy / "a.txt").read_text() == "one"
    assert "1 change" in app_control.update() and (copy / "a.txt").read_text() == "two" and not installed
    publish("requirements.txt", "x", "feat: new package")
    app_control.update()
    assert installed == ["requirements.txt"]


def test_an_update_never_overwrites_local_work(copies):
    copy, publish, _ = copies
    publish("a.txt", "two", "feat: better")
    (copy / "a.txt").write_text("mine")
    with pytest.raises(RuntimeError, match="changed on this computer"):
        app_control.update()
    assert (copy / "a.txt").read_text() == "mine"


@pytest.fixture
def installed_copy(tmp_path, monkeypatch):
    """A copy made by the installer, and what GitHub answers it."""
    copy = tmp_path / "app"
    copy.mkdir()
    for name, text in {"main.py": "old", "gone.py": "x", "same.py": "s"}.items():
        (copy / name).write_text(text)
    (copy / "mine.db").write_text("my conversations")
    (copy / app_control.INSTALLED).write_text(json.dumps({"commit": "aaa", "files": {n: app_control.fingerprint(copy / n) for n in ("main.py", "gone.py", "same.py")}}))
    files = {"main.py": "new", "same.py": "s", "core/fresh.py": "f", "tests/test_x.py": "t", "requirements.txt": "x"}

    def answer(url, timeout=60):
        if url.endswith("/releases/latest"):
            return b'{"tag_name": "v2.0.0"}'
        if "compare/aaa...v2.0.0" in url:
            return json.dumps({"ahead_by": 2, "commits": [{"sha": "b", "commit": {"message": "one"}}, {"sha": "c", "commit": {"message": "two\n\nmore"}}]}).encode()
        assert url.endswith("/zip/c")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for n, text in files.items():
                z.writestr(f"ROSE-c/{n}", text)
        return out.getvalue()
    monkeypatch.setattr(app_control, "ROOT", copy)
    monkeypatch.setattr(app_control, "_download", answer)
    ran = []
    monkeypatch.setattr(extras, "pip_install", lambda python, file: ran.append(file.name))
    return copy, files, ran


def test_an_installed_copy_updates_without_git(installed_copy):
    copy, _, ran = installed_copy
    assert app_control.check_update()["news"] == ["two", "one"]
    assert "2 changes" in app_control.update()
    assert (copy / "main.py").read_text() == "new" and (copy / "core" / "fresh.py").exists() and not (copy / "gone.py").exists()
    assert (copy / "mine.db").read_text() == "my conversations" and not (copy / "tests").exists() and ran == ["requirements.txt"]
    assert json.loads((copy / app_control.INSTALLED).read_text())["commit"] == "c"


@pytest.mark.parametrize("spoil,says", [("edited", "changed on this computer"), ("outside", "outside ROSE"), ("cut", "isn't complete"), ("taken", "already exists")])
def test_an_installed_copy_is_left_alone_when_something_is_wrong(installed_copy, spoil, says):
    copy, files, _ = installed_copy
    if spoil == "edited":
        (copy / "same.py").write_text("mine")
    if spoil == "outside":
        files["../../evil.py"] = "x"
    if spoil == "cut":
        del files["main.py"]
    if spoil == "taken":
        (copy / "requirements.txt").write_text("mine")
    with pytest.raises(RuntimeError, match=says):
        app_control.update()
    assert (copy / "main.py").read_text() == "old" and (copy / "gone.py").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")
def test_the_shortcut_opens_rose(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(1) as worker:   # the dashboard also makes it on a worker thread
        paths = [worker.submit(app_control.make_shortcut, tmp_path).result() for _ in range(3)]
    # Windows itself reads it back, in a process of its own
    read = f"$l = (New-Object -ComObject WScript.Shell).CreateShortcut('{paths[0]}'); $l.TargetPath; $l.Arguments; $l.IconLocation"
    said = subprocess.run(["powershell", "-NoProfile", "-Command", read], capture_output=True, text=True, timeout=60).stdout.lower()
    assert "python" in said and "main.py" in said and "rose.ico" in said


def test_hinglish_uses_the_model_trained_for_it(monkeypatch):
    fw = pytest.importorskip("faster_whisper")
    from core import stt
    asked = []
    monkeypatch.setattr(fw, "WhisperModel", lambda name, **k: asked.append((name, k.get("revision"))))
    engine = stt.WhisperSTT("base", stt.MIXED)
    assert asked[-1] == (stt.HINGLISH_MODEL, stt.HINGLISH_REVISION) and engine._language == "en"
    stt.WhisperSTT("small", stt.MIXED)
    stt.WhisperSTT("base", "en")
    assert [a[0] for a in asked[-2:]] == ["small", "base"]


def test_the_dashboard_starts_without_a_console(tmp_path):
    """Opened from its icon, ROSE has no console: sys.stdout is None."""
    code = f"""
import sys, pathlib
real, sys.stdout, sys.stderr = sys.stdout, None, None
from core import logs
logs.LOG_FILE = pathlib.Path({str(tmp_path / 'rose.log')!r})
logs.setup_logging()
import uvicorn
uvicorn.Config(None, log_level="warning")
print("fine")
real.write("started")
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=app_control.ROOT, capture_output=True, text=True, timeout=60)
    assert done.stdout == "started", done.stderr
    assert "fine" in (tmp_path / "rose.log").read_text()


def test_a_new_version_is_mentioned_once(installed_copy):
    from memory.db import read_note
    assert "ROSE 2.0.0 is available" in app_control.look_for_update()
    assert read_note("update", {}) == {"count": 2, "version": "2.0.0"} and app_control.look_for_update() == ""
    app_control.update()
    assert not read_note("update", {})


def test_the_dashboard_shows_an_update_unless_it_is_turned_off(local):
    from memory.config_manager import update_config
    from memory.db import keep_note
    keep_note("update", {"count": 3, "version": "2.0.0"})
    assert local.get("/api/overview").json()["update"]["version"] == "2.0.0"
    update_config({"update_check": False})
    assert local.get("/api/overview").json()["update"] == {}
