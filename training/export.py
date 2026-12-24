"""
training/export.py — turn ROSE's own good conversations into training examples.

    python -m training.export

Writes training/data/rose.jsonl: one finished request per line, with the tools that were offered,
the steps taken and the reply. Requests that failed, were stopped or had a failed step are left out.
So are those the user corrected straight afterwards. Nothing leaves this computer.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent / "data" / "rose.jsonl"
_CORRECTION = re.compile(r"^\s*(no\b|nope|wrong|that'?s not|not what|i meant|i said|undo|galat|nahi+n?\b)", re.I)


def examples() -> list[dict[str, Any]]:
    """Every request that went well, as a chat with tool calls."""
    from actions.security_broker import redact
    from core.prompting import build_system_prompt, select_tools, tools_named
    from core.tool_declarations import tool_names
    from memory.db import get_db

    # Personal facts and lessons belong in memory, not baked into a model.
    system = build_system_prompt(personal=False)
    rows = [dict(r) for r in get_db().all("SELECT * FROM runs WHERE source='user' ORDER BY started")]
    corrected = {a["id"] for a, b in zip(rows, rows[1:])
                 if b["conversation_id"] == a["conversation_id"] and _CORRECTION.search(b["request"])}
    found = []
    for run in rows:
        if run["status"] != "done" or not run["reply"].strip() or run["id"] in corrected:
            continue
        steps = get_db().all("SELECT * FROM steps WHERE run_id=? ORDER BY id", (run["id"],))
        if any(s["status"] != "success" or s["tool_name"] not in tool_names() or " …" in s["parameters"] for s in steps):
            continue
        messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": run["request"]}]
        for s in steps:
            messages += [{"role": "assistant", "content": "", "tool_calls": [
                              {"type": "function", "function": {"name": s["tool_name"], "arguments": json.loads(s["parameters"])}}]},
                         {"role": "tool", "content": s["result"]}]
        messages.append({"role": "assistant", "content": run["reply"]})
        tools = select_tools(run["request"])
        tools += tools_named({s["tool_name"] for s in steps} - {t["function"]["name"] for t in tools})
        found.append(redact({"messages": messages, "tools": tools}))
    return found


def main() -> None:
    found = examples()
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in found), encoding="utf-8")
    print(f"{len(found)} examples in {DATA}")
    if len(found) < 200:
        print("That is too few to train on: the model would get worse at everything else. Aim for 200 or more, "
              "and read through them first.")


if __name__ == "__main__":
    main()
