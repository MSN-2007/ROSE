"""
actions/mcp_client.py — Model Context Protocol client (stdio transport).

Starts a configured MCP server, performs the initialize handshake, and lists or
calls its tools over newline-delimited JSON-RPC. Calling a tool and adding a
server are both Tier 2: a server is a command that runs on this machine.
"""
from __future__ import annotations

import json
import queue
import shutil
import subprocess
import threading
from typing import Any

from memory.config_manager import load_api_keys, update_config

PROTOCOL_VERSION = "2024-11-05"


class MCPError(RuntimeError):
    pass


class _StdioSession:
    """One running MCP server process."""

    def __init__(self, command: str, args: list[str], env: dict[str, str] | None = None) -> None:
        import os
        exe = shutil.which(command)
        if not exe:
            raise MCPError(f"command not found: {command}")
        self._proc = subprocess.Popen(
            [exe, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1, env={**os.environ, **(env or {})},
        )
        self._lock = threading.Lock()
        self._next_id = 0
        self._inbox: queue.Queue[dict | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.request("initialize", {
                "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                "clientInfo": {"name": "rose", "version": "2.0"},
            }, timeout=30)
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Exception:
            self.close()
            raise

    @property
    def alive(self) -> bool:
        return self._proc.poll() is None

    def _read(self) -> None:
        for line in self._proc.stdout:
            try:
                self._inbox.put(json.loads(line))
            except json.JSONDecodeError:
                continue   # stray log output on stdout
        self._inbox.put(None)

    def _send(self, message: dict) -> None:
        try:
            self._proc.stdin.write(json.dumps(message) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise MCPError("the server stopped running") from e

    def request(self, method: str, params: dict | None = None, timeout: float = 60) -> dict:
        with self._lock:
            self._next_id += 1
            msg_id = self._next_id
            self._send({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}})
            while True:
                try:
                    reply = self._inbox.get(timeout=timeout)
                except queue.Empty:
                    raise MCPError(f"no reply to {method} within {timeout:.0f}s") from None
                if reply is None:
                    raise MCPError("the server stopped running")
                if reply.get("id") != msg_id or "method" in reply:
                    continue   # notification, server request, or a late reply
                if "error" in reply:
                    raise MCPError(reply["error"].get("message", "unknown error"))
                return reply.get("result") or {}

    def close(self) -> None:
        if self.alive:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()


class MCPClient:
    """Configured MCP servers, started on first use."""

    def __init__(self) -> None:
        self._sessions: dict[str, _StdioSession] = {}
        self._lock = threading.RLock()

    @staticmethod
    def _config() -> dict[str, dict[str, Any]]:
        servers = load_api_keys().get("mcp_servers", {})
        return servers if isinstance(servers, dict) else {}

    def register_server(self, name: str, command: str, args: list[str] | None = None,
                        env: dict[str, str] | None = None) -> dict[str, Any]:
        """Start the server to prove it works, then save it."""
        name, command = name.strip(), command.strip()
        if not name or not command:
            return {"ok": False, "error": "A server needs a name and a command."}
        try:
            session = _StdioSession(command, args or [], env)
            tools = session.request("tools/list").get("tools", [])
        except Exception as e:
            return {"ok": False, "error": f"Could not start '{name}': {e}"}
        with self._lock:
            old = self._sessions.pop(name, None)
            self._sessions[name] = session
            servers = {**self._config(), name: {"command": command, "args": args or [], "env": env or {}}}
            update_config({"mcp_servers": servers})
        if old:
            old.close()
        return {"ok": True, "server": name, "tools": [t.get("name") for t in tools]}

    def remove_server(self, name: str) -> bool:
        with self._lock:
            servers = self._config()
            if name not in servers:
                return False
            servers.pop(name)
            update_config({"mcp_servers": servers})
            session = self._sessions.pop(name, None)
        if session:
            session.close()
        return True

    def list_servers(self) -> list[dict[str, Any]]:
        return [{
            "name": n, "command": c.get("command"), "args": c.get("args", []),
            "status": "running" if n in self._sessions and self._sessions[n].alive else "stopped",
        } for n, c in self._config().items()]

    def _session(self, name: str) -> _StdioSession:
        with self._lock:
            session = self._sessions.get(name)
            if session and session.alive:
                return session
            cfg = self._config().get(name)
            if not cfg:
                raise MCPError(f"server '{name}' is not registered")
            session = _StdioSession(cfg["command"], cfg.get("args", []), cfg.get("env"))
            self._sessions[name] = session
            return session

    def list_tools(self, server_name: str) -> list[dict[str, Any]]:
        try:
            return self._session(server_name).request("tools/list").get("tools", [])
        except Exception as e:
            return [{"error": str(e)}]

    def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            res = self._session(server_name).request(
                "tools/call", {"name": tool_name, "arguments": arguments or {}})
        except Exception as e:
            return {"ok": False, "error": str(e)}
        text = "\n".join(c.get("text", f"[{c.get('type', 'content')}]") for c in res.get("content", []))
        if res.get("isError"):
            return {"ok": False, "error": text or "tool reported an error"}
        return {"ok": True, "server": server_name, "tool": tool_name, "result": text}

    def close_all(self) -> None:
        with self._lock:
            for session in self._sessions.values():
                session.close()
            self._sessions.clear()


_mcp_client = MCPClient()


def get_mcp_client() -> MCPClient:
    return _mcp_client
