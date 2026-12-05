"""Optional cross-project acceptance using the separately built pinned engine.

Supply its out-of-tree Python build and matching tests directory on PYTHONPATH.
Only this acceptance command uses the upstream authored event construction helpers.
"""
import hashlib
import json
from fractions import Fraction
from pathlib import Path

from gig.microstructure.engine_book import SPEC_COMMIT, compare_books, inspect_book


def main():
    import gig_microstructure as engine
    import python_fixtures
    from jsonschema import Draft202012Validator
    from python_fixtures import add, event, replay_config, rules

    schema_file = Path(python_fixtures.__file__).resolve().parents[1] / "schemas/gig.metric_result-v1.schema.json"
    schema = schema_file.read_bytes()
    schema_sha256 = hashlib.sha256(schema).hexdigest()
    assert schema_sha256 == "db3c347cbd33ac4cb353d7f22efa449eecf9a5625d8cd4e8cebe4bac1ee7219f"
    validator = Draft202012Validator(json.loads(schema))
    replay = engine.Replay(rules(), replay_config())
    results = []
    originals = []
    for name in ("empty", "one_sided", "two_sided"):
        if name == "one_sided":
            replay.apply(event(value=add(13, "0", 140, 11)))
        if name == "two_sided":
            replay.apply(event(value=add(14, "1", 144, 7), seq=1))
        raw = engine.dumps(replay.metrics())
        validator.validate(json.loads(raw))
        originals.append({"wire_json": raw})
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
    replay.apply(event(value=add(15, "0", 140, 7), seq=2))
    after = {"wire_json": engine.dumps(replay.metrics())}
    validator.validate(json.loads(after["wire_json"]))
    comparison = compare_books({"earlier": originals[-1], "later": after})
    by_metric = {row["metric"]: row for row in comparison["rows"]}
    assert by_metric["bid_depth"]["delta"] == {"numerator": "7", "denominator": "1"}
    assert by_metric["microprice"]["delta"] == {"numerator": "98", "denominator": "225"}
    opening = compare_books({"earlier": originals[0], "later": originals[-1]})
    assert opening["rows"][3]["change_state"] == "BECAME_AVAILABLE" and opening["rows"][3]["delta"] is None
    results.append({"case": "add_seven_displayed_bid_lots", "wire_sha256": comparison["later_sha256"],
                    "bid_depth_change_lots": "7", "microprice_change_ticks": "98/225"})
    print(json.dumps({"reference_revision": SPEC_COMMIT, "schema_sha256": schema_sha256, "dataset": "AUTHORED_SYNTHETIC",
                      "engine_build": "separate native CPU producer", "results": results}, indent=2))


if __name__ == "__main__":
    main()
