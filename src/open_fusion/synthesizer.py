"""
open_fusion.synthesizer - grounded final writer (no web tools) + fallback writer.

write() consumes the validated Analysis. write_fallback() is the degradation
path used when the judge cannot produce valid JSON: it synthesizes directly from
raw panel responses. Both pass toolset_for_phase(SYNTHESIS) == () so no tools
are available — evidence is frozen before the final answer is written.
"""
from __future__ import annotations

import json
import time

from .client import ModelClient
from .config import ModelSpec, Params
from .cost import Telemetry
from .prompts import (FALLBACK_SYSTEM, FALLBACK_USER, SYNTH_SYSTEM, SYNTH_USER,
                      label_responses)
from .schema import Analysis, PanelResponse, Phase
from .tools import toolset_for_phase


async def write(client: ModelClient, judge: ModelSpec, question: str,
                analysis: Analysis, responses: list[PanelResponse],
                params: Params, *, tel: Telemetry | None = None) -> str:
    t0 = time.monotonic()
    messages = [
        {"role": "system", "content": SYNTH_SYSTEM},
        {"role": "user",
         "content": SYNTH_USER(question, json.dumps(analysis.to_dict()), label_responses(responses))},
    ]
    comp = await client.complete(judge, messages, tools=toolset_for_phase(Phase.SYNTHESIS),
                                 params=params)
    if tel:
        tel.add_usage(f"synth:{judge.slug}", comp.usage)
        tel.synth_ms = int((time.monotonic() - t0) * 1000)
    return comp.content


async def write_fallback(client: ModelClient, judge: ModelSpec, question: str,
                         responses: list[PanelResponse], params: Params, *,
                         tel: Telemetry | None = None) -> str:
    t0 = time.monotonic()
    messages = [
        {"role": "system", "content": FALLBACK_SYSTEM},
        {"role": "user", "content": FALLBACK_USER(question, label_responses(responses))},
    ]
    comp = await client.complete(judge, messages, tools=toolset_for_phase(Phase.SYNTHESIS),
                                 params=params)
    if tel:
        tel.add_usage(f"synth:{judge.slug}", comp.usage)
        tel.synth_ms = int((time.monotonic() - t0) * 1000)
    return comp.content
