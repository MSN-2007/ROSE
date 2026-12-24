"""Training examples come only from requests that went well, and carry nothing private from the prompt."""
import json

from actions.trace_logger import get_trace_logger
from memory.memory_manager import update_memory
from training.export import examples


def _run(request, reply="Done.", status="done", tool=None, tool_status="success"):
    log = get_trace_logger()
    run = log.start_run(request)
    if tool:
        log.log_tool_call(tool[0], tool[1], "ok", 0.1, status=tool_status, run_id=run)
    log.finish_run(run, status, reply)


def test_only_good_requests_become_examples():
    update_memory({"identity": {"city": {"value": "Atlantis"}}})
    _run("weather in Pune", "Sunny.", tool=("weather_report", {"city": "Pune"}))
    _run("set volume", status="failed")
    _run("weather in Delhi", tool=("weather_report", {"city": "Delhi"}), tool_status="error")
    _run("open the notes")
    _run("no, I meant the other notes")
    found = examples()
    assert [e["messages"][1]["content"] for e in found] == ["weather in Pune", "no, I meant the other notes"]
    call = found[0]["messages"][2]["tool_calls"][0]["function"]
    assert call == {"name": "weather_report", "arguments": {"city": "Pune"}} and found[0]["messages"][-1]["content"] == "Sunny."
    assert "weather_report" in [t["function"]["name"] for t in found[0]["tools"]]
    assert "Atlantis" not in json.dumps(found)


def test_only_the_assistants_words_are_learned():
    from training.finetune import IGNORE, encode

    class Tokenizer:
        def apply_chat_template(self, messages, add_generation_prompt=False, **_):
            return "".join(f"<{m['role'][0]}>{m['content']}." for m in messages) + ("<a>" if add_generation_prompt else "")

        def __call__(self, text, **_):
            return {"input_ids": [ord(c) for c in text]}
    row = {"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"}], "tools": []}
    got = encode(Tokenizer(), row, 100)
    assert "".join(chr(x) for x in got["labels"] if x != IGNORE) == "yo."
    assert encode(Tokenizer(), row, 3) is None
