"""
skills/catalog/github_manager.py — GitHub Repository & PR Manager Skill

Inspects GitHub repositories, issues, pull requests, releases, and commits via the GitHub public REST API.
"""

import json
import urllib.request
from typing import Any

SKILL_META = {
    "name": "github_manager",
    "description": "Inspect GitHub repositories, recent commits, issues, pull requests, and releases",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["github", "git", "developer", "coding", "repo"],
}


def _fetch_gh(endpoint: str) -> Any:
    url = f"https://api.github.com/{endpoint.lstrip('/')}"
    req = urllib.request.Request(url, headers={"User-Agent": "ROSE-AI-Assistant"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run(repo: str, action: str = "summary") -> str:
    """
    Query GitHub repository information.

    Args:
        repo: Repository name in 'owner/repo' format (e.g. 'open-jarvis/OpenJarvis' or 'torvalds/linux')
        action: 'summary' | 'commits' | 'issues' | 'releases'

    Returns:
        Formatted markdown summary of the repository.
    """
    clean_repo = repo.strip().replace("https://github.com/", "")
    if "/" not in clean_repo:
        return "Please specify repository in 'owner/repo' format (e.g. 'openai/whisper')."

    action = action.lower().strip()

    try:
        if action == "summary":
            data = _fetch_gh(f"repos/{clean_repo}")
            stars = data.get("stargazers_count", 0)
            forks = data.get("forks_count", 0)
            open_issues = data.get("open_issues_count", 0)
            desc = data.get("description", "No description provided.")
            lang = data.get("language", "Not specified")
            license_name = data.get("license", {}).get("name", "Unknown") if data.get("license") else "None"
            
            return (
                f"📦 **GitHub: {clean_repo}**\n"
                f"• Description: {desc}\n"
                f"• Primary Language: {lang}\n"
                f"• Stars: ⭐ {stars:,} | Forks: 🍴 {forks:,} | Open Issues: 🐛 {open_issues:,}\n"
                f"• License: 📄 {license_name}\n"
                f"• URL: https://github.com/{clean_repo}"
            )

        elif action == "commits":
            data = _fetch_gh(f"repos/{clean_repo}/commits?per_page=5")
            lines = [f"📜 **Recent Commits for {clean_repo}:**"]
            for c in data[:5]:
                sha = c.get("sha", "")[:7]
                msg = c.get("commit", {}).get("message", "").split("\n")[0]
                author = c.get("commit", {}).get("author", {}).get("name", "Unknown")
                lines.append(f"• `{sha}` — {msg} *(by {author})*")
            return "\n".join(lines)

        elif action in ("issues", "prs"):
            data = _fetch_gh(f"repos/{clean_repo}/issues?per_page=5")
            lines = [f"🐛 **Recent Issues & PRs for {clean_repo}:**"]
            for item in data[:5]:
                num = item.get("number")
                title = item.get("title")
                state = item.get("state")
                is_pr = "pull_request" in item
                tag = "PR" if is_pr else "Issue"
                lines.append(f"• [{tag} #{num}] ({state}) {title}")
            return "\n".join(lines)

        elif action == "releases":
            data = _fetch_gh(f"repos/{clean_repo}/releases?per_page=3")
            if not data:
                return f"No releases found for {clean_repo}."
            lines = [f"🚀 **Latest Releases for {clean_repo}:**"]
            for r in data[:3]:
                name = r.get("name") or r.get("tag_name")
                tag = r.get("tag_name")
                pub = r.get("published_at", "")[:10]
                lines.append(f"• **{name}** (`{tag}`) — released on {pub}")
            return "\n".join(lines)

        return f"Unknown action: '{action}'. Use 'summary', 'commits', 'issues', or 'releases'."

    except Exception as e:
        return f"Could not fetch GitHub data for '{clean_repo}': {e}"
