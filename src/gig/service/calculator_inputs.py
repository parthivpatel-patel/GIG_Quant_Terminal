"""What the workbench form needs to know about calculator inputs beyond their examples: optional settings and fixed choices."""
from __future__ import annotations

import inspect
from typing import Any

from gig.service.quant_analytics import ANALYSES

_KIND = ["CALL", "PUT"]
CHOICES: dict[str, dict[str, list[str]]] = {
    "trade-bars": {"kind": ["TIME", "TICK", "VOLUME", "DOLLAR"]},
    "barrier-option": {"direction": ["DOWN", "UP"], "knock": ["OUT", "IN"]},
    "transient-impact": {"kernel": ["EXPONENTIAL", "POWER"]},
    "lot-accounting": {"method": ["FIFO", "LIFO", "HIFO", "AVERAGE"]},
    "yield-curve": {"model": ["NELSON_SIEGEL", "SVENSSON"]},
    "model-tuning": {"model": ["RIDGE", "ELASTIC_NET", "RANDOM_FOREST", "GRADIENT_BOOSTING"]},
    "option-strategy": {"legs.kind": [*_KIND, "UNDERLYING"]},
    "scenario-margin": {"positions.kind": [*_KIND, "UNDERLYING"]},
    "option-structure": {"quotes.kind": _KIND},
    "expiry-plan": {"positions.kind": _KIND},
    "policy-expectations": {"meetings.contract": ["MEETING_MONTH", "NEXT_MONTH"]},
}


def inputs() -> dict[str, dict[str, Any]]:
    """Optional settings with their defaults, and the choices for text settings, for every calculator that has either."""
    found: dict[str, dict[str, Any]] = {}
    for key, analysis in ANALYSES.items():
        parameters = inspect.signature(analysis.function).parameters
        optional = {name: list(value) if isinstance(value := parameters[name].default, tuple) else value for name in analysis.optional}
        entry = {name: value for name, value in (("optional", optional), ("choices", CHOICES.get(key))) if value}
        if entry:
            found[key] = entry
    return found
