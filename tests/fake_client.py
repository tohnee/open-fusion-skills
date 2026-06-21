"""
Scriptable in-memory client for offline tests. Zero network.

scripts: {model_slug: [script_entry, ...]}. Each complete() pops the next entry.
An entry is either:
  - a callable returning a Completion (see text()/with_tool_call()), or
  - a BaseException instance, which is raised (so panel.py can exercise its
    Timeout/ClientError handling).
"""
from __future__ import annotations

import json

from open_fusion.client import Completion, ToolCall


class FakeClient:
    def __init__(self, scripts=None):
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.calls: list[dict] = []

    async def complete(self, model, messages, *, tools=(), params=None, response_format=None):
        self.calls.append({
            "model": model.slug, "tools": tools,
            "response_format": response_format, "messages": messages,
        })
        script = self.scripts.get(model.slug, [])
        if not script:
            return Completion(content="", model=model.slug)
        entry = script.pop(0)
        if isinstance(entry, BaseException):
            raise entry
        return entry()


def text(s):
    """Script entry: a Completion with plain text content."""
    def _fn():
        return Completion(content=s, model="",
                          raw_message={"role": "assistant", "content": s})
    return _fn


def with_tool_call(name, args):
    """Script entry: a Completion that requests one tool call."""
    def _fn():
        return Completion(
            content="",
            tool_calls=[ToolCall(id="t1", name=name, arguments=args)],
            raw_message={
                "role": "assistant", "content": "",
                "tool_calls": [{"id": "t1", "type": "function",
                                "function": {"name": name,
                                             "arguments": json.dumps(args)}}],
            },
        )
    return _fn
