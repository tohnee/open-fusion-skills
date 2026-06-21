"""
open_fusion.orchestrator - the top-level pipeline.

Wires the state machine: depth guard -> FAN_OUT -> {ALL_PANEL_FAILED | JUDGE}
-> {JUDGE_FAILED -> fallback | SYNTHESIZE} -> DONE. See ARCHITECTURE.md section 5.
"""
from __future__ import annotations

from . import judge as judge_mod
from . import panel as panel_mod
from . import synthesizer as synth_mod
from .client import ModelClient
from .config import FusionConfig, MAX_FUSION_DEPTH, Phase
from .cost import Telemetry
from .judge import JudgeError
from .schema import FusionResult, FusionStatus


async def fuse(question: str, config: FusionConfig, *, client: ModelClient | None = None) -> FusionResult:
    """Run the full Fusion pipeline for one question.

    Pass a custom `client` (e.g. a fake) for testing; otherwise a real
    ModelClient is built from config/env.
    """
    problems = [p for p in config.validate() if not p.startswith("WARNING")]
    if problems:
        raise ValueError("invalid config: " + "; ".join(problems))

    tel = Telemetry()

    # --- recursion guard ----------------------------------------------------
    if config.depth >= MAX_FUSION_DEPTH:
        tel.status = "depth_exceeded"
        return FusionResult(status=FusionStatus.ERROR,
                            error="fusion depth exceeded; answer without fusion",
                            telemetry=tel.summary())

    if client is None:
        client = ModelClient(fusion_depth=config.depth + 1,
                             base_url=config.base_url, api_key=config.api_key)

    # --- FAN_OUT ------------------------------------------------------------
    responses = await panel_mod.run(
        client, config.panel, question, config.params[Phase.PANEL],
        tools_enabled=config.tools_enabled,
        max_in_flight=config.max_in_flight,
        excluded_domains=config.excluded_domains,
        fast_majority_k=config.fast_majority_k,
    )
    tel.n_panel_ok = sum(1 for r in responses if r.ok)
    tel.n_panel_failed = len(responses) - tel.n_panel_ok
    tel.panel_latencies_ms = [r.latency_ms for r in responses if r.ok]
    tel.panel_rounds = [max(1, len(r.tool_trace) + 1) for r in responses if r.ok]
    for r in responses:
        tel.add_usage(f"panel:{r.model}", r.usage)

    # --- ALL_PANEL_FAILED ---------------------------------------------------
    if tel.n_panel_ok == 0:
        tel.status = "all_panel_failed"
        first_err = next((r.error for r in responses if r.error), "unknown")
        return FusionResult(status=FusionStatus.ERROR, panel_responses=responses,
                            error=f"all panel models failed (e.g. {first_err})",
                            telemetry=tel.summary())

    # --- JUDGE --------------------------------------------------------------
    try:
        analysis = await judge_mod.synthesize(
            client, config.judge, question, responses, config.params[Phase.JUDGE],
            tools_enabled=config.tools_enabled, tel=tel)
    except JudgeError:
        # --- JUDGE_FAILED: degrade to raw-response synthesis ----------------
        text = await synth_mod.write_fallback(
            client, config.judge, question, responses,
            config.params[Phase.SYNTHESIS], tel=tel)
        tel.status = "judge_fallback"
        return FusionResult(status=FusionStatus.JUDGE_FALLBACK, text=text,
                            panel_responses=responses, telemetry=tel.summary())

    # --- SYNTHESIZE ---------------------------------------------------------
    text = await synth_mod.write(
        client, config.judge, question, analysis, responses,
        config.params[Phase.SYNTHESIS], tel=tel)
    tel.status = "ok"
    return FusionResult(status=FusionStatus.OK, text=text, analysis=analysis,
                        panel_responses=responses, telemetry=tel.summary())
