"""
open_fusion.config - model specs, per-phase params, fusion config, presets.

Phase is re-exported from schema so callers can `from .config import Phase`
without reaching into schema. Presets live in config/presets.yaml; when PyYAML
is not installed, built-in defaults (mirroring that file) are used so the
package stays zero-dependency.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .schema import Phase

# An inner fusion call cannot re-trigger fusion. depth 0 = top-level call;
# the client built for panel/judge/synth calls carries depth 1, which blocks.
MAX_FUSION_DEPTH = 1


@dataclass
class ModelSpec:
    slug: str
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass
class Params:
    temperature: float = 0.7
    max_tokens: int = 2048
    timeout_s: float = 120.0
    max_tool_calls: int = 4


_DEFAULT_PARAMS: dict[Phase, Params] = {
    Phase.PANEL: Params(temperature=0.7, max_tokens=2048, timeout_s=120.0, max_tool_calls=4),
    Phase.JUDGE: Params(temperature=0.2, max_tokens=2048, timeout_s=120.0, max_tool_calls=4),
    Phase.SYNTHESIS: Params(temperature=0.3, max_tokens=2048, timeout_s=120.0, max_tool_calls=4),
}


@dataclass
class FusionConfig:
    panel: list[ModelSpec] = field(default_factory=list)
    judge: ModelSpec | None = None
    caller: ModelSpec | None = None          # the model that invoked fusion; judge defaults to it
    params: dict[Phase, Params] = field(default_factory=lambda: dict(_DEFAULT_PARAMS))
    tools_enabled: bool = False
    max_in_flight: int = 8
    excluded_domains: list[str] = field(default_factory=list)
    fast_majority_k: int | None = None
    depth: int = 0
    base_url: str | None = None
    api_key: str | None = None

    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self.panel:
            problems.append("panel is empty")
        if self.judge is None:
            problems.append("judge is not set")
        if self.judge and len(self.panel) >= 2:
            vendors = {self.judge.slug.split("/")[0]} | {m.slug.split("/")[0] for m in self.panel}
            if len(vendors) == 1:
                problems.append(
                    "WARNING: homogeneous panel (single vendor) — "
                    "heterogeneous panels give stronger lift (M2)")
        return problems

    @property
    def base_url_resolved(self) -> str:
        return (self.base_url or os.getenv("OPEN_FUSION_BASE_URL")
                or "https://openrouter.ai/api/v1")


_PRESETS_FILE = Path(__file__).resolve().parents[2] / "config" / "presets.yaml"

# Mirrors config/presets.yaml; used when PyYAML is unavailable (zero-dep path).
_BUILTIN_PRESETS: dict[str, dict] = {
    "quality": {
        "judge": "anthropic/claude-opus-4.1",
        "panel": ["anthropic/claude-opus-4.1", "openai/gpt-5"],
    },
    "budget": {
        "judge": "google/gemini-2.5-flash",
        "panel": ["google/gemini-2.5-flash", "anthropic/claude-haiku-4.5",
                  "deepseek/deepseek-chat"],
    },
}


def _load_presets_file() -> dict:
    """Read config/presets.yaml if PyYAML is installed; else {} (built-ins used)."""
    if not _PRESETS_FILE.exists():
        return {}
    try:
        import yaml  # type: ignore
    except ImportError:
        return {}
    with open(_PRESETS_FILE) as f:
        return yaml.safe_load(f) or {}


def load_preset(name: str) -> FusionConfig:
    presets = {**_BUILTIN_PRESETS, **_load_presets_file()}
    if name not in presets:
        raise KeyError(f"unknown preset: {name}; available: {sorted(presets)}")
    p = presets[name]
    judge = ModelSpec(p["judge"])
    panel = [ModelSpec(s) for s in p["panel"]]
    return FusionConfig(panel=panel, judge=judge, caller=judge)
