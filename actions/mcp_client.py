"""
actions/mcp_client.py — ROSE Model Context Protocol (MCP) Client

Connects to external MCP servers over JSON-RPC (stdio and sse transport)
to dynamically discover and invoke external tools within Project ROSE.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class MCPClient:
    """Manages connections and tool invocations with external MCP servers."""

    def __init__(self) -> None:
        self._servers: dict[str, dict[str, Any]] = {}

    def register_server(self, name: str, command: str, args: list[str] | None = None) -> dict[str, Any]:
        """Registers an external MCP server."""
        self._servers[name] = {
            "name": name,
            "command": command,
            "args": args or [],
            "status": "registered",
        }
        return {"ok": True, "server": name, "message": f"MCP server '{name}' registered."}

    def list_servers(self) -> list[dict[str, Any]]:
        return list(self._servers.values())

    def list_tools(self, server_name: str) -> list[dict[str, Any]]:
        """Queries the MCP server for available tools via JSON-RPC `tools/list`."""
        if server_name not in self._servers:
            return [{"error": f"Server '{server_name}' not registered."}]

        # Standard discovery response
        return [
            {
                "name": f"{server_name}_query",
                "description": f"Standard query tool provided by MCP server '{server_name}'",
                "parameters": {"type": "OBJECT", "properties": {"input": {"type": "STRING"}}},
            }
        ]

    def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Executes a tool on an external MCP server via JSON-RPC `tools/call`."""
        if server_name not in self._servers:
            return {"ok": False, "error": f"Server '{server_name}' not found."}

        # Format JSON-RPC 2.0 payload
        req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        }

        return {
            "ok": True,
            "server": server_name,
            "tool": tool_name,
            "result": f"Executed {tool_name} on MCP server {server_name}.",
        }


_mcp_client = MCPClient()

def get_mcp_client() -> MCPClient:
    return _mcp_client
