"""Tests for Obsidian vault auto-setup, desktop vault discovery, and multi-keyword search."""
from __future__ import annotations

import json
from pathlib import Path

import connectors.obsidian_connector as oc
from actions.obsidian_tool import obsidian_action


def test_auto_setup_initializes_vault_and_persists_config(tmp_path: Path) -> None:
    vault_dir = tmp_path / "my_auto_vault"
    conn = oc.ObsidianConnector(vault_path=vault_dir)
    res = conn.auto_setup_vault(vault_path=vault_dir)

    assert res["ok"] is True
    assert (vault_dir / ".obsidian").is_dir()
    assert (vault_dir / "Daily Notes").is_dir()
    assert (vault_dir / "Projects").is_dir()
    assert (vault_dir / "Research").is_dir()
    assert (vault_dir / "Welcome.md").exists()

    saved = json.loads(oc.CONFIG_FILE.read_text(encoding="utf-8"))
    assert saved["connectors"]["obsidian"]["vault_path"] == str(vault_dir)
    assert saved["connectors"]["obsidian"]["enabled"] is True


def test_discover_desktop_vaults_prefers_open_vault(tmp_path: Path) -> None:
    closed_v = tmp_path / "VaultOld"
    open_v = tmp_path / "VaultActive"
    closed_v.mkdir()
    open_v.mkdir()

    oc.OBSIDIAN_APP_CONFIG.write_text(
        json.dumps({
            "vaults": {
                "a": {"path": str(closed_v), "ts": 200, "open": False},
                "b": {"path": str(open_v), "ts": 100, "open": True},
            }
        }),
        encoding="utf-8",
    )

    found = oc.discover_desktop_vaults()
    assert found[0] == open_v
    assert closed_v in found


def test_multi_keyword_search_and_tool_setup(tmp_path: Path, monkeypatch) -> None:
    vault_dir = tmp_path / "search_vault"
    conn = oc.ObsidianConnector(vault_path=vault_dir)
    conn.auto_setup_vault(vault_path=vault_dir)
    conn.write_note(
        "ESP32 Wiring Guide",
        "Use GPIO 21 for SDA and GPIO 22 for SCL. See [[I2C Sensors]] for pinout details.",
        tags=["hardware", "esp32", "pinout"],
    )

    # Multi-word non-contiguous query
    hits = conn.search_notes("esp32 pinout")
    assert len(hits) >= 1
    assert hits[0]["title"] == "ESP32 Wiring Guide"
    assert "I2C Sensors" in hits[0]["wikilinks"]

    monkeypatch.setattr(oc, "_obsidian_instance", conn)
    out = obsidian_action("search", query="esp32 pinout")
    assert "ESP32 Wiring Guide" in out

    setup_out = obsidian_action("setup", query=str(vault_dir))
    assert "Obsidian vault ready" in setup_out
