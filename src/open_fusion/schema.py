"""
open_fusion.schema - typed data contracts. No I/O, no deps.

This is the shared vocabulary every other module speaks. The Analysis type in
particular is the structured intermediate representation the judge produces and
the synthesizer consumes; its invariants (per-model attribution, non-emptiness)
are enforced in Analysis.validate().
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Phase(str, Enum):
    """Pipeline phase. Used to gate toolsets and select per-phase Params."""
    PANEL = "panel"
    JUDGE = "judge"
    SYNTHESIS = "synthesis"


class FusionStatus(str, Enum):
    OK = "ok"
    ERROR = "error"
    JUDGE_FALLBACK = "judge_fallback"


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def add(self, other: "TokenUsage") -> "TokenUsage":
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        return self


@dataclass
class PanelResponse:
    """One panel model's result. status is ok | error | timeout."""
    model: str
    content: str = ""
    tool_trace: list[dict] = field(default_factory=list)
    status: str = "ok"
    error: str | None = None
    latency_ms: int = 0
    usage: TokenUsage = field(default_factory=TokenUsage)

    @property
    def ok(self) -> bool:
        return self.status == "ok"


@dataclass
class ContradictionStance:
    model: str        # panel label, e.g. "MODEL A" — attribution is mandatory
    stance: str


@dataclass
class Contradiction:
    topic: str
    stances: list[ContradictionStance] = field(default_factory=list)


@dataclass
class PartialCoverage:
    models: list[str] = field(default_factory=list)
    point: str = ""


@dataclass
class UniqueInsight:
    model: str
    insight: str


@dataclass
class Analysis:
    """The structured distillation the judge produces. The core lever of the system."""
    consensus: list[str] = field(default_factory=list)
    contradictions: list[Contradiction] = field(default_factory=list)
    partial_coverage: list[PartialCoverage] = field(default_factory=list)
    unique_insights: list[UniqueInsight] = field(default_factory=list)
    blind_spots: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, obj: dict[str, Any]) -> "Analysis":
        def _as_list(v):
            return list(v) if isinstance(v, list) else ([v] if v else [])

        return cls(
            consensus=list(obj.get("consensus") or []),
            contradictions=[
                Contradiction(
                    topic=c.get("topic", ""),
                    stances=[
                        ContradictionStance(model=s.get("model", ""), stance=s.get("stance", ""))
                        for s in (c.get("stances") or [])
                    ],
                )
                for c in (obj.get("contradictions") or [])
            ],
            partial_coverage=[
                PartialCoverage(models=_as_list(pc.get("models")), point=pc.get("point", ""))
                for pc in (obj.get("partial_coverage") or [])
            ],
            unique_insights=[
                UniqueInsight(model=ui.get("model", ""), insight=ui.get("insight", ""))
                for ui in (obj.get("unique_insights") or [])
            ],
            blind_spots=list(obj.get("blind_spots") or []),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "consensus": list(self.consensus),
            "contradictions": [
                {"topic": c.topic,
                 "stances": [{"model": s.model, "stance": s.stance} for s in c.stances]}
                for c in self.contradictions
            ],
            "partial_coverage": [{"models": list(pc.models), "point": pc.point}
                                 for pc in self.partial_coverage],
            "unique_insights": [{"model": ui.model, "insight": ui.insight}
                                for ui in self.unique_insights],
            "blind_spots": list(self.blind_spots),
        }

    def validate(self) -> list[str]:
        """Return a list of problems. WARNING-prefixed items are advisory and do
        not block the pipeline (orchestrator filters them out)."""
        problems: list[str] = []
        if not (self.consensus or self.contradictions or self.partial_coverage
                or self.unique_insights or self.blind_spots):
            problems.append("empty analysis: no consensus/contradictions/coverage/insights/blind_spots")
        for i, c in enumerate(self.contradictions):
            if not c.stances:
                problems.append(f"WARNING: contradictions[{i}] has no stances")
            for j, s in enumerate(c.stances):
                if not s.model:
                    problems.append(
                        f"contradictions[{i}].stances[{j}].model missing — "
                        "per-model attribution required")
        return problems


@dataclass
class FusionResult:
    status: FusionStatus = FusionStatus.ERROR
    text: str = ""
    analysis: Analysis | None = None
    panel_responses: list[PanelResponse] = field(default_factory=list)
    error: str | None = None
    telemetry: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        st = self.status.value if isinstance(self.status, FusionStatus) else str(self.status)
        return {
            "status": st,
            "text": self.text,
            "analysis": self.analysis.to_dict() if self.analysis else None,
            "error": self.error,
            "telemetry": self.telemetry,
            "panel_responses": [
                {"model": r.model, "status": r.status, "error": r.error,
                 "latency_ms": r.latency_ms, "rounds": len(r.tool_trace) + 1}
                for r in self.panel_responses
            ],
        }
