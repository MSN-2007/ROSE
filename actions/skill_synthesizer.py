"""
actions/skill_synthesizer.py — ROSE Autonomous Skill Synthesizer & Learning Engine

Implements the Dynamic Skill Synthesis & Learning Loop:
1. Capability Check: Determines if ROSE already knows how to perform task X.
2. Research: Gathers API docs, GitHub repos, and tutorials via Deep Research.
3. Extraction & Generation: Synthesizes an agentskills.io standard Python module.
4. Test run: executes the code in a separate process and folder. This is not a security
   sandbox, so the whole tool is Tier 2 and needs approval first.
5. Self-Healing / Repair: Automatically patches code if sandbox execution fails.
6. Persistence: Saves verified skill to skills/catalog/<name>.py and generates SKILL.md.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
CATALOG_DIR = BASE_DIR / "skills" / "catalog"
SKILLS_DIR = BASE_DIR / "skills"


@dataclass
class SynthesisResult:
    ok: bool
    skill_name: str
    skill_file: Optional[str] = None
    skill_md: Optional[str] = None
    iterations: int = 1
    error: Optional[str] = None
    test_output: Optional[str] = None


class SkillSynthesizer:
    """Autonomous Learning Engine for dynamic skill discovery, synthesis, sandboxing, and persistence."""

    def __init__(self) -> None:
        CATALOG_DIR.mkdir(parents=True, exist_ok=True)

    def classify_knowledge(self, query: str) -> tuple[str, Optional[dict]]:
        """
        Classifies task query into the Three Kinds of Knowledge:
        - "KNOWN": ROSE has a verified built-in skill/tool.
        - "LEARNED": ROSE researched, synthesized, and sandbox-verified a new skill.
        - "UNKNOWN": ROSE has not yet learned how to perform it.

        Returns (knowledge_state: "KNOWN" | "LEARNED" | "UNKNOWN", skill_info: Optional[dict]).
        """
        from skills.manager import list_skills
        q_lower = query.lower()
        q_words = set(re.findall(r"\w+", q_lower))

        for s in list_skills():
            name = s.get("name", "").lower()
            desc = s.get("description", "").lower()
            tags = [t.lower() for t in s.get("tags", [])]
            desc_words = set(re.findall(r"\w+", desc))

            is_match = (
                name in q_lower
                or any(t in q_lower for t in tags if len(t) > 3)
                or len(q_words & desc_words) >= 3
            )

            if is_match:
                k_type = s.get("knowledge_type", "KNOWN")
                return k_type, s

        return "UNKNOWN", None

    def knows_task(self, query: str) -> tuple[bool, Optional[str]]:
        """Backwards-compatible helper: returns (knows: bool, skill_id: Optional[str])."""
        k_type, s = self.classify_knowledge(query)
        if k_type in ("KNOWN", "LEARNED") and s:
            return True, s.get("id")
        return False, None

    def research_task(self, task_description: str) -> dict[str, Any]:
        """
        Perform hybrid multi-source research across:
        - Local documentation & Obsidian notes
        - Installed package references
        - GitHub patterns & open-source implementations
        - Official documentation & technical articles
        """
        context_parts = []
        sources = []

        # 1. Local Obsidian & personal documentation
        try:
            from connectors.obsidian_connector import get_obsidian_connector
            obs = get_obsidian_connector()
            local_notes = obs.search_notes(task_description)
            if local_notes:
                context_parts.append(f"### LOCAL NOTES / OBSIDIAN:\n{local_notes[0].get('snippet', '')[:400]}")
                sources.append("Local Obsidian Vault")
        except Exception:
            pass

        # 2. Deep Web & Technical Documentation Research
        try:
            from actions.deep_research import deep_research
            query = f"Python implementation and API guide for: {task_description}"
            research_summary = deep_research(query)
            context_parts.append(f"### TECHNICAL RESEARCH & DOCUMENTATION:\n{research_summary[:2500]}")
            sources.append("Web research")
        except Exception as e:
            logger.warning(f"Deep research fallback: {e}")
            try:
                from actions.web_search import _quick_search
                qs = _quick_search(f"Python code how to {task_description}")
                context_parts.append(f"### WEB SEARCH RESULTS:\n{qs[:1500]}")
                sources.append("Web Search")
            except Exception:
                context_parts.append(f"### TASK REQUIREMENTS:\n{task_description}")

        combined_context = "\n\n".join(context_parts)
        return {
            "context": combined_context,
            "sources": sources,
            "comparative_summary": f"Generated from research across: {', '.join(sources) or 'the task description only'}.",
        }

    def generate_skill_code(
        self,
        task_name: str,
        task_description: str,
        research_context: str,
        error_context: Optional[str] = None,
    ) -> str:
        """
        Generate an agentskills.io compliant Python skill module.
        """
        from core.ai import generate_text

        slug_name = re.sub(r"[^a-zA-Z0-9_]", "_", task_name.lower().strip()).strip("_")
        if not slug_name:
            slug_name = "custom_skill"

        err_snippet = (
            f"PREVIOUS ATTEMPT FAILED WITH ERROR:\n{error_context}\nFix the error and produce working code.\n"
            if error_context else ""
        )

        prompt = f"""You are the Project ROSE Autonomous Skill Engineer.
Synthesize a standalone, robust Python skill following the agentskills.io open standard.

TASK NAME: {slug_name}
TASK DESCRIPTION: {task_description}

RESEARCH CONTEXT:
{research_context[:3000]}

{err_snippet}
REQUIREMENTS:
1. Must define SKILL_META dictionary with:
   - "name": "{slug_name}"
   - "description": concise 1-sentence description
   - "version": "1.0.0"
   - "author": "ROSE Autonomous Synthesizer"
   - "tags": list of 2-4 keywords
   - "platform_req": ["windows", "linux", "macos"]
   - "tier": 0 or 1
2. Must define: def run(**kwargs) -> str
   - Accepts parameters or keyword arguments
   - Returns a structured, human-readable string result
   - Fully handles exceptions with try/except and clear error messages
3. Standard library or common packages only. No interactive prompts (e.g. no input()).
4. Return ONLY valid Python code inside a ```python ... ``` block. No conversational fluff."""

        raw_output = generate_text(prompt, timeout=180)

        # Extract python code block
        match = re.search(r"```(?:python)?\s*\n([\s\S]*?)```", raw_output)
        if match:
            return match.group(1).strip()
        return raw_output.strip()

    def sandbox_verify(self, skill_code: str, test_kwargs: Optional[dict] = None) -> tuple[bool, str]:
        """
        Executes the synthesized skill code in the isolated SandboxWorkspace to verify it runs without crashing.
        """
        from actions.sandbox_workspace import get_sandbox_workspace
        ws = get_sandbox_workspace()
        res = ws.run_isolated_python(skill_code, test_kwargs, timeout_sec=15)
        if res.ok:
            return True, res.stdout
        return False, res.stderr or res.stdout or f"Exit code: {res.exit_code}"

    def generate_skill_md(
        self,
        skill_name: str,
        skill_code: str,
        description: str,
        procedure: str = "",
        test_results: str = "Passed sandbox verification",
        sources: Optional[list[str]] = None,
        tier: int = 1,
        dependencies: Optional[list[str]] = None,
    ) -> str:
        """
        Generate standardized SKILL.md documentation following the Project ROSE & agentskills.io standard.
        """
        deps_str = ", ".join(dependencies) if dependencies else "standard library"
        sources_str = "\n".join(f"- {s}" for s in (sources or ["Task description"]))

        return f"""---
Name: {skill_name}
Purpose: {description}
When to use: When the user requests {skill_name.replace('_', ' ')} or related automation.
Required inputs: kwargs (parameters matching task requirements)
Dependencies: {deps_str}
Procedure: {procedure or "Multi-step automated execution via Python runtime"}
Tools: {skill_name}
Permissions: Tier {tier}
Known limitations: Sandboxed execution; rate-limits may apply on external API endpoints.
Test results: {test_results}
Version: 1.0.0
Sources:
{sources_str}
---

# {skill_name.replace('_', ' ').title()}

## Overview
- **Name**: `{skill_name}`
- **Purpose**: {description}
- **Security Tier**: Tier {tier}
- **Dependencies**: `{deps_str}`

## When to Use
Triggered when the user issues commands related to `{skill_name.replace('_', ' ')}`.

## Required Inputs
Key-value parameters passed to `run(**kwargs)`.

## Procedure
1. Parse and validate input parameters.
2. Execute core logic and API calls.
3. Handle exceptions gracefully with structured status output.

## Test Results
- **Status**: {test_results}
- **Sandbox**: Ran without errors in a separate process.

## Implementation
```python
{skill_code}
```
"""

    def synthesize_and_learn(
        self,
        task_name: str,
        task_description: str,
        test_kwargs: Optional[dict] = None,
        max_repairs: int = 3,
    ) -> SynthesisResult:
        """
        Full autonomous learning execution:
        Research -> Code Generation -> Sandbox Test -> Self-Healing Loop -> Persistence.
        """
        slug_name = re.sub(r"[^a-zA-Z0-9_]", "_", task_name.lower().strip()).strip("_") or "new_skill"
        from skills.manager import _BUNDLED
        if slug_name in _BUNDLED:
            return SynthesisResult(ok=False, skill_name=slug_name, error="a built-in skill already has that name")
        logger.info(f"[SkillSynthesizer] Starting synthesis for '{slug_name}'...")

        # 1. Research across hybrid sources
        research_info = self.research_task(task_description)
        research_ctx = research_info.get("context", "") if isinstance(research_info, dict) else str(research_info)
        research_sources = research_info.get("sources", []) if isinstance(research_info, dict) else ["Web Search"]
        comparative_summary = research_info.get("comparative_summary", "") if isinstance(research_info, dict) else ""

        # 2. Iterative Code Gen & Sandboxing (with self-healing)
        code = ""
        error_context = None
        iterations = 0
        success = False
        last_test_output = ""

        for attempt in range(1, max_repairs + 1):
            iterations = attempt
            logger.info(f"[SkillSynthesizer] Synthesis attempt {attempt}/{max_repairs} for '{slug_name}'...")
            
            code = self.generate_skill_code(
                task_name=slug_name,
                task_description=task_description,
                research_context=research_ctx,
                error_context=error_context,
            )

            ok, output = self.sandbox_verify(code, test_kwargs)
            if ok:
                success = True
                last_test_output = output
                logger.info(f"[SkillSynthesizer] Sandbox passed on attempt {attempt} in dedicated workspace!")
                break
            else:
                error_context = output
                logger.warning(f"[SkillSynthesizer] Attempt {attempt} failed: {output[:200]}")

        if not success:
            return SynthesisResult(
                ok=False,
                skill_name=slug_name,
                iterations=iterations,
                error=error_context or "Failed sandbox verification after maximum repairs.",
            )

        # 3. Save Python skill to catalog
        target_py = CATALOG_DIR / f"{slug_name}.py"
        target_py.write_text(code, encoding="utf-8")

        # 4. Save standardized SKILL.md
        skill_md = self.generate_skill_md(
            skill_name=slug_name,
            skill_code=code,
            description=task_description,
            procedure=comparative_summary,
            sources=research_sources,
            test_results=f"Passed sandbox verification ({iterations} iterations)",
        )
        md_dir = SKILLS_DIR / "docs"
        md_dir.mkdir(parents=True, exist_ok=True)
        target_md = md_dir / f"{slug_name}.md"
        target_md.write_text(skill_md, encoding="utf-8")

        logger.info(f"[SkillSynthesizer] Saved verified skill to {target_py} and {target_md}")

        return SynthesisResult(
            ok=True,
            skill_name=slug_name,
            skill_file=str(target_py),
            skill_md=str(target_md),
            iterations=iterations,
            test_output=last_test_output,
        )


_synthesizer = SkillSynthesizer()


def get_skill_synthesizer() -> SkillSynthesizer:
    return _synthesizer


def auto_learn_skill(task_name: str, task_description: str, test_kwargs: Optional[dict] = None) -> dict[str, Any]:
    """Top-level convenience function for voice and agent triggers."""
    res = _synthesizer.synthesize_and_learn(task_name, task_description, test_kwargs)
    return {
        "ok": res.ok,
        "skill_name": res.skill_name,
        "file": res.skill_file,
        "iterations": res.iterations,
        "error": res.error,
        "test_output": res.test_output,
    }
