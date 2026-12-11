"""Sprint 9 executed-cost evidence keeps estimated, simulated and observed classes apart."""
from __future__ import annotations

import asyncio
import copy
import unittest
from decimal import Decimal
from fractions import Fraction

import httpx

from gig.execution.cost_evidence import cost_evidence_report
from gig.service.app import create_app
from gig.service.contracts import EnvelopeSchema


def request():
    return {
        "currency": "USD", "as_of": "2026-09-30T21:00:00Z", "match_tolerance_seconds": 1,
        "max_participation": "0.25",
        "estimates": [{"estimate_id": "est-1", "instrument": "SYN001", "side": "BUY", "quantity": "100",
                       "reference_price": "50", "spread_bps": "4", "commission_bps": "1",
                       "impact_eta": "0.1", "adv_value": "5000000"}],
        "fills": [
            {"fill_id": "sim-1", "instrument": "SYN001", "side": "BUY", "quantity": "100", "price": "50.03",
             "fees": "1.00", "executed_at": "2026-09-30T14:00:05Z", "knowledge_at": "2026-09-30T14:00:05Z",
             "evidence_class": "SIMULATED", "source": "offline-simulator",
             "arrival": {"bid": "49.98", "ask": "50.02", "observed_at": "2026-09-30T14:00:00Z", "source": "authored-quote"},
             "post_trade": {"mid": "50.04", "observed_at": "2026-09-30T14:05:00Z", "source": "authored-quote"}},
            {"fill_id": "obs-1", "instrument": "SYN002", "side": "SELL", "quantity": "200", "price": "20.00",
             "fees": "0.50", "executed_at": "2026-09-30T15:00:00Z", "knowledge_at": "2026-09-30T16:00:00Z",
             "evidence_class": "OBSERVED_HISTORICAL", "source": "authored-execution-report",
             "arrival": {"bid": "20.01", "ask": "20.03", "observed_at": "2026-09-30T14:59:59Z", "source": "authored-quote"}},
            {"fill_id": "obs-2", "instrument": "SYN003", "side": "BUY", "quantity": "10", "price": "10",
             "fees": "0", "executed_at": "2026-09-30T15:00:00Z", "knowledge_at": "2026-09-30T15:00:00Z",
             "evidence_class": "OBSERVED_HISTORICAL", "source": "authored-execution-report",
             "arrival": {"bid": "9.99", "ask": "10.01", "observed_at": "2026-09-30T14:59:00Z", "source": "authored-quote"}},
        ],
        "prints": [
            {"print_id": "p-1", "instrument": "SYN002", "price": "20.00", "size": "200",
             "observed_at": "2026-09-30T15:00:00.400Z", "source": "authored-tape"},
            {"print_id": "p-2", "instrument": "SYN002", "price": "20.02", "size": "600",
             "observed_at": "2026-09-30T14:59:59.500Z", "source": "authored-tape"},
            {"print_id": "p-3", "instrument": "SYN001", "price": "50.03", "size": "100",
             "observed_at": "2026-09-30T14:00:05Z", "source": "authored-tape"},
        ],
    }


class CostEvidenceTests(unittest.TestCase):
    def test_decomposition_conserves_shortfall_exactly(self):
        report = cost_evidence_report(request())
        sim = next(f for f in report["fills"] if f["fill_id"] == "sim-1")
        self.assertEqual(sim["arrival_mid"], Decimal("50.00"))
        self.assertEqual(sim["spread_cost"], Decimal("2.00"))
        self.assertEqual(sim["slippage"], Decimal("1.00"))
        self.assertEqual(sim["transaction_fees"], Decimal("1.00"))
        self.assertEqual(sim["implementation_shortfall"], Decimal("4.00"))
        self.assertEqual(sim["market_impact"], Decimal("4.00"))
        self.assertEqual(sim["market_impact_state"], "MEASURED_PRICE_MOVE_NOT_CAUSAL")
        sell = next(f for f in report["fills"] if f["fill_id"] == "obs-1")
        # Sell at 20.00 against bid 20.01: half-spread 2.00 plus 2.00 adverse slippage.
        self.assertEqual(sell["spread_cost"], Decimal("2.00"))
        self.assertEqual(sell["slippage"], Decimal("2.00"))
        self.assertIsNone(sell["market_impact"])
        self.assertEqual(sell["market_impact_state"], "UNKNOWN_NO_POST_TRADE_QUOTE")

    def test_clocked_effective_and_realized_spreads_separate_from_arrival_costs(self):
        data = request()
        fill = data["fills"][0]
        quote = {"instrument": fill["instrument"], "source": "authored-quote", "bid": "50", "ask": "50.04",
                 "observed_at": "2026-09-30T14:00:04.999Z", "knowledge_at": fill["executed_at"], "max_age_ms": 1}
        fill["execution_quote"] = quote
        fill["post_trade"]["knowledge_at"] = fill["post_trade"]["observed_at"]
        for side, sign in (("BUY", 1), ("SELL", -1)):
            fill["side"] = side
            report = cost_evidence_report(data)
            a = report["fills"][0]["spread_attribution"]
            self.assertEqual(a["effective_spread_per_unit"], sign*Decimal(".02"))
            self.assertEqual(a["realized_spread_per_unit"], -sign*Decimal(".02"))
            self.assertEqual(a["signed_midpoint_move_per_unit"], sign*Decimal(".02"))
            self.assertEqual(a["effective_half_spread_cost_usd"], sign*Decimal("1"))
            self.assertEqual(a["effective_spread_per_unit"], a["realized_spread_per_unit"]+2*a["signed_midpoint_move_per_unit"])
            self.assertEqual(a["quote_age_ns"], 1_000_000)
            self.assertEqual(a["post_horizon_ns"], 295_000_000_000)
            self.assertFalse(a["causal_impact_established"])
            self.assertEqual(report["version"], "executed-cost-evidence-v4")
        quote["observed_at"] = "2026-09-30T14:00:04.998999999Z"
        stale = cost_evidence_report(data)["fills"][0]["spread_attribution"]
        self.assertEqual((stale["state"], stale["effective_spread_per_unit"]), ("UNAVAILABLE", None))
        quote["observed_at"] = quote["knowledge_at"]
        fill["post_trade"]["source"] = "other-feed"
        mixed = cost_evidence_report(data)["fills"][0]["spread_attribution"]
        self.assertEqual(mixed["realized_state"], "UNKNOWN_DIFFERENT_QUOTE_SOURCES")
        self.assertIsNone(mixed["realized_spread_per_unit"])
        self.assertEqual(mixed["same_timestamp_ordering"], "UNKNOWN")
        del fill["post_trade"]
        self.assertEqual(cost_evidence_report(data)["fills"][0]["spread_attribution"]["realized_state"], "UNKNOWN_NO_POST_TRADE_QUOTE")

    def test_exact_rational_spread_reference_for_improvement_and_price_moves(self):
        payload = request()
        fill = payload["fills"][0]
        payload["fills"] = [fill]
        fill["execution_quote"] = {"instrument": fill["instrument"], "source": "authored-quote",
            "bid": "49.97", "ask": "50.04", "observed_at": fill["executed_at"],
            "knowledge_at": fill["executed_at"], "max_age_ms": 0}
        fill["post_trade"]["knowledge_at"] = fill["post_trade"]["observed_at"]
        mid = (Fraction(4997, 100) + Fraction(5004, 100)) / 2
        for side, sign in (("BUY", 1), ("SELL", -1)):
            fill["side"] = side
            for price in ("49.97", "50.005", "50.02", "50.04"):
                fill["price"] = price
                for later in ("49.94", "50.005", "50.09"):
                    fill["post_trade"]["mid"] = later
                    attribution = cost_evidence_report(payload)["fills"][0]["spread_attribution"]
                    with self.subTest(side=side, price=price, later=later):
                        self.assertEqual(Fraction(attribution["effective_spread_per_unit"]), 2*sign*(Fraction(price)-mid))
                        self.assertEqual(Fraction(attribution["realized_spread_per_unit"]), 2*sign*(Fraction(price)-Fraction(later)))
                        self.assertEqual(Fraction(attribution["signed_midpoint_move_per_unit"]), sign*(Fraction(later)-mid))

    def test_execution_quote_identity_clocks_source_and_precision_fail_closed(self):
        data = request()
        fill = data["fills"][1]
        quote = {"instrument": fill["instrument"], "source": "authored-quote", "bid": "20", "ask": "20.02",
                 "observed_at": fill["executed_at"], "knowledge_at": fill["executed_at"], "max_age_ms": 0}
        for change in ({"instrument": "OTHER"}, {"knowledge_at": "2026-09-30T15:00:00.000000001Z"},
                       {"observed_at": "2026-09-30T15:00:01Z"}, {"source": "offline-simulator"},
                       {"max_age_ms": True}, {"ask": "19"}, {"bid": "1e-100"}, {"certified": True}):
            fill["execution_quote"] = {**quote, **change}
            with self.subTest(change=change), self.assertRaises(ValueError):
                cost_evidence_report(data)
        fill["execution_quote"] = quote
        fill["post_trade"] = {"mid": "21", "observed_at": "2026-09-30T15:05:00Z", "source": "authored-quote"}
        with self.assertRaises(ValueError):
            cost_evidence_report(data)
        del fill["execution_quote"]
        self.assertNotIn("spread_attribution", cost_evidence_report(data)["fills"][1])

    def test_classes_never_merge_and_simulation_is_never_promoted(self):
        report = cost_evidence_report(request())
        classes = report["classes"]
        self.assertEqual(classes["ESTIMATED"]["count"], 1)
        self.assertEqual(classes["SIMULATED"]["count"], 1)
        self.assertEqual(classes["OBSERVED_HISTORICAL"]["count"], 1)
        self.assertEqual(classes["OBSERVED_UNCORROBORATED_EXCLUDED"]["count"], 1)
        self.assertEqual(classes["BROKER_RECONCILED"]["state"], "UNAVAILABLE")
        sim = next(f for f in report["fills"] if f["fill_id"] == "sim-1")
        self.assertEqual(sim["print_corroboration"], "MATCHED")
        self.assertEqual(sim["evidence_state"], "SIMULATED_NOT_MARKET_EXECUTION")
        self.assertFalse(report["claims"]["simulated_promoted_by_prints"])
        self.assertFalse(report["claims"]["broker_reconciled"])
        self.assertTrue(report["claims"]["observed_executions_print_corroborated"])
        self.assertIsNone(report["classes"]["ESTIMATED"]["slippage"])

    def test_estimate_matches_square_root_model(self):
        est = cost_evidence_report(request())["estimates"][0]
        self.assertEqual(est["notional"], Decimal("5000"))
        self.assertEqual(est["transaction_fees"], Decimal("0.5000"))
        self.assertEqual(est["spread_cost"], Decimal("1.0000"))
        # 0.1 * sqrt(5000/5e6) * 1e4 bps = 316.227766 bps of 5000.
        self.assertAlmostEqual(float(est["market_impact"]), 5000 * 0.1 * (0.001 ** 0.5), places=9)

    def test_capacity_uses_only_independent_prints_in_arrival_window(self):
        sell = next(f for f in cost_evidence_report(request())["fills"] if f["fill_id"] == "obs-1")
        self.assertEqual(sell["observed_interval_volume"], Decimal("600"))
        self.assertEqual(sell["capacity_state"], "EXCEEDS_ASSUMPTION")
        other = next(f for f in cost_evidence_report(request())["fills"] if f["fill_id"] == "obs-2")
        self.assertEqual(other["capacity_state"], "UNKNOWN_NO_INDEPENDENT_PRINTS")
        self.assertIsNone(other["participation"])

    def test_ambiguous_and_same_source_prints_do_not_corroborate(self):
        payload = request()
        payload["prints"].append({"print_id": "p-dup", "instrument": "SYN002", "price": "20.00", "size": "200",
                                  "observed_at": "2026-09-30T14:59:59.900Z", "source": "authored-tape"})
        report = cost_evidence_report(payload)
        obs = next(f for f in report["fills"] if f["fill_id"] == "obs-1")
        self.assertEqual(obs["print_corroboration"], "AMBIGUOUS")
        self.assertEqual(report["classes"]["OBSERVED_HISTORICAL"]["count"], 0)
        self.assertFalse(report["claims"]["observed_executions_print_corroborated"])
        payload = request()
        payload["prints"][0]["source"] = "authored-execution-report"
        obs = next(f for f in cost_evidence_report(payload)["fills"] if f["fill_id"] == "obs-1")
        self.assertEqual(obs["print_corroboration"], "SAME_SOURCE_UNVERIFIED")
        self.assertEqual(obs["evidence_state"], "CALLER_ASSERTED_UNCORROBORATED")

    def test_mixed_tapes_exclude_only_simulator_prints_before_ambiguity_and_volume(self):
        payload = request()
        for row in list(payload["prints"]):
            payload["prints"].append(dict(row, print_id="sim-"+row["print_id"], source="OFFLINE-OMS"))
        original = copy.deepcopy(payload)
        report = cost_evidence_report(payload)
        self.assertEqual(report, cost_evidence_report(payload))
        self.assertEqual(payload, original)
        self.assertEqual(report["prints_admitted"], 6)
        self.assertEqual(report["prints_excluded_simulator_source"], 3)
        sell = report["fills"][1]
        self.assertEqual(sell["evidence_state"], "OBSERVED_PRINT_CORROBORATED")
        self.assertEqual(sell["matched_print_id"], "p-1")
        self.assertEqual(sell["observed_interval_volume"], Decimal("600"))

    def test_simulation_can_use_its_own_quotes_with_explicit_market_move_provenance(self):
        for role in ("arrival", "post_trade"):
            payload = request()
            fill = payload["fills"][0]
            fill[role]["source"] = "OFFLINE-OMS"
            result = cost_evidence_report(payload)["fills"][0]
            with self.subTest(role=role):
                self.assertEqual(result["evidence_state"], "SIMULATED_NOT_MARKET_EXECUTION")
                self.assertEqual(result["market_impact_state"], "SIMULATED_QUOTE_MOVE_NOT_CAUSAL")
                self.assertEqual(result["market_impact"], Decimal("4.00"))
                self.assertEqual(result["post_trade_source"], fill["post_trade"]["source"])
                self.assertEqual(result["post_trade_at"], "2026-09-30T14:05:00+00:00")
                self.assertEqual(result["knowledge_at"], "2026-09-30T14:00:05+00:00")

    def test_fail_closed_inputs(self):
        cases = []
        broker = request()
        broker["fills"][0]["evidence_class"] = "BROKER_RECONCILED"
        cases.append(broker)
        relabel = request()
        relabel["fills"][0]["evidence_class"] = "OBSERVED_HISTORICAL"
        cases.append(relabel)
        future_quote = request()
        future_quote["fills"][1]["arrival"]["observed_at"] = "2026-09-30T15:00:01Z"
        cases.append(future_quote)
        late_knowledge = request()
        late_knowledge["fills"][1]["knowledge_at"] = "2026-10-01T00:00:00Z"
        cases.append(late_knowledge)
        early_post = request()
        early_post["fills"][0]["post_trade"]["observed_at"] = "2026-09-30T14:00:05Z"
        cases.append(early_post)
        crossed = request()
        crossed["fills"][0]["arrival"]["bid"] = "50.05"
        cases.append(crossed)
        duplicate = request()
        duplicate["fills"][2]["fill_id"] = "obs-1"
        cases.append(duplicate)
        currency = request()
        currency["currency"] = "EUR"
        cases.append(currency)
        nonfinite = request()
        nonfinite["fills"][0]["price"] = float("nan")
        cases.append(nonfinite)
        extra = request()
        extra["fills"][0]["venue"] = "X"
        cases.append(extra)
        naive = request()
        naive["as_of"] = "2026-09-30T21:00:00"
        cases.append(naive)
        for case in cases:
            with self.subTest(case=case), self.assertRaises((ValueError, TypeError)):
                cost_evidence_report(case)

    def test_replay_is_deterministic_and_inputs_unmodified(self):
        payload = request()
        original = copy.deepcopy(payload)
        first, second = cost_evidence_report(payload), cost_evidence_report(payload)
        self.assertEqual(payload, original)
        self.assertEqual(first["report_sha256"], second["report_sha256"])
        payload["fills"][0]["fees"] = "1.01"
        self.assertNotEqual(cost_evidence_report(payload)["report_sha256"], first["report_sha256"])


class CostEvidenceHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def clock():
            while True:
                await asyncio.sleep(.01)
        self.clock = asyncio.create_task(clock())
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        self.clock.cancel()

    async def test_source_identity_and_evidence_class_errors_are_safely_serialized(self):
        for field, value in (("source", "offline-simulator "), ("evidence_class", {}), ("evidence_class", [])):
            payload = request()
            payload['fills'][0][field] = value
            response = await self.client.post('/api/v1/analytics/cost-evidence', json=payload)
            with self.subTest(field=field, value=value):
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()['error']['code'], 'INVALID_REQUEST')
                self.assertNotIn('unhashable', response.text)
                self.assertNotIn('offline-simulator', response.text)

    async def test_simulator_or_same_source_tape_cannot_establish_observed_costs_or_volume(self):
        for source, expected in (("offline-oms", "UNMATCHED"), ("ＳＹＮＴＨＥＴＩＣ", "UNMATCHED"),
                                 ("AUTHORED-EXECUTION-REPORT", "SAME_SOURCE_UNVERIFIED")):
            payload = request()
            for printed in payload["prints"]:
                printed["source"] = source
            response = await self.client.post("/api/v1/analytics/cost-evidence", json=payload)
            with self.subTest(source=source):
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()["data"]
                sell = result["fills"][1]
                self.assertEqual(sell["print_corroboration"], expected)
                self.assertIsNone(sell["observed_interval_volume"])
                self.assertEqual(sell["capacity_state"], "UNKNOWN_NO_INDEPENDENT_PRINTS")
                self.assertEqual(result["classes"]["OBSERVED_HISTORICAL"]["count"], 0)
                self.assertEqual(result["classes"]["OBSERVED_UNCORROBORATED_EXCLUDED"]["count"], 2)
                self.assertFalse(result["claims"]["broker_reconciled"])

    async def test_simulated_arrival_and_post_quotes_are_rejected_for_observed_fills(self):
        for role in ("arrival", "post_trade"):
            payload = request()
            fill = payload["fills"][1]
            fill["post_trade"] = {"mid": "1.1", "observed_at": "2026-09-30T15:00:01Z", "source": "authored-quote"}
            fill[role]["source"] = "offline-simulator"
            response = await self.client.post("/api/v1/analytics/cost-evidence", json=payload)
            with self.subTest(role=role):
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()["error"]["code"], "INVALID_REQUEST")
                self.assertNotIn("offline-simulator", response.text)

    async def test_envelope_and_rejections(self):
        response = await self.client.post("/api/v1/analytics/cost-evidence", json=request())
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        EnvelopeSchema.model_validate(body)
        self.assertEqual(body["state"], "AVAILABLE")
        self.assertEqual(body["data"]["classes"]["BROKER_RECONCILED"]["reason"], "BROKER_DISCONNECTED")
        broker = request()
        broker["fills"][0]["evidence_class"] = "BROKER_RECONCILED"
        response = await self.client.post("/api/v1/analytics/cost-evidence", json=broker)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "INVALID_REQUEST")
