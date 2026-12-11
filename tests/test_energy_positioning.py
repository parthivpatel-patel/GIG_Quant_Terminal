"""Observed NYMEX WTI positions and their historical knowledge boundary."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gig.data.cftc_positions import SP500_EMINI, WTI, normalize_rows
from gig.data.energy_positioning import FIXTURE, load_energy_positions
from gig.service.energy_positioning import energy_positioning_contract


class EnergyPositioningTests(unittest.TestCase):
    def test_full_sample_reconciles_to_original_all_maturity_counts(self):
        source, rows = load_energy_positions()
        raw = json.loads(FIXTURE.read_bytes())
        self.assertEqual([row["report_week"] for row in rows], list(range(1, 53)))
        for obs, row in zip(raw, rows, strict=True):
            cats = {c["id"]: c for c in row["categories"]}
            self.assertEqual(cats["managed_money"]["net"], int(obs["m_money_positions_long_all"])-int(obs["m_money_positions_short_all"]))
            for side in ("long", "short"):
                self.assertEqual(sum(c[side] + (c["spread"] or 0) for c in cats.values()), int(obs["open_interest_all"]))
            self.assertIsNone(cats["producer_merchant"]["spread"])
        self.assertEqual(source["dataset_id"], "72hh-3qpy")
        self.assertFalse(source["point_in_time_backtest_eligible"])

    def test_prior_history_and_acquisition_cutoffs(self):
        source, _ = load_energy_positions()
        self.assertEqual(energy_positioning_contract(as_of="2023-12-31T23:59:59Z").to_dict()["state"], "UNAVAILABLE")
        self.assertEqual(energy_positioning_contract("2022-12-31").to_dict()["state"], "UNAVAILABLE")
        data = energy_positioning_contract(as_of=source["acquired_at"]).to_dict()["data"]
        self.assertEqual(data["freshness"]["state"], "STALE")
        self.assertFalse(data["execution_enabled"])
        rows = data["rows"]
        mm = [r["categories"][2]["net"] for r in rows]
        last = rows[-1]["categories"][2]
        self.assertEqual((last["net"], last["weekly_net_change"]), (107403, 20075))
        self.assertEqual(last["net_share_of_open_interest"], 107403/1554682)
        self.assertEqual(last["prior_only_percentile"], (sum(v < mm[-1] for v in mm[:-1]) + .5*mm[:-1].count(mm[-1])) / 51)
        self.assertEqual(energy_positioning_contract(rows[8]["report_date"]).to_dict()["data"]["rows"], rows[:9])
        self.assertIsNone(rows[0]["categories"][2]["weekly_net_change"])

    def test_different_report_and_modified_or_duplicate_counts_are_rejected(self):
        sample = json.loads(FIXTURE.read_bytes())[0]
        with self.assertRaises(ValueError):
            normalize_rows([sample], identity=SP500_EMINI)
        with self.assertRaises(ValueError):
            normalize_rows([sample, sample], identity=WTI)
        for key, value in (("cftc_market_code", "CME"), ("tot_rept_positions_short", "0"), ("swap__positions_short_all", "-1")):
            row = copy.deepcopy(sample)
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                normalize_rows([row], identity=WTI)
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "modified.json"
            file.write_bytes(FIXTURE.read_bytes() + b" ")
            with patch("gig.data.energy_positioning.FIXTURE", file):
                self.assertEqual(energy_positioning_contract().to_dict()["state"], "UNAVAILABLE")
