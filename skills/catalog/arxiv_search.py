"""
skills/catalog/arxiv_search.py — arXiv Paper Search Skill

Search and summarize academic papers from arXiv.
"""

import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

SKILL_META = {
    "name": "arxiv_search",
    "description": "Search and summarize academic papers from arXiv",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["research", "academic", "papers", "science"],
}

_NS = {"atom": "http://www.w3.org/2005/Atom"}
_BASE = "http://export.arxiv.org/api/query"


def run(query: str, max_results: int = 5) -> str:
    """
    Search arXiv for papers matching the query.

    Args:
        query: Search query string
        max_results: Number of results to return (default 5, max 10)

    Returns:
        Formatted string with paper titles, authors, and abstracts
    """
    max_results = min(int(max_results), 10)
    params = urllib.parse.urlencode({
        "search_query": f"all:{query}",
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    })
    url = f"{_BASE}?{params}"

    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            xml_data = resp.read()
    except Exception as e:
        return f"arXiv search failed: {e}"

    root = ET.fromstring(xml_data)
    entries = root.findall("atom:entry", _NS)

    if not entries:
        return f"No arXiv papers found for: '{query}'"

    results = [f"📚 arXiv results for '{query}':\n"]
    for i, entry in enumerate(entries, 1):
        title   = (entry.findtext("atom:title", "", _NS) or "").replace("\n", " ").strip()
        summary = (entry.findtext("atom:summary", "", _NS) or "").replace("\n", " ").strip()
        link    = entry.findtext("atom:id", "", _NS) or ""
        authors = [a.findtext("atom:name", "", _NS) for a in entry.findall("atom:author", _NS)]

        author_str = ", ".join(authors[:3])
        if len(authors) > 3:
            author_str += f" et al. ({len(authors)} total)"

        summary_short = summary[:200] + "…" if len(summary) > 200 else summary
        results.append(
            f"{i}. **{title}**\n"
            f"   Authors: {author_str}\n"
            f"   Abstract: {summary_short}\n"
            f"   Link: {link}\n"
        )

    return "\n".join(results)
