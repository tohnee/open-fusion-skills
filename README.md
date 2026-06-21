# open-fusion

An open, vendor-neutral implementation of OpenRouter's **Fusion** pattern: fan one
prompt out to a panel of models in parallel → a judge distills their outputs into a
structured `Analysis` (consensus / contradictions / partial coverage / unique
insights / blind spots) → synthesize one grounded final answer with web tools off.

**Status: implemented & install-and-use.** Zero required dependencies (stdlib
only). 31 offline tests pass with no network.

## Quickstart

```bash
cd open-fusion-skill
pip install -e .
export OPENROUTER_API_KEY="sk-or-..."          # or OPEN_FUSION_API_KEY + OPEN_FUSION_BASE_URL

open-fusion "What are the strongest arguments for and against a carbon tax?"
open-fusion "Compare ridge, lasso, elastic-net." --preset budget --show-analysis
```

Library:
```python
import asyncio
from open_fusion import fuse, load_preset
r = asyncio.run(fuse("question", load_preset("quality")))
print(r.text)            # final answer
print(r.telemetry)       # completions / tokens / latency / status
```

Verify offline (no key needed):
```bash
python tests/test_open_fusion.py     # 31 passed
```

## Layout

```
open-fusion-skill/
├── SKILL.md                 # skill manifest + when-to-use + run cmds (Claude Code / Codex)
├── INSTALL.md               # install + agent integration + grounded-tool setup
├── ARCHITECTURE.md          # module map, contracts, data flow, state machine
├── pyproject.toml           # pip-installable; registers the `open-fusion` script
├── config/presets.yaml      # quality / budget panels
├── references/
│   └── fusion-mechanism.md  # the principle-level mechanism this models
├── tests/
│   ├── fake_client.py       # scriptable in-memory client (zero network)
│   └── test_open_fusion.py  # 31 offline tests
└── src/open_fusion/
    ├── schema.py        data contract (Analysis, PanelResponse, FusionResult, ...)
    ├── prompts.py       judge + synthesis prompt templates
    ├── config.py        ModelSpec / Params / FusionConfig / presets / from_cli
    ├── cost.py          completion / token / latency accounting + Telemetry
    ├── tools.py         phase->toolset gating + web_search/web_fetch/bash execution
    ├── client.py        OpenAI-compatible async client (stdlib HTTP, retries, JSON mode)
    ├── panel.py         parallel fan-out + agent loop + timeouts + partial failure
    ├── judge.py         distill -> validate -> retry-on-bad-JSON
    ├── synthesizer.py   grounded final writer (no web tools) + fallback writer
    ├── orchestrator.py  pipeline + depth guard + degradation state machine
    └── cli.py           `open-fusion "..." --preset quality`
```

## Design rules that are correctness, not style

1. Synthesis phase has **no web tools** (`tools.toolset_for_phase`).
2. Panel responses carry `[MODEL X]` labels; `contradictions` carry per-model
   attribution (also the audit trail).
3. Graceful degradation: all-fail → error; judge-fail → answer from raw responses.
4. Bounded recursion: inner calls cannot re-trigger fusion (`MAX_FUSION_DEPTH`).
5. Heterogeneous panels by default (mechanism M2).

Tools are **off by default** so the skill runs with only a model API key. Enable
grounded panels with `--tools` (`web_fetch` needs no key; `web_search` needs
`EXA_API_KEY`/`BRAVE_API_KEY`; `bash` needs `OPEN_FUSION_ENABLE_BASH=1`).

See `INSTALL.md` for Claude Code / Codex integration and `ARCHITECTURE.md` for internals.
