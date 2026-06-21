"""
Offline test suite for open-fusion. Runs with zero network via FakeClient.

Run directly:   python tests/test_open_fusion.py
Or with pytest: pytest tests/
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

# allow running from repo root without install
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from open_fusion import FusionConfig, ModelSpec, Phase, FusionStatus
from open_fusion.client import Timeout
from open_fusion.orchestrator import fuse
from open_fusion.judge import parse_analysis, JudgeError
from open_fusion.schema import Analysis, PanelResponse
from open_fusion.prompts import label_responses
from open_fusion.tools import toolset_for_phase
from open_fusion.config import load_preset
from fake_client import FakeClient, text, with_tool_call

VALID_ANALYSIS = json.dumps({
    "consensus": ["carbon taxes price externalities"],
    "contradictions": [{"topic": "regressivity",
                        "stances": [{"model": "MODEL A", "stance": "regressive"},
                                    {"model": "MODEL B", "stance": "fixable with rebates"}]}],
    "partial_coverage": [{"models": ["MODEL A"], "point": "border adjustments"}],
    "unique_insights": [{"model": "MODEL B", "insight": "revenue recycling"}],
    "blind_spots": ["political feasibility"],
})

PASS, FAIL = 0, 0


def check(name: str, cond: bool):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}")


def cfg(panel=("a/x", "b/y"), judge="a/x", **kw) -> FusionConfig:
    return FusionConfig(panel=[ModelSpec(s) for s in panel], judge=ModelSpec(judge), **kw)


# --------------------------------------------------------------------------- #
def test_schema_and_gating():
    print("schema + gating")
    a = Analysis.from_dict(json.loads(VALID_ANALYSIS))
    check("valid analysis passes validation", a.validate() == [])
    bad = Analysis.from_dict({"contradictions": [{"topic": "t", "stances": [{"stance": "x"}]}]})
    check("missing stance.model is flagged", any("attribution" in p for p in bad.validate()))
    check("empty analysis flagged", any("empty" in p for p in Analysis.from_dict({}).validate()))
    # the correctness invariant:
    check("SYNTHESIS has no tools", toolset_for_phase(Phase.SYNTHESIS) == ())
    check("PANEL has 3 tools", len(toolset_for_phase(Phase.PANEL)) == 3)
    check("JUDGE has 2 tools (no bash)", len(toolset_for_phase(Phase.JUDGE)) == 2)


def test_labels_and_parse():
    print("labels + parse")
    rs = [PanelResponse("m1", "aaa"), PanelResponse("m2", status="error"),
          PanelResponse("m3", "ccc")]
    lab = label_responses(rs)
    check("labels skip failures, stable A/C", "MODEL A" in lab and "MODEL C" in lab and "MODEL B" not in lab)
    check("parse strips fences", parse_analysis("```json\n" + VALID_ANALYSIS + "\n```").consensus != [])
    raised = False
    try:
        parse_analysis("not json")
    except ValueError:
        raised = True
    check("parse raises on bad json", raised)


def test_preset_fallback():
    print("presets")
    q = load_preset("quality")
    b = load_preset("budget")
    check("quality has 2 panel models", len(q.panel) == 2)
    check("budget has 3 panel models", len(b.panel) == 3)
    check("caller defaults to judge", q.caller.slug == q.judge.slug)


async def _happy():
    c = FakeClient(scripts={
        "a/x": [text("answer from A"), text(VALID_ANALYSIS), text("FINAL ANSWER")],
        "b/y": [text("answer from B")],
    })
    # call order for judge a/x: panel(1) then judge(2) then synth(3)
    r = await fuse("q", cfg(), client=c)
    return r, c


def test_happy_path():
    print("orchestrator: happy path")
    r, c = asyncio.run(_happy())
    check("status ok", r.status == FusionStatus.OK)
    check("final text present", r.text == "FINAL ANSWER")
    check("analysis populated", r.analysis is not None and r.analysis.consensus)
    check("telemetry completions = 2 panel +1 +1 = 4", r.telemetry["completions"] == 4)
    check("2 panels ok", r.telemetry["panel_ok"] == 2)
    synth_calls = [k for k in c.calls if k["tools"] == () and k["response_format"] is None]
    check("a synthesis call had no tools", len(synth_calls) >= 1)


def test_partial_failure():
    print("orchestrator: partial panel failure")
    c = FakeClient(scripts={
        "a/x": [text("A answer"), text(VALID_ANALYSIS), text("FINAL")],
        "b/y": [Timeout("slow")],
    })
    r = asyncio.run(fuse("q", cfg(), client=c))
    check("still OK with 1 survivor", r.status == FusionStatus.OK)
    check("1 ok, 1 failed", r.telemetry["panel_ok"] == 1 and r.telemetry["panel_failed"] == 1)


def test_all_fail():
    print("orchestrator: all panels fail")
    c = FakeClient(scripts={"a/x": [Timeout("x"), text(VALID_ANALYSIS), text("F")],
                            "b/y": [Timeout("y")]})
    r = asyncio.run(fuse("q", cfg(), client=c))
    check("status error", r.status == FusionStatus.ERROR)
    check("no text", r.text == "")


def test_judge_retry_then_ok():
    print("orchestrator: judge bad-json then good")
    c = FakeClient(scripts={
        "a/x": [text("A"), text("NOT JSON"), text(VALID_ANALYSIS), text("FINAL")],
        "b/y": [text("B")],
    })
    r = asyncio.run(fuse("q", cfg(), client=c))
    check("recovers to OK", r.status == FusionStatus.OK)
    check("one retry recorded", r.telemetry["judge_retries"] == 1)


def test_judge_fail_fallback():
    print("orchestrator: judge fails twice -> fallback")
    c = FakeClient(scripts={
        "a/x": [text("A"), text("NOPE"), text("STILL NOPE"), text("FALLBACK ANSWER")],
        "b/y": [text("B")],
    })
    r = asyncio.run(fuse("q", cfg(), client=c))
    check("status judge_fallback", r.status == FusionStatus.JUDGE_FALLBACK)
    check("fallback text present", r.text == "FALLBACK ANSWER")


def test_depth_guard():
    print("orchestrator: depth guard")
    c = FakeClient()
    r = asyncio.run(fuse("q", cfg(depth=1), client=c))
    check("blocked at depth", r.status == FusionStatus.ERROR)
    check("no panel calls made", len(c.calls) == 0)


def test_tool_loop():
    print("panel: tool loop executes then answers")
    # tools_enabled; A calls web_fetch once then answers. (web_fetch on a fake url
    # returns ok:false 'domain excluded' only if blocked; here it will try real net,
    # so we exclude the domain to keep it offline-deterministic.)
    c = FakeClient(scripts={
        "a/x": [with_tool_call("web_fetch", {"url": "http://example.com"}),
                text("A after tool"), text(VALID_ANALYSIS), text("FINAL")],
        "b/y": [text("B")],
    })
    r = asyncio.run(fuse("q", cfg(tools_enabled=True, excluded_domains=["example.com"]), client=c))
    check("status ok with tool loop", r.status == FusionStatus.OK)
    a_resp = next(p for p in r.panel_responses if p.model == "a/x")
    check("tool trace recorded", len(a_resp.tool_trace) == 1)
    check("excluded domain blocked offline", a_resp.tool_trace[0]["result"]["ok"] is False)


def main():
    test_schema_and_gating()
    test_labels_and_parse()
    test_preset_fallback()
    test_happy_path()
    test_partial_failure()
    test_all_fail()
    test_judge_retry_then_ok()
    test_judge_fail_fallback()
    test_depth_guard()
    test_tool_loop()
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
