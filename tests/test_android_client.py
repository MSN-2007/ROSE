"""Runs the phone app's own client against a real, encrypted ROSE server. Needs the Android SDK, so it is skipped without one."""
from __future__ import annotations

import asyncio
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest

APP = Path(__file__).resolve().parent.parent / "mobile" / "android"


@pytest.mark.skipif(not os.environ.get("ANDROID_HOME"), reason="needs the Android SDK")
def test_the_app_pairs_chats_and_answers_approvals(dispatcher: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dashboard import network, server as module
    monkeypatch.setattr(network, "CERT_DIR", tmp_path / "certs")
    monkeypatch.setattr(module, "REMOTE_PORT", 18001)
    monkeypatch.setattr(module, "ensure_network_access", lambda port: None)
    rose, loop = module.DashboardServer(dispatcher), asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()

    async def answer() -> None:
        text = await rose._command_queue.get()
        await rose.broadcast({"type": "log", "speaker": "rose", "text": f"You said: {text}"})

    asyncio.run_coroutine_threadsafe(rose.enable_remote(), loop).result(15)
    job = asyncio.run_coroutine_threadsafe(answer(), loop)
    waiting = dispatcher._broker.request_execution("run_code", "Run some code", {"command": "echo hi"}, lambda: "done")
    assert waiting["status"] == "pending_approval"
    invite = rose._invite(rose.get_url(), network.key_fingerprint(tmp_path / "certs" / "rose.crt"))["app_link"]
    try:
        done = subprocess.run([str(APP / "gradlew"), "-p", str(APP), "testDebugUnitTest", "--rerun", "--console=plain", "-q"],
                              env={**os.environ, "ROSE_INVITE": invite}, capture_output=True, text=True, timeout=600)
        assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
        assert job.done(), "the message from the phone did not arrive"
    finally:
        rose._remote.should_exit = True
