---
name: vault-and-memory
description: Search or initialize the Obsidian vault, inspect or prune ROSE's 4-tier memory retention, and audit self-improving skill health. Use for 'obsidian', 'vault', 'prune memory', 'retention', 'skill health', or 'improve skills'.
---

1. For Obsidian notes, use `obsidian` with `action: "setup"` if the vault is missing, `action: "search"` for multi-keyword lookup, `action: "read"` for full notes, or `action: "daily"` to append dated updates.
2. For 4-tier memory retention and pruning, call `run_skill` with name `memory_maintenance` and `{"action": "policy"}` or `{"action": "maintenance", "dry_run": true}` before executing destructive cleanup.
3. For self-improving skill audits, call `run_skill` with name `skill_evolver` and `{"action": "health"}` or `{"action": "cycle", "dry_run": true}` to inspect `repair`, `crystallize`, and `archive_candidate` signals.
4. Live skill promotions via `skill_evolver` `propose` require Tier 2 user approval. Never bypass approval gates.
