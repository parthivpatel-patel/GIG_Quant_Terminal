"""Indexed independent volume must preserve the old report's decimal representation."""
import random
from decimal import Decimal, localcontext

import pytest

from gig.execution.cost_evidence import _IntervalVolume


@pytest.mark.parametrize("scale", [0, 4, 8, 12, None])
def test_window_volume_matches_submission_order_under_source_and_time_filters(scale):
    rng = random.Random(92)
    rows = [
        {"instrument": symbol, "source_key": rng.choice(["a", "b", "c"]),
         "observed_ns": rng.randrange(12),
         "size": Decimal(rng.randrange(1, 10**15)).scaleb(-(rng.randrange(7) if scale is None else scale))}
        for symbol in ["X", "Y"] for _ in range(90)
    ]
    index = _IntervalVolume(rows)
    for symbol in ["X", "Y", "MISSING"]:
        for source in ["A", "B", "Ｃ", "unknown"]:
            for start in range(13):
                for end in (start, start + 1, 13):
                    fill = {"instrument": symbol, "source": source, "arrival_ns": start, "executed_ns": end}
                    key = {"A": "a", "B": "b", "Ｃ": "c", "unknown": "unknown"}[source]
                    expected = sum((row["size"] for row in rows if row["instrument"] == symbol and
                                    row["source_key"] != key and start <= row["observed_ns"] <= end), Decimal(0))
                    actual = index.volume(fill)
                    assert actual == expected
                    if expected:  # Empty windows are exposed as UNKNOWN, without a serialized zero.
                        assert actual.as_tuple() == expected.as_tuple()


def test_nonstandard_precision_keeps_legacy_rounding_order():
    rows = [{"instrument": "X", "source_key": "a", "observed_ns": time, "size": Decimal(size)}
            for time, size in [(3, "1"), (1, "999"), (2, "1")]]
    with localcontext() as context:
        context.prec = 2
        index = _IntervalVolume(rows)
        assert not index.series
        assert index.volume({"instrument": "X", "source": "B", "arrival_ns": 2, "executed_ns": 3}) == 2
