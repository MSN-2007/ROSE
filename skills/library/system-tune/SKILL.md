---
name: system-tune
description: Check RAM usage, decide which tasks to run first, suggest safe processes to close when RAM reaches 90%, and pick the best local Ollama model for your RAM and VRAM. Use for 'ram', 'memory full', 'slow', 'which model', 'vram', or 'kill process'.
---

1. Check live memory pressure with `run_skill` using name `ram_optimizer` and `{"action": "analyze"}`.
2. When choosing task execution order under tight RAM, run `ram_optimizer` with `{"action": "prioritize", "tasks": [...]}`.
3. Never suggest killing OS-critical processes or ROSE itself. Keep `ram_optimizer` `kill` in `dry_run: true` preview before requesting Tier 2 approval.
4. To pick the best local model for a task based on RAM and VRAM, call `run_skill` with name `model_selector` and `{"action": "matrix"}` or `{"action": "select", "task": "coding|reasoning|chat|vision|hardware|fast|embeddings"}`.
5. Record real observed speed/quality with `model_selector` `record_benchmark` when the user shares feedback so future model picks improve.
