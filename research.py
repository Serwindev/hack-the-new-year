"""Tavily research service for Theophorous.

Searches documentation and public reports related to a GitHub issue.
The API key remains on the server and is never sent to the browser.
"""
import os
import re
import time
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
TAVILY_URL = "https://api.tavily.com/search"
SEARCH_DEPTH = os.getenv("TAVILY_SEARCH_DEPTH", "basic").strip().lower()
MAX_RESULTS = max(1, min(int(os.getenv("TAVILY_MAX_RESULTS", "3")), 3))

# Small in-process cache to avoid repeated API calls for the same issue.
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 10 * 60


def is_configured() -> bool:
    return bool(TAVILY_API_KEY)


def _redact_secrets(value: str) -> str:
    """Remove common credential patterns before sending issue text to Tavily."""
    value = re.sub(
        r"(?i)(api[_-]?key|access[_-]?token|token|password|secret)\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        value,
    )
    value = re.sub(r"gh[pousr]_[A-Za-z0-9_]{20,}", "[REDACTED_GITHUB_TOKEN]", value)
    value = re.sub(r"tvly-[A-Za-z0-9_-]{15,}", "[REDACTED_TAVILY_KEY]", value)
    return value


def build_issue_query(issue: dict[str, Any]) -> str:
    """Build a concise search query; issue text is treated as untrusted data."""
    title = _redact_secrets(" ".join(str(issue.get("title", "")).split()))[:180]
    body = _redact_secrets(" ".join(str(issue.get("body", "")).split()))[:350]
    repo = str(issue.get("repository", "")).strip()
    # Do not forward the full issue report or any attached code to a search provider.
    parts = [f"Troubleshooting: {title}"]
    if repo:
        parts.append(f"project {repo}")
    if body:
        parts.append(body)
    parts.append("official documentation known fixes related GitHub issues")
    return " ".join(parts)[:900]


def search_issue(issue: dict[str, Any], refresh: bool = False) -> dict[str, Any]:
    """Return an answer seed and source list from Tavily."""
    if not is_configured():
        return {
            "configured": False,
            "query": "",
            "answer": None,
            "results": [],
            "message": "Tavily is not configured. Add TAVILY_API_KEY to the server .env file.",
        }

    query = build_issue_query(issue)
    cache_key = query.casefold()
    cached = _CACHE.get(cache_key)
    now = time.time()
    if not refresh and cached and now - cached[0] < _CACHE_TTL_SECONDS:
        result = dict(cached[1])
        result["cached"] = True
        return result

    payload = {
        "query": query,
        "search_depth": SEARCH_DEPTH if SEARCH_DEPTH in {"basic", "advanced"} else "basic",
        "topic": "general",
        "max_results": MAX_RESULTS,
        "include_answer": False,
        "include_raw_content": False,
        "safe_search": True,
    }
    headers = {
        "Authorization": f"Bearer {TAVILY_API_KEY}",
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=35) as client:
        response = client.post(TAVILY_URL, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()

    results = []
    for item in data.get("results", []):
        url = str(item.get("url", ""))
        if not url.startswith("https://"):
            continue
        results.append({
            "title": str(item.get("title", "Untitled source"))[:240],
            "url": url,
            "content": " ".join(re.sub(r"\[|\]\([^)]*\)|https?://\S+|[#*_`|>]", " ", str(item.get("content", ""))).split())[:140].rsplit(" ", 1)[0] + "…",
            "score": item.get("score"),
        })

    output = {
        "configured": True,
        "query": query,
        "answer": str(data.get("answer", ""))[:1800] or None,
        "results": results,
        "cached": False,
        "provider": "Tavily",
        "note": "Search results are references, not proof that this issue has the same root cause. Verify sources before acting.",
    }
    _CACHE[cache_key] = (now, output)
    return output
