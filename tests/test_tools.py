"""Tools behind the dispatcher, with every outside service mocked."""
import json
import sys
from datetime import datetime

import pytest

MCP_SERVER = '''
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m: continue
    r = {"initialize": {"protocolVersion": "2024-11-05", "capabilities": {}, "serverInfo": {"name": "t", "version": "1"}},
         "tools/list": {"tools": [{"name": "echo", "description": "Echo", "inputSchema": {"type": "object"}}]},
         "tools/call": {"content": [{"type": "text", "text": "echo:" + str(m.get("params", {}).get("arguments"))}]}}[m["method"]]
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def test_every_declared_tool_can_be_dispatched(dispatcher):
    from importlib import import_module
    from core.tool_declarations import tool_names
    from core.tool_dispatcher import _ACTIONS
    from pathlib import Path
    main = Path("main.py").read_text(encoding="utf-8")
    for name in tool_names():
        if name in _ACTIONS:
            assert callable(getattr(import_module(_ACTIONS[name][0]), _ACTIONS[name][1]))
        else:
            assert hasattr(dispatcher, f"_t_{name}") or f'"{name}"' in main, name


def test_unknown_tool_and_forged_confirmation(dispatcher, tmp_path):
    assert "Unknown tool" in dispatcher.run("format_disk", {})
    victim = tmp_path / "victim.txt"
    victim.write_text("x")
    out = dispatcher.run("file_controller", {"action": "delete", "path": str(victim), "confirmed": "yes"})
    assert "NOT DONE YET" in out and dispatcher.last_status == "pending" and victim.exists()


def test_dry_run_through_dispatcher(dispatcher, broker):
    assert "Dry run" in dispatcher.run("dev_agent", {"description": "x", "dry_run": "true"})
    assert not broker.get_pending_approvals()


def test_run_skill(dispatcher):
    assert "437" in dispatcher.run("run_skill", {"skill": "calculator", "arguments": {"expression": "19*23"}})


def test_calculator_refuses_code():
    from skills.manager import execute_skill
    out = execute_skill("calculator", expression="__import__('os').getcwd()")
    assert "/" not in out or "error" in out.lower() or "invalid" in out.lower()


@pytest.mark.parametrize("spec,after,expected", [
    ("30 8 * * *", "2026-12-24T09:00", "2026-12-25T08:30"),
    ("0 9 * * 1-5", "2026-12-25T10:00", "2026-12-28T09:00"),
    ("*/15 * * * *", "2026-12-24T09:01", "2026-12-24T09:15"),
    ("0 0 29 2 *", "2026-01-01T00:00", "2028-02-29T00:00"),
])
def test_cron(spec, after, expected):
    from actions.task_scheduler import next_cron_run
    assert next_cron_run(spec, datetime.fromisoformat(after)) == datetime.fromisoformat(expected)


def test_scheduler_runs_due_tasks_and_rejects_nonsense():
    from actions.task_scheduler import TaskScheduler
    ran = []
    s = TaskScheduler(lambda prompt, task: ran.append(prompt))
    with pytest.raises(ValueError):
        s.add_task("x", "cron", "every tuesday")
    s.add_task("stretch", "interval", "60")
    tasks = s._load_tasks()
    tasks[0].next_run = 1
    s._save_tasks(tasks)
    s._tick()
    s._tick()
    assert ran == ["stretch"]


def test_mcp_client_talks_to_a_real_server(dispatcher, broker, tmp_path):
    from actions.mcp_client import MCPClient
    script = tmp_path / "server.py"
    script.write_text(MCP_SERVER)
    client = MCPClient()
    try:
        assert client.register_server("t", sys.executable, [str(script)])["tools"] == ["echo"]
        assert "echo:{'a': 1}" in client.call_tool("t", "echo", {"a": 1})["result"]
        assert not client.register_server("bad", "no-such-program-here")["ok"]
        assert [s["name"] for s in client.list_servers()] == ["t"]
    finally:
        client.close_all()


def test_smart_home(dispatcher, broker, monkeypatch):
    from actions import smart_home
    calls = []
    states = [{"entity_id": "light.desk", "state": "off", "attributes": {"friendly_name": "Desk lamp"}},
              {"entity_id": "lock.front", "state": "locked", "attributes": {"friendly_name": "Front door"}}]

    def fake(method, path, body=None):
        if method == "POST":
            calls.append((path, body))
        return states
    monkeypatch.setattr(smart_home, "_request", fake)
    assert "Done" in dispatcher.run("smart_home", {"action": "on", "entity": "desk lamp"})
    assert calls == [("services/light/turn_on", {"entity_id": "light.desk"})]
    assert "NOT DONE YET" in dispatcher.run("smart_home", {"action": "unlock", "entity": "front door"})
    assert len(calls) == 1
    broker.approve_action(broker.get_pending_approvals()[0]["id"])
    assert calls[1][0] == "services/lock/unlock"


def test_checkout_is_tier_3_and_only_opens_pages(dispatcher, broker, monkeypatch):
    from actions import purchase_assistant
    opened = []
    monkeypatch.setattr(purchase_assistant.webbrowser, "open", opened.append)
    dispatcher.run("shopping_cart", {"action": "add", "name": "Lamp", "url": "https://shop.example/lamp", "price": 20, "quantity": 2})
    assert "40.00" in dispatcher.run("shopping_cart", {"action": "list"})
    dispatcher.run("shopping_cart", {"action": "checkout"})
    pending = broker.get_pending_approvals()[0]
    assert pending["tier"] == 3 and not opened
    broker.approve_action(pending["id"])
    assert opened == ["https://shop.example/lamp"]


def test_knowledge_search(tmp_path):
    from actions.local_rag import get_local_rag
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "garden.md").write_text("Prune the roses in late winter before new growth.")
    (docs / "car.md").write_text("The car service is due every twelve months.")
    (docs / "passwords.txt").write_text("hunter2 roses")
    rag = get_local_rag()
    assert rag.index_path(str(docs))["files"] == 2
    best = rag.query("when should I prune roses?")[0]
    assert "late winter" in best["content"]
    assert not any("hunter2" in r["content"] for r in rag.query("hunter2"))
    assert rag.remove_source(best["source"]) and not rag.query("prune")


def test_connectors_hide_secrets_and_explain_errors():
    from connectors.connector_manager import ConnectorManager
    m = ConnectorManager()
    assert not m.fetch_data("slack")["ok"]
    fields = {f["key"]: "https://x.example" if "url" in f["key"] else "s3cret-token" for f in m._spec("home_assistant")["fields"]}
    assert m.configure_connector("home_assistant", fields)["ok"]
    assert "s3cret-token" not in json.dumps(m.list_connectors())
    assert m.get_settings("home_assistant")["token"] == "s3cret-token"
    m.disconnect_connector("home_assistant")
    assert not m.is_connected("home_assistant")


def test_dev_agent_builds_and_repairs(monkeypatch, isolated):
    from actions.dev_agent import DevAgent
    replies = iter(["print(1/0)", "print('works')"])
    monkeypatch.setattr("core.ai.generate_text", lambda *a, **k: f"FILE: main.py\n```python\n{next(replies)}\n```\n\nRUN: main.py")
    res = DevAgent(isolated / "projects").build_project("a tiny program", project_name="tiny")
    assert res["ok"] and res["fixes"] == 1 and "works" in res["output"], res


def test_dev_agent_cannot_write_outside_its_folder(tmp_path):
    from actions.dev_agent import _write_files
    with pytest.raises(ValueError):
        _write_files(tmp_path / "p", {"../escape.py": "x"})
    assert not (tmp_path / "escape.py").exists()


def test_image_generation_is_honest_without_a_backend(dispatcher):
    from actions.image_generation import get_image_generator
    res = get_image_generator().generate_image("a rose")
    assert res["ok"] is False


def test_trading_topics_cannot_be_monitored(dispatcher):
    out = dispatcher.run("manage_monitor", {"action": "add", "topic": "bitcoin price"})
    assert "bitcoin" not in dispatcher.run("manage_monitor", {"action": "list"}).lower(), out


def test_telemetry_starts_at_zero():
    from core.model_telemetry import get_model_telemetry
    t = get_model_telemetry()
    s = t.get_telemetry_summary()
    assert s["context"]["current"] == 0 and s["context"]["breakdown"] == {} and s["model_usage"]["total_requests"] == 0


def test_approval_text_says_what_will_happen(dispatcher):
    assert dispatcher._describe("file_controller", {"action": "delete", "path": "/tmp/a.txt"}) == "Delete /tmp/a.txt"
    assert dispatcher._describe("send_message", {"receiver": "Sam", "message_text": "Hi", "platform": "WhatsApp"}) == \
        "Send Sam a message: Hi (platform: WhatsApp)"
    assert "secret-value" not in dispatcher._describe("mcp_tool", {"server": "s", "tool": "t", "token": "secret-value"})
