# Architecture

This document describes the internal structure of `open_fusion`: the module
map, the data contracts that cross module boundaries, the data flow through one
`fuse()` call, and the degradation state machine.

## 1. Module map

```
src/open_fusion/
├── schema.py        data contracts (Phase, FusionStatus, TokenUsage,
│                    PanelResponse, Analysis + sub-types, FusionResult). No I/O.
├── prompts.py       judge/synthesis prompt templates + label_responses()
├── config.py        ModelSpec / Params / FusionConfig / MAX_FUSION_DEPTH /
│                    load_preset() (reads config/presets.yaml if PyYAML present)
├── cost.py          Telemetry: per-key usage accounting + summary()
├── tools.py         phase->toolset gating + web_search/web_fetch/bash execution
├── client.py        OpenAI-compatible async client (stdlib HTTP, retries, JSON mode)
├── panel.py         parallel fan-out + bounded agent loop + partial failure
├── judge.py         distill -> validate -> retry-once-on-bad-JSON
├── synthesizer.py   grounded final writer (no web tools) + fallback writer
├── orchestrator.py  pipeline + depth guard + degradation state machine
└── cli.py           `open-fusion "..." --preset quality`
```

Dependency direction (no cycles): `schema` <- `config`/`prompts`/`cost`/`tools`
<- `client` <- `panel`/`judge`/`synthesizer` <- `orchestrator` <- `cli`.

## 2. Contracts that cross boundaries

- **`Phase`** (schema, re-exported by config): `PANEL | JUDGE | SYNTHESIS`.
  Used to (a) gate toolsets via `tools.toolset_for_phase` and (b) select
  per-phase `Params` via `config.params[Phase.X]`.
- **`PanelResponse`** (schema): one panel model's result. `status` is
  `ok | error | timeout`; the `.ok` property drives survival counting.
- **`Analysis`** (schema): the structured distillation the judge produces and
  the synthesizer consumes. `validate()` enforces non-emptiness and per-model
  attribution (`contradictions[].stances[].model` must be set). WARNING-prefixed
  problems are advisory; the orchestrator filters them out.
- **`Telemetry`** (cost): threaded through every phase; `add_usage(key, usage)`
  counts one completion each call; `summary()` is attached to
  `FusionResult.telemetry`.
- **`FusionResult`** (schema): `{status, text, analysis, panel_responses, error,
  telemetry}`. `status` is `FusionStatus.OK | ERROR | JUDGE_FALLBACK`.

## 3. Data flow (one `fuse()` call)

```
question
   │
   ├─ depth guard (config.depth >= MAX_FUSION_DEPTH? -> ERROR, no calls)
   │
   ├─ FAN_OUT  (panel.run)
   │     asyncio.gather over panel models, each a bounded tool-using agent loop
   │     >=1 survivor proceeds; responses keep panel order (stable MODEL A/B/C)
   │
   ├─ ALL_PANEL_FAILED?  -> ERROR
   │
   ├─ JUDGE  (judge.synthesize)
   │     label_responses() -> JUDGE prompt -> JSON mode -> parse_analysis()
   │     on bad JSON: one repair turn -> on second failure raise JudgeError
   │
   ├─ JUDGE_FAILED?  -> synthesizer.write_fallback() (raw responses) -> JUDGE_FALLBACK
   │
   └─ SYNTHESIZE  (synthesizer.write)
         Analysis + labeled responses -> final answer, tools=() (evidence frozen)
         -> OK
```

## 4. Tool gating (correctness invariant)

| phase     | web_search | web_fetch | bash |
|-----------|:---------:|:---------:|:----:|
| PANEL     | yes       | yes       | yes* |
| JUDGE     | yes       | yes       | no   |
| SYNTHESIS | no        | no        | no   |

`*` bash requires `OPEN_FUSION_ENABLE_BASH=1`. Tools are OFF by default at the
orchestrator level (`tools_enabled=False`); even when enabled, synthesis never
receives them — `toolset_for_phase(SYNTHESIS) == ()` is asserted by tests.

## 5. Degradation state machine

```
                 ┌──────────────┐
                 │  depth guard │── exceeded ──> ERROR (no calls)
                 └──────┬───────┘
                        │ ok
                 ┌──────▼───────┐
                 │   FAN_OUT    │
                 └──────┬───────┘
                        │
              n_panel_ok == 0 ?── yes ──> ERROR (all_panel_failed)
                        │ no
                 ┌──────▼───────┐
                 │    JUDGE     │── JudgeError ──> write_fallback ──> JUDGE_FALLBACK
                 └──────┬───────┘                        (answer from raw responses)
                        │ Analysis ok
                 ┌──────▼───────┐
                 │ SYNTHESIZE   │──> OK (grounded, no tools)
                 └──────────────┘
```

## 6. Recursion guard

`MAX_FUSION_DEPTH = 1`. A top-level `fuse()` runs at `depth=0`. The
`ModelClient` it builds carries `fusion_depth=1`; if an inner call attempted to
re-enter `fuse()` at depth 1, the guard returns `ERROR` immediately with no
panel calls. This bounds recursion so fusion cannot call itself.
