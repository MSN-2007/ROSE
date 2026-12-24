"""Hardware, RAM and model skills, and the Slack, Telegram and WhatsApp connectors."""
import os

import pytest

from connectors.connector_manager import ConnectorManager
from skills.catalog import hardware_controller, model_selector, ram_optimizer

HW = {"ram_total_gb": 16, "ram_available_gb": 10, "vram_total_gb": 8, "vram_free_gb": 7,
      "backend": "cuda/nvidia", "installed_ollama_models": []}


def test_hardware_knowledge_and_gate(broker):
    assert "devices" in hardware_controller.scan_hardware()
    esp = hardware_controller.inspect_board("esp32")
    assert esp["found"] and "3.3V" in esp["profile"]["logic_voltage"]
    assert hardware_controller.learn_hardware("esp32", note="GPIO2 is the LED")["ok"]
    assert "GPIO2 is the LED" in hardware_controller.run("inspect", board="esp32")
    assert hardware_controller.send_serial_command("COM99", "PING")["dry_run"]
    assert hardware_controller.send_serial_command("COM99", "PING", dry_run=False)["status"] == "pending_approval"


def test_ram_optimizer_plans_and_protects(broker):
    assert "recommended_kills" in ram_optimizer.build_kill_plan()
    plan = ram_optimizer.prioritize_tasks(["voice", "image_gen", "backup"], available_ram_mb=2000)
    assert plan["execution_order"] and any(t["name"] == "image_gen" for t in plan["deferred_needs_ram"])
    assert ram_optimizer.kill_process(os.getpid(), dry_run=False)["blocked"]


def test_model_selector_fits_the_hardware():
    assert "qwen2.5-coder" in model_selector.select_best_model("coding", hw_override=HW)["recommended"]["model"]
    assert model_selector.select_best_model("vision", hw_override=HW)["recommended"]["model"] in (
        "qwen2.5vl:7b", "qwen2.5vl:3b", "llava:7b")


@pytest.mark.parametrize("cid", ["slack", "telegram", "whatsapp"])
def test_sending_waits_for_approval(broker, cid):
    m = ConnectorManager()
    assert cid in {c["id"] for c in m.list_connectors()} and broker.get_tier(f"{cid}_send") == 2
    assert m.send_message(cid, "someone", "Hello")["status"] == "dry_run"
    assert m.send_message(cid, "someone", "Hello", dry_run=False)["status"] == "pending_approval"
    assert len(broker.get_pending_approvals()) == 1
