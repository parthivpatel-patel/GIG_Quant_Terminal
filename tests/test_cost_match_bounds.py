"""Interval matching preserves the independent brute-force evidence rules."""
import random
import unittest
from copy import deepcopy
from decimal import Decimal

from gig.execution.cost_evidence import _match_prints, cost_evidence_report
from test_sprint9_cost_evidence import request


def reference(fills, prints, tolerance):
    """Small quadratic oracle: one-to-one, exact Decimal, inclusive time window."""
    edges = [[p for p in prints if p['instrument'] == f['instrument'] and p['price'] == f['price']
              and p['size'] == f['quantity'] and abs(p['observed_ns']-f['executed_ns']) <= tolerance]
             for f in fills]
    for fill, candidates in zip(fills, edges, strict=True):
        chosen = None
        if not candidates:
            status = 'UNMATCHED'
        elif len(candidates) > 1 or sum(candidates[0] in edge for edge in edges) > 1:
            status = 'AMBIGUOUS'
        else:
            chosen = candidates[0]
            status = 'MATCHED' if chosen['source'] != fill['source'] else 'SAME_SOURCE_UNVERIFIED'
        fill['print_corroboration'] = status
        fill['matched_print_id'] = chosen['print_id'] if chosen is not None else None
    return fills


class CostMatchingBoundsTests(unittest.TestCase):
    def test_randomized_permutations_match_independent_reference_without_mutating_prints(self):
        rng = random.Random(206)
        for trial in range(75):
            fills = [{'fill_id': str(i), 'instrument': rng.choice(['A', 'B']),
                      'price': Decimal(rng.randrange(1, 4)), 'quantity': Decimal(rng.randrange(1, 3)),
                      'executed_ns': rng.randrange(-5, 6), 'source': rng.choice(['X', 'Y'])}
                     for i in range(rng.randrange(25))]
            prints = [{'print_id': str(i), 'instrument': rng.choice(['A', 'B']),
                       'price': Decimal(rng.randrange(1, 4)), 'size': Decimal(rng.randrange(1, 3)),
                       'observed_ns': rng.randrange(-5, 6), 'source': rng.choice(['X', 'Y'])}
                      for i in range(rng.randrange(25))]
            before = deepcopy(prints)
            tolerance = rng.randrange(4)
            expected = reference(deepcopy(fills), prints, tolerance)
            _match_prints(fills, prints, tolerance)
            with self.subTest(trial=trial):
                self.assertEqual(fills, expected)
                self.assertEqual(prints, before)
                rng.shuffle(fills)
                rng.shuffle(prints)
                _match_prints(fills, prints, tolerance)
                self.assertEqual(sorted(fills, key=lambda f: f['fill_id']),
                                 sorted(expected, key=lambda f: f['fill_id']))

    def test_inclusive_boundaries_and_shared_claim_from_an_ambiguous_fill(self):
        prints = [{'print_id': str(i), 'instrument': 'A', 'price': Decimal('1.00'), 'size': Decimal('2'),
                   'observed_ns': stamp, 'source': 'tape'} for i, stamp in enumerate([9, 11])]
        fills = [{'fill_id': str(i), 'instrument': 'A', 'price': Decimal('1'), 'quantity': Decimal('2.0'),
                  'executed_ns': stamp, 'source': 'fixture'} for i, stamp in enumerate([10, 12])]
        _match_prints(fills, prints, 1)
        self.assertEqual([f['print_corroboration'] for f in fills], ['AMBIGUOUS', 'AMBIGUOUS'])
        self.assertEqual([f['matched_print_id'] for f in fills], [None, None])

    def test_full_admission_limit_dense_ambiguity_remains_excluded(self):
        fills = [{'fill_id': str(i), 'instrument': 'A', 'price': Decimal(1), 'quantity': Decimal(1),
                  'executed_ns': 0, 'source': 'fixture'} for i in range(5000)]
        prints = [{'print_id': str(i), 'instrument': 'A', 'price': Decimal(1), 'size': Decimal(1),
                   'observed_ns': 0, 'source': 'tape'} for i in range(5000)]
        _match_prints(fills, prints, 0)
        self.assertTrue(all(f['print_corroboration'] == 'AMBIGUOUS' and f['matched_print_id'] is None for f in fills))

    def test_public_report_is_order_independent_and_does_not_promote_simulation(self):
        payload = request()
        first = cost_evidence_report(payload)
        payload['prints'].reverse()
        second = cost_evidence_report(payload)
        self.assertEqual(first['fills'], second['fills'])
        self.assertEqual(first['classes'], second['classes'])
        self.assertFalse(second['claims']['simulated_promoted_by_prints'])

    def test_padded_or_control_character_source_labels_reject_in_every_evidence_role(self):
        for label in ['offline-simulator ', ' offline-simulator', 'offline-simulator\t', 'offline-simulator\x00',
                      'offline-simulator\u200b', 'offline-simulator\u202e']:
            payload = request()
            payload['fills'][0]['evidence_class'] = 'OBSERVED_HISTORICAL'
            payload['fills'][0]['source'] = label
            with self.subTest(source=repr(label)), self.assertRaises(ValueError):
                cost_evidence_report(payload)
        for role in ('arrival', 'post_trade', 'print'):
            payload = request()
            selected = payload['prints'][0] if role == 'print' else payload['fills'][0][role]
            selected['source'] += ' '
            with self.subTest(role=role), self.assertRaises(ValueError):
                cost_evidence_report(payload)

    def test_malformed_evidence_classes_are_admission_errors(self):
        for value in ({}, [], True, None, 1):
            payload = request()
            payload['fills'][0]['evidence_class'] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                cost_evidence_report(payload)


class IntervalBenchmarkTests(unittest.TestCase):
    @staticmethod
    def payload():
        payload = request()
        payload["benchmark_source"] = payload["prints"][0]["source"]
        for fill in payload["fills"]:
            for key in ("arrival", "post_trade"):
                if key in fill:
                    fill[key]["knowledge_at"] = fill[key]["observed_at"]
        for printed in payload["prints"]:
            printed["knowledge_at"] = printed["observed_at"]
        return payload

    def test_legacy_unclocked_fixture_replays_its_published_v2_digest(self):
        result = cost_evidence_report(request())
        self.assertEqual(result["report_sha256"], "217c38920cadac53f4e120106733e265aa9388e7d3375c92fef4f3d08db96e4c")
        self.assertNotIn("interval_benchmark", result["fills"][0])

    def test_weighted_reference_and_unavailable_instruments(self):
        payload = self.payload()
        fill = payload["fills"][1]
        price = payload["prints"][0]
        opening, end = fill["arrival"]["observed_at"], fill["executed_at"]
        def trade(identity, level, quantity, stamp):
            return dict(price, print_id=identity, price=level, size=quantity, observed_at=stamp, knowledge_at=stamp,
                        instrument=fill["instrument"])
        payload["prints"] = [trade("first", "10", "3", opening), trade("last", "20", "1", end),
                             dict(trade("second-feed", "999", "1", end), source="other-tape")]
        result = cost_evidence_report(payload)
        row = result["fills"][1]["interval_benchmark"]
        self.assertEqual((row["print_count"], row["volume"], row["vwap"]), (2, 4, Decimal("12.5")))
        self.assertEqual(row["side_adjusted_bps"], (Decimal("12.5") - Decimal(fill["price"])) * 800)
        self.assertIsNone(result["fills"][0]["interval_benchmark"]["vwap"])
        payload["prints"].reverse()
        self.assertEqual(cost_evidence_report(payload)["fills"], result["fills"])
        payload["fills"][1]["source"] = price["source"].upper()
        row = cost_evidence_report(payload)["fills"][1]["interval_benchmark"]
        self.assertEqual((row["reason"], row["volume"]), ("SAME_SOURCE", None))

    def test_missing_late_and_impossible_vintages_reject(self):
        for role in ("arrival", "post_trade", "print"):
            for invalid in (None, "2026-01-01T00:00:00Z", "2026-09-30T21:00:00.000000001Z"):
                payload = self.payload()
                obj = payload["prints"][0] if role == "print" else payload["fills"][0][role]
                if invalid is None:
                    del obj["knowledge_at"]
                else:
                    obj["knowledge_at"] = invalid
                with self.subTest(role=role, invalid=invalid), self.assertRaises(ValueError):
                    cost_evidence_report(payload)
        payload = self.payload()
        payload["fills"][0]["arrival"]["knowledge_at"] = "2026-09-30T14:00:05.000000001Z"
        with self.assertRaises(ValueError):
            cost_evidence_report(payload)
        payload = self.payload()
        payload["benchmark_source"] = "ＳＹＮＴＨＥＴＩＣ"
        with self.assertRaises(ValueError):
            cost_evidence_report(payload)
