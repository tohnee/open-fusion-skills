"""
open_fusion - open, vendor-neutral Fusion.

A single-layer Mixture-of-Agents with a structured-JSON judge step:
fan one prompt out to a panel of models in parallel -> a judge distills their
outputs into a typed Analysis -> synthesize one grounded final answer with web
tools turned off. Zero required dependencies (stdlib only).
"""
from .config import MAX_FUSION_DEPTH, FusionConfig, ModelSpec, Params, load_preset
from .orchestrator import fuse
from .schema import (Analysis, FusionResult, FusionStatus, PanelResponse, Phase,
                     TokenUsage)

__all__ = [
    "fuse", "load_preset", "FusionConfig", "ModelSpec", "Params",
    "Phase", "FusionStatus", "FusionResult", "Analysis", "PanelResponse",
    "TokenUsage", "MAX_FUSION_DEPTH",
]
__version__ = "0.1.0"
