"""Every test runs on throwaway files: no real memory, config, network services or approvals."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.dev_agent
import actions.local_rag
import actions.purchase_assistant
import actions.security_broker
import actions.task_scheduler
import actions.trace_logger
import core.agent_skills
import core.learning
import core.meeting
import core.move_in
import core.llm_client
import core.model_telemetry
import core.tts
import core.wake_word
import core.self_improvement
import connectors.obsidian_connector
import memory.config_manager
import memory.db
import memory.memory_architecture
import memory.memory_manager
import skills.catalog.hardware_controller
import skills.catalog.model_selector
import skills.manager


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config = tmp_path / "api_keys.json"
    config.write_text('{"mode": "local"}', encoding="utf-8")
    for module, name, value in (
        (memory.config_manager, "CONFIG_FILE", config),
        (memory.config_manager, "CONFIG_DIR", tmp_path),
        (core.llm_client, "CONFIG_PATH", config),
        (memory.memory_manager, "MEMORY_PATH", tmp_path / "long_term.json"),
        (memory.db, "DB_PATH", tmp_path / "rose.db"),
        (memory.memory_architecture, "TRACES_FILE", tmp_path / "traces.json"),
        (memory.memory_manager, "CONVERSATION_LOG_PATH", tmp_path / "conversations.json"),
        (actions.task_scheduler, "TASKS_FILE", tmp_path / "tasks.json"),
        (actions.purchase_assistant, "CART_FILE", tmp_path / "cart.json"),
        (actions.dev_agent, "PROJECTS_DIR", tmp_path / "projects"),
        (core.learning, "LESSONS_FILE", tmp_path / "lessons.json"),
        (core.self_improvement, "EVOLUTION_FILE", tmp_path / "skill_evolution.json"),
        (core.agent_skills, "LEARNED_DIR", tmp_path / "learned"),
        (skills.manager, "_STATE_FILE", tmp_path / "skills_state.json"),
        (skills.catalog.hardware_controller, "KB_FILE", tmp_path / "hardware_kb.json"),
        (skills.catalog.model_selector, "BENCHMARK_FILE", tmp_path / "benchmarks.json"),
        (connectors.obsidian_connector, "CONFIG_FILE", config),
        (connectors.obsidian_connector, "OBSIDIAN_APP_CONFIG", tmp_path / "obsidian.json"),
        (actions.local_rag, "_embed", lambda texts: None),
        (core.wake_word, "WAKE_DIR", tmp_path / "wake"),
        (core.move_in, "ROOT", tmp_path / "app"),
        (core.meeting, "FOLDER", tmp_path / "meetings"),
        (core.meeting, "_recorder", core.meeting.Recorder()),
        (core.tts, "VOICE_SAMPLE", tmp_path / "voice" / "sample.wav"),
    ):
        assert hasattr(module, name), f"{module.__name__}.{name} moved; tests would touch real data"
        monkeypatch.setattr(module, name, value)
    monkeypatch.setattr(core.model_telemetry, "_manager", core.model_telemetry.ModelTelemetryManager(tmp_path / "t.db"))
    return tmp_path


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch) -> Any:
    fresh = actions.security_broker.SecurityBroker()
    monkeypatch.setattr(actions.security_broker, "_broker", fresh)
    return fresh


@pytest.fixture
def dispatcher(broker: Any) -> Any:
    from core.tool_dispatcher import ToolDispatcher
    return ToolDispatcher(broker=broker)


@pytest.fixture
def server(dispatcher: Any) -> Any:
    from dashboard.server import DashboardServer
    return DashboardServer(dispatcher)


@pytest.fixture
def local(server: Any) -> TestClient:
    return TestClient(server.app, base_url="http://localhost:8000", client=("127.0.0.1", 5), headers={"Authorization": f"Bearer {server._local_token}"})
