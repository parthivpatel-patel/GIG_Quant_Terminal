"""Optional cross-project acceptance using the separately built pinned engine.

Supply its out-of-tree Python build and matching tests directory on PYTHONPATH.
Only this acceptance command uses the upstream authored event construction helpers.
"""
import hashlib
import json
from fractions import Fraction

from gig.microstructure.engine_book import SPEC_COMMIT, inspect_book


def main():
    import gig_microstructure as engine
    from python_fixtures import add, event, replay_config, rules

    replay = engine.Replay(rules(), replay_config())
    results = []
    for name in ("empty", "one_sided", "two_sided"):
        if name == "one_sided":
            replay.apply(event(value=add(13, "0", 140, 11)))
        if name == "two_sided":
            replay.apply(event(value=add(14, "1", 144, 7), seq=1))
        raw = engine.dumps(replay.metrics())
        digest = hashlib.sha256(raw.encode()).hexdigest()
        report = inspect_book({"wire_json": raw, "expected_sha256": digest})
        original = json.loads(raw)["data"]["result"]["metrics"]
        for row in report["rows"]:
            metric = original[row["metric"]]
            assert row["fraction"] == metric["value"] and row["engine_reason_code"] == metric["unavailable"]
            assert (row["state"] == "AVAILABLE") == (metric["value"] is not None)
        midpoint = engine.as_fraction(original["midpoint"])
        microprice = engine.as_fraction(original["microprice"])
        if name == "two_sided":
            assert midpoint == Fraction(140 + 144, 2)
            assert microprice == Fraction(144 * 11 + 140 * 7, 18)
        else:
            assert midpoint is None and microprice is None
        results.append({"case": name, "wire_sha256": digest, "available": sum(r["state"] == "AVAILABLE" for r in report["rows"]),
                        "midpoint_ticks": str(midpoint) if midpoint is not None else None,
                        "microprice_ticks": str(microprice) if microprice is not None else None})
    print(json.dumps({"reference_revision": SPEC_COMMIT, "dataset": "AUTHORED_SYNTHETIC",
                      "engine_build": "separate native CPU producer", "results": results}, indent=2))


if __name__ == "__main__":
    main()
