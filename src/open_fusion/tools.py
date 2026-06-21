"""
open_fusion.tools - phase->toolset gating + web_search/web_fetch/bash execution.

The gating rule is a correctness invariant: toolset_for_phase(SYNTHESIS) == ().
Tools are OFF by default at the orchestrator level (tools_enabled=False); even
when enabled, synthesis never receives them, so evidence is frozen before the
final answer is written.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .schema import Phase


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


_WEB_SEARCH = ToolSpec(
    name="web_search",
    description="Search the web for fresh information. Returns results (title, url, snippet).",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "search query"},
            "num_results": {"type": "integer", "description": "max results (default 5)", "default": 5},
        },
        "required": ["query"],
    },
)

_WEB_FETCH = ToolSpec(
    name="web_fetch",
    description="Fetch a URL and return its text content (truncated). For reading a specific page.",
    parameters={
        "type": "object",
        "properties": {"url": {"type": "string", "description": "http(s) URL to fetch"}},
        "required": ["url"],
    },
)

_BASH = ToolSpec(
    name="bash",
    description="Run a shell command locally; return stdout/stderr. For computation/file inspection.",
    parameters={
        "type": "object",
        "properties": {"command": {"type": "string", "description": "shell command to run"}},
        "required": ["command"],
    },
)

_PANEL_TOOLS: tuple[ToolSpec, ...] = (_WEB_SEARCH, _WEB_FETCH, _BASH)
_JUDGE_TOOLS: tuple[ToolSpec, ...] = (_WEB_SEARCH, _WEB_FETCH)
_SYNTH_TOOLS: tuple[ToolSpec, ...] = ()


def toolset_for_phase(phase: Phase) -> tuple[ToolSpec, ...]:
    if phase == Phase.PANEL:
        return _PANEL_TOOLS
    if phase == Phase.JUDGE:
        return _JUDGE_TOOLS
    if phase == Phase.SYNTHESIS:
        return _SYNTH_TOOLS
    return ()


def _is_excluded(url: str, excluded_domains: list[str]) -> bool:
    try:
        host = urllib.parse.urlparse(url).hostname or ""
    except Exception:
        host = ""
    return any(host == d or host.endswith("." + d) for d in excluded_domains)


def _http_get(url: str) -> tuple[str, int]:
    req = urllib.request.Request(url, headers={"User-Agent": "open-fusion/0.1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace"), resp.status


async def execute_tool(name: str, arguments: dict[str, Any], *,
                       excluded_domains: list[str] | None = None) -> dict[str, Any]:
    excluded = excluded_domains or []
    if name == "web_search":
        return await _web_search(arguments, excluded)
    if name == "web_fetch":
        return await _web_fetch(arguments, excluded)
    if name == "bash":
        return await asyncio.get_running_loop().run_in_executor(None, _bash, arguments)
    return {"ok": False, "error": f"unknown tool: {name}"}


async def _web_fetch(arguments: dict[str, Any], excluded: list[str]) -> dict[str, Any]:
    url = arguments.get("url", "")
    if not url:
        return {"ok": False, "error": "missing url"}
    if _is_excluded(url, excluded):
        return {"ok": False, "error": "domain excluded", "url": url}
    try:
        raw, status = await asyncio.get_running_loop().run_in_executor(None, _http_get, url)
        return {"ok": True, "url": url, "content": raw[:8000], "status": status}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "url": url}


async def _web_search(arguments: dict[str, Any], excluded: list[str]) -> dict[str, Any]:
    query = arguments.get("query", "")
    if not query:
        return {"ok": False, "error": "missing query"}
    api_key = os.getenv("EXA_API_KEY") or os.getenv("BRAVE_API_KEY")
    if not api_key:
        return {"ok": False,
                "error": "web_search not configured (set EXA_API_KEY or BRAVE_API_KEY)"}
    try:
        body = json.dumps({
            "query": query,
            "num_results": arguments.get("num_results", 5),
            "exclude_domains": excluded,
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.exa.ai/search", data=body,
            headers={"Content-Type": "application/json", "x-api-key": api_key},
            method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = [
            {"title": r.get("title", ""), "url": r.get("url", ""),
             "snippet": (r.get("text") or "")[:300]}
            for r in (data.get("results") or [])
        ]
        return {"ok": True, "query": query, "results": results}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "query": query}


def _bash(arguments: dict[str, Any]) -> dict[str, Any]:
    if os.getenv("OPEN_FUSION_ENABLE_BASH") != "1":
        return {"ok": False, "error": "bash disabled (set OPEN_FUSION_ENABLE_BASH=1)"}
    command = arguments.get("command", "")
    try:
        proc = subprocess.run(command, shell=True, capture_output=True,
                              text=True, timeout=30)
        return {"ok": proc.returncode == 0, "stdout": proc.stdout[:8000],
                "stderr": proc.stderr[:2000], "returncode": proc.returncode}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
