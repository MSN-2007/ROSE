# STANDARDS.md — conventions every agent follows

## Security tiers (the core convention — implement before anything else)

Every tool Rose can call declares a tier. The security broker enforces the rule for that tier; no tool implementation may skip the broker.

| Tier | Examples | Rule |
|---|---|---|
| 0 — Read-only | Read a file, query RAG, check calendar | Executes immediately, logged |
| 1 — Reversible write | Create a file, add a calendar event, draft (not send) a message | Executes immediately, logged, easily undoable |
| 2 — Destructive | Delete a file/directory, overwrite, registry edit, run an unreviewed generated script | Requires explicit confirmation (voice "approve" or app tap) before executing |
| 3 — Financial / irreversible | Any purchase, entering payment info, submitting an OTP, account changes | Requires explicit confirmation every single time, regardless of amount or prior approvals — no auto-approval thresholds |

New tools default to the highest tier that could plausibly apply until a human downgrades them explicitly in review.

## Code conventions

- Python for the orchestrator, tool registry, and ML-adjacent services (STT/TTS/OCR/RAG glue). Type hints required on all function signatures.
- Prefer small, single-purpose modules over large files — each tool integration is its own file under `tools/`.
- No hardcoded credentials, tokens, or API keys anywhere in the repo — use environment variables or a git-ignored local secrets file.
- Every Tier 2/3 tool function must accept and honor a `dry_run` flag that reports what it *would* do without doing it.
- **Task-first / UI minimalism**: All tools, skills, and connectors must work headlessly without importing or requiring `ui.py`. Do not couple task execution to GUI widgets, and avoid spending effort on UI cosmetics unless explicitly requested.

## Testing

- New tool integrations need at least one test that exercises the tier-gating logic — prove a Tier 2 call actually blocks on confirmation in tests, not just in theory.
- Mock external services (Home Assistant, purchase flows, cluster calls) in tests; don't hit real hardware or accounts from the test suite.

## Commits

- Conventional commit format: `feat(orchestrator): add intent routing`, `fix(broker): close confirmation-bypass edge case`.
- One logical change per commit, reviewable as a single coherent diff — including commits made by an agent like Aider.

## Documentation

- Every module gets a short summary of what it does and which security tier (if any) its tools operate at.
- Anything an agent decides on its own — a library choice, a workaround, a tradeoff — gets one sentence in the relevant `PROGRESS.md` entry, not buried only in code comments.

## Dependencies

- A new dependency added on an agent's own initiative (not explicitly requested by the user) runs its first pass in a disposable sandboxed venv/container with no access to the real filesystem, per `AGENTS.md` rule 3. Promote to the main environment only after it's proven to do what was expected.

## When an agent should stop and ask instead of proceeding

- The task would touch Tier 2/3 code paths in a way not already covered by an existing broker rule.
- Two reasonable implementations exist that lead to materially different user-facing behavior, not just style.
- A `FEATURES.md` item's scope is ambiguous enough that two agents could reasonably build different things.

Otherwise: pick the most reasonable approach, note the assumption in the `PROGRESS.md` entry, and keep moving.
