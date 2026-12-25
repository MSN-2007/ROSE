"""
core/tool_dispatcher.py — the only path from a model to an action.

Gemini, the local model, the dashboard and the scheduler all call
ToolDispatcher.run(). It asks the security broker for a tier, runs Tier 0-1
immediately and queues Tier 2-3 until the user approves. Tools are imported on
first use, so one missing library disables one tool rather than the app.
"""
from __future__ import annotations

import threading
import time
from importlib import import_module
from typing import Any, Callable

from actions.security_broker import SecurityBroker, get_security_broker
from actions.trace_logger import current_run
from core.extras import explain
from core.outside_text import READS_CODE, READS_OUTSIDE, OutsideText

# tool -> (module, function). Called as fn(parameters=..., player=ui[, speak=...]).
_ACTIONS: dict[str, tuple[str, str]] = {
    "open_app": ("actions.open_app", "open_app"),
    "weather_report": ("actions.weather_report", "weather_action"),
    "browser_control": ("actions.browser_control", "browser_control"),
    "file_controller": ("actions.file_controller", "file_controller"),
    "send_message": ("actions.send_message", "send_message"),
    "reminder": ("actions.reminder", "reminder"),
    "youtube_video": ("actions.youtube_video", "youtube_video"),
    "computer_settings": ("actions.computer_settings", "computer_settings"),
    "desktop_control": ("actions.desktop", "desktop_control"),
    "code_helper": ("actions.code_helper", "code_helper"),
    **{name: ("actions.coder", name) for name in
       ("list_code", "read_code", "search_code", "write_code", "edit_code", "run_command")},
    "write_3d_page": ("actions.page_3d", "write_3d_page"),
    "dev_agent": ("actions.dev_agent", "dev_agent"),
    "web_search": ("actions.web_search", "web_search"),
    "file_processor": ("actions.file_processor", "file_processor"),
    "computer_control": ("actions.computer_control", "computer_control"),
    "game_updater": ("actions.game_updater", "game_updater"),
    "flight_finder": ("actions.flight_finder", "flight_finder"),
    "daily_briefing": ("actions.briefing_engine", "daily_briefing"),
    "read_connector": ("connectors.connector_manager", "read_connector"),
    "send_connector_message": ("connectors.connector_manager", "send_connector_message"),
    "smart_home": ("actions.smart_home", "smart_home"),
    "shopping_cart": ("actions.purchase_assistant", "shopping_cart"),
    "ocr": ("actions.ocr", "ocr"),
    "sort_files": ("actions.sort_files", "sort_files"),
    "money": ("actions.money", "money"),
    "study": ("actions.study", "study"),
    "spot_tasks": ("actions.spot_tasks", "spot_tasks"),
    "meeting": ("core.meeting", "meeting"),
    "activity_report": ("actions.trace_logger", "activity_report"),
    "use_skill": ("core.agent_skills", "use_skill"),
    "create_skill": ("core.agent_skills", "create_skill"),
    "learn_lesson": ("core.learning", "learn_lesson"),
}
_WANTS_SPEAK = {"file_processor", "game_updater", "flight_finder", "code_helper", "youtube_video"}


class ToolDispatcher:
    def __init__(
        self,
        ui: Any = None,
        speak: Callable[[str], None] | None = None,
        overrides: dict[str, Callable[[dict[str, Any]], str]] | None = None,
        broker: SecurityBroker | None = None,
    ) -> None:
        self._ui = ui
        self._speak = speak
        self._overrides = overrides or {}
        self._broker = broker or get_security_broker()
        self._local = threading.local()
        self.outside = OutsideText()

    @property
    def last_status(self) -> str:
        """Outcome of the last run() on this thread: ok | error | pending | dry_run."""
        return getattr(self._local, "status", "ok")

    @property
    def last_action_id(self) -> str:
        """Broker id of the last run() on this thread, to match it with a later approval."""
        return getattr(self._local, "action_id", "")

    def run(self, name: str, args: dict[str, Any] | None = None, by_user: bool = False) -> str:
        """Run a tool or queue it for approval. Never raises. Blocking: call from a worker thread.

        `by_user` is for buttons the user pressed, where no model chose the call."""
        args = dict(args) if isinstance(args, dict) else {}
        args.pop("confirmed", None)   # only the user can confirm, through the broker
        dry_run = str(args.pop("dry_run", "")).lower() in ("true", "1", "yes")
        if name not in self._overrides and name not in _ACTIONS and not hasattr(self, f"_t_{name}"):
            self._local.status = "error"
            return f"Unknown tool: {name}"
        if name == "file_processor" and not args.get("file_path") and getattr(self._ui, "current_file", None):
            args["file_path"] = self._ui.current_file

        if name == "smart_home":
            self._resolve_device(args)
        if name == "sort_files" and args.get("action") == "apply" and not args.get("plan"):
            from memory.db import read_note
            args["plan"] = read_note("sort_plan", {}).get("id", "")   # the plan the user sees is the one that runs
        if missing := self._missing(name, args):
            self._local.status = "error"
            return f"{name} was not run: {', '.join(missing)} is missing. Call it again with every detail."
        description = self._describe(name, args)
        concern = "" if by_user else self.outside.concern(name, args)
        if name == "run_command":
            from core.code_check import check_code
            if problems := check_code(str(args.get("command") or ""), ".sh"):
                concern = f"Careful: this command {' and '.join(problems)}."
        approved = bool(concern) or self._broker.classify_tier(name, args) >= 2
        run_id = current_run.get()   # an approved step may run later, on another thread
        res = self._broker.request_execution(
            tool_name=name, description=description, parameters=args,
            execute_fn=lambda: self._execute(name, args, approved, run_id), dry_run=dry_run, concern=concern)

        status = res.get("status")
        self._local.action_id = res.get("action_id", "")
        if status == "executed":
            self._local.status = "ok"
            result = str(res.get("result") or "Done.")
            return result if by_user else self.outside.mark(name, result)
        if status == "pending_approval":
            self._local.status = "pending"
            return (f"NOT DONE YET. This needs the user's approval: {description}. Tell them it is waiting in "
                    "Approvals, or that they can say 'approve' or 'reject'. Do not call the tool again.")
        if status == "dry_run":
            self._local.status = "dry_run"
            return f"Dry run only, nothing changed. This would run: {description}"
        self._local.status = "error"
        return f"{name} failed: {res.get('error', 'unknown error')}"

    def _missing(self, name: str, args: dict[str, Any]) -> list[str]:
        """Required details left out of a call that needs approval, so the user is never asked to approve nothing."""
        if self._broker.classify_tier(name, args) < 2:
            return []   # harmless tools ask for what they need themselves
        from core.tool_declarations import TOOL_DECLARATIONS
        spec = next((t["parameters"] for t in TOOL_DECLARATIONS if t["name"] == name), {})
        return [key for key in spec.get("required") or [] if args.get(key) is None
                and "default:" not in spec["properties"][key].get("description", "")]

    @staticmethod
    def _describe(name: str, args: dict[str, Any]) -> str:
        """What the user is asked to approve, in plain words. Every argument stays visible."""
        from actions.security_broker import redact
        args = {k: str(v)[:200] for k, v in redact(args).items() if v not in ("", None)}
        lead = ""
        if name == "file_controller" and args.get("action"):
            target = "/".join(x for x in (args.pop("path", "").rstrip("/"), args.pop("name", "")) if x)
            lead = f"{args.pop('action').replace('_', ' ')} {target}"
        elif name == "send_message":
            lead = f"send {args.pop('receiver', 'someone')} a message: {args.pop('message_text', '')}"
        elif name == "send_connector_message":
            lead = (f"send a {args.pop('platform', 'connector')} message to "
                    f"{args.pop('target', 'default')}: {args.pop('text', '')}")
        elif name == "smart_home" and args.get("entity"):
            lead = f"{args.pop('action', 'change')} {args.pop('entity')}"
        elif name == "shopping_cart":
            lead = f"{args.pop('action', '')} shopping cart"
        elif name == "mcp_tool":
            lead = f"use {args.pop('tool', '?')} on tool server {args.pop('server', '?')}"
        elif name == "mcp_add_server":
            lead = f"add tool server {args.pop('name', '?')}, which runs: {args.pop('command', '?')}"
        elif name in ("write_code", "edit_code", "read_code"):
            verb = {"write_code": "write", "edit_code": "edit", "read_code": "read"}[name]
            return f"{verb.capitalize()} {args.get('path', 'a file')}"   # the preview holds the full change
        elif name == "write_3d_page":
            return f"Write the 3D page {args.get('path', '')}".strip()
        elif name == "sort_files":
            args.pop("plan", None)
            lead = {"apply": "sort files into folders", "undo": "put sorted files back"}.get(args.pop("action", ""), "plan sorting files")
        elif name == "meeting" and args.get("action") == "start":
            args.pop("action")
            lead = "record a meeting with this computer's microphone"
        elif name == "money":
            lead = f"read the bank export {args.pop('path', '?')} and send the totals to the model provider"
        elif name == "run_command":
            lead = f"run: {args.pop('command', '?')}"
        elif name == "dev_agent":
            lead = f"write and run code: {args.pop('description', '')}"
        lead = (lead or name.replace("_", " ")).strip()
        shown = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in args.items())
        return lead[0].upper() + lead[1:] + (f" ({shown})" if shown else "")

    @staticmethod
    def _resolve_device(args: dict[str, Any]) -> None:
        """Turn 'front door' into 'lock.front_door' so the broker sees the real device type."""
        entity = str(args.get("entity") or "")
        if entity:
            try:
                from actions.smart_home import resolve_entity
                args["entity"] = resolve_entity(entity) or entity
            except Exception:
                pass   # unresolved names are classified as Tier 2

    def _execute(self, name: str, args: dict[str, Any], approved: bool, run_id: str | None = None) -> str:
        """Run the tool itself. Failures are raised so the broker logs them as failed."""
        started, status, result = time.time(), "success", ""
        try:
            if name in self._overrides:
                result = self._overrides[name](args)
            elif name in _ACTIONS:
                module, fn_name = _ACTIONS[name]
                fn = getattr(import_module(module), fn_name)
                if approved and name in ("computer_settings", "send_connector_message"):
                    args = {**args, "confirmed": "yes"}
                extra = {"speak": self._speak} if name in _WANTS_SPEAK else {}
                result = fn(parameters=args, player=self._ui, **extra)
            else:
                result = getattr(self, f"_t_{name}")(args)
            result = str(result or "Done.")
            if name in READS_OUTSIDE or name in READS_CODE:
                self.outside.add(result)
            return result
        except Exception as e:
            status, result = "error", explain(e)
            if result != str(e):
                raise RuntimeError(result) from e
            raise
        finally:
            try:
                from actions.trace_logger import get_trace_logger
                get_trace_logger().log_tool_call(name, args, result, time.time() - started,
                                                 self._broker.classify_tier(name, args), status, run_id)
            except Exception as e:
                print(f"[Trace] {e}")

    # ── Tools with their own calling convention ──────────────────────────────

    def _t_system_status(self, a: dict) -> str:
        from actions.system_monitor import get_system_status
        return str(get_system_status())

    def _t_save_memory(self, a: dict) -> str:
        from memory.memory_manager import remember
        if not a.get("key") or not a.get("value"):
            return "Nothing to remember."
        return remember(str(a["key"]), str(a["value"]), str(a.get("category") or "notes"))

    def _t_forget_memory(self, a: dict) -> str:
        from memory.memory_manager import forget
        return forget(str(a.get("key", "")), str(a.get("category") or "notes"))

    def _t_manage_monitor(self, a: dict) -> str:
        from actions.background_monitor import add_monitor, list_monitors, remove_monitor
        action, topic = str(a.get("action", "")).lower().strip(), str(a.get("topic", "")).strip()
        if action == "list":
            topics = list_monitors()
            return "Monitoring: " + ", ".join(topics) if topics else "No topics are being monitored."
        if topic and action in ("add", "remove"):
            return add_monitor(topic) if action == "add" else remove_monitor(topic)
        return "Specify an action (add, remove or list) and a topic."

    def _t_deep_research(self, a: dict) -> str:
        from actions.deep_research import deep_research
        report = deep_research(str(a.get("query", "")), int(a.get("depth") or 2))
        if self._ui:
            self._ui.show_content(f"RESEARCH: {str(a.get('query', ''))[:38]}", report)
        return report

    def _t_knowledge_search(self, a: dict) -> str:
        from actions.local_rag import get_local_rag
        hits = get_local_rag().query(str(a.get("query", "")), top_k=4)
        return "\n\n".join(f"[{h['source']}]\n{h['content']}" for h in hits) or "Nothing in the knowledge base matches."

    def _t_recall_chats(self, a: dict) -> str:
        from memory.archive import recall
        return recall(str(a.get("query", "")))

    def _t_knowledge_index(self, a: dict) -> str:
        from actions.local_rag import get_local_rag
        res = get_local_rag().index_path(str(a.get("path", "")))
        if not res["ok"]:
            return f"Could not index that: {res['error']}"
        extra = [f"{res[k]} {k}" for k in ("unchanged", "removed") if res[k]]
        return f"Indexed {res['files']} file(s)" + (f" ({', '.join(extra)})." if extra else ".")

    def _t_obsidian(self, a: dict) -> str:
        from actions.obsidian_tool import obsidian_action
        return obsidian_action(**{k: str(a.get(k) or "") for k in ("action", "query", "note_name", "content", "tags")})

    def _t_schedule_task(self, a: dict) -> str:
        from datetime import datetime

        from actions.task_scheduler import get_scheduler
        sched, action = get_scheduler(), str(a.get("action") or "list").lower()
        if action == "add":
            if not str(a.get("prompt") or "").strip():
                return "What should run at that time?"
            try:
                task = sched.add_task(str(a["prompt"]), str(a.get("schedule_type") or "cron"), str(a.get("schedule_value") or ""))
            except (ValueError, TypeError) as e:
                return f"That schedule isn't valid: {e}"
            if task["schedule_type"] == "idle":
                return f"Queued. It runs once, when the user has been away from the computer for a while. Id {task['id']}."
            return f"Scheduled. First run: {datetime.fromtimestamp(task['next_run']):%A %d %B, %H:%M}. Id {task['id']}."
        if action == "remove":
            return "Removed." if sched.remove_task(str(a.get("task_id", ""))) else "No task has that id."
        return "\n".join(f"- {t['prompt']} ({'when the user is away' if t['schedule_type'] == 'idle' else t['schedule_type'] + ' ' + t['schedule_value']}, id {t['id']}"
                         f"{'' if t['enabled'] else ', off'})" for t in sched.list_tasks()) or "Nothing is scheduled."

    def _t_generate_image(self, a: dict) -> str:
        from actions.image_generation import get_image_generator
        size = {k: max(64, min(2048, int(a.get(k) or 512))) for k in ("width", "height")}
        res = get_image_generator().generate_image(str(a.get("prompt", "")), **size)
        return f"Saved the image to {res['file_path']}" if res["ok"] else res["error"]

    def _t_list_skills(self, a: dict) -> str:
        from skills.manager import list_skills
        return "\n".join(f"- {s['id']}({', '.join(p['name'] + ('' if p['required'] else '?') for p in s.get('params', []))}): "
                         f"{s.get('description', '')}" for s in list_skills() if s.get("enabled", True))

    def _t_run_skill(self, a: dict) -> str:
        from skills.manager import execute_skill
        arguments = a.get("arguments")
        return execute_skill(str(a.get("skill", "")), **(arguments if isinstance(arguments, dict) else {}))

    def _t_install_skill(self, a: dict) -> str:
        from skills.manager import install_skill
        return install_skill(str(a.get("source", "")), a.get("name") or None)

    def _t_learn_skill(self, a: dict) -> str:
        from actions.skill_synthesizer import auto_learn_skill
        res = auto_learn_skill(str(a.get("task_name", "")), str(a.get("task_description", "")))
        if res["ok"]:
            return f"Learned '{res['skill_name']}' after {res['iterations']} attempt(s). It is ready to run."
        return f"I couldn't get '{res['skill_name']}' working: {str(res['error'])[:300]}"

    def _t_list_mcp_tools(self, a: dict) -> str:
        from actions.mcp_client import get_mcp_client
        client, lines = get_mcp_client(), []
        for server in client.list_servers():
            for t in client.list_tools(server["name"]):
                lines.append(f"- {server['name']}: " + (f"unavailable ({t['error']})" if "error" in t
                                                        else f"{t['name']}: {t.get('description', '')}"))
        return "\n".join(lines) or "No MCP servers are connected."

    def _t_mcp_tool(self, a: dict) -> str:
        from actions.mcp_client import get_mcp_client
        arguments = a.get("arguments")
        res = get_mcp_client().call_tool(str(a.get("server", "")), str(a.get("tool", "")),
                                         arguments if isinstance(arguments, dict) else {})
        if not res["ok"]:
            raise RuntimeError(res["error"])
        return res["result"]

    def _t_mcp_add_server(self, a: dict) -> str:
        from actions.mcp_client import get_mcp_client
        res = get_mcp_client().register_server(str(a.get("name", "")), str(a.get("command", "")), a.get("args") or [])
        if not res["ok"]:
            raise RuntimeError(res["error"])
        return f"Connected {res['server']} with {len(res['tools'])} tools."
