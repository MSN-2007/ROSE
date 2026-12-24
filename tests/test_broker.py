"""Tier gating: nothing that can lose, send, run or spend happens without approval."""
import pytest

GATED = [
    ("file_controller", {"action": "delete", "path": "x"}), ("file_controller", {"action": "move", "path": "x"}),
    ("send_message", {"receiver": "a", "message_text": "b"}), ("dev_agent", {"description": "x"}),
    ("code_helper", {"action": "run"}), ("computer_settings", {"action": "shutdown"}),
    ("computer_settings", {"description": "please restart the computer"}),
    ("smart_home", {"action": "unlock", "entity": "lock.front_door"}), ("smart_home", {"action": "open", "entity": "cover.garage"}),
    ("smart_home", {"action": "off", "entity": "mystery"}), ("shopping_cart", {"action": "checkout"}),
    ("mcp_tool", {"server": "s", "tool": "t"}), ("mcp_add_server", {"name": "s", "command": "c"}),
    ("learn_skill", {"task_name": "x"}), ("install_skill", {"source": "x"}), ("create_skill", {"name": "x"}),
    ("a_tool_nobody_declared", {}),
]
OPEN = [
    ("file_controller", {"action": "read", "path": "x"}), ("web_search", {"query": "x"}), ("ocr", {}),
    ("smart_home", {"action": "on", "entity": "light.desk"}), ("shopping_cart", {"action": "add", "name": "x"}),
    ("use_skill", {"name": "x"}), ("read_connector", {"connector": "rss"}), ("knowledge_search", {"query": "x"}),
]


@pytest.mark.parametrize("tool,params", GATED)
def test_gated_tools_wait_for_approval(broker, tool, params):
    ran = []
    res = broker.request_execution(tool, "d", params, lambda: ran.append(1))
    assert res["status"] == "pending_approval" and not ran


@pytest.mark.parametrize("tool,params", OPEN)
def test_safe_tools_run_at_once(broker, tool, params):
    assert broker.request_execution(tool, "d", params, lambda: "ok")["status"] == "executed"


def test_overwriting_a_file_is_gated_but_creating_one_is_not(broker, tmp_path):
    (tmp_path / "old.txt").write_text("keep")
    new = {"action": "create_file", "path": str(tmp_path), "name": "new.txt"}
    assert broker.get_tier("file_controller", new) == 1
    assert broker.get_tier("file_controller", {**new, "name": "old.txt"}) == 2


def test_approval_runs_the_action_exactly_once(broker):
    ran, events = [], []
    broker.add_listener(lambda event, entry, result: events.append(event))
    action = broker.request_execution("delete_file", "d", {}, lambda: ran.append(1))["action_id"]
    assert broker.approve_action(action)["ok"]
    assert not broker.approve_action(action)["ok"]
    assert ran == [1] and events == ["pending", "executed"]


def test_rejection_never_runs(broker):
    ran = []
    action = broker.request_execution("delete_file", "d", {}, lambda: ran.append(1))["action_id"]
    assert broker.reject_action(action)["ok"]
    assert not broker.approve_action(action)["ok"] and not ran


def test_dry_run_changes_nothing(broker):
    ran = []
    assert broker.request_execution("delete_file", "d", {}, lambda: ran.append(1), dry_run=True)["status"] == "dry_run"
    assert not ran and not broker.get_pending_approvals()


def test_spoken_approval_only_matches_clear_answers(broker):
    assert broker.match_reply("approve") == "approve"
    assert broker.match_reply("reject") == "reject"
    assert broker.match_reply("I don't approve of that film") is None


def test_secrets_are_not_logged(broker, isolated):
    broker.request_execution("web_search", "d", {"token": "s3cr3t-value"}, lambda: "ok")
    assert broker.get_audit_log()[-1]["parameters"] == {"token": "•••"}
    assert not any(b"s3cr3t-value" in f.read_bytes() for f in isolated.glob("rose.db*"))


def test_legacy_router_is_gated_too(broker, monkeypatch):
    from core.capability_router import CapabilityRouter, SemanticRequest
    router, ran = CapabilityRouter(), []
    router._handlers[("delete", "file")] = lambda req: ran.append(1)
    reply = router.execute(SemanticRequest(intent="delete", target_type="file", target="x"))
    assert "approval" in reply and not ran
