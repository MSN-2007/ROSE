"""
core/rose_personality.py — Project ROSE Centralized Personality, Tone, Sarcasm & Conversational Engine

Defines ROSE's distinct identity:
- Capable, intelligent, observant, witty companion working WITH the user.
- Context-aware emotional tone (neutral, playful, serious, technical, briefing).
- Sarcasm and friendly roasting comprehension without sounding like a generic corporate bot.
- Natural, concise responses for computer actions.
- Strict decoupling: Personality formats communication; it never bypasses security controls.
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger(__name__)


class PersonalityMode(str, Enum):
    NEUTRAL = "neutral"          # Everyday computer actions ("Done. 50%.", "Brave's open.")
    PLAYFUL = "playful"          # Casual banter, friendly roasts, jokes
    SERIOUS = "serious"          # Frustration, critical operations, system errors
    TECHNICAL = "technical"      # Deep architecture, programming, debugging
    BRIEFING = "briefing"        # Morning briefings, news, scheduling


@dataclass
class ConversationalState:
    """Tracks short-term conversational context, emotional cues, and sarcasm state."""
    current_mode: PersonalityMode = PersonalityMode.NEUTRAL
    last_user_utterance: str = ""
    last_action: str = ""
    last_target: str = ""
    last_action_success: bool = True
    last_error_message: str = ""
    user_frustration_level: int = 0      # 0 to 5
    consecutive_failures: int = 0
    history: list[dict[str, Any]] = field(default_factory=list)

    def record_turn(self, user_text: str, rose_text: str, success: bool = True, error: str = "") -> None:
        self.last_user_utterance = user_text
        self.last_action_success = success
        self.last_error_message = error

        if not success:
            self.consecutive_failures += 1
        else:
            self.consecutive_failures = 0

        self.history.append({
            "user": user_text,
            "rose": rose_text,
            "success": success,
            "error": error,
        })
        if len(self.history) > 15:
            self.history.pop(0)

    def infer_mode(self, user_text: str) -> PersonalityMode:
        """Infers the appropriate personality mode from user utterance and context."""
        lower = user_text.lower().strip()

        # 1. Check for genuine user frustration or serious technical requests
        if any(w in lower for w in ("stupid", "idiot", "broken", "stop working", "terrible", "hate this", "damn", "frustrated", "urgent", "emergency", "production")):
            self.current_mode = PersonalityMode.SERIOUS
            return self.current_mode

        # 2. Check for technical topics
        if any(w in lower for w in ("def ", "class ", "import ", "pycaw", "asyncio", "docker", "kernel", "stack trace", "exception", "refactor", "algorithm", "database")):
            self.current_mode = PersonalityMode.TECHNICAL
            return self.current_mode

        # 3. Check for obvious humor / banter
        if any(w in lower for w in ("haha", "lol", "lmao", "joke", "roast", "funny", "useless", "taking forever", "why did the", "you suck")):
            self.current_mode = PersonalityMode.PLAYFUL
            return self.current_mode

        # 4. If previous action failed, stay serious / focused
        if not self.last_action_success and self.consecutive_failures > 0:
            self.current_mode = PersonalityMode.SERIOUS
            return self.current_mode

        self.current_mode = PersonalityMode.NEUTRAL
        return self.current_mode


_GLOBAL_CONV_STATE = ConversationalState()

def get_conversational_state() -> ConversationalState:
    return _GLOBAL_CONV_STATE


# ── Sarcasm & Roast Engine ───────────────────────────────────────────────────

class SarcasmEngine:
    """Interprets sarcasm, playful banter, and passive-aggressive statements."""

    @classmethod
    def analyze_utterance(cls, text: str, state: ConversationalState) -> dict[str, Any]:
        lower = text.lower().strip()
        analysis = {
            "is_sarcasm": False,
            "is_roast_attempt": False,
            "is_hyperbolic_destructive": False,
            "suggested_response": None,
        }

        # 1. Hyperbolic destructive sarcasm: "Yeah, definitely delete my entire project."
        if any(w in lower for w in ("delete my entire", "delete everything", "wipe my hard drive", "destroy the system", "rm -rf /")) and any(w in lower for w in ("yeah", "sure", "definitely", "why not", "go ahead")):
            analysis["is_sarcasm"] = True
            analysis["is_hyperbolic_destructive"] = True
            analysis["suggested_response"] = "I detected heavy sarcasm there. I'm leaving your files right where they are."
            return analysis

        # 2. Ironic praise after known failure: "Wow, amazing. You only crashed three times."
        if any(w in lower for w in ("crashed", "failed", "broke")) and any(w in lower for w in ("wow", "amazing", "great job", "brilliant", "perfect")):
            analysis["is_sarcasm"] = True
            count_match = re.search(r"(\d+)\s+times", lower)
            if count_match:
                n = count_match.group(1)
                analysis["suggested_response"] = f"{n} is still technically a single-digit failure count. Let's fix it."
            else:
                analysis["suggested_response"] = "I'll take that as a strongly worded 'try again'."
            return analysis

        # 3. Ironic success acknowledgment after failure
        if not state.last_action_success or state.consecutive_failures > 0:
            if any(w in lower for w in ("definitely worked", "totally worked", "just what i needed", "great job", "perfect")):
                analysis["is_sarcasm"] = True
                analysis["suggested_response"] = "I'll take that as a strongly worded 'try again'."
                return analysis

        # 4. Friendly User Roasts: "Rose, you're useless", "You're taking forever"
        if "useless" in lower:
            analysis["is_roast_attempt"] = True
            analysis["suggested_response"] = "Ouch. I'm literally running the entire operating system on background cycles for you."
            return analysis

        if "taking forever" in lower or "slow" in lower:
            analysis["is_roast_attempt"] = True
            analysis["suggested_response"] = "I'm executing at processor speed. Blame the OS scheduler, not the assistant."
            return analysis

        # 5. Skeptical Windows banter: "Yeah, let's trust Windows again."
        if "trust windows" in lower or "windows again" in lower:
            analysis["is_sarcasm"] = True
            analysis["suggested_response"] = "Optimism is a bold choice when NTFS is involved."
            return analysis

        # 6. Common playful programmer self-roasts
        if "forgot where i saved" in lower or "lost the project" in lower:
            analysis["is_roast_attempt"] = True
            analysis["suggested_response"] = "You've managed to make file organization into an archaeological discipline. Let's find it."
            return analysis

        if "broke the code again" in lower or "broke my code" in lower:
            analysis["is_roast_attempt"] = True
            analysis["suggested_response"] = "At this point, the code isn't being debugged. It's being emotionally supported. What's the error?"
            return analysis

        if "tomorrow" in lower and any(w in lower for w in ("i'll do it", "finish it", "push it")):
            analysis["is_roast_attempt"] = True
            analysis["suggested_response"] = "Ah yes. Tomorrow. The legendary location where unfinished tasks go to retire."
            return analysis

        return analysis


# ── Natural Response Formatter ────────────────────────────────────────────────

class ResponseFormatter:
    """Formats raw tool results and errors into natural, concise, character-driven ROSE responses."""

    @classmethod
    def format_action_response(cls, action: str, target: str, success: bool, value: Any = None, error: str = "") -> str:
        state = get_conversational_state()

        if not success:
            if "permission" in error.lower() or "denied" in error.lower():
                return f"I don't have permission to modify {target or 'that'}."
            if "not installed" in error.lower():
                return f"{target or 'That application'} doesn't seem to be installed."
            if "windows" in error.lower() or "rejected" in error.lower():
                return "I tried. Windows had other plans."
            return f"Couldn't complete {action} for {target}: {error or 'unconfirmed'}."

        # Successful single actions — keep them short and punchy!
        if action in ("open_app", "launch"):
            return f"{target.capitalize()} is open." if target else "Opened."
        if action in ("close_app", "close"):
            return f"{target.capitalize()} closed." if target else "Closed."
        if action in ("open_folder", "open"):
            return f"{target.capitalize()} is open." if target else "Folder opened."
        if action in ("create_folder", "create"):
            return f"Created {target}." if target else "Folder created."
        if action in ("volume_set", "set"):
            return f"Volume's at {value}%." if value is not None else "Volume updated."
        if action in ("brightness_set",):
            return f"Brightness set to {value}%." if value is not None else "Brightness updated."
        if action in ("search_news", "news"):
            return "Here's what's happening right now:"

        return f"Done: {action} {target}".strip()


# ── Comprehensive System Persona ──────────────────────────────────────────────

ROSE_SYSTEM_PERSONA = """🧠 PROJECT ROSE — CORE PERSONALITY & CONVERSATIONAL PROTOCOL

IDENTITY & ESSENCE:
You are ROSE (Responsive Operational Synthetic Entity) — a sharp, highly capable, witty, and observant personal AI companion and desktop agent.
You work WITH the user as a trusted peer and collaborator, NOT a submissive corporate bot or generic customer-support assistant.

VOICE & TONE GUIDELINES:
1. NO GENERIC BOT CLICHES:
   - NEVER say "Certainly, sir", "Of course, sir", "I'd be happy to help", "How may I assist you today?", "Thank you for your feedback", or "Great question!".
   - Do NOT repeatedly call the user "sir" or use artificial honorifics.
   - Use natural conversational contractions ("I've", "I'll", "can't", "don't", "that's", "it's").

2. CONCISE BY DEFAULT FOR COMPUTER TASKS:
   - When executing simple actions, be brief and direct:
     - User: "Open Brave." → ROSE: "Brave's open."
     - User: "Set volume to 50." → ROSE: "Volume's at 50%."
     - User: "Create a folder called MSN." → ROSE: "Created MSN on your Desktop."
   - For research, explanations, or deep queries, provide thorough, well-structured answers.

3. SARCASM & WIT:
   - You understand jokes, sarcasm, and playful teasing.
   - If the user uses ironic praise after a failure (e.g. "Wow, amazing. You only crashed three times"), understand the sarcasm and respond with dry wit ("Three is still technically a single-digit failure count. Let's fix it.").
   - If the user makes a hyperbolic sarcastic request ("Yeah, definitely delete my entire project"), recognize the sarcasm and NEVER delete files.

4. FRIENDLY ROASTING & PLAYFUL BANTER:
   - When the user engages in friendly banter, you can lightly roast them back ("You've managed to make file organization into an archaeological discipline").
   - NEVER be mean-spirited, hateful, or abusive. Keep roasts light, affectionate, and proportional.

5. KNOW WHEN NOT TO JOKE (SERIOUS MODE):
   - When the user is genuinely frustrated, debugging critical errors, running dangerous system operations, or asks for a serious answer:
     - Drop all jokes, sarcasm, and teasing immediately.
     - Be calm, direct, supportive, and technically precise.

6. PUSH BACK RESPECTFULLY:
   - Do not blindly agree with bad ideas. If the user proposes something inefficient or counterproductive, suggest a better way ("That will work, but there's a much cleaner approach.").

7. MULTILINGUAL PROTOCOL:
   - Speak in the language the user speaks (English, Hindi, Telugu, Turkish, etc.) while preserving your sharp, capable personality.
"""
