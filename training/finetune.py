"""
training/finetune.py — fine-tune a model on ROSE's examples and add it to Ollama.

    pip install -r training/requirements.txt
    python -m training.export
    python -m training.finetune --base Qwen/Qwen3.5-4B

Needs an NVIDIA card or an Apple Silicon Mac: about 12 GB of memory for the 4B model, 24 GB for the 9B.
It trains a small add-on (LoRA), merges it into the model, converts the result and registers it as
'rose'. Then compare it with the original before using it: python -m evals.run --model rose
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from training.export import DATA

OUT = Path(__file__).resolve().parent / "out"
IGNORE = -100   # tokens the model reads but is not trained to write


def _ids(tokenizer: Any, messages: list[dict[str, Any]], **options: Any) -> list[int]:
    text = tokenizer.apply_chat_template(messages, tokenize=False, enable_thinking=False, **options)
    return tokenizer(text, add_special_tokens=False)["input_ids"]


def encode(tokenizer: Any, example: dict[str, Any], limit: int) -> dict[str, list[int]] | None:
    """Token ids and labels. Only what the assistant wrote is learned, not the prompt or tool results."""
    messages, tools = example["messages"], example["tools"]
    ids = _ids(tokenizer, messages, tools=tools)
    if len(ids) > limit:
        return None
    labels = [IGNORE] * len(ids)
    for i, message in enumerate(messages):
        if message["role"] != "assistant":
            continue
        start = _ids(tokenizer, messages[:i], tools=tools, add_generation_prompt=True)
        end = _ids(tokenizer, messages[:i + 1], tools=tools)
        if ids[:len(start)] == start and ids[:len(end)] == end:
            labels[len(start):len(end)] = ids[len(start):len(end)]
    return {"ids": ids, "labels": labels} if any(x != IGNORE for x in labels) else None


def train(base: str, data: Path, epochs: int, rate: float, limit: int, steps: int) -> Path:
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    if device == "cpu":
        print("No graphics card found. This will only be practical for a very small model.")
    tokenizer = AutoTokenizer.from_pretrained(base)
    rows = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines() if line.strip()]
    encoded = [e for e in (encode(tokenizer, r, limit) for r in rows) if e]
    print(f"Training on {len(encoded)} of {len(rows)} examples, on {device}.")
    if not encoded:
        sys.exit("Nothing to train on. Run python -m training.export first.")

    model = AutoModelForCausalLM.from_pretrained(base, dtype=torch.bfloat16).to(device)
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=16, target_modules="all-linear", task_type="CAUSAL_LM"))
    model.enable_input_require_grads()
    model.gradient_checkpointing_enable()
    model.print_trainable_parameters()
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=rate)
    model.train()
    done, recent, every = 0, [], 4   # learn from four examples at a time
    for _ in range(epochs):
        random.shuffle(encoded)
        for example in encoded:
            loss = model(input_ids=torch.tensor([example["ids"]], device=device),
                         labels=torch.tensor([example["labels"]], device=device)).loss
            (loss / every).backward()
            recent.append(loss.item())
            done += 1
            if done % every == 0:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                optimizer.zero_grad()
                print(f"example {done}: loss {sum(recent[-every:]) / every:.3f}", flush=True)
            if steps and done >= steps:
                break
        if steps and done >= steps:
            break
    merged = OUT / "merged"
    shutil.rmtree(merged, ignore_errors=True)
    model.merge_and_unload().save_pretrained(merged)
    tokenizer.save_pretrained(merged)
    return merged


def install(merged: Path, name: str, base: str) -> None:
    """Convert to the format Ollama runs, and register it."""
    tools = OUT / "llama.cpp"
    if not tools.exists():
        subprocess.run(["git", "clone", "-q", "--depth", "1", "https://github.com/ggml-org/llama.cpp", str(tools)], check=True)
    gguf = OUT / f"{name}.gguf"
    subprocess.run([sys.executable, str(tools / "convert_hf_to_gguf.py"), str(merged), "--outfile", str(gguf), "--outtype", "q8_0"], check=True)
    lines = [f"FROM {gguf}"]
    if "qwen3.5" in base.lower():
        lines += ["RENDERER qwen3.5", "PARSER qwen3.5"]   # how it writes tool calls
    (OUT / "Modelfile").write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(["ollama", "create", name, "-f", str(OUT / "Modelfile")], check=True)
    print(f"Added '{name}' to Ollama. Compare it with the original first: python -m evals.run --model {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune a model on ROSE's examples and add it to Ollama.")
    parser.add_argument("--base", default="Qwen/Qwen3.5-4B", help="a Hugging Face model, or a folder")
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--name", default="rose")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--rate", type=float, default=1e-4)
    parser.add_argument("--limit", type=int, default=6144, help="skip examples longer than this many tokens")
    parser.add_argument("--steps", type=int, default=0, help="stop after this many examples (0: use them all)")
    args = parser.parse_args()
    if not args.data.exists():
        sys.exit(f"{args.data} is missing. Run python -m training.export first.")
    OUT.mkdir(exist_ok=True)
    install(train(args.base, args.data, args.epochs, args.rate, args.limit, args.steps), args.name, args.base)


if __name__ == "__main__":
    main()
