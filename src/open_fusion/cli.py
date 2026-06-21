"""
open_fusion.cli - `open-fusion` console script.

Final answer -> stdout; telemetry/analysis -> stderr, so
`open-fusion "..." > answer.md` captures just the answer.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from .config import FusionConfig, ModelSpec, load_preset
from .orchestrator import fuse


def _build_config(args: argparse.Namespace) -> FusionConfig:
    panel = ([ModelSpec(s.strip()) for s in args.panel.split(",") if s.strip()]
             if args.panel else None)
    judge = ModelSpec(args.judge) if args.judge else None

    if args.preset:
        cfg = load_preset(args.preset)
    elif panel:
        cfg = FusionConfig(panel=panel, judge=judge or panel[0], caller=judge or panel[0])
    else:
        cfg = load_preset("quality")

    if panel:
        cfg.panel = panel
    if judge:
        cfg.judge = judge
        cfg.caller = judge

    cfg.tools_enabled = args.tools
    if args.exclude_domains:
        cfg.excluded_domains = [d.strip() for d in args.exclude_domains.split(",") if d.strip()]
    cfg.fast_majority_k = args.fast_majority
    return cfg


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="open-fusion",
        description="Multi-model deliberation: panel -> judge -> synthesis.")
    p.add_argument("question", help="the question to fuse")
    p.add_argument("--preset", default=None, help="preset name (quality/budget)")
    p.add_argument("--panel", default=None, help="comma-separated model slugs")
    p.add_argument("--judge", default=None, help="judge model slug")
    p.add_argument("--tools", action="store_true",
                   help="enable web/bash tools for panel+judge (synthesis never gets tools)")
    p.add_argument("--exclude-domains", default=None, help="comma-separated domains to block")
    p.add_argument("--fast-majority", type=int, default=None,
                   help="stop after K ok panel responses")
    p.add_argument("--show-analysis", action="store_true",
                   help="print structured analysis to stderr")
    p.add_argument("--json", action="store_true", help="emit full result as JSON to stdout")
    args = p.parse_args(argv)

    cfg = _build_config(args)
    try:
        result = asyncio.run(fuse(args.question, cfg))
    except Exception as e:  # config errors, etc.
        print(f"open-fusion error: {e}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0

    print(result.text)
    if args.show_analysis and result.analysis:
        print("\n--- ANALYSIS ---", file=sys.stderr)
        print(json.dumps(result.analysis.to_dict(), indent=2), file=sys.stderr)
    tel = result.telemetry
    print(f"[telemetry] status={tel.get('status')} completions={tel.get('completions')} "
          f"panel_ok={tel.get('panel_ok')} panel_failed={tel.get('panel_failed')} "
          f"judge_retries={tel.get('judge_retries')} critical_path_ms={tel.get('critical_path_ms')}",
          file=sys.stderr)
    status = result.status.value if hasattr(result.status, "value") else str(result.status)
    return 0 if status != "error" else 2


if __name__ == "__main__":
    raise SystemExit(main())
