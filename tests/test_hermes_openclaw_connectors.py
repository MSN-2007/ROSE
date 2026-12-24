"""Isolated tests for Hermes/OpenClaw-inspired connectors: Discord, Matrix, Signal, and Webhook."""
from __future__ import annotations

import json
from typing import Any

import pytest

from actions.security_broker import get_security_broker
from connectors import discord_connector, matrix_connector, signal_connector, webhook_connector
from connectors.connector_manager import get_connector_manager
from skills.catalog import messaging_hub


NEW_PLATFORMS = ("discord", "matrix", "signal", "webhook")


def test_hermes_openclaw_connectors_registered_and_tier2_gated() -> None:
    cm = get_connector_manager()
    ids = {c["id"] for c in cm.list_connectors()}
    assert set(NEW_PLATFORMS).issubset(ids)

    broker = get_security_broker()
    for cid in NEW_PLATFORMS:
        assert broker.get_tier(f"{cid}_send") == 2
        dry = cm.send_message(cid, "test-target", "hello", dry_run=True)
        assert dry["status"] == "dry_run"
        gated = cm.send_message(cid, "test-target", "hello", dry_run=False)
        assert gated["status"] == "pending_approval"
        assert gated["tier"] == 2


def test_messaging_hub_exposes_all_seven_platforms() -> None:
    status = json.loads(messaging_hub.run(action="status"))
    assert status["ok"] is True
    found = {p["id"] for p in status["platforms"]}
    assert set(NEW_PLATFORMS).issubset(found)
    assert {"slack", "telegram", "whatsapp"}.issubset(found)

    draft = json.loads(messaging_hub.run(action="draft", platform="discord", target="123", text="Ping"))
    assert draft["ok"] is True
    assert draft["status"] == "draft"


def test_send_connector_message_single_gate_for_discord(
    dispatcher: Any,
    broker: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delivered: list[tuple[str | None, str]] = []
    monkeypatch.setattr(
        discord_connector,
        "_deliver_message",
        lambda target, text: (delivered.append((target, text)) or {"ok": True}),
    )

    out = dispatcher.run("send_connector_message", {"platform": "discord", "target": "999", "text": "Build green"})
    assert dispatcher.last_status == "pending"
    assert "NOT DONE YET" in out
    assert delivered == []

    approved = broker.approve_action(dispatcher.last_action_id, approver="test")
    assert approved["ok"] is True
    assert approved["action"]["status"] == "executed"
    assert delivered == [("999", "Build green")]


def test_unconfigured_status_does_not_leak_secrets() -> None:
    for mod in (discord_connector, matrix_connector, signal_connector, webhook_connector):
        st = mod.get_status()
        assert isinstance(st, dict)
        assert "ok" in st
        assert "secret" not in json.dumps(st).lower() or "has_secret" in st
