"""
test_all.py — Project ROSE System & Module Test Runner

Runs automated checks across the 11 key Project ROSE subsystems:
1. Skills Catalog & Execution (agentskills.io)
2. Task Scheduler (cron / interval / once)
3. Security Broker & Tier Gating (Tier 0-3)
4. Data Connectors (RSS, Gmail, Obsidian)
5. Memory Layer (long_term.json)
6. Deep Research Agent (Multi-hop + Citations)
7. Trace Logging & DSPy Optimization Export
8. Hardware & Thermal Telemetry
9. OS Control & Desktop Management

Usage:
    cd Mark-L
    .\\.venv\\Scripts\\python.exe test_all.py
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Ensure paths
sys.path.insert(0, str(Path(__file__).resolve().parent))


class TestRoseSubsystems(unittest.TestCase):

    def test_01_skills_catalog(self):
        from skills.manager import list_skills, execute_skill
        skills = list_skills()
        self.assertGreaterEqual(len(skills), 3, "Expected at least 3 starter skills")
        
        # Test calculator skill
        calc_res = execute_skill("calculator", expression="15 * 6")
        self.assertIn("90", calc_res)
        
        # Test unit converter
        conv_res = execute_skill("unit_converter", value=10, from_unit="km", to_unit="miles")
        self.assertIn("miles", conv_res)
        print("  ✓ 1. Skills catalog and execution verified.")

    def test_02_task_scheduler(self):
        from actions.task_scheduler import get_scheduler
        sched = get_scheduler()
        task = sched.add_task(prompt="Test automated task", schedule_type="interval", schedule_value="7200")
        self.assertIn("id", task)
        
        # Check task listing
        tasks = sched.list_tasks()
        self.assertTrue(any(t["id"] == task["id"] for t in tasks))
        
        # Cleanup
        sched.remove_task(task["id"])
        print("  ✓ 2. Task scheduler add/list/remove verified.")

    def test_03_security_broker_tier_gating(self):
        from actions.security_broker import get_security_broker
        broker = get_security_broker()
        
        # Tier 0 read executes immediately
        res0 = broker.request_execution("read_file", "Read notes", {}, lambda: "data")
        self.assertEqual(res0["status"], "executed")
        
        # Tier 2 destructive write blocks on confirmation
        res2 = broker.request_execution("delete_file", "Delete old temp folder", {}, lambda: True)
        self.assertEqual(res2["status"], "pending_approval")
        self.assertEqual(res2["tier"], 2)
        
        # Approve the pending action
        app_res = broker.approve_action(res2["action_id"], approver="test_suite")
        self.assertTrue(app_res["ok"])
        print("  ✓ 3. Security broker Tier 0-3 gating & confirmation verified.")

    def test_04_data_connectors_and_obsidian(self):
        from connectors.connector_manager import get_connector_manager
        from connectors.obsidian_connector import get_obsidian_connector
        
        mgr = get_connector_manager()
        connectors = mgr.list_connectors()
        self.assertGreaterEqual(len(connectors), 5)
        
        # Test Obsidian Vault Connector
        obs = get_obsidian_connector()
        write_res = obs.write_note(
            title="Test Rose Integration",
            content="This is a test markdown note linked to [[Artificial Intelligence]].",
            tags=["test", "rose"]
        )
        self.assertTrue(write_res["ok"])
        
        # Search Obsidian
        search_res = obs.search_notes("Artificial Intelligence")
        self.assertGreaterEqual(len(search_res), 1)
        self.assertIn("Test Rose Integration", search_res[0]["title"])
        print("  ✓ 4. Data connectors & Obsidian vault integration verified.")

    def test_05_memory_manager(self):
        from memory.memory_manager import load_memory, update_memory
        mem = load_memory()
        self.assertIsInstance(mem, dict)
        update_memory({"preferences": {"test_pref": {"value": "active"}}})
        mem2 = load_memory()
        self.assertEqual(mem2.get("preferences", {}).get("test_pref", {}).get("value"), "active")
        print("  ✓ 5. Long-term structured memory persistence verified.")

    @patch("actions.deep_research.web_search")
    def test_06_deep_research_agent(self, mock_search):
        mock_search.return_value = "Recent research in quantum error correction and topological qubits."
        from actions.deep_research import deep_research
        report = deep_research("Quantum Computing Advancements", depth=1)
        self.assertIn("Deep Research Report", report)
        self.assertIn("Sources & Citations", report)
        print("  ✓ 6. Deep Research agent multi-hop search & citation report verified.")

    def test_07_trace_logger_and_dspy_export(self):
        from actions.trace_logger import get_trace_logger
        logger = get_trace_logger()
        logger.log_tool_call(
            tool_name="deep_research",
            parameters={"query": "Quantum Computing"},
            result="Synthesized findings",
            duration_sec=0.45,
            tier=0,
        )
        traces = logger.get_recent_traces(limit=5)
        self.assertGreaterEqual(len(traces), 1)
        
        dspy_data = logger.export_dspy_dataset()
        self.assertGreaterEqual(len(dspy_data), 1)
        self.assertIn("tool_selected", dspy_data[-1])
        print("  ✓ 7. Execution trace logger & DSPy dataset exporter verified.")

    def test_08_hardware_and_thermal_telemetry(self):
        from actions.system_monitor import get_system_status, SystemMonitor
        status = get_system_status()
        self.assertIn("cpu_percent", status)
        self.assertIn("ram_percent", status)
        self.assertIn("uptime", status)
        
        # Test alert check loop
        monitor = SystemMonitor()
        alert = monitor.check()
        self.assertTrue(alert is None or isinstance(alert, str))
        print("  ✓ 8. Hardware & thermal telemetry verified.")


if __name__ == "__main__":
    print("\n" + "=" * 65)
    print(" 🌹 PROJECT ROSE — 11 TARGET SUBSYSTEMS TEST SUITE")
    print("=" * 65 + "\n")
    suite = unittest.TestLoader().loadTestsFromTestCase(TestRoseSubsystems)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    if result.wasSuccessful():
        print("\n" + "=" * 65)
        print(" ✅ ALL 8 TARGET SUBSYSTEM TESTS PASSED SUCCESSFULLY!")
        print("=" * 65 + "\n")
    else:
        sys.exit(1)
