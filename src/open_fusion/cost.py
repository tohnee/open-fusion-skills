"""
open_fusion.cost - completion/token/latency accounting + Telemetry.

Telemetry is threaded through the pipeline so every phase can record its usage.
summary() produces the dict attached to FusionResult.telemetry.
"""
from __future__ import annotations

from .schema import TokenUsage


class Telemetry:
    def __init__(self) -> None:
        self.n_panel_ok = 0
        self.n_panel_failed = 0
        self.panel_latencies_ms: list[int] = []
        self.panel_rounds: list[int] = []
        self.judge_ms: int = 0
        self.judge_retries: int = 0
        self.status: str = "running"
        self._usage: dict[str, TokenUsage] = {}
        self._completions = 0

    def add_usage(self, key: str, usage: TokenUsage) -> None:
        self._completions += 1
        if key not in self._usage:
            self._usage[key] = TokenUsage()
        self._usage[key].add(usage)

    def summary(self) -> dict:
        prompt = sum(u.prompt_tokens for u in self._usage.values())
        completion = sum(u.completion_tokens for u in self._usage.values())
        critical = (max(self.panel_latencies_ms) if self.panel_latencies_ms else 0) + self.judge_ms
        return {
            "completions": self._completions,
            "tokens": {"prompt": prompt, "completion": completion, "total": prompt + completion},
            "panel_ok": self.n_panel_ok,
            "panel_failed": self.n_panel_failed,
            "panel_latencies_ms": list(self.panel_latencies_ms),
            "panel_rounds": list(self.panel_rounds),
            "judge_ms": self.judge_ms,
            "judge_retries": self.judge_retries,
            "critical_path_ms": critical,
            "status": self.status,
        }
