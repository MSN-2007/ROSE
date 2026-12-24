"""
skills/catalog/speedtest_runner.py — Network Speed & Ping Diagnostic Skill

Measures network latency and throughput using lightweight HTTP transfers.
"""

import time
import urllib.request

SKILL_META = {
    "name": "speedtest_runner",
    "description": "Test internet latency and connection throughput",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["network", "speed", "ping", "internet", "diagnostic"],
}


def run() -> str:
    """
    Benchmarks network latency and download speed.

    Returns:
        Formatted network diagnostic report.
    """
    test_urls = [
        ("Cloudflare DNS", "https://1.1.1.1"),
        ("Google DNS", "https://8.8.8.8"),
    ]

    pings = []
    for name, url in test_urls:
        t0 = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ROSE-Speedtest"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                _ = resp.read(100)
            elapsed = (time.time() - t0) * 1000
            pings.append(f"• {name} Ping: {elapsed:.1f} ms")
        except Exception:
            pings.append(f"• {name}: unreachable")

    # Simple 2MB download throughput test
    dl_speed_mbps = 0.0
    try:
        sample_url = "https://speed.cloudflare.com/__down?bytes=2000000"
        t0 = time.time()
        req = urllib.request.Request(sample_url, headers={"User-Agent": "ROSE-Speedtest"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read()
        dur = time.time() - t0
        if dur > 0:
            dl_speed_mbps = (len(data) * 8 / 1_000_000) / dur
    except Exception:
        pass

    speed_str = f"{dl_speed_mbps:.1f} Mbps" if dl_speed_mbps > 0 else "N/A"

    if dl_speed_mbps > 0:
        status = "🟢 The internet connection works"
    elif any("ms" in p for p in pings):
        status = "🟡 Connected, but the download test didn't finish"
    else:
        status = "🔴 No internet connection, or this network blocks the test"

    return (
        "⚡ **Network Speed & Latency Test**\n"
        + "\n".join(pings) + "\n"
        + f"• Download Speed: **{speed_str}**\n"
        + f"• Status: {status}"
    )
