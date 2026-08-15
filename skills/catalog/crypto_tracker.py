"""
skills/catalog/crypto_tracker.py — Cryptocurrency Price & Market Tracker Skill

Fetches live read-only spot rates for major cryptocurrencies via public CoinGecko API.
"""

import json
import urllib.request

SKILL_META = {
    "name": "crypto_tracker",
    "description": "Fetch live read-only cryptocurrency prices, 24h changes, and market rates",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["crypto", "bitcoin", "ethereum", "finance", "market"],
}


def run(coin: str = "bitcoin", currency: str = "usd") -> str:
    """
    Fetch cryptocurrency market price.

    Args:
        coin: Coin name or ticker, e.g. 'bitcoin', 'ethereum', 'solana', 'dogecoin'
        currency: Target fiat currency, e.g. 'usd', 'eur', 'inr', 'gbp'

    Returns:
        Formatted market spot price and 24h change.
    """
    coin_id = coin.lower().strip()
    curr = currency.lower().strip()

    # Normalization aliases
    aliases = {
        "btc": "bitcoin",
        "eth": "ethereum",
        "sol": "solana",
        "doge": "dogecoin",
        "ada": "cardano",
        "xrp": "ripple",
    }
    coin_id = aliases.get(coin_id, coin_id)

    url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies={curr}&include_24hr_change=true"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ROSE-Crypto-Tracker"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if coin_id not in data:
            return f"Coin '{coin}' not found on CoinGecko."

        price = data[coin_id].get(curr, 0)
        change_24h = data[coin_id].get(f"{curr}_24h_change", 0)

        sym = "$" if curr == "usd" else "₹" if curr == "inr" else "€" if curr == "eur" else f"{curr.upper()} "
        change_emoji = "🟢" if change_24h >= 0 else "🔴"

        return (
            f"🪙 **{coin_id.capitalize()} ({curr.upper()})**\n"
            f"• Current Price: **{sym}{price:,.2f}**\n"
            f"• 24h Change: {change_emoji} {change_24h:+.2f}%\n"
            f"• Source: CoinGecko (Read-Only)"
        )
    except Exception as e:
        return f"Could not fetch crypto rates for '{coin_id}': {e}"
