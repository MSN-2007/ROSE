"""
actions/money.py — read a bank export and say where the money went.

Kept apart from shopping on purpose: it opens one CSV or Excel file the user names, adds it
up and forgets it. It has no accounts, no connections, no writing and no way to pay. Long
numbers such as account and card numbers are masked. The broker asks first whenever the
model runs on someone else's computer, because the totals would be sent there.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_COLUMNS = {
    "date": r"^(txn|transaction|value|posting|posted|completed|started)?\s*date\b|^date",
    "text": r"desc|narration|particular|details|payee|merchant|remark|memo|^name$|reference",
    "out": r"debit|withdraw|paid out|money out|^dr\b", "in": r"credit|deposit|paid in|money in|^cr\b",
    "amount": r"^(transaction |txn )?amount|^value$|^amt",
}
_KINDS = [(name, re.compile(words, re.I)) for name, words in (
    ("Salary and income", r"salary|payroll|wages|stipend|interest (paid|credit)|dividend"),
    ("Rent and home", r"\brent\b|landlord|mortgage|maintenance|housing"),
    ("Groceries", r"grocer|supermarket|bigbasket|blinkit|zepto|dmart|tesco|aldi|lidl|walmart|kroger|whole foods|sainsbury"),
    ("Eating out", r"restaurant|cafe|coffee|starbucks|swiggy|zomato|uber ?eats|deliveroo|doordash|mcdonald|domino|pizza|\bkfc\b"),
    ("Transport", r"\buber\b|\bola\b|rapido|lyft|metro|railway|irctc|petrol|fuel|\bshell\b|parking|toll|fastag|airlines?|indigo|flight"),
    ("Bills and phone", r"electric|water board|\bgas\b|broadband|airtel|\bjio\b|vodafone|recharge|insurance|\btax\b|\bbill\b"),
    ("Subscriptions", r"netflix|spotify|prime|youtube|hotstar|disney|icloud|google one|openai|anthropic|microsoft|adobe|subscription|membership"),
    ("Health", r"pharmac|hospital|clinic|doctor|medic|apollo|dental|\bgym\b|fitness"),
    ("Shopping", r"amazon|flipkart|myntra|ebay|ikea|decathlon|\bstore\b|\bshop\b|\bmall\b"),
    ("Education", r"school|college|university|tuition|course|udemy|coursera|\bfees?\b"),
    ("Cash", r"\batm\b|cash withdrawal|\bnwd\b"),
    ("Transfers", r"\bupi\b|\bneft\b|\bimps\b|\brtgs\b|transfer|\bself\b"),
)]


def is_private() -> bool:
    """True when the model that would see the totals runs on this computer."""
    from core.llm_client import is_local_url
    from memory.config_manager import get_mode, load_api_keys
    return get_mode() == "local" and is_local_url(str(load_api_keys().get("llm_url") or "http://localhost"))


def _number(raw: Any) -> float:
    text = str(raw).strip()
    if text.lower() in ("", "nan", "none", "-"):
        return 0.0
    negative = text.startswith("(") or "-" in text or bool(re.search(r"\bdr\b", text, re.I))
    digits = re.sub(r"[^\d.,]", "", text).strip(".,")
    if re.search(r",\d{1,2}$", digits):   # 1.234,56
        digits = digits.replace(".", "").replace(",", ".")
    digits = digits.replace(",", "")
    return (-1 if negative else 1) * float(digits) if digits else 0.0


def _find(columns: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for part, words in _COLUMNS.items():
        for c in columns:
            if c not in found.values() and re.search(words, c.strip(), re.I) and "balance" not in c.lower():
                found[part] = c
                break
    return found


def _dates(column: Any) -> tuple[Any, bool]:
    """Parsed dates, and whether day and month could be the other way round."""
    import pandas as pd
    text = column.astype(str).str.strip()
    parts = text.str.extract(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.]\d{2,4}").astype(float)
    if parts[0].notna().mean() < 0.5:
        return pd.to_datetime(text, errors="coerce", format="mixed"), False
    month_first = bool((parts[1] > 12).any())
    unsure = not month_first and not (parts[0] > 12).any()
    return pd.to_datetime(text, errors="coerce", dayfirst=not month_first, format="mixed"), unsure


def read_statement(path: Path) -> tuple[Any, bool]:
    """A table with date, text and amount (money out is negative)."""
    import pandas as pd
    if path.suffix.lower() in (".xlsx", ".xls"):
        raw = pd.read_excel(path, header=None, dtype=str)
        rows = [["" if pd.isna(x) else str(x) for x in r] for r in raw.values.tolist()]
    else:
        import csv
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        mark = max(",;\t|", key=text[:20_000].count)
        rows = [r for r in csv.reader(text.splitlines(), delimiter=mark)]
    # Banks put the account holder and address above the table.
    for at, row in enumerate(rows[:40]):
        cols = _find(row)
        if "date" in cols and ("amount" in cols or "out" in cols or "in" in cols):
            break
    else:
        raise ValueError("I can't find columns for the date and the amount in this file.")
    table = pd.DataFrame([(r + [""] * len(row))[:len(row)] for r in rows[at + 1:]], columns=range(len(row)))
    pick = {k: table[row.index(v)] for k, v in cols.items()}
    if "out" in pick or "in" in pick:
        zero = pd.Series(0.0, index=table.index)
        amount = pick["in"].map(_number).abs() if "in" in pick else zero
        amount = amount - (pick["out"].map(_number).abs() if "out" in pick else zero)
    else:
        amount = pick["amount"].map(_number)
    dates, unsure = _dates(pick["date"])
    words = pick["text"].astype(str) if "text" in pick else pd.Series("", index=table.index)
    words = words.str.replace(r"\d{5,}", "…", regex=True).str.replace(r"\s+", " ", regex=True).str.strip()
    out = pd.DataFrame({"date": dates, "text": words, "amount": amount})
    out = out[out["date"].notna() & (out["amount"] != 0)].reset_index(drop=True)
    if out.empty:
        raise ValueError("I found no payments in this file.")
    return out, unsure


def _kind(text: str, amount: float) -> str:
    for name, words in _KINDS:
        if words.search(text) and (name != "Salary and income" or amount > 0):
            return name
    return "Other money in" if amount > 0 else "Other"


def money(parameters: dict, player: Any = None) -> str:
    path = Path(str(parameters.get("path") or "")).expanduser()
    if not path.is_file():
        raise ValueError("Give the full path of a bank export (CSV or Excel).")
    t, unsure = read_statement(path)
    t["kind"] = [_kind(x, a) for x, a in zip(t["text"], t["amount"])]
    t["month"] = t["date"].dt.strftime("%Y-%m")
    out, came = t[t["amount"] < 0], t[t["amount"] > 0]
    if out.empty and len(t) > 3:
        note = "Every amount in this file is positive, so it may list spending without a minus sign.\n"
    else:
        note = ""
    lines = [f"{len(t)} payments, {t['date'].min():%d %b %Y} to {t['date'].max():%d %b %Y}. Amounts are in the account's own currency.",
             f"Money in: {came['amount'].sum():,.2f}. Money out: {-out['amount'].sum():,.2f}. Difference: {t['amount'].sum():,.2f}.",
             "", "Money out by kind (sorted by keywords, so check the odd ones):"]
    by_kind = (-out.groupby("kind")["amount"].sum()).sort_values(ascending=False)
    lines += [f"- {k}: {v:,.2f} ({v / by_kind.sum():.0%})" for k, v in by_kind.items()]
    lines += ["", "By month:"]
    for month, rows in t.groupby("month"):
        lines.append(f"- {month}: in {rows.loc[rows['amount'] > 0, 'amount'].sum():,.2f}, out {-rows.loc[rows['amount'] < 0, 'amount'].sum():,.2f}")
    lines += ["", "Largest payments:"]
    lines += [f"- {r.date:%d %b}: {-r.amount:,.2f}, {r.text[:60] or 'no description'}" for r in out.nsmallest(5, "amount").itertuples()]
    repeats = []
    for name, rows in out.assign(who=out["text"].str.lower().str.replace(r"[\d…#*/-]+", " ", regex=True).str.split().str[:3].str.join(" ")).groupby("who"):
        typical = -rows["amount"].median()
        if name and rows["month"].nunique() >= 3 and len(rows) <= rows["month"].nunique() * 1.5 and ((-rows["amount"] - typical).abs() <= typical * 0.1).all():
            repeats.append((typical, name))
    if repeats:
        lines += ["", "Paid about the same every month:"] + [f"- {n.title()}: about {v:,.2f}" for v, n in sorted(repeats, reverse=True)[:12]]
    if unsure:
        note += "The dates could be day first or month first. I read them as day first.\n"
    return note + "\n".join(lines)
