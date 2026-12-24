"""Turns, learning, skills, wake word and prompts, with a scripted model."""
import time

import pytest


@pytest.fixture
def orchestrator(dispatcher, monkeypatch):
    """An orchestrator whose model replies with the queued (text, tool_calls) pairs."""
    from core import local_orchestrator as lo
    script, seen, events = [], [], []

    def stream(messages, tools=None, **_):
        seen.append((messages, tools))
        text, calls = script.pop(0)
        if text:
            yield {"type": "sentence", "text": text}
        yield {"type": "done", "content": text, "tool_calls": calls}
    monkeypatch.setattr(lo, "call_llm_stream", stream)

    async def on_event(e):
        events.append(e)
    o = lo.LocalOrchestrator({"learning_enabled": False}, dispatcher, on_event=on_event)
    monkeypatch.setattr(o, "_learn", lambda *a: None)
    o.script, o.seen, o.events = script, seen, events
    return o


def call(name, **args):
    return [{"function": {"name": name, "arguments": args}}]


async def test_turn_uses_a_tool_then_answers(orchestrator):
    orchestrator.script += [("", call("run_skill", skill="calculator", arguments={"expression": "6*7"})), ("It's 42.", [])]
    assert await orchestrator.handle_text("work out 6*7", speak=False) == "It's 42."
    assert "42" in orchestrator.seen[1][0][-1]["content"]
    assert any(e["type"] == "log" for e in orchestrator.events)


async def test_history_is_kept_and_reset(orchestrator):
    orchestrator.script += [("Hi Sam.", []), ("Sam.", [])]
    await orchestrator.handle_text("my name is Sam", speak=False)
    await orchestrator.handle_text("what is my name", speak=False)
    assert "my name is Sam" in str(orchestrator.seen[1][0])
    orchestrator.reset()
    assert not orchestrator._history


async def test_risky_tool_call_waits(orchestrator, broker):
    orchestrator.script += [("", call("dev_agent", description="wipe")), ("Waiting for you.", [])]
    await orchestrator.handle_text("please build it", speak=False)
    assert "NOT DONE YET" in orchestrator.seen[1][0][-1]["content"] and len(broker.get_pending_approvals()) == 1


async def test_endless_tool_loop_ends(orchestrator):
    orchestrator.script += [("", call("list_skills"))] * 30
    assert await orchestrator.handle_text("loop please", speak=False)
    assert len(orchestrator.seen) < 20


async def test_model_failure_is_reported(orchestrator):
    assert "went wrong" in await orchestrator.handle_text("the script is empty", speak=False)


@pytest.mark.parametrize("text,tool", [
    ("open Spotify", "open_app"), ("set the volume to 40%", "computer_settings"), ("weather in Pune", "weather_report"),
    ("what time is it?", ""), ("open the garage door", None), ("open the report and email it", None),
    ("tell me about volume 3 of the series", None),
])
def test_fast_intents(text, tool):
    from core.fast_intents import match_fast_intent
    intent = match_fast_intent(text)
    assert (intent[0] if intent else None) == tool


def test_wake_word():
    from core.wake_word import WakeGate
    g = WakeGate({"wake_word_enabled": True, "assistant_name": "ROSE"})
    assert g.filter("turn off the lights") is None
    assert g.filter("rosemary is a herb") is None
    assert g.filter("Hey Rose, turn off the lights") == "turn off the lights"
    assert g.filter("and the fan") == "and the fan"
    g._open_until = 0
    assert g.filter("and the fan") is None
    assert WakeGate({}).filter("anything") == "anything"


def test_learns_a_preference_and_uses_it(monkeypatch):
    from core import learning
    from core.prompting import build_system_prompt
    monkeypatch.setattr("core.ai.generate_text", lambda *a, **k: "Answer in metric units.")
    assert learning.learn_from_message("what's the time?") is None
    lesson = learning.learn_from_message("from now on use metric units")
    assert "Answer in metric units." in build_system_prompt()
    learning.add_lesson("Answer in metric units always.")
    assert len(learning.list_lessons()) == 1
    assert learning.delete_lesson(learning.list_lessons()[0]["id"]) and lesson
    assert "metric" not in build_system_prompt()


def test_one_off_requests_are_not_learned(monkeypatch):
    from core import learning
    monkeypatch.setattr("core.ai.generate_text", lambda *a, **k: "NONE")
    assert learning.learn_from_message("don't open that one") is None and not learning.list_lessons()


def test_learning_can_be_turned_off(monkeypatch):
    from core import learning
    from memory.config_manager import update_config
    update_config({"learning_enabled": False})
    monkeypatch.setattr("core.ai.generate_text", lambda *a, **k: pytest.fail("model called"))
    assert learning.learn_from_message("always be brief") is None


def test_new_skill_needs_approval_then_works(broker, monkeypatch):
    from core import agent_skills, learning
    monkeypatch.setattr("core.ai.generate_text", lambda *a, **k:
                        '{"name": "weekly-report", "description": "Write the weekly report", "instructions": "1. Read notes"}')
    steps = [{"name": n, "args": [], "ok": True} for n in ("web_search", "obsidian", "file_controller")]
    assert learning.propose_skill("weekly report", steps[:2]) is None
    assert learning.propose_skill("weekly report", steps) == "weekly-report"
    assert agent_skills.load_skill("weekly-report") is None
    broker.approve_action(broker.get_pending_approvals()[0]["id"])
    assert "Read notes" in agent_skills.load_skill("weekly-report")
    assert "weekly-report" in agent_skills.skills_prompt()
    assert agent_skills.delete_skill("weekly-report")


def test_bundled_skills_are_valid_and_protected():
    from core.agent_skills import delete_skill, list_agent_skills
    names = {s["name"] for s in list_agent_skills()}
    assert {"deep-research", "debug-code", "plan-my-day", "study-coach"} <= names
    assert not delete_skill("deep-research") and not delete_skill("../library/deep-research")


def test_tool_selection_is_relevant_and_bounded():
    from core.prompting import select_tools
    names = [t["function"]["name"] for t in select_tools("turn on the bedroom lights")]
    assert "smart_home" in names and len(names) <= 16


def test_memory_round_trip():
    from memory.memory_manager import forget, load_memory, remember
    remember("tea", "oolong", "preferences")
    assert load_memory()["preferences"]["tea"]["value"] == "oolong"
    forget("tea", "preferences")
    assert "tea" not in load_memory()["preferences"]


def test_config_updates_merge():
    from memory.config_manager import load_api_keys, update_config
    update_config({"city": "Pune"})
    update_config({"user_name": "Sam"})
    assert load_api_keys() == {"mode": "local", "city": "Pune", "user_name": "Sam"}
