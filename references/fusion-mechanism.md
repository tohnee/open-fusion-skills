# The Fusion Mechanism

This document captures the principle-level mechanism `open_fusion` models, so
the design choices in the code can be checked against it.

## 1. Core idea

Fusion is a single-layer **Mixture-of-Agents (MoA)**: instead of asking one
model a question, ask N models in parallel, then have another model (the judge)
distill their answers into a structured representation, and finally synthesize
one grounded answer from that representation. The lift over a single model
comes from the judge being able to see *where models agree, disagree, and leave
gaps* — information no single model's output carries.

## 2. Mechanisms (why it helps)

- **M1 — Error cancellation.** Independent models make independent errors. On
  consensus questions, the judge sees agreement and can weight it; on
  contradictions, it surfaces the disagreement rather than silently picking one.
- **M2 — Heterogeneous lift.** Models from different vendors/families are
  trained on different data with different inductive biases. A heterogeneous
  panel covers more of the answer space than a same-vendor panel. This is why
  `FusionConfig.validate()` warns on homogeneous panels.
- **M3 — Structured intermediate.** Forcing the judge to emit a typed
  `Analysis` (consensus / contradictions / partial coverage / unique insights /
  blind spots) before writing the final answer makes the deliberation auditable
  and gives the synthesizer a stable contract to ground against.
- **M4 — Frozen evidence.** Synthesis runs with web tools OFF. Once the panel +
  judge phases have gathered evidence, the final answer is written from that
  frozen evidence only — it cannot go fetch new facts mid-synthesis. This keeps
  the final answer traceable to what the panel produced.

## 3. Why a judge, not a vote

A majority vote throws away the structure of disagreement. The judge's job is
not to pick the most popular answer but to produce a *map* of the panel's
output: where they agree, where (and why) they disagree, what only one model
noticed, and what nobody addressed. The synthesizer then writes an answer that
respects that map.

## 4. When fusion helps vs. hurts

- **Helps**: high-stakes or ambiguous questions where being wrong is expensive
  (architecture decisions, research, multi-domain review). The cost is ~2-3x a
  single model in latency and additive in billing.
- **Hurts**: short tactical prompts and latency-sensitive chat. Fusion is
  overkill there. Trigger selectivity is part of the design, not a limitation.

## 5. Grounded panels and contamination

When tools are enabled (`--tools`), panels can fetch fresh evidence. For
benchmarking, always pass `--exclude-domains` against answer/rubric sources to
avoid contaminating the panel with the ground truth. `web_fetch` needs no key;
`web_search` needs `EXA_API_KEY` (preferred, supports domain exclusion) or
`BRAVE_API_KEY`; `bash` needs `OPEN_FUSION_ENABLE_BASH=1` and a trusted sandbox.

## 6. Failure modes the design absorbs

- One panel model times out / errors -> the batch proceeds with the survivors
  (>=1 is enough).
- All panel models fail -> `ERROR`, no fabricated answer.
- Judge produces invalid JSON twice -> `JUDGE_FALLBACK`: synthesize directly
  from raw panel responses.
- An inner call tries to re-enter fusion -> blocked by `MAX_FUSION_DEPTH`.
