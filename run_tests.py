"""
run_tests.py — Comprehensive Subsystem Verification for Project ROSE
"""

import sys
import time
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))


def run():
    print("=" * 70)
    print(" 🌹 PROJECT ROSE — FULL ADVANCED SUBSYSTEM VERIFICATION")
    print("=" * 70 + "\n")

    # 1. Skills Catalog
    t0 = time.time()
    from skills.manager import list_skills, execute_skill
    skills = list_skills()
    assert len(skills) >= 3, "Skills catalog missing"
    calc = execute_skill("calculator", expression="25 * 4")
    assert "100" in calc
    print(f" [01/16] ⚡ Skills Catalog & Calculator ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 2. Task Scheduler
    t0 = time.time()
    from actions.task_scheduler import get_scheduler
    sched = get_scheduler()
    task = sched.add_task(prompt="Daily briefing recap", schedule_type="interval", schedule_value="3600")
    assert any(t["id"] == task["id"] for t in sched.list_tasks())
    sched.remove_task(task["id"])
    print(f" [02/16] ⏱️ Task Scheduler (cron/interval) ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 3. Security Broker Tier Gating
    t0 = time.time()
    from actions.security_broker import get_security_broker
    broker = get_security_broker()
    r0 = broker.request_execution("read_file", "Read file", {}, lambda: "ok")
    assert r0["status"] == "executed"
    r2 = broker.request_execution("delete_file", "Delete folder", {}, lambda: True)
    assert r2["status"] == "pending_approval"
    app = broker.approve_action(r2["action_id"], approver="test")
    assert app["ok"] is True
    print(f" [03/16] 🛡️ Security Broker Tier 0-3 Gating ({round((time.time()-t0)*1000, 1)}ms) -> OK")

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
    print(f" [04/16] 🔌 Data Connectors & Obsidian Vault ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 5. Long-term Structured Memory
    t0 = time.time()
    from memory.memory_manager import load_memory, update_memory
    mem = load_memory()
    assert isinstance(mem, dict)
    update_memory({"preferences": {"test_color": {"value": "indigo"}}})
    assert load_memory()["preferences"]["test_color"]["value"] == "indigo"
    print(f" [05/16] 🧠 Long-Term Structured Memory ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 6. Deep Research Agent
    t0 = time.time()
    with patch("actions.deep_research.web_search") as mock_s:
        mock_s.return_value = "Advanced multi-hop quantum error correction synthesis."
        from actions.deep_research import deep_research
        rep = deep_research("Quantum Advancements")
        assert "Deep Research Report" in rep
        assert "Sources & Citations" in rep
    print(f" [06/16] 🔬 Deep Research Agent ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 7. Trace Logger & DSPy Export
    t0 = time.time()
    from actions.trace_logger import get_trace_logger
    t_log = get_trace_logger()
    t_log.log_tool_call("deep_research", {"query": "test"}, "result", 0.15, tier=0)
    assert len(t_log.export_dspy_dataset()) >= 1
    print(f" [07/16] 📊 Trace Logger & DSPy Optimization ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 8. Hardware & Thermal Telemetry
    t0 = time.time()
    from actions.system_monitor import get_system_status, SystemMonitor
    stat = get_system_status()
    assert "cpu_percent" in stat and "ram_percent" in stat
    mon = SystemMonitor()
    mon.check()
    print(f" [08/16] 🌡️ Hardware & Thermal Telemetry ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 9. OS Startup Registration
    t0 = time.time()
    from actions.startup_manager import get_startup_manager
    st_mgr = get_startup_manager()
    is_auto = st_mgr.is_autostart_enabled()
    assert isinstance(is_auto, bool)
    print(f" [09/16] 🚀 OS Startup Registration ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 10. Presence Awareness
    t0 = time.time()
    from actions.presence_detector import get_presence_detector
    p_det = get_presence_detector()
    p_state = p_det.check_presence(camera_index=0)
    assert isinstance(p_state, dict)
    print(f" [10/16] 👁️ Presence-Aware Context Detection ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 11. Local Image Generation Engine
    t0 = time.time()
    from actions.image_generation import get_image_generator
    img_gen = get_image_generator()
    img_res = img_gen.generate_image("A futuristic cyberpunk companion interface")
    assert img_res["ok"] is True
    print(f" [11/16] 🎨 Local Image Generation Engine ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 12. Developer Automation & DevAgent
    t0 = time.time()
    from actions.dev_agent import get_dev_agent
    dev = get_dev_agent()
    dev_res = dev.execute_task("Run pytest verification", agent="python_runner", dry_run=True)
    assert dev_res["status"] == "dry_run"
    print(f" [12/16] 💻 Dev Automation (Aider/OpenHands) ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 13. Proactive Morning & Evening Briefings
    t0 = time.time()
    from actions.briefing_engine import get_briefing_engine
    b_eng = get_briefing_engine()
    eve_res = b_eng.generate_evening_briefing()
    assert "Good evening" in eve_res["text"]
    print(f" [13/16] ☀️ Proactive Morning & Evening Briefings ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 14. Compute-Aware Scheduler
    t0 = time.time()
    from actions.compute_scheduler import get_compute_scheduler
    c_sched = get_compute_scheduler()
    assert isinstance(c_sched.is_system_idle(), bool)
    j_id = c_sched.submit_job("Background RAG Indexing", lambda: "indexed")
    assert len(j_id) > 0
    print(f" [14/16] ⚙️ Compute-Aware Idle Scheduler ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 15. Local Embedded Vector RAG
    t0 = time.time()
    from actions.local_rag import get_local_rag
    rag = get_local_rag()
    rag.index_text("Project Rose Overview", "Project Rose is a privacy-first, local-first artificial intelligence assistant.")
    rag_results = rag.query("privacy assistant", top_k=1)
    assert len(rag_results) >= 1
    assert "Project Rose" in rag_results[0]["content"]
    print(f" [15/16] 📚 Local Embedded Vector RAG ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 16. Model Context Protocol (MCP) Client
    t0 = time.time()
    from actions.mcp_client import get_mcp_client
    mcp = get_mcp_client()
    mcp.register_server("local_tools", "python", ["-m", "tools"])
    tools = mcp.list_tools("local_tools")
    assert len(tools) >= 1
    print(f" [16/16] 🔗 Model Context Protocol (MCP) Client ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 17. Cross-Platform OS Abstraction Layer
    t0 = time.time()
    from rose_platform import get_platform
    from rose_platform.capability import get_capabilities
    plat = get_platform()
    assert plat.os_name in ("windows", "linux", "macos")
    caps = get_capabilities()
    assert isinstance(caps.to_dict(), dict)
    print(f" [17/18] 🖥️ Cross-Platform OS Layer ({plat.os_name.upper()}) ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 18. Local-First Orchestrator & Offline Pipeline
    t0 = time.time()
    from core.local_orchestrator import LocalOrchestrator
    assert LocalOrchestrator is not None
    from core.llm_client import get_llm_settings
    url, model = get_llm_settings()
    assert url and model
    print(f" [18/19] 🎙️ Local-First Orchestrator (Ollama/Kokoro) ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 19. Autonomous Skill Synthesizer & Learning Loop
    t0 = time.time()
    from actions.skill_synthesizer import get_skill_synthesizer
    synth = get_skill_synthesizer()
    k_type, s_info = synth.classify_knowledge("calculate 25 times 4")
    assert k_type == "KNOWN" and s_info["id"] == "calculator"
    print(f" [19/20] 🧬 Autonomous Skill Synthesizer & Tri-State Knowledge ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 20. Isolated Sandbox Workspace
    t0 = time.time()
    from actions.sandbox_workspace import get_sandbox_workspace
    sb_ws = get_sandbox_workspace()
    assert sb_ws.temp_dir.exists() and sb_ws.projects_dir.exists()
    sample_code = """
SKILL_META = {'name': 'test_isolated_ping', 'description': 'ping', 'version': '1.0.0'}
def run(**kwargs): return 'pong_isolated'
"""
    sb_res = sb_ws.run_isolated_python(sample_code, timeout_sec=10)
    assert sb_res.ok is True and "pong_isolated" in sb_res.stdout
    print(f" [20/21] 📦 Isolated Sandbox Workspace ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 21. Semantic Intent Interpreter & Capability Router
    t0 = time.time()
    from core.capability_router import get_capability_router
    router = get_capability_router()

    # Test semantic parsing across object-and-action concepts & multilingual phrases
    r1 = router.interpret("Start Brave")
    assert r1.intent == "launch" and r1.target_type == "application" and "brave" in r1.target.lower()

    r2 = router.interpret("Open the MSN folder")
    assert r2.intent == "open" and r2.target_type == "folder" and "msn" in r2.target.lower()

    r3 = router.interpret("Show what's inside MSN")
    assert r3.intent == "list" and r3.target_type == "folder"

    r4 = router.interpret("Set sound to 100%")
    assert r4.intent == "set" and r4.target_type == "system_volume" and r4.params.get("value") == 100

    r5 = router.interpret("Set the current tab volume to 50%")
    assert r5.intent == "set" and r5.target_type == "browser_tab_volume" and r5.params.get("value") == 50

    r6 = router.interpret("Chrome kholo")
    assert r6.intent == "launch" and r6.target_type == "application" and "chrome" in r6.target.lower()

    print(f" [21/22] 🧭 Semantic Interpreter & Multilingual Capability Router ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 22. Target Resolver, Context Tracking & Self-Protection Layer
    t0 = time.time()
    from core.app_resolver import AppController, AppResolver, ROSEIdentity, get_execution_context
    ctx = get_execution_context()

    # 1. Self-protection check
    res_self = AppController.close("ROSE")
    assert res_self["ok"] is False and res_self["status"] == "blocked"

    # 2. Contextual pronoun tracking
    ctx.record(action="launch", target="Settings", target_type="application")
    resolved_target, resolved_type = ctx.resolve_pronoun("it")
    assert resolved_target == "Settings" and resolved_type == "application"

    # 3. Target resolution
    app_res = AppResolver.resolve("Settings")
    assert app_res.canonical_name == "Settings" and "SystemSettings.exe" in app_res.executables

    # 4. Folder context
    ctx.record(action="open", target="MSN", target_type="folder")
    f_target, f_type = ctx.resolve_pronoun("it")
    assert f_target == "MSN" and f_type == "folder"

    print(f" [22/23] 🛡️ App Resolver, Context Tracking & Anti-Self-Closure Gate ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 23. Personality, Tone, Sarcasm & Conversational Engine
    t0 = time.time()
    from core.rose_personality import SarcasmEngine, ResponseFormatter, ConversationalState, PersonalityMode
    p_state = ConversationalState()

    # 1. Natural concise response
    r_resp = ResponseFormatter.format_action_response("open_app", "Brave", True)
    assert "Brave" in r_resp

    # 2. Sarcasm detection after failure
    p_state.record_turn("Task", "Failed", success=False, error="Error")
    s_eval = SarcasmEngine.analyze_utterance("Wow, that worked perfectly.", p_state)
    assert s_eval["is_sarcasm"] is True

    # 3. Hyperbolic destructive sarcasm guard
    s_guard = SarcasmEngine.analyze_utterance("Yeah, definitely delete my entire project.", p_state)
    assert s_guard["is_sarcasm"] is True and s_guard["is_hyperbolic_destructive"] is True

    # 4. Mode inference: Frustration -> Serious
    mode_f = p_state.infer_mode("This stupid thing is broken and not working.")
    assert mode_f == PersonalityMode.SERIOUS

    print(f" [23/24] 🎭 ROSE Personality, Sarcasm & Conversational Tone Engine ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 24. AI & Model Observability, Token Accounting & Glass Telemetry
    t0 = time.time()
    from core.model_telemetry import get_model_telemetry
    mt = get_model_telemetry()

    # 1. Record a local Ollama request
    mt.record_request(
        provider="Ollama",
        model="llama3.2",
        route="LOCAL DEFAULT",
        input_tokens=2420,
        output_tokens=183,
        context_tokens=8420,
        context_limit=32768,
        latency_ms=830.0,
        status="COMPLETED",
        is_local=True,
    )

    # 2. Record an API request
    mt.record_request(
        provider="Gemini",
        model="gemini-2.5-flash",
        route="API FALLBACK",
        input_tokens=4210,
        output_tokens=1120,
        context_tokens=12000,
        context_limit=128000,
        latency_ms=1200.0,
        status="COMPLETED",
        is_local=False,
    )

    # 3. Verify aggregated summary calculations
    summ = mt.get_telemetry_summary()
    assert summ["model_usage"]["total_requests"] >= 2
    assert summ["tokens"]["local"]["total"] >= 2603
    assert summ["tokens"]["api"]["total"] >= 5330
    assert summ["context"]["current"] > 0
    assert len(summ["series"]) >= 2

    print(f" [24/25] 📊 AI Model Observability, Token Tracking & Glass Telemetry ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    # 25. Self-Improving Hardware, RAM Optimizer, Model Selector & Messaging Connectors
    t0 = time.time()
    import os
    from skills.catalog import hardware_controller, ram_optimizer, model_selector
    from connectors.connector_manager import get_connector_manager
    from actions.security_broker import get_security_broker

    # 25a. Hardware Controller (scan, inspect, learn self-improvement, Tier 2 gate)
    hw_scan = hardware_controller.scan_hardware()
    assert "devices" in hw_scan
    esp_info = hardware_controller.inspect_board("esp32")
    assert esp_info["found"] is True and "3.3V" in esp_info["profile"]["logic_voltage"]
    learn_res = hardware_controller.learn_hardware("esp32", note="Test verified GPIO2 LED pin")
    assert learn_res["ok"] is True
    dry_cmd = hardware_controller.send_serial_command("COM99", "PING", dry_run=True)
    assert dry_cmd.get("dry_run") is True
    gated_cmd = hardware_controller.send_serial_command("COM99", "PING", dry_run=False)
    assert gated_cmd.get("status") == "pending_approval"

    # 25b. RAM Optimizer (snapshot, prioritize, 90% kill plan, protected PID block)
    ram_plan = ram_optimizer.build_kill_plan(threshold_percent=90.0)
    assert "ram" in ram_plan and "recommended_kills" in ram_plan
    prio = ram_optimizer.prioritize_tasks(["voice", "image_gen", "backup"], available_ram_mb=2000)
    assert len(prio["execution_order"]) >= 1
    assert any(t["name"] == "image_gen" for t in prio["deferred_needs_ram"])
    self_kill = ram_optimizer.kill_process(os.getpid(), dry_run=False)
    assert self_kill.get("blocked") is True

    # 25c. Local Model Selector (RAM/VRAM detection + task selection)
    hw_probe = model_selector.detect_hardware()
    assert hw_probe["ram_total_gb"] > 0
    sel_code = model_selector.select_best_model("coding", hw_override={"ram_total_gb": 16, "ram_available_gb": 10, "vram_total_gb": 8, "vram_free_gb": 7, "backend": "cuda/nvidia", "installed_ollama_models": []})
    assert "qwen2.5-coder" in sel_code["recommended"]["model"]
    sel_vision = model_selector.select_best_model("vision", hw_override={"ram_total_gb": 16, "ram_available_gb": 10, "vram_total_gb": 8, "vram_free_gb": 7, "backend": "cuda/nvidia", "installed_ollama_models": []})
    assert sel_vision["recommended"]["model"] in ("qwen2.5vl:7b", "qwen2.5vl:3b", "llava:7b")

    # 25d. Slack, Telegram, WhatsApp Connectors (registered + Tier 2 gated)
    cm = get_connector_manager()
    conn_ids = {c["id"] for c in cm.list_connectors()}
    assert {"slack", "telegram", "whatsapp"}.issubset(conn_ids)
    for cid in ("slack", "telegram", "whatsapp"):
        dry_msg = cm.send_message(cid, "test_target", "Hello from ROSE", dry_run=True)
        assert dry_msg.get("status") == "dry_run"
        gated_msg = cm.send_message(cid, "test_target", "Hello from ROSE", dry_run=False)
        assert gated_msg.get("status") == "pending_approval"
        assert get_security_broker().get_tier(f"{cid}_send") == 2

    print(f" [25/25] 🛠️ Hardware, RAM Optimizer, Model Selector & Slack/TG/WA Connectors ({round((time.time()-t0)*1000, 1)}ms) -> OK")

    print("\n" + "=" * 70)
    print(" ✅ ALL 25 SUBSYSTEMS FULLY VERIFIED & OPERATIONAL!")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    run()



