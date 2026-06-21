"""
open_fusion.prompts - judge + synthesis prompt templates and response labeling.

label_responses() assigns stable MODEL A/B/C... labels by original panel index,
skipping failures. The letter for a failed model is burned (not reused), so the
same panel order yields the same labels across runs — which is also the audit
trail referenced by Analysis.contradictions[].stances[].model.
"""
from __future__ import annotations

from .schema import PanelResponse

_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def label_responses(responses: list[PanelResponse]) -> str:
    parts: list[str] = []
    for i, r in enumerate(responses):
        if not r.ok or not r.content:
            continue
        label = f"MODEL {_LABELS[i]}" if i < len(_LABELS) else f"MODEL {i}"
        parts.append(f"=== {label} ({r.model}) ===\n{r.content}")
    return "\n\n".join(parts)


JUDGE_SYSTEM = (
    "You are the judge in a multi-model deliberation. You are given one question "
    "and the responses of several panel models (labeled MODEL A, MODEL B, ...). "
    "Your job is to distill them into a structured analysis, NOT to answer the "
    "question yourself.\n\n"
    "Return STRICT JSON with exactly these keys:\n"
    "- consensus: list of strings — points most models agree on\n"
    "- contradictions: list of {topic, stances:[{model, stance}]} — disagreements "
    "with per-model attribution (model must be the panel label, e.g. \"MODEL A\")\n"
    "- partial_coverage: list of {models:[str], point} — points only some models addressed\n"
    "- unique_insights: list of {model, insight} — valuable points raised by only one model\n"
    "- blind_spots: list of strings — important aspects no model addressed\n\n"
    "Every stance.model MUST be populated with the panel label. Output JSON only."
)


def JUDGE_USER(question: str, labeled_responses: str) -> str:
    return (f"QUESTION:\n{question}\n\nPANEL RESPONSES:\n{labeled_responses}\n\n"
            "Return the JSON analysis.")


def JSON_RETRY(bad_output: str, error: str) -> str:
    return (
        f"Your previous output was not valid JSON or failed validation:\n"
        f"error: {error}\n\nYour output was:\n{bad_output}\n\n"
        "Return ONLY valid JSON with the required keys. "
        "Every contradictions[].stances[].model must be set to a panel label."
    )


SYNTH_SYSTEM = (
    "You are the synthesizer. Using ONLY the structured analysis and panel "
    "responses provided, write the final answer to the question. Do not introduce "
    "new information. Be balanced: surface consensus, note contradictions with "
    "attribution, and flag blind spots. Write in clear prose."
)


def SYNTH_USER(question: str, analysis_json: str, labeled_responses: str) -> str:
    return (f"QUESTION:\n{question}\n\nSTRUCTURED ANALYSIS:\n{analysis_json}\n\n"
            f"PANEL RESPONSES:\n{labeled_responses}\n\nWrite the final answer.")


FALLBACK_SYSTEM = (
    "You are the synthesizer. The judge step failed, so no structured analysis "
    "is available. Using ONLY the raw panel responses provided, write the best "
    "final answer you can to the question. Note where the models disagree."
)


def FALLBACK_USER(question: str, labeled_responses: str) -> str:
    return (f"QUESTION:\n{question}\n\nPANEL RESPONSES:\n{labeled_responses}\n\n"
            "Write the final answer.")
