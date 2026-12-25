"""
actions/study.py — question cards made from the user's own notes, or from general knowledge without any, asked again just before they are forgotten.

A right answer makes the wait longer, a wrong one brings the card back within minutes. The
timing follows SM-2, the method behind most flashcard programs. Cards live in memory/rose.db.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from memory.db import get_db

DAY = 86400
GRADES = ("again", "hard", "good", "easy")


def _material(topic: str, path: str) -> str:
    from actions.local_rag import extract_text, get_local_rag
    if path:
        file = Path(path).expanduser()
        if not file.is_file():
            raise ValueError(f"There is no file {path}.")
        return extract_text(file)
    return "\n\n".join(hit["content"] for hit in get_local_rag().query(topic, top_k=8))


def _parse(reply: str) -> list[tuple[str, str]]:
    found = re.findall(r"^\W*(?:\d+[.)]\s*)?Q(?:uestion)?\W*:\s*(.+?)\s*^\W*A(?:nswer)?\W*:\s*(.+?)(?=^\W*(?:\d+[.)]\s*)?Q(?:uestion)?\W*:|\Z)",
                       reply, re.S | re.M | re.I)
    clean = [(" ".join(q.replace("**", "").split()), " ".join(a.replace("**", "").split())) for q, a in found]
    return [(q[:500], a[:1000]) for q, a in clean if len(q) > 5 and a]


def make_cards(topic: str, path: str = "", count: int = 8) -> tuple[str, int, bool]:
    """The deck, how many cards were made, and whether they come from the user's own notes."""
    from core.ai import generate_text
    topic, path = topic.strip(), path.strip()
    if not topic and not path:
        raise ValueError("Give a topic or a file.")
    deck = (topic or Path(path).stem)[:60]
    text = _material(topic, path).strip()
    if not text and path:
        raise ValueError(f"There is no text in {path}.")
    count = max(1, min(20, count))
    known = {r["question"].lower() for r in get_db().all("SELECT question FROM cards WHERE deck=?", (deck,))}
    new: list[tuple[str, str]] = []
    # Long notes are taken in parts, so that the end gets questions too.
    parts = [text[i:i + 7000] for i in range(0, min(len(text), 28_000), 7000)] or [""]
    for part in parts:
        want = -(-count // len(parts))
        reply = generate_text(
            f"Write {want} study questions with short answers about {topic or 'these notes'}, "
            + ("using only the notes below" if part else "using only well-known facts you are sure of") + ". Ask about understanding as well as facts. "
            + ("Use the language of the notes. " if part else "") + "Reply only in this form:\nQ: ...\nA: ..." + (f"\n\nNOTES:\n{part}" if part else ""), timeout=600)
        for q, a in _parse(reply):
            if q.lower() not in known:
                known.add(q.lower())
                new.append((q, a))
    if not new:
        raise RuntimeError("The model didn't write usable questions. Try again, or use a larger model.")
    new = new[:count]
    with get_db().write() as db:
        db.executemany("INSERT INTO cards(deck, question, answer, due) VALUES (?,?,?,?)", [(deck, q, a, time.time()) for q, a in new])
    return deck, len(new), bool(text)


def next_card(deck: str = "") -> dict[str, Any] | None:
    row = get_db().one("SELECT * FROM cards WHERE due<=? AND (?='' OR deck=? COLLATE NOCASE) ORDER BY due, id LIMIT 1", (time.time(), deck, deck))
    return dict(row) if row else None


def answer_card(card_id: int, grade: str) -> float:
    """Record how it went. Returns the days until the card comes back."""
    if grade not in GRADES:
        raise ValueError(f"The grade is one of {', '.join(GRADES)}.")
    with get_db().write() as db:
        card = db.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
        if not card:
            raise ValueError("That card doesn't exist.")
        days, ease = card["days"], max(1.3, card["ease"] + {"again": -0.2, "hard": -0.15, "good": 0.0, "easy": 0.15}[grade])
        if grade == "again":
            days = 10 / 1440
        elif days < 1:
            days = {"hard": 1.0, "good": 1.0, "easy": 4.0}[grade]
        else:
            days = min(365.0, max(days + 1, days * {"hard": 1.2, "good": ease, "easy": ease * 1.3}[grade]))
        db.execute("UPDATE cards SET due=?, days=?, ease=?, reviews=reviews+1, lapses=lapses+? WHERE id=?",
                   (time.time() + days * DAY, days, ease, grade == "again", card_id))
    return days


def decks() -> list[dict[str, Any]]:
    return [dict(r) for r in get_db().all(
        "SELECT deck, count(*) AS cards, sum(due<=?) AS due, min(due) AS next_due FROM cards GROUP BY deck ORDER BY due DESC, deck", (time.time(),))]


def remove_deck(deck: str) -> int:
    with get_db().write() as db:
        return db.execute("DELETE FROM cards WHERE deck=?", (deck,)).rowcount


def study(parameters: dict, player: Any = None) -> str:
    action, deck = str(parameters.get("action") or "next").lower(), str(parameters.get("topic") or "").strip()
    if action == "make":
        name, made, own = make_cards(deck, str(parameters.get("path") or ""), int(parameters.get("count") or 8))
        source = "" if own else " Tell the user this: they come from general knowledge, not from your notes, so check them against your book."
        return f"Made {made} cards about {name}.{source} They are on the Study page, or ask me to quiz you."
    if action == "next":
        card = next_card(deck)
        if not card:
            return "No cards are due." if decks() else "There are no cards yet. Make some with action make."
        return (f"Card {card['id']} ({card['deck']})\nQuestion: {card['question']}\nAnswer, for you only: {card['answer']}\n"
                "Ask the question without the answer. When the user has replied, judge it and call this tool with action answer, the card and a grade.")
    if action == "answer":
        days = answer_card(int(parameters.get("card") or 0), str(parameters.get("grade") or "").lower())
        return "Saved. The card comes back " + ("in 10 minutes." if days < 1 else f"in {round(days)} day{'' if round(days) == 1 else 's'}.")
    if action == "list":
        return "\n".join(f"- {d['deck']}: {d['cards']} cards, {d['due']} due" for d in decks()) or "There are no cards yet."
    if action == "remove":
        return f"Removed {remove_deck(deck)} cards." if deck else "Which topic?"
    raise ValueError(f"Unknown action {action}. Use make, next, answer, list or remove.")
