"""Whole-share participation must respect the submitted decimal cap exactly."""
from fractions import Fraction
from random import Random

import pytest

from gig.execution.schedule import participation_schedule


@pytest.mark.parametrize(("volume", "rate", "expected"), [
    ([1], .9999999999, [0]),
    ([100], .0099999999999, [0]),
    ([100], .01, [1]),
    ([2**62, 2**62], 1, [3, 2]),
    ([2**63 - 1, 2**63 - 2], 1, [3, 2]),
    ([9, 9, 9, 50], .1, [0, 0, 0, 5]),
    ([0.25, 0.5, 4.9999999999], 1, [0, 0, 4]),
])
def test_integer_capacity_cannot_round_up_or_wrap(volume, rate, expected):
    result = participation_schedule(5, volume, max_participation=rate)
    assert result["slices"] == expected
    assert result["scheduled_shares"] == sum(expected)
    assert result["unfilled_shares"] == 5 - sum(expected)


def test_bounded_proportional_allocation_against_exact_capacity():
    rng = Random(38)
    for _ in range(200):
        volumes = [rng.randrange(0, 10**rng.randint(1, 19)) for _ in range(12)]
        shares = rng.randrange(1, 10**12 + 1)
        limit = rng.choice([.01, .9999999999999999, .13, .000000001, 1.])
        report = participation_schedule(shares, volumes, max_participation=limit)
        caps = [int(Fraction(str(limit)) * v) for v in volumes]
        assert all(0 <= n <= cap for n, cap in zip(report["slices"], caps, strict=True))
        assert sum(report["slices"]) == min(shares, sum(caps))
        assert report["feasible"] == (sum(caps) >= shares)


def test_large_forecasts_replay_only_through_verified_integer_encoding(tmp_path):
    from gig.service.calculator_journal import CalculatorJournal
    from gig.service.serialization import dumps

    journal = CalculatorJournal(tmp_path)
    inputs = {"shares": 5, "volumes": [2**62, 2**62 + 1], "max_participation": 1}
    record = journal.save("participation-schedule", inputs)
    assert record["result"]["slices"] == [2, 3]
    replay = CalculatorJournal(tmp_path).replay(record["record_id"])
    assert replay["result"] == record["result"]
    assert dumps(replay["inputs"]) == dumps(inputs)
    with pytest.raises(ValueError):
        journal.save("participation-schedule", replay["inputs"])
