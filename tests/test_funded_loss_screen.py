"""Read-only loss targeting over verified scenario P&L from the simulated USD book."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from gig.execution.oms import OfflineOMS
from gig.service.funded_risk_workspace import FundedRiskWorkspace
from test_funded_accounting import NOW, funded_fill, reserve_request, seed_funded
from test_funded_risk import risk_request


class FundedLossScreenTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.book = seed_funded(self.base, "10000")
        self.risk = FundedRiskWorkspace(self.base)
        self.book.run(reserve_request("held", "A", quantity="5", limit_price="100", fee_budget="0"))
        self.book.run({"operation": "dispatch", "now": NOW.isoformat()})
        funded_fill(self.book, "held", "held-fill", quantity="5", price="100", fee="0")
        self.book.run(reserve_request("working", "A", quantity="2", limit_price="102", fee_budget="1"))
        self.request = risk_request([])
        self.request["marks"] = {"A": {"price": "100", "as_of": NOW.isoformat()}}
        self.book.run({"operation": "mark", "now": NOW.isoformat(), "marks": self.request["marks"], "max_age_seconds": 60})

    def save(self):
        return self.risk.run(self.request).to_dict()["provenance"]["model_identity"]

    def test_working_and_held_boundaries_replay_after_restart(self):
        report_id = self.save()
        for target, held, working in ((50, 1, 1), (51, 0, 1), (75, 0, 1), (76, 0, 0)):
            query = {"report_id": report_id, "loss_target_usd": target}
            with self.subTest(target=target):
                reply = self.risk.screen_losses(query).to_dict()
                self.assertEqual(reply, FundedRiskWorkspace(self.base).screen_losses(query).to_dict())
                data = reply["data"]
                self.assertEqual((data["current_matches"], data["working_matches"]), (held, working))
                down, up = data["scenarios"]
                self.assertEqual((down["name"], down["current_loss_usd"], down["worst_working_loss_usd"]), ("down", 50, 75))
                self.assertEqual(down["spot_shocks"], self.request["scenarios"][0]["spot_shocks"])
                self.assertEqual(up["current_loss_usd"], 0)
                self.assertIsNone(data["breach_probability"])
                self.assertEqual(reply["provenance"]["source_identity"], report_id)

    def test_reverse_stress_prices_working_costs_at_zero_and_first_grid_crossing(self):
        report_id = self.save()
        query = {"report_id": report_id, "loss_target_usd": 25, "reverse_stress": {"scenario": "down", "steps": 10}}
        result = self.risk.screen_losses(query).to_dict()
        path = result["data"]["reverse_stress"]
        self.assertEqual(len(path["points"]), 11)
        for i, point in enumerate(path["points"]):
            self.assertAlmostEqual(point["current_loss_usd"], 5*i)
            self.assertAlmostEqual(point["working_loss_usd"], 5+7*i)
        self.assertEqual(path["first_held_fraction"], .5)
        self.assertEqual(path["first_working_fraction"], .3)
        self.assertEqual(path["between_grid_points"], "UNKNOWN")
        self.assertIsNone(path["breach_probability"])
        self.assertEqual(FundedRiskWorkspace(self.base).screen_losses(query).to_dict(), result)
        smaller = self.risk.screen_losses({**query, "loss_target_usd": 5}).to_dict()["data"]
        self.assertEqual(smaller["reverse_stress"]["first_working_fraction"], 0)
        larger = self.risk.screen_losses({**query, "loss_target_usd": 76}).to_dict()["data"]
        self.assertIsNone(larger["reverse_stress"]["first_working_fraction"])
        with OfflineOMS(self.base / "funded-account/oms.sqlite") as oms:
            self.assertFalse(oms.kill_switch)
            self.assertEqual(oms.connection.execute("SELECT count(*) FROM funded_risk_reports").fetchone()[0], 1)

    def test_reverse_stress_refuses_unregistered_or_unbounded_paths(self):
        report_id = self.save()
        for spec in (None, {}, {"scenario": "invented", "steps": 5},
                     *({"scenario": "down", "steps": n} for n in (True, 1, 2.5, 25))):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                self.risk.screen_losses({"report_id": report_id, "loss_target_usd": 1, "reverse_stress": spec})

    def test_breached_risk_report_remains_readable_and_kill_stays_engaged(self):
        self.request["limits"]["max_scenario_loss"] = 49
        report_id = self.save()
        data = self.risk.screen_losses({"report_id": report_id, "loss_target_usd": 51}).to_dict()["data"]
        self.assertEqual(data["source_risk_state"], "ERROR")
        self.assertFalse(data["trading_approved"])
        with OfflineOMS(self.base / "funded-account/oms.sqlite") as oms:
            self.assertTrue(oms.kill_switch)
            self.assertEqual(oms.connection.execute("SELECT count(*) FROM funded_risk_reports").fetchone()[0], 1)

    def test_invalid_target_missing_or_tampered_evidence(self):
        report_id = self.save()
        for invalid in (0, -1, True, "2", float("nan"), 1e16):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.risk.screen_losses({"report_id": report_id, "loss_target_usd": invalid})
        unknown = self.risk.screen_losses({"report_id": "0"*64, "loss_target_usd": 1}).to_dict()
        self.assertEqual(unknown["state"], "UNAVAILABLE")
        self.assertIsNone(unknown["data"])
        with sqlite3.connect(self.base / "funded-account/oms.sqlite") as db:
            db.execute("UPDATE funded_risk_reports SET as_of='2001-01-01T00:00:00Z'")
        with self.assertRaisesRegex(ValueError, "index"):
            self.risk.screen_losses({"report_id": report_id, "loss_target_usd": 1})

    def test_signed_loss_bridge_disaggregates_holdings_and_unfilled_reserves(self):
        report_id = self.save()
        query = {"report_id": report_id, "loss_target_usd": 75, "attribute_scenario": "down"}
        result = self.risk.screen_losses(query).to_dict()
        self.assertEqual(FundedRiskWorkspace(self.base).screen_losses(query).to_dict(), result)
        bridge = result["data"]["attribution"]
        self.assertEqual(bridge["totals"], {"held_pnl": -50., "adverse_working_pnl": -20.,
                                           "fee_reserve": 1., "limit_cost": 4., "bound_pnl": -75.})
        self.assertEqual(bridge["instruments"][0]["working_orders"], 1)
        self.assertEqual(bridge["underlyings"][0]["bound_pnl"], -75.)
        up = self.risk.screen_losses({**query, "attribute_scenario": "up"}).to_dict()["data"]["attribution"]
        self.assertEqual(up["totals"]["bound_pnl"], 45.)
        self.assertEqual(up["totals"]["adverse_working_pnl"], 0.)
        with self.assertRaisesRegex(ValueError, "unknown saved"):
            self.risk.screen_losses({**query, "attribute_scenario": "new"})

    def test_offsetting_legs_and_partial_sell_fee_are_never_double_counted(self):
        from gig.risk.scenario_attribution import attribute_scenario

        report = {"account_snapshot": {"orders": [
            {"client_id": "p", "symbol": "PA", "side": "sell", "quantity": "3", "filled": "1",
             "funded_limit_price": "1.9", "fee_budget": "3", "state": "PARTIALLY_FILLED"}],
            "executions": [{"client_id": "p", "fee": "1.2"}, {"client_id": "p", "fee": "0.8"}]},
            "units": {"A": {"underlying_id": "A", "scenario_pnl": {"shock": -10.}},
                      "PA": {"underlying_id": "A", "scenario_pnl": {"shock": 25.}, "multiplier": 100, "mark_value": 200}},
            "scenarios": [{"name": "shock", "current_model_pnl": 0., "worst_async_model_pnl": -71.}],
            "rows": [{"instrument_id": "A", "actual_quantity": 5}, {"instrument_id": "PA", "actual_quantity": 2}]}
        view = attribute_scenario(report, "shock")
        self.assertEqual(len(view["underlyings"]), 1)
        self.assertEqual(view["underlyings"][0]["instruments"], 2)
        self.assertEqual(view["totals"]["fee_reserve"], 1.)
        self.assertEqual(view["totals"]["limit_cost"], 20.)
        self.assertEqual(view["totals"]["bound_pnl"], -71.)
        report["scenarios"][0]["worst_async_model_pnl"] = -70.
        with self.assertRaisesRegex(ValueError, "differ"):
            attribute_scenario(report, "shock")
