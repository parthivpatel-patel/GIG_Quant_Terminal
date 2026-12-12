"""Benchmark the complete fixed-mark risk envelope on a synthetic 32-name book."""
import json
import os
import platform
from statistics import median
from timeit import timeit
from unittest.mock import patch

import numpy as np
import pandas as pd

from gig.risk import partial_fills
from gig.risk.factor_model import RiskModel


def main():
    native = partial_fills._cpp_vertices
    if native is None:
        raise RuntimeError("install the CPU wheel with gig._speed.fill_vertices first")
    rng = np.random.default_rng(817)
    names = [f"Test{i}" for i in range(32)]
    model = RiskModel(pd.DataFrame(rng.normal(size=(32, 5)), index=names),
                      pd.Series(rng.uniform(size=32), index=names), 80, 5, .8)
    start = dict(zip(names, rng.normal(size=32), strict=True))
    end = {**start, **dict.fromkeys(names[::2][:12], 0.)}

    def evaluate():
        return partial_fills.envelope(model, start, end, 252)

    reference = evaluate()
    times: dict[str, list[float]] = {"numpy": [], "native": []}
    for i in range(10):
        for key in (("numpy", "native") if i % 2 else ("native", "numpy")):
            with patch.object(partial_fills, "_cpp_vertices", native if key == "native" else None):
                if evaluate() != reference:
                    raise ValueError("native risk report differs from the reference")
                times[key].append(timeit(evaluate, number=50)*1e6/50)
    print(json.dumps({"seed": 817, "scope": "Synthetic fixed-mark envelope only, excluding fitting and persistence",
                      "architecture": platform.machine(), "python": platform.python_version(), "numpy": np.__version__,
                      "threads": {k: os.getenv(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")},
                      "equal_reports": True, "vertices": reference["vertices_tested"], "calls_per_batch": 50,
                      "batch_mean_us": times, "median_batch_mean_us": {k: median(v) for k, v in times.items()}},
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
