"""Compare the submitted-print participation kernel with its direct reference."""
import hashlib
import json
import platform
import statistics
import time
from decimal import Decimal

from gig.execution.cost_evidence import _IntervalVolume


def main():
    prints = [
        {"instrument": "I", "source_key": f"feed-{j % 3}", "observed_ns": j // 2, "size": Decimal(j % 83 + 1)}
        for j in range(5000)
    ]
    fills = [
        {"source": f"feed-{j % 4}", "instrument": "I", "arrival_ns": j // 4, "executed_ns": j // 4 + 500}
        for j in range(5000)
    ]
    reference_times, indexed_times = [], []
    for _ in range(3):
        start = time.perf_counter()
        reference = [sum((p["size"] for p in prints if p["instrument"] == f["instrument"]
                          and f["arrival_ns"] <= p["observed_ns"] <= f["executed_ns"]
                          and p["source_key"] != f["source"]), Decimal(0)) for f in fills]
        reference_times.append(time.perf_counter() - start)

        start = time.perf_counter()
        index = _IntervalVolume(prints)
        indexed = [index.volume(f) for f in fills]
        indexed_times.append(time.perf_counter() - start)
        if list(map(str, reference)) != list(map(str, indexed)):
            raise AssertionError("volume representations differ")
    print(json.dumps({
        "fixture": "authored same-scale integer sizes, 5000 prints, 5000 overlapping source-excluded windows",
        "python": platform.python_version(), "arch": platform.machine(),
        "reference_seconds": reference_times, "indexed_seconds_including_build": indexed_times,
        "median_kernel_speedup": statistics.median(reference_times) / statistics.median(indexed_times),
        "volume_strings_sha256": hashlib.sha256(json.dumps(list(map(str, indexed))).encode()).hexdigest(),
    }, indent=2))


if __name__ == "__main__":
    main()
