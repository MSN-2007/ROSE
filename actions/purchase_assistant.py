"""
actions/purchase_assistant.py — shopping list with a gated checkout.

Editing the cart is Tier 1. Checkout is Tier 3: after approval it only opens the
product pages. ROSE never enters card details, one-time codes or places orders.
"""
from __future__ import annotations

import json
import threading
import uuid
import webbrowser
from pathlib import Path
from typing import Any

from memory.config_manager import write_json_atomic

CART_FILE = Path(__file__).resolve().parent.parent / "memory" / "cart.json"
_lock = threading.RLock()


def get_cart() -> list[dict[str, Any]]:
    try:
        return json.loads(CART_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def add_item(name: str, url: str = "", price: float = 0.0, quantity: int = 1) -> dict[str, Any]:
    if not name.strip():
        raise ValueError("an item needs a name")
    if url and not url.startswith(("http://", "https://")):
        raise ValueError("the link must start with http:// or https://")
    item = {"id": uuid.uuid4().hex[:8], "name": name.strip(), "url": url,
            "price": max(0.0, float(price or 0)), "quantity": max(1, int(quantity or 1))}
    with _lock:
        write_json_atomic(CART_FILE, get_cart() + [item])
    return item


def remove_item(ref: str) -> bool:
    ref = ref.strip().lower()
    with _lock:
        cart = get_cart()
        kept = [i for i in cart if i["id"] != ref and i["name"].lower() != ref]
        write_json_atomic(CART_FILE, kept)
    return len(kept) < len(cart)


def total(cart: list[dict[str, Any]]) -> float:
    return round(sum(i["price"] * i["quantity"] for i in cart), 2)


def shopping_cart(parameters: dict, player=None) -> str:
    action = str(parameters.get("action") or "list").lower().strip()
    try:
        if action == "add":
            item = add_item(str(parameters.get("name", "")), str(parameters.get("url") or ""),
                            parameters.get("price") or 0, parameters.get("quantity") or 1)
            return f"Added {item['quantity']} × {item['name']} to your cart."
        if action == "remove":
            return "Removed." if remove_item(str(parameters.get("name", ""))) else "That isn't in your cart."
        cart = get_cart()
        if not cart:
            return "Your cart is empty."
        if action == "checkout":
            links = [i["url"] for i in cart if i["url"]]
            for url in links:
                webbrowser.open(url)
            missing = len(cart) - len(links)
            return (f"Opened {len(links)} product page(s). Review and pay there yourself; I don't place orders."
                    + (f" {missing} item(s) had no link." if missing else ""))
        if action == "clear":
            with _lock:
                write_json_atomic(CART_FILE, [])
            return "Cart cleared."
        return "\n".join(f"- {i['quantity']} × {i['name']}" + (f" at {i['price']:.2f}" if i["price"] else "")
                         for i in cart) + f"\nTotal: {total(cart):.2f}"
    except ValueError as e:
        return f"I couldn't do that: {e}."
