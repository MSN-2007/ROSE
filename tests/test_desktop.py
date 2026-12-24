"""Desktop window, drawn off screen. Skipped where Qt can't start."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ui = pytest.importorskip("ui", exc_type=ImportError)


@pytest.fixture
def window(monkeypatch, isolated):
    (isolated / "api_keys.json").unlink()
    monkeypatch.setattr(ui, "API_FILE", isolated / "api_keys.json")
    app = ui.JarvisUI("face.png")
    yield app
    app._win.close()


def pump(app, until, seconds=5):
    end = time.time() + seconds
    while time.time() < end and not until():
        app._app.processEvents()
        time.sleep(0.01)
    assert until()


def test_starts_locally_without_a_key(window):
    from memory.config_manager import load_api_keys
    window._win._overlay._submit()
    assert window._win._ready and load_api_keys()["mode"] == "local"


@pytest.mark.parametrize("approve", [True, False])
def test_approval_prompt(window, broker, approve):
    ran = []
    broker.add_listener(lambda event, entry, result: event == "pending" and window.show_approval(entry))
    broker.request_execution("delete_file", "Delete it", {}, lambda: ran.append(1))
    pump(window, lambda: window._win._approval_overlay)
    assert not ran
    window._win._decide_approval(window._win._approval_overlay.action_id, approve)
    pump(window, lambda: not broker.get_pending_approvals())
    pump(window, lambda: bool(ran) == approve)
    assert window._win._approval_overlay is None
