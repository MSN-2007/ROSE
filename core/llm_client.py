"""
Local LLM client for MARK XL.

Supports two backends — selected via  "llm_provider"  in config/api_keys.json:

  "llm_provider": "ollama"   (default)
        Uses Ollama's native /api/chat endpoint.
        Download: https://ollama.com
        Default port: 11434

  "llm_provider": "openai"
        Uses any OpenAI-compatible server: LM Studio, Jan, LocalAI,
        llama.cpp server, vLLM, etc.
        LM Studio download: https://lmstudio.ai   (default port: 1234)
        Set  "llm_url": "http://localhost:1234"  in config.
        Note: tool-calling support depends on the model; use a model that
        supports function/tool calls (e.g. Qwen2.5, Llama-3.1, Mistral).
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Generator

import requests

# Matches a sentence boundary: [.!?] followed by whitespace, or a blank line.
# Avoids splitting on decimals (3.5) because those have no space after the dot.
_SENT_END = re.compile(r'(?<=[.!?])\s+|(?<=\n)\s*\n')

# Without a graphics card, loading a model and reading a long prompt can take minutes before the first word.
REPLY_TIMEOUT = 600


class _BrokenReply(requests.exceptions.RequestException):
    """Ollama gave up in the middle of a reply."""


class _WithoutNote:
    """Drops the app's [Context: ...] note when a model copies it to the start of its reply. Works on a stream."""

    _START = "[Context:"

    def __init__(self) -> None:
        self._held: str | None = ""   # None once the reply itself has begun

    def feed(self, text: str) -> str:
        if self._held is None:
            return text
        self._held += text
        start = self._held.lstrip()
        if start.startswith(self._START):
            if "]" not in start:
                return ""
            start = start.split("]", 1)[1].lstrip()
            if not start:
                self._held = self._START + "]"   # the reply may start with the next piece
                return ""
        elif self._START.startswith(start):
            return ""
        self._held = None
        return start

    def rest(self) -> str:
        """What is still held when the reply ends: a very short reply, or an unfinished note, which is dropped."""
        held, self._held = self._held or "", None
        return "" if held.lstrip().startswith(self._START) else held


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR    = get_base_dir()
CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"

_DEFAULTS = {
    "llm_url":      "http://localhost:11434",
    "llm_model":    "qwen3.5:4b",
    "llm_provider": "ollama",   # "ollama" | "openai"
}


def get_llm_provider() -> str:
    """Returns 'ollama' or 'openai' (covers LM Studio, LocalAI, Jan, etc.)."""
    raw = _load_config().get("llm_provider", "ollama").strip().lower()
    return "openai" if raw in ("openai", "lmstudio", "localai", "jan", "llamacpp") else "ollama"


def _load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def ensure_ollama_running(timeout: int = 15) -> bool:
    """
    For Ollama: ping /api/tags; auto-launch 'ollama serve' if not running.
    For OpenAI-compatible providers: just ping /v1/models (server must be started manually).
    Returns True if the LLM server is reachable.
    """
    url, _   = get_llm_settings()
    provider = get_llm_provider()

    if provider == "openai":
        # OpenAI-compatible servers (LM Studio, LocalAI, etc.) must be started
        # by the user — we just check if they're reachable.
        health = f"{url}/v1/models"
        try:
            ok = requests.get(health, timeout=5).status_code == 200
            if ok:
                print(f"[LLM] OpenAI-compatible server reachable at {url}")
            else:
                print(f"[LLM] Server at {url} returned non-200.  Is it running?")
            return ok
        except Exception as e:
            print(
                f"[LLM] Cannot reach OpenAI-compatible server at {url}.\n"
                "      Make sure LM Studio / LocalAI / Jan is running and the server is started."
            )
            return False

    # ── Ollama ──────────────────────────────────────────────────────────────
    health = f"{url}/api/tags"

    def _is_up() -> bool:
        try:
            return requests.get(health, timeout=3).status_code == 200
        except Exception:
            return False

    if _is_up():
        return True

    print("[LLM] Ollama not running — launching 'ollama serve'…")
    try:
        kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        subprocess.Popen(["ollama", "serve"], **kwargs)
    except FileNotFoundError:
        print("[LLM] 'ollama' command not found. Install Ollama from https://ollama.com")
        return False
    except Exception as e:
        print(f"[LLM] Could not launch Ollama: {e}")
        return False

    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(1.0)
        if _is_up():
            print("[LLM] Ollama started successfully.")
            return True

    print("[LLM] Ollama did not respond within the timeout.")
    return False


def warmup_model(system_prompt: str | None = None, tools: list | None = None) -> bool:
    """
    Pre-load the model AND prime Ollama's KV prefix cache.

    Why the system_prompt matters
    ─────────────────────────────
    Ollama caches the KV attention state of the prompt prefix across requests.
    If warmup includes the same system prompt that real requests will use, Ollama
    evaluates those tokens ONCE at startup.  Every subsequent request only needs
    to evaluate the small delta (user message ± time context) instead of the full
    300-500 token system prompt → drops first-token latency from ~17 s to <1 s.

    Pass the *static* part of the system prompt (the JARVIS protocol text, without
    timestamps or per-minute context) so the prefix stays valid across calls.
    """
    url, model = get_llm_settings()
    provider   = get_llm_provider()
    print(f"[LLM] Warming up '{model}' ({provider})…")

    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": "hi"})

    if provider == "openai" and tools is not None and not is_local_url(url):
        return True   # a hosted model has nothing to load, and the request would cost money

    if provider == "openai":
        # OpenAI-compatible: just fire a minimal request to ensure the model is loaded.
        # No keep_alive or KV-cache priming available — server manages this internally.
        payload = {
            "model":      model,
            "messages":   messages,
            "stream":     False,
            "max_tokens": 1,
        }
        try:
            resp = requests.post(f"{url}/v1/chat/completions", json=payload, timeout=REPLY_TIMEOUT, headers=llm_headers())
            resp.raise_for_status()
            print(f"[LLM] '{model}' ready (OpenAI-compatible server).")
            return True
        except Exception as e:
            print(f"[LLM] Warmup failed (non-fatal): {e}")
            return False

    # ── Ollama ──────────────────────────────────────────────────────────────
    payload = {
        "model":      model,
        "messages":   messages,
        "stream":     False,
        "keep_alive": _keep_alive(),
        **_thinking(),
        # This is safe even without a GPU — Ollama silently ignores if n_gpu_layers=0
        "options":    _options(1),
    }
    if tools:
        payload["tools"] = tools
    try:
        resp = requests.post(f"{url}/api/chat", json=payload, timeout=REPLY_TIMEOUT)
        resp.raise_for_status()
        print(f"[LLM] '{model}' loaded and KV cache primed.")
        return True
    except Exception as e:
        print(f"[LLM] Warmup failed (non-fatal): {e}")
        return False


_cached_resolved_model: tuple[str, str, str] | None = None   # (url, configured model, resolved model)
CONTEXT_TOKENS   = 8192   # Ollama's default window can cut off the prompt; override with llm_context
MAX_REPLY_TOKENS = 4096   # a tool call can hold a whole file


def _thinking() -> dict[str, bool]:
    """Newer models think at length before every answer, which takes a minute on a normal computer. Off unless chosen."""
    return {"think": True} if _load_config().get("llm_thinking") else {"think": False}


def _keep_alive() -> int | str:
    """How long Ollama keeps the model loaded after a reply. Always, unless a number of minutes is set.

    Loading takes seconds with a graphics card and minutes without. A loaded model holds several gigabytes of the
    card, even after ROSE is closed, so someone who also renders video or plays games wants it back.
    """
    try:
        minutes = int(_load_config().get("llm_keep_minutes") or 0)
    except (TypeError, ValueError):
        minutes = 0
    return f"{minutes}m" if minutes > 0 else -1


def _options(reply_tokens: int = MAX_REPLY_TOKENS) -> dict[str, float]:
    """The same for every request: Ollama reloads the model when the window or batch size changes."""
    return {
        "num_predict": reply_tokens, "num_ctx": context_tokens(),
        # Newer models can only pick up reading again from one batch before the end of the last prompt. With the
        # usual 512 to 1024 every reply re-reads that much, about 15 s without a graphics card. With 128 it is 3 s.
        # On an 8 GB graphics card 128 is also quickest for follow-ups: 0.2 s, against 0.3 to 0.4 s with 512.
        "num_batch": 128,
        "temperature": 0.5,   # steadier tool arguments than the usual 0.8, still lively in conversation
    }


def context_tokens() -> int:
    try:
        return max(2048, int(_load_config().get("llm_context") or CONTEXT_TOKENS))
    except (TypeError, ValueError):
        return CONTEXT_TOKENS


def get_llm_settings() -> tuple[str, str]:
    """Returns (base_url, model_name). Auto-resolves to pulled Ollama models if needed."""
    global _cached_resolved_model
    cfg   = _load_config()
    url   = cfg.get("llm_url",   _DEFAULTS["llm_url"]).rstrip("/").removesuffix("/v1")
    model = cfg.get("llm_model", _DEFAULTS["llm_model"])

    if get_llm_provider() == "ollama":
        if _cached_resolved_model and _cached_resolved_model[:2] == (url, model):
            return url, _cached_resolved_model[2]
        try:
            resp = requests.get(f"{url}/api/tags", timeout=2)
            if resp.status_code == 200:
                pulled = [m.get("name", "") for m in resp.json().get("models", [])
                          if "embed" not in m.get("name", "")]
                if pulled:
                    # 1. Exact match
                    if model in pulled:
                        _cached_resolved_model = (url, model, model)
                        return url, model
                    # 2. Base match (e.g. "llama3" in "llama3:latest" or "llama3.2" -> "llama3:latest")
                    base = model.split(":")[0].replace(".2", "")
                    for p in pulled:
                        if p == model or p.startswith(base):
                            _cached_resolved_model = (url, model, p)
                            return url, p
                    # 3. Fallback to best installed model
                    for preferred in ("qwen3.5:4b", "qwen3.5:9b", "qwen2.5:7b", "llama3:latest", "mistral:latest", "gemma3:4b"):
                        if preferred in pulled:
                            _cached_resolved_model = (url, model, preferred)
                            return url, preferred
                    _cached_resolved_model = (url, model, pulled[0])
                    return url, pulled[0]
        except Exception:
            pass
    return url, model


def llm_headers() -> dict[str, str]:
    """Sign-in for a hosted OpenAI-style service. The key is never sent over plain http to another machine."""
    cfg = _load_config()
    key, url = str(cfg.get("llm_api_key") or "").strip(), str(cfg.get("llm_url") or "")
    return {"Authorization": f"Bearer {key}"} if key and (url.startswith("https://") or is_local_url(url)) else {}


def is_local_url(url: str) -> bool:
    from urllib.parse import urlparse
    return (urlparse(url).hostname or "localhost") in ("localhost", "127.0.0.1", "::1", "0.0.0.0")


def call_llm_text(
    prompt:  str,
    system:  str | None = None,
    model:   str | None = None,
    timeout: int = REPLY_TIMEOUT,
    images:  list[str] | None = None,
) -> str:
    """
    Simple text-only generation (no tools).
    Used by planner, executor, error_handler, code_helper, dev_agent.
    """
    url, default_model = get_llm_settings()
    endpoint = f"{url}/api/chat"
    m        = model or default_model

    if get_llm_provider() == "openai":
        content: str | list = prompt
        if images:
            content = [{"type": "text", "text": prompt}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{i}"}} for i in images]
        oa_messages: list[dict] = [{"role": "system", "content": system}] if system else []
        oa_messages.append({"role": "user", "content": content})
        try:
            resp = requests.post(f"{url}/v1/chat/completions", timeout=timeout, headers=llm_headers(),
                                 json={"model": m, "messages": oa_messages, "stream": False, "max_tokens": 4096})
            resp.raise_for_status()
            return (resp.json()["choices"][0]["message"].get("content") or "").strip()
        except Exception as e:
            raise RuntimeError(f"LLM text call failed: {e}")

    messages: list[dict] = []
    if system:
        messages.append({"role": "system", "content": system})
    user_msg: dict = {"role": "user", "content": prompt}
    if images:
        user_msg["images"] = images
    messages.append(user_msg)

    payload = {"model": m, "messages": messages, "stream": False, "keep_alive": _keep_alive(), **_thinking(), "options": _options()}

    t0 = time.time()
    try:
        resp = requests.post(endpoint, json=payload, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        lat_ms = (time.time() - t0) * 1000.0
        in_t = data.get("prompt_eval_count") or max(len(prompt) // 4, 1)
        out_t = data.get("eval_count") or max(len(data.get("message", {}).get("content", "")) // 4, 1)
        try:
            from core.model_telemetry import get_model_telemetry
            get_model_telemetry().record_request(
                provider="Ollama",
                model=m,
                route="LOCAL TEXT",
                routing_reason="Direct local query",
                input_tokens=in_t,
                output_tokens=out_t,
                context_tokens=in_t,
                context_limit=context_tokens(),
                latency_ms=lat_ms,
                status="COMPLETED",
                is_local=True,
            )
        except Exception:
            pass
        return (data.get("message", {}).get("content") or "").strip()
    except requests.exceptions.ConnectionError:
        if ensure_ollama_running():
            try:
                resp = requests.post(endpoint, json=payload, timeout=timeout)
                resp.raise_for_status()
                return (resp.json().get("message", {}).get("content") or "").strip()
            except Exception:
                pass
        raise RuntimeError(
            f"Cannot connect to Ollama at {url}. "
            "Make sure Ollama is installed and run: ollama serve"
        )
    except Exception as e:
        raise RuntimeError(f"LLM text call failed: {e}")


def _stream_openai(
    messages: list,
    tools:    list | None,
    timeout:  int,
) -> Generator[dict, None, None]:
    """
    Streaming backend for OpenAI-compatible servers (LM Studio, LocalAI, Jan…).

    Parses Server-Sent Events (SSE) and accumulates streaming tool-call fragments
    so the output format is identical to the Ollama backend.
    """
    url, model = get_llm_settings()
    endpoint   = f"{url}/v1/chat/completions"

    payload: dict = {
        "model":      model,
        "messages":   messages,
        "stream":     True,
        "max_tokens": MAX_REPLY_TOKENS,
    }
    if tools:
        payload["tools"]       = tools
        payload["tool_choice"] = "auto"

    try:
        with requests.post(endpoint, json=payload, timeout=timeout, stream=True, headers=llm_headers()) as resp:
            resp.raise_for_status()
            full_content = ""
            buf          = ""
            # tool_call fragments: index → {"id", "function": {"name", "arguments"}}
            tc_fragments: dict[int, dict] = {}
            note         = _WithoutNote()

            for raw in resp.iter_lines():
                if not raw:
                    continue
                # SSE lines look like: b"data: {...}" or b"data: [DONE]"
                line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue

                choice = chunk.get("choices", [{}])[0]
                delta  = choice.get("delta", {})
                text   = note.feed(delta.get("content") or "")
                if choice.get("finish_reason"):
                    text += note.rest()

                full_content += text
                buf          += text

                # Accumulate sentence boundaries for streaming TTS
                while True:
                    m = _SENT_END.search(buf)
                    if not m:
                        break
                    sentence = buf[: m.start() + 1].strip()
                    buf      = buf[m.end():]
                    if sentence:
                        yield {"type": "sentence", "text": sentence}

                # Accumulate streaming tool-call fragments
                for tc in (delta.get("tool_calls") or []):
                    idx = tc.get("index", 0)
                    if idx not in tc_fragments:
                        tc_fragments[idx] = {"id": "", "function": {"name": "", "arguments": ""}}
                    frag = tc_fragments[idx]
                    frag["id"] = frag["id"] or tc.get("id", "")
                    fn = tc.get("function", {})
                    frag["function"]["name"]      += fn.get("name") or ""
                    frag["function"]["arguments"] += fn.get("arguments") or ""

                finish = choice.get("finish_reason")
                if finish in ("stop", "tool_calls", "length"):
                    break

            # Flush any trailing content
            if buf.strip():
                yield {"type": "sentence", "text": buf.strip()}

            # Parse accumulated tool-call argument strings → dicts
            tool_calls: list = []
            for idx in sorted(tc_fragments):
                frag = tc_fragments[idx]
                args = frag["function"]["arguments"]
                try:
                    args = json.loads(args)
                except Exception:
                    pass   # leave as raw string; _execute_tool handles it
                tool_calls.append({
                    "id":       frag["id"],
                    "function": {"name": frag["function"]["name"], "arguments": args},
                })

            yield {
                "type":       "done",
                "content":    full_content.strip(),
                "tool_calls": tool_calls,
            }

    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            f"Cannot reach OpenAI-compatible server at {url}.\n"
            "Make sure LM Studio / LocalAI / Jan is running and the server is started."
        )
    except requests.exceptions.Timeout:
        raise RuntimeError("OpenAI-compatible stream timed out.")
    except requests.exceptions.HTTPError as e:
        raise RuntimeError(f"The model service refused the request ({e.response.status_code}): {e.response.text[:200]}")
    except Exception as e:
        raise RuntimeError(f"OpenAI-compatible stream failed: {e}")


def call_llm_stream(
    messages: list,
    tools:    list | None = None,
    timeout:  int = REPLY_TIMEOUT,
) -> Generator[dict, None, None]:
    """
    Streaming chat request.  Routes to Ollama or OpenAI-compatible backend.

    Yields:
        {"type": "sentence", "text": str}   — each complete sentence as it arrives
        {"type": "done", "content": str, "tool_calls": list}  — when stream ends

    Sentences are split on [.!?] + whitespace so TTS can start immediately.
    Tool calls always appear in the final "done" event.
    """
    provider = get_llm_provider()
    if provider == "openai":
        yield from _stream_openai(messages, tools, timeout)
        return

    url, model = get_llm_settings()
    endpoint   = f"{url}/api/chat"

    payload: dict = {
        "model":      model,
        "messages":   messages,
        "stream":     True,
        "keep_alive": _keep_alive(),
        **_thinking(),
        "options":    _options(),
    }
    if tools:
        payload["tools"] = tools

    def _do_stream() -> Generator[dict, None, None]:
        with requests.post(endpoint, json=payload, timeout=timeout, stream=True) as resp:
            resp.raise_for_status()
            full_content = ""
            tool_calls:  list = []
            buf          = ""
            note         = _WithoutNote()

            for raw in resp.iter_lines():
                if not raw:
                    continue
                try:
                    chunk = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                if chunk.get("error"):   # sent inside a reply that began well
                    raise _BrokenReply(str(chunk["error"]))

                msg   = chunk.get("message", {})
                delta = note.feed(msg.get("content") or "")
                if chunk.get("done"):
                    delta += note.rest()

                full_content += delta
                buf          += delta

                # Yield complete sentences as they accumulate
                while True:
                    m = _SENT_END.search(buf)
                    if not m:
                        break
                    sentence = buf[: m.start() + 1].strip()
                    buf      = buf[m.end() :]
                    if sentence:
                        yield {"type": "sentence", "text": sentence}

                tc = msg.get("tool_calls")
                if tc:
                    tool_calls.extend(tc)

                if chunk.get("done"):
                    if buf.strip():
                        yield {"type": "sentence", "text": buf.strip()}

                    in_tokens = chunk.get("prompt_eval_count", 0)
                    out_tokens = chunk.get("eval_count", 0)
                    dur_ns = chunk.get("total_duration", 0)
                    lat_ms = (dur_ns / 1_000_000.0) if dur_ns else 0.0

                    try:
                        from core.model_telemetry import get_model_telemetry
                        get_model_telemetry().record_request(
                            provider="Ollama",
                            model=model,
                            route="LOCAL DEFAULT",
                            routing_reason="Ollama local streaming",
                            input_tokens=in_tokens,
                            output_tokens=out_tokens,
                            context_tokens=in_tokens,
                            context_limit=context_tokens(),
                            latency_ms=lat_ms,
                            status="COMPLETED",
                            is_local=True,
                        )
                    except Exception:
                        pass

                    yield {
                        "type":       "done",
                        "content":    full_content.strip(),
                        "tool_calls": tool_calls,
                        "metrics": {
                            "input_tokens": in_tokens,
                            "output_tokens": out_tokens,
                            "latency_ms": lat_ms,
                        },
                    }
                    return

    def _with_retry() -> Generator[dict, None, None]:
        """Now and then a model writes a tool call Ollama can't read. Asking once more nearly always works."""
        started = False
        try:
            for event in _do_stream():
                started = True
                yield event
        except (requests.exceptions.HTTPError, _BrokenReply) as e:
            if started or (e.response is not None and e.response.status_code != 500):
                raise   # already partly said, or a mistake that asking again won't fix
            print("[LLM] The reply could not be read. Asking once more.")
            yield from _do_stream()

    try:
        yield from _with_retry()
    except requests.exceptions.ConnectionError as e:
        print(f"[LLM] Stream ConnectionError — trying to restart Ollama… ({e})")
        if ensure_ollama_running():
            yield from _do_stream()
            return
        raise RuntimeError(
            f"Cannot connect to Ollama at {url}. "
            "Make sure Ollama is installed and run: ollama serve"
        )
    except requests.exceptions.Timeout:
        raise RuntimeError("The language model took too long to answer.")
    except requests.exceptions.HTTPError as e:
        raise RuntimeError(f"Ollama HTTP error: {e.response.status_code} {e.response.text[:200]}")
    except Exception as e:
        print(f"[LLM] Stream error: {type(e).__name__}: {e}")
        raise RuntimeError(f"LLM stream failed: {e}")
