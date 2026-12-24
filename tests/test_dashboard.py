"""Dashboard security and API. Requests come from a client that is not the local browser unless stated."""
import re

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from dashboard.server import DashboardServer


@pytest.fixture
def server(dispatcher):
    return DashboardServer(dispatcher)


@pytest.fixture
def local(server):
    c = TestClient(server.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))
    token = re.search(r'rose-token" content="([^"]*)"', c.get("/").text).group(1)
    c.headers["Authorization"] = f"Bearer {token}"
    c.token = token
    return c


@pytest.fixture
def remote(server):
    return TestClient(server.app, base_url="https://192.168.1.5:8001", client=("192.168.1.9", 5000))


def test_token_only_reaches_the_local_browser(server, local, remote):
    assert len(local.token) > 30
    assert local.token not in remote.get("/").text
    rebound = TestClient(server.app, base_url="http://evil.example", client=("127.0.0.1", 5000))
    assert local.token not in rebound.get("/").text


def test_every_api_route_needs_a_token(server, remote):
    checked = 0
    for path, methods in server.app.openapi()["paths"].items():
        if path.startswith(("/api/", "/uploads/")) and path != "/api/device-login":
            for method in methods:
                r = remote.request(method.upper(), re.sub(r"\{[^}]+\}", "x", path), json={})
                assert r.status_code == 401, (method, path, r.status_code)
                checked += 1
    assert checked > 35


def test_old_hardcoded_tokens_are_refused(remote):
    for t in ("local", "rose", "dev", "null", ""):
        assert remote.get("/api/overview", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_pairing_key_works_once_and_can_be_revoked(server, local, remote):
    key = server.new_key()
    paired = remote.post("/login", json={"pin": key.lower()}).json()
    head = {"Authorization": f"Bearer {paired['token']}"}
    assert remote.get("/api/memory", headers=head).status_code == 200
    assert not remote.post("/login", json={"pin": key}).json().get("ok")
    assert remote.post("/api/device-login", json={"device_token": paired["device_token"]}).json()["token"]
    assert local.post("/api/revoke-devices").json()["revoked"] == 1
    assert remote.get("/api/memory", headers=head).status_code == 401
    assert remote.post("/api/device-login", json={"device_token": paired["device_token"]}).status_code == 401


def test_guessing_keys_is_throttled(remote):
    codes = [remote.post("/login", json={"pin": f"WRONG{i:03}"}).status_code for i in range(15)]
    assert codes[-1] == 429


def test_expired_key(server, remote):
    assert not remote.post("/login", json={"pin": server.new_key(expiry_secs=-1)}).json().get("ok")


def test_websocket_needs_token(server, local, remote):
    with remote.websocket_connect("/ws") as ws:
        ws.send_json({"token": "nope"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4001
    with local.websocket_connect("/ws") as ws:
        ws.send_json({"token": local.token})
        assert ws.receive_json() == {"type": "history", "items": []}


def test_static_files_and_headers(local):
    r = local.get("/")
    assert "script-src 'self'" in r.headers["content-security-policy"]
    for f in ("app.js", "app.css", "login.js", "mic.js", "icon.svg", "manifest.webmanifest", "fonts/instrument.woff2"):
        assert local.get(f"/static/{f}").status_code == 200, f
    for f in ("../server.py", "..%2fserver.py", "app.html"):
        assert local.get(f"/static/{f}").status_code == 404
    assert not re.search(r"<script(?![^>]*src)|\son\w+=", r.text)


def test_approvals_over_the_api(local, broker):
    ran = []
    broker.request_execution("delete_file", "Delete it", {}, lambda: ran.append(1))
    action = local.get("/api/security/pending").json()["pending"][0]["id"]
    assert not ran
    assert local.post("/api/security/approve", json={"action_id": action}).json()["ok"]
    assert ran == [1]
    assert local.post("/api/security/approve", json={"action_id": action}).json()["ok"] is False


def test_everyday_endpoints(local):
    assert local.post("/api/memory", json={"category": "notes", "key": "tea", "value": "oolong"}).json()["ok"]
    assert "oolong" in local.get("/api/memory").text
    assert local.delete("/api/memory/notes/tea").json()["ok"]
    assert local.post("/api/scheduler/tasks", json={"prompt": "x", "schedule_type": "cron", "schedule_value": "0 8 * * *"}).json()["ok"]
    assert not local.post("/api/scheduler/tasks", json={"prompt": "x", "schedule_type": "cron", "schedule_value": "nope"}).json()["ok"]
    task = local.get("/api/scheduler/tasks").json()["tasks"][0]
    assert local.delete(f"/api/scheduler/tasks/{task['id']}").json()["ok"]
    assert local.post("/api/learning", json={"text": "Be brief"}).json()["ok"]
    assert local.get("/api/learning").json()["lessons"][0]["text"] == "Be brief"
    assert local.post("/api/skills/execute", json={"id": "calculator", "params": {"expression": "2+2"}}).json()["ok"]
    assert not local.post("/api/command", json={"text": " "}).json()["ok"]
    for path in ("connectors", "skills", "home", "knowledge", "model_telemetry", "monitors", "files", "overview", "security/audit"):
        assert local.get(f"/api/{path}").status_code == 200, path


def test_settings_never_return_the_key(local):
    assert local.post("/api/settings", json={"mode": "gemini"}).status_code == 400
    assert local.post("/api/settings", json={"gemini_api_key": "AIza-very-secret-key-123", "mode": "gemini"}).json()["restart"]
    text = local.get("/api/settings").text
    assert "very-secret" not in text and '"gemini_key_set":true' in text


def test_upload_names_are_made_safe(local, tmp_path, monkeypatch):
    import dashboard.server as ds
    monkeypatch.setattr(ds, "UPLOADS", tmp_path / "up", raising=False)
    r = local.post("/api/upload", files={"file": ("../../evil.txt", b"hi")}).json()
    assert r["ok"] and ".." not in r["path"] and "/" not in r["name"]
    from pathlib import Path
    Path(r["path"]).unlink()


def test_voice_to_text(local, monkeypatch):
    import core.stt
    heard = []
    monkeypatch.setattr(core.stt, "transcribe", lambda audio, cfg: heard.append(len(audio)) or "hello there")
    assert local.post("/api/transcribe", content=b"\0\1" * 1600).json() == {"ok": True, "text": "hello there"}
    assert heard == [1600]
    assert local.post("/api/transcribe", content=b"\0" * 2_000_000).status_code == 413


def test_voice_to_text_says_when_it_is_missing(local, monkeypatch):
    import core.stt

    def missing(*_):
        raise RuntimeError("Speech recognition isn't ready. Run: python setup.py")
    monkeypatch.setattr(core.stt, "transcribe", missing)
    assert "setup.py" in local.post("/api/transcribe", content=b"\0\1" * 1600).json()["error"]


def test_workspace_pages(local, tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / "a.py").write_text("print(1)")
    assert local.post("/api/workspace", json={"path": str(folder)}).json()["ok"]
    assert local.get("/api/workspace").json()["files"] == ["a.py"]
    assert local.get("/api/workspace/file?path=a.py").json()["text"] == "print(1)"
    assert not local.get("/api/workspace/file?path=../api_keys.json").json()["ok"]


def test_model_key_is_never_sent_back(local):
    local.post("/api/settings", json={"llm_api_key": "sk-hidden"})
    got = local.get("/api/settings")
    assert got.json()["llm_key_set"]
    assert "sk-hidden" not in got.text


def test_conversations_activity_and_logs(server, local):
    import asyncio
    seen = []

    async def switch(events):
        seen.append(events)
        return True
    server.set_reset_callback(switch)
    asyncio.run(server.broadcast({"type": "log", "speaker": "user", "text": "Hello"}))
    first = local.get("/api/conversations").json()["conversations"][0]
    assert first["title"] == "Hello" and first["current"]
    assert local.post("/api/conversation/reset").json()["ok"] and seen == [None, []]
    assert local.post(f"/api/conversations/{first['id']}/open").json()["ok"] and seen[-1][0]["text"] == "Hello"
    assert local.delete(f"/api/conversations/{first['id']}").json()["ok"] and local.get("/api/conversations").json()["conversations"] == []
    assert local.post("/api/conversations/999/open").json() == {"ok": False}
    assert local.get("/api/activity?problems=true").json() == {"runs": []} and "lines" in local.get("/api/logs").json()


def test_a_busy_engine_keeps_the_conversation(server, local):
    async def busy(events):
        return False
    server.set_reset_callback(busy)
    server.conversations.add({"type": "log", "speaker": "user", "text": "Hello"})
    assert local.post("/api/conversation/reset").status_code == 409 and server.conversations.items()


def test_stop_reaches_the_engine(server, local):
    pressed = []
    server.set_interrupt_callback(lambda: pressed.append(1))
    assert local.post("/api/interrupt").json()["ok"] and pressed


@pytest.mark.parametrize("system,file", [("Linux", ".config/autostart/rose.desktop"), ("Darwin", "Library/LaunchAgents/com.rose.assistant.plist")])
def test_start_with_the_computer(local, tmp_path, monkeypatch, system, file):
    from actions import startup_manager
    monkeypatch.setattr(startup_manager, "_OS", system)
    monkeypatch.setattr(startup_manager.Path, "home", lambda: tmp_path)
    assert local.get("/api/settings").json()["autostart"] is False
    assert local.post("/api/settings", json={"autostart": True}).json()["ok"]
    assert "main.py" in (tmp_path / file).read_text() and local.get("/api/settings").json()["autostart"] is True
    local.post("/api/settings", json={"autostart": False})
    assert not (tmp_path / file).exists()
