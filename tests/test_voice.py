"""Wake phrase, cloned voice, Tailscale, computer clusters and phone pairing, with stand-ins for what they talk to."""
from __future__ import annotations

import base64
import json
import stat
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import numpy as np
import pytest
from starlette.testclient import TestClient

from core import cluster, tailscale, wake_word
from core.local_orchestrator import LocalOrchestrator
from core.wake_word import RATE, STEP, WINDOW, Classifier, WakeGate, WakeListener, fit
from memory.config_manager import load_api_keys, update_config


def tone(seconds: float, level: float = 0.2) -> np.ndarray:
    return (np.sin(np.arange(int(seconds * RATE)) * 0.2) * level).astype(np.float32)


class FakeFeatures:
    """Loud sound becomes one embedding, silence another."""

    def mel(self, audio: np.ndarray) -> np.ndarray:
        frames = (len(audio) - 480) // 160
        return np.full((frames, 32), float(np.abs(audio[480:]).mean()), np.float32)

    def embed(self, mel: np.ndarray) -> np.ndarray:
        return np.stack([np.full(96, mel[i:i + 76][-8:].mean() * 10, np.float32) for i in range(0, len(mel) - 75, 8)])

    def whole(self, audio: np.ndarray) -> np.ndarray:
        return self.embed(self.mel(audio))


@pytest.fixture
def ears(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(wake_word, "_Features", FakeFeatures)
    monkeypatch.setattr(wake_word, "models_ready", lambda: True)
    background = tmp_path / "background.npz"
    np.savez(background, frames=np.zeros((400, 96), np.int8), scale=0.1)
    monkeypatch.setattr(wake_word, "BACKGROUND", background)


# ── Wake phrase ──────────────────────────────────────────────────────────────

def test_fit_separates_and_survives_saving(tmp_path):
    rng = np.random.default_rng(1)
    yes, no = rng.normal(1, 1, (40, WINDOW, 96)), rng.normal(-1, 1, (400, WINDOW, 96))
    fit(yes, no).save(tmp_path / "m.npz")
    model = Classifier.load(tmp_path / "m.npz")
    assert model.score(yes).min() > 0.5 > model.score(no).max()


def test_teaching_and_hearing_a_phrase(ears):
    result = wake_word.teach("Computer please", [tone(0.8, v) for v in (0.2, 0.25, 0.3)])
    assert result["recordings"] == 3
    assert wake_word.phrase_file("Computer please").exists()
    listener = wake_word.open_listener({"wake_word_enabled": True, "wake_phrases": ["Computer please"]})
    quiet, loud = np.zeros(RATE * 3, np.float32), tone(2)
    assert not any(listener.feed(quiet[i:i + 1024]) for i in range(0, len(quiet), 1024))
    assert any(listener.feed(loud[i:i + 1024]) for i in range(0, len(loud), 1024))
    listener.reset()
    assert not listener.feed(np.zeros(STEP, np.float32))


def test_teaching_needs_clear_recordings(ears):
    with pytest.raises(ValueError, match="I could use 1"):
        wake_word.teach("Hello there", [tone(0.8), np.zeros(RATE, np.float32), tone(5)])


def test_a_missing_model_falls_back_to_the_transcript(monkeypatch):
    def offline() -> None:
        raise OSError("no network")
    monkeypatch.setattr(wake_word, "download_models", offline)
    assert wake_word.open_listener({"wake_word_enabled": True}) is None
    assert wake_word.open_listener({"wake_word_enabled": False}) is None
    assert wake_word.open_listener({"wake_word_enabled": True, "wake_phrases": ["never taught"]}) is None


def test_downloaded_models_are_checked(monkeypatch):
    import requests
    fake = types.SimpleNamespace(content=b"something else", raise_for_status=lambda: None)
    monkeypatch.setattr(requests, "get", lambda *a, **k: fake)
    with pytest.raises(RuntimeError, match="did not download correctly"):
        wake_word.download_models()
    assert not wake_word.models_ready()


def test_gate_trusts_the_listener():
    gate = WakeGate({"wake_word_enabled": True})
    assert gate.filter("Hey Rows.", heard=True) == ""
    gate._open_until = 0
    assert gate.filter("Hey Rose, open the calendar", heard=True) == "open the calendar"
    gate._open_until = 0
    assert gate.filter("open the calendar for tomorrow") is None
    assert gate.filter("we should talk about dinner", heard=True) is None     # it only sounded similar
    assert gate.filter("Hey, Roz. what time is it?", heard=True) == "what time is it?"
    taught = WakeGate({"wake_word_enabled": True, "wake_phrases": ["zyxo zu"]})
    assert taught.filter("Zixo Zoo lights off", heard=True) == "lights off"


def test_speech_without_the_phrase_is_never_transcribed(dispatcher):
    orch, queued = LocalOrchestrator({"tts_engine": "off", "wake_word_enabled": True}, dispatcher), []
    orch._utterance = lambda audio, woken=False: queued.append(woken)
    orch._listener = types.SimpleNamespace(feed=lambda s: s.max() > 0.5, reset=lambda: None)

    def hear(level: float) -> None:
        for sound in (tone(1, level), np.zeros(RATE, np.float32)):
            for i in range(0, len(sound), 1024):
                orch._mic_callback(sound[i:i + 1024, None], 1024, None, None)
    hear(0.2)
    assert queued == []
    hear(0.9)
    assert queued == [True]
    orch._wake.keep_open()      # follow-ups need no phrase
    hear(0.2)
    assert queued == [True, False]


# ── Cloned voice ─────────────────────────────────────────────────────────────

def test_cloned_voice(monkeypatch):
    import core.tts as tts
    spoken: list[Any] = []

    class FakeTTS:
        def __init__(self, model: str) -> None:
            assert "xtts_v2" in model

        def to(self, device: str) -> FakeTTS:
            return self

        def tts(self, **kw: Any) -> list[float]:
            spoken.append(kw)
            return [0.0, 0.1]
    torch = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False))
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "TTS", types.ModuleType("TTS"))
    monkeypatch.setitem(sys.modules, "TTS.api", types.SimpleNamespace(TTS=FakeTTS))
    monkeypatch.setenv("COQUI_TOS_AGREED", "")
    monkeypatch.setattr(tts, "_play_np", lambda samples, rate: spoken.append((len(samples), rate)))
    with pytest.raises(RuntimeError, match="licence"):
        tts.create_tts_player({"tts_engine": "xtts"})
    with pytest.raises(RuntimeError, match="Record a voice"):
        tts.create_tts_player({"tts_engine": "xtts", "xtts_licence_accepted": True})
    assert tts.save_voice_sample(tone(8)) == 8
    if sys.platform != "win32":
        assert stat.S_IMODE(tts.VOICE_SAMPLE.stat().st_mode) == 0o600
    tts.create_tts_player({"tts_engine": "xtts", "xtts_licence_accepted": True}).speak("Hello")
    assert spoken == [{"text": "Hello", "speaker_wav": str(tts.VOICE_SAMPLE), "language": "en"}, (2, 24000)]


def pcm(audio: np.ndarray) -> bytes:
    return (audio * 32767).astype("<i2").tobytes()


def test_voice_sample_needs_consent(local):
    import core.tts as tts
    assert local.post("/api/voice/sample?licence=true", content=pcm(tone(8))).status_code == 400
    assert local.post("/api/settings", json={"tts_engine": "xtts"}).status_code == 400
    assert not local.post("/api/voice/sample?licence=true&consent=true", content=pcm(tone(2))).json()["ok"]
    assert not tts.VOICE_SAMPLE.exists()
    assert local.post("/api/voice/sample?licence=true&consent=true", content=pcm(tone(8))).json()["ok"]
    assert local.post("/api/settings", json={"tts_engine": "xtts"}).json()["ok"]
    assert local.delete("/api/voice/sample").json()["ok"]
    assert not tts.VOICE_SAMPLE.exists() and load_api_keys()["tts_engine"] == "kokoro"


def test_teaching_over_the_api(local, ears):
    clips = [base64.b64encode(pcm(tone(0.8, v))).decode() for v in (0.2, 0.25, 0.3)]
    r = local.post("/api/voice/wake", json={"phrase": "Computer", "recordings": clips}).json()
    assert r["ok"], r
    assert load_api_keys()["wake_phrases"] == ["Computer"] and load_api_keys()["wake_word_enabled"]
    assert local.get("/api/settings").json()["wake_phrase"] == "Computer"
    assert not local.post("/api/voice/wake", json={"phrase": "Computer", "recordings": clips[:1]}).json()["ok"]
    assert local.post("/api/voice/wake", json={"phrase": "", "recordings": clips}).status_code == 400


# ── Phones ───────────────────────────────────────────────────────────────────

def test_a_paired_phone_survives_a_restart(server, dispatcher):
    from dashboard.server import DashboardServer
    from memory.db import get_db
    phone = {"base_url": "https://192.168.1.5:8001", "client": ("192.168.1.9", 5)}
    device = TestClient(server.app, **phone).post("/login", json={"pin": server.new_key()}).json()["device_token"]
    assert device not in str([tuple(r) for r in get_db().all("SELECT * FROM devices")])     # only a hash is kept
    after = DashboardServer(dispatcher)
    assert TestClient(after.app, **phone).post("/api/device-login", json={"device_token": device}).json()["token"]
    here = TestClient(after.app, base_url="http://localhost:8000", client=("127.0.0.1", 5), headers={"Authorization": f"Bearer {after._local_token}"})
    assert here.post("/api/revoke-devices").json()["revoked"] == 1
    assert TestClient(DashboardServer(dispatcher).app, **phone).post("/api/device-login", json={"device_token": device}).status_code == 401


@pytest.mark.parametrize("header", ["X-Forwarded-For", "Tailscale-User-Login"])
def test_a_proxied_visitor_is_never_local(server, header):
    visitor = TestClient(server.app, base_url="http://localhost:8000", client=("127.0.0.1", 5), headers={header: "100.64.0.7"})
    assert server._local_token not in visitor.get("/").text


def test_the_certificate_key_is_kept_on_renewal(tmp_path, monkeypatch):
    from dashboard import network
    monkeypatch.setattr(network, "CERT_DIR", tmp_path / "certs")
    first = network.key_fingerprint(network.ensure_certificate("192.168.1.5")[0])
    old = (tmp_path / "certs" / "rose.crt").read_bytes()
    assert network.key_fingerprint(network.ensure_certificate("192.168.1.6")[0]) == first
    assert (tmp_path / "certs" / "rose.crt").read_bytes() != old


# ── Tailscale ────────────────────────────────────────────────────────────────

class FakeTailscale:
    def __init__(self) -> None:
        self.web: dict[str, Any] = {}
        self.running, self.reply, self.calls = True, (0, ""), []

    def __call__(self, *args: str, timeout: float = 10) -> tuple[int, str]:
        self.calls.append(args)
        if args[0] == "status":
            return 0, json.dumps({"BackendState": "Running" if self.running else "NeedsLogin", "Self": {"DNSName": "pc.tail1.ts.net."}})
        if args[:2] == ("serve", "status"):
            return 0, json.dumps({"Web": self.web})
        if args[1] == "--bg" and self.reply[0] == 0:
            self.web = {"pc.tail1.ts.net:443": {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{args[2]}"}}}}
        elif args[-1] == "off":
            self.web = {}
        return self.reply


@pytest.fixture
def tail(monkeypatch: pytest.MonkeyPatch) -> FakeTailscale:
    fake = FakeTailscale()
    monkeypatch.setattr(tailscale, "_program", lambda: "tailscale")
    monkeypatch.setattr(tailscale, "_run", fake)
    return fake


def test_away_from_home(local, tail):
    assert local.get("/api/away").json()["state"] == "ready"
    r = local.post("/api/away", json={"on": True}).json()
    assert r["url"] == "https://pc.tail1.ts.net" and r["key"] in r["app_link"] and "pin=" not in r["app_link"]
    assert not local.post("/api/away", json={"on": False}).json()["on"]
    assert not any("funnel" in c for c in tail.calls)


def test_tailscale_problems_are_explained(tail, monkeypatch):
    tail.reply = (124, "To enable, visit:\n\n  https://login.tailscale.com/f/serve?node=abc\n")
    assert tailscale.enable(8000)["allow_url"].startswith("https://login.tailscale.com/f/serve")
    tail.reply = (1, "Access denied: serve config denied")
    with pytest.raises(RuntimeError, match="operator"):
        tailscale.enable(8000)
    tail.web = {"pc.tail1.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}
    with pytest.raises(RuntimeError, match="something else"):
        tailscale.enable(8000)
    tailscale.disable(8000)
    assert tail.web, "another program's setup must be left alone"
    tail.running = False
    assert tailscale.status(8000)["state"] == "signed_out"
    monkeypatch.setattr(tailscale, "_program", lambda: None)
    assert tailscale.status(8000)["state"] == "missing"


# ── Several computers as one ─────────────────────────────────────────────────

@pytest.fixture
def exo(monkeypatch: pytest.MonkeyPatch) -> Any:
    seen: dict[str, Any] = {"posted": [], "error": None, "instances": {}}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, data: Any) -> None:
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/state":
                self._send({"topology": {"nodes": ["a", "b"]}, "instances": seen["instances"]})
            elif self.path == "/v1/models":
                self._send({"data": [{"id": "big/model"}, {"id": "small/model"}]})
            else:
                self._send({"previews": [{"instance": None, "error": "too large"},
                                         {"instance": None if seen["error"] else {"id": 1}, "error": seen["error"]}]})

        def do_POST(self) -> None:
            seen["posted"].append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self._send({})

        def log_message(self, *_: Any) -> None: ...

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(cluster, "URL", f"http://127.0.0.1:{httpd.server_port}")
    yield seen
    httpd.shutdown()
    httpd.server_close()


def test_cluster(local, exo):
    r = local.get("/api/cluster").json()
    assert (r["computers"], r["models"], r["loaded"]) == (2, ["big/model", "small/model"], [])
    update_config({"llm_api_key": "for-another-service"})
    assert local.post("/api/cluster", json={"model": "big/model"}).json()["ok"]
    assert exo["posted"] == [("/instance", {"instance": {"id": 1}})]
    cfg = load_api_keys()
    assert (cfg["llm_provider"], cfg["llm_url"], cfg["llm_model"]) == ("openai", cluster.URL, "big/model")
    assert "llm_api_key" not in cfg     # never sent to a different server
    exo["instances"] = {"1": {"shardAssignments": {"modelId": "big/model"}}}
    local.post("/api/cluster", json={"model": "big/model"})
    assert len(exo["posted"]) == 1      # already loaded


def test_cluster_problems(local, exo, monkeypatch):
    exo["error"] = "not enough memory"
    assert "too large" in local.post("/api/cluster", json={"model": "big/model"}).json()["error"]
    assert not local.post("/api/cluster", json={"model": "unknown"}).json()["ok"]
    monkeypatch.setattr(cluster, "URL", "http://127.0.0.1:9")
    assert not local.get("/api/cluster").json()["running"]
    assert "isn't running" in local.post("/api/cluster", json={"model": "big/model"}).json()["error"]


def test_the_shipped_wake_files_load():
    model = wake_word.Classifier.load(wake_word.BUILT_IN)
    with np.load(wake_word.BACKGROUND, allow_pickle=False) as d:
        speech = d["frames"].astype(np.float32) * d["scale"]
    assert speech.shape[1] == 96
    assert float(np.mean(model.score(wake_word.windows_of(speech, 5)) > model.threshold)) < 0.01


@pytest.fixture
def kokoro(monkeypatch):
    """ROSE's voice without its model: phonemes in, one sample per letter out."""
    from core import tts
    engine = tts.KokoroTTSEngine.__new__(tts.KokoroTTSEngine)
    engine.voice, engine.speed, engine._stop = "am_michael", 1.0, threading.Event()
    asked: list[tuple[str, str, str]] = []

    class Model:
        class tokenizer:
            @staticmethod
            def phonemize(text, lang):
                Model.lang = lang
                return f"(en){text}(hi)" if lang == "hi" else text

        def create(self, sounds, voice, **_):
            asked.append((Model.lang, voice, sounds))
            return np.ones(len(sounds), np.float32), 24_000
    engine._kokoro = Model()
    played: list[int] = []
    monkeypatch.setattr(tts, "_play_np", lambda sound, rate: played.append(len(sound)))
    return engine, asked, played


def test_hinglish_is_read_by_the_hindi_voice_without_language_marks(kokoro):
    engine, asked, played = kokoro
    engine.speak("Light band kar di hai. Theek hai?", hindi=True)
    engine.speak("Done.")
    assert [a[:2] for a in asked] == [("hi", "hm_omega")] * 2 + [("en-us", "am_michael")]
    assert not any("(" in a[2] for a in asked) and len(played) == 3


def test_stopping_drops_the_remaining_sentences(kokoro, monkeypatch):
    from core import tts
    engine, _, played = kokoro
    monkeypatch.setattr(tts, "_play_np", lambda sound, rate: (played.append(1), engine.stop()))
    engine.speak("One. Two. Three.")
    assert played == [1]
