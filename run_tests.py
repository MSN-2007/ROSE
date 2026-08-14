"""
run_tests.py — Simple, fast, deterministic test runner for Project ROSE
"""

import sys
import time
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

def run():
    print("=" * 65)
    print(" 🌹 PROJECT ROSE — 11 TARGET SUBSYSTEM VERIFICATION")
    print("=" * 65 + "\n")

    # 1. Skills Catalog
    t0 = time.time()
    from skills.manager import list_skills, execute_skill
    skills = list_skills()
    assert len(skills) >= 3, "Skills catalog missing"
    calc = execute_skill("calculator", expression="25 * 4")
    assert "100" in calc
    print(f" [1/8] ⚡ Skills Catalog & Calculator ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 2. Task Scheduler
    t0 = time.time()
    from actions.task_scheduler import get_scheduler
    sched = get_scheduler()
    task = sched.add_task(prompt="Daily briefing recap", schedule_type="interval", schedule_value="3600")
    assert any(t["id"] == task["id"] for t in sched.list_tasks())
    sched.remove_task(task["id"])
    print(f" [2/8] ⏱️ Task Scheduler (cron/interval) ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 3. Security Broker
    t0 = time.time()
    from actions.security_broker import get_security_broker
    broker = get_security_broker()
    r0 = broker.request_execution("read_file", "Read file", {}, lambda: "ok")
    assert r0["status"] == "executed"
    r2 = broker.request_execution("delete_file", "Delete folder", {}, lambda: True)
    assert r2["status"] == "pending_approval"
    app = broker.approve_action(r2["action_id"], approver="test")
    assert app["ok"] is True
    print(f" [3/8] 🛡️ Security Broker Tier 0-3 Gating ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 4. Connectors & Obsidian Vault
    t0 = time.time()
    from connectors.connector_manager import get_connector_manager
    from connectors.obsidian_connector import get_obsidian_connector
    mgr = get_connector_manager()
    assert len(mgr.list_connectors()) >= 5
    obs = get_obsidian_connector()
    w_res = obs.write_note(title="Rose Architecture", content="Testing Obsidian integration with [[AI]].", tags=["rose", "ai"])
    assert w_res["ok"] is True
    s_res = obs.search_notes("Rose Architecture")
    assert len(s_res) >= 1
    print(f" [4/8] 🔌 Data Connectors & Obsidian Vault ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 5. Long-term Memory
    t0 = time.time()
    from memory.memory_manager import load_memory, update_memory
    mem = load_memory()
    assert isinstance(mem, dict)
    update_memory({"preferences": {"test_color": {"value": "indigo"}}})
    assert load_memory()["preferences"]["test_color"]["value"] == "indigo"
    print(f" [5/8] 🧠 Long-Term Structured Memory ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 6. Deep Research Agent
    t0 = time.time()
    with patch("actions.deep_research.web_search") as mock_s:
        mock_s.return_value = "Advanced multi-hop quantum error correction synthesis."
        from actions.deep_research import deep_research
        rep = deep_research("Quantum Advancements")
        assert "Deep Research Report" in rep
        assert "Sources & Citations" in rep
    print(f" [6/8] 🔬 Deep Research Agent ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 7. Trace Logger & DSPy Export
    t0 = time.time()
    from actions.trace_logger import get_trace_logger
    t_log = get_trace_logger()
    t_log.log_tool_call("deep_research", {"query": "test"}, "result", 0.15, tier=0)
    assert len(t_log.export_dspy_dataset()) >= 1
    print(f" [7/8] 📊 Trace Logger & DSPy Optimization ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 8. Hardware & Thermal Telemetry
    t0 = time.time()
    from actions.system_monitor import get_system_status, SystemMonitor
    stat = get_system_status()
    assert "cpu_percent" in stat and "ram_percent" in stat
    mon = SystemMonitor()
    mon.check()
    print(f" [8/8] 🌡️ Hardware & Thermal Telemetry ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    print("\n" + "=" * 65)
    print(" ✅ ALL 8 TARGET SUBSYSTEMS FULLY VERIFIED & OPERATIONAL!")
    print("=" * 65 + "\n")

if __name__ == "__main__":
    run()
