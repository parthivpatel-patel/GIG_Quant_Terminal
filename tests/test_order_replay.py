"""The order replay against a matching engine, its own reference and hand-worked books."""
from __future__ import annotations

import contextlib
import io
import json
import random
import tempfile
import unittest
from pathlib import Path

import numpy as np

from gig.cli import main
from gig.microstructure import order_replay as engine
from gig.microstructure.order_flow import authored_flow, match


def columns(messages):
    known, rows = {}, []
    for message in messages:
        if message[1] == "ADD":
            known[message[2]] = engine.SIDES[message[3]], message[4]
        rows.append((message[0], engine.KINDS[message[1]], message[2], *known[message[2]], message[-1]))
    return [np.array(column) for column in zip(*rows, strict=True)]


def one(messages, *, at, horizon=100, quantity=10, backend="python"):
    placed, stats = engine.replay(*columns(messages), every=10**12, horizon=horizon, quantity=quantity, warmup=at-messages[0][0], backend=backend)
    return [dict(zip(engine.COLUMNS, row.tolist(), strict=True)) for row in placed], dict(zip(engine.STATS, stats.tolist(), strict=True))


OPENING = [[0, "ADD", 1, "BUY", 100, 30], [0, "ADD", 2, "BUY", 99, 50], [0, "ADD", 3, "SELL", 102, 40]]


class HandWorkedTests(unittest.TestCase):
    def check(self, later, **expected):
        for backend in ("python", "native") if engine.available() else ("python",):
            with self.subTest(backend=backend):
                (buy, sell), _ = one([*OPENING, *later, [500, "ADD", 99, "BUY", 90, 1]], at=5, backend=backend)
                self.assertEqual((buy["price"], sell["price"], sell["ahead"], buy["bid_depth"]), (100, 102, 40, 80))
                self.assertEqual({key: buy[key] for key in expected}, expected)

    def test_an_order_ahead_must_go_first_and_a_later_one_is_behind(self):
        self.check([[6, "ADD", 4, "BUY", 100, 20], [7, "EXECUTE", 1, 30], [8, "EXECUTE", 4, 6]], ahead=30, still_ahead=0, filled=6, first_fill=8,
                   complete=engine.NONE)
        self.check([[6, "ADD", 4, "BUY", 100, 20], [7, "CANCEL", 4, 20]], filled=0, still_ahead=30)
        self.check([[6, "CANCEL", 1, 25]], filled=0, still_ahead=5)

    def test_volume_through_the_price_fills_it(self):
        self.check([[6, "EXECUTE", 1, 30], [7, "EXECUTE", 2, 12]], filled=10, first_fill=7, complete=7)
        self.check([[6, "CANCEL", 1, 30], [7, "ADD", 5, "SELL", 100, 4]], filled=4, first_fill=7)
        self.check([[6, "CANCEL", 1, 30], [7, "ADD", 5, "SELL", 101, 4]], filled=0)

    def test_a_message_at_the_end_counts_and_one_after_it_does_not(self):
        self.check([[105, "EXECUTE", 1, 30], [105, "EXECUTE", 2, 1]], filled=1)
        self.check([[105, "EXECUTE", 1, 30], [106, "EXECUTE", 2, 1]], filled=0, end_bid=99)

    def test_orders_from_before_the_record_are_counted_and_only_trades_through_the_price_fill(self):
        rows = columns([*OPENING, [500, "ADD", 9, "BUY", 90, 1]])
        for price, filled in ((100, 0), (99, 7)):
            data = [np.insert(column, 3, value) for column, value in zip(rows, (6, engine.EXECUTE, 777, 0, price, 7), strict=True)]
            for backend in ("python", "native") if engine.available() else ("python",):
                placed, stats = engine.replay(*data, every=1000, horizon=100, quantity=10, warmup=5, backend=backend)
                self.assertEqual((placed[0, engine.COLUMNS.index("filled")], stats[engine.STATS.index("unknown_orders")]), (filled, 1))

    def test_broken_records_are_refused_alike(self):
        broken = {"order identity": [[6, "ADD", 1, "BUY", 100, 1]], "more than": [[6, "EXECUTE", 1, 31]], "time order": [[6, "CANCEL", 1, 1], [5, "CANCEL", 1, 1]]}
        for reason, later in broken.items():
            for backend in ("python", "native") if engine.available() else ("python",):
                with self.subTest(reason=reason, backend=backend), self.assertRaisesRegex(ValueError, reason):
                    engine.replay(*columns([*OPENING, *later]), every=10, horizon=10, quantity=1, backend=backend)
        with self.assertRaisesRegex(ValueError, "whole numbers"):
            engine.replay([0.5], [0], [1], [0], [1], [1], every=10, horizon=10, quantity=1)
        with self.assertRaisesRegex(ValueError, "never added"):
            engine.order_replay([OPENING[0], [1, "CANCEL", 8, 1]], every=10, horizon=10, quantity=1)
        with self.assertRaisesRegex(ValueError, "no longer rests"):
            engine.order_replay([OPENING[0], [1, "CANCEL", 1, 30], [2, "CANCEL", 1, 1]], every=10, horizon=10, quantity=1)


class MatchingEngineTests(unittest.TestCase):
    def test_predicted_fills_equal_the_fills_of_a_real_order_in_the_same_flow(self):
        compared = filled = 0
        for seed in range(12):
            flow = authored_flow(1500, seed=seed)
            messages, none = match(flow)
            self.assertEqual(none, [])
            draw = random.Random(seed)
            for place in sorted(draw.sample(range(200, 1300), 6)):
                start, horizon, quantity = flow[place][0]-1, 150_000, draw.randrange(1, 15)*100
                placed, _ = one(messages, at=start, horizon=horizon, quantity=quantity)
                for row in placed:
                    _, fills = match(flow, extra=(place, row["side"], row["price"], quantity))
                    fills = [(time, size) for time, size in fills if time <= start+horizon]
                    self.assertEqual(row["filled"], sum(size for _, size in fills))
                    self.assertEqual(row["first_fill"], fills[0][0] if fills else engine.NONE)
                    compared, filled = compared+1, filled+bool(fills)
        self.assertEqual(compared, 144)
        self.assertGreater(filled, 40)

    @unittest.skipUnless(engine.available(), "C++20 replay kernel is not built")
    def test_the_kernel_equals_the_reference_exactly(self):
        for seed in range(8):
            data = columns(match(authored_flow(4000, seed=seed, tick_move=.02*(seed+1)))[0])
            if seed % 2:
                data = [column[150:] for column in data]
            for every, horizon, quantity, levels in ((20_000, 20_000, 300, 1), (7_001, 3_000, 1, 5), (50_000, 49_999, 5_000, 100)):
                settings = {"every": every, "horizon": horizon, "quantity": quantity, "levels": levels, "warmup": seed*100}
                expected, actual = (engine.replay(*data, **settings, backend=backend) for backend in ("python", "native"))
                for a, b in zip(expected, actual, strict=True):
                    np.testing.assert_array_equal(a, b)
                self.assertGreater(len(expected[0]), 40)
                self.assertEqual(bool(expected[1][engine.STATS.index("unknown_orders")]), bool(seed % 2))


class OutcomeTests(unittest.TestCase):
    def test_a_market_that_never_moves_rewards_waiting_and_one_that_runs_away_does_not(self):
        def market(step):
            messages, identity, resting = [], 0, []
            for k in range(60):
                time, bid = k*1000, 1000+step*k
                messages += [[time, "CANCEL", number, size] for number, size in resting]
                resting = []
                for side, price in (("BUY", bid), ("SELL", bid+2)):
                    identity += 1
                    messages.append([time, "ADD", identity, side, price, 100])
                    resting.append((identity, 100))
                if not step:
                    for number, side, price in ((identity-1, "BUY", bid), (identity, "SELL", bid+2)):
                        messages += [[time+500, "EXECUTE", number, 100], [time+500, "ADD", number+10_000, side, price, 100],
                                     [time+501, "EXECUTE", number+10_000, 50]]
                    resting = [(identity-1+10_000, 50), (identity+10_000, 50)]
            return sorted(messages, key=lambda message: message[0])
        calm = engine.order_replay(market(0), every=1000, horizon=900, quantity=50, warmup=1)
        self.assertEqual((calm["verdict"], calm["fill_rate"], calm["saving_ticks"], calm["typical_wait"]), ("WAITING_COST_LESS", 1., 2., 500.))
        running = engine.order_replay(market(5), every=1000, horizon=1000, quantity=50, warmup=1)
        self.assertEqual(running["verdict"], "CROSSING_COST_LESS")
        self.assertLess(running["fill_rate"], .6)
        self.assertLess(running["move_after_fill"], 0)

    def test_too_little_evidence_gives_no_verdict(self):
        messages, _ = match(authored_flow(300, seed=1))
        found = engine.order_replay(messages, every=40_000, horizon=20_000, quantity=100)
        self.assertEqual((found["verdict"], found["by_queue"]), ("TOO_FEW_ORDERS", []))


class FileTests(unittest.TestCase):
    def test_a_lobster_file_gives_the_same_answer_as_the_messages_it_came_from(self):
        messages, _ = match(authored_flow(900, seed=2))
        times, kinds, identities, sides, prices, sizes = columns(messages)
        lines = [f"{34200+t/1e6:.9f},{(1, 3, 4)[k]},{i},{q},{p*100},{-1 if s else 1}" for t, k, i, s, p, q in
                 zip(times, kinds, identities, sides, prices, sizes, strict=True)]
        lines[200:200] = [lines[199].split(",")[0]+tail for tail in (",7,0,0,-1,-1", ",5,0,50,999950,1")]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"messages.csv"
            path.write_text("\n".join(lines)+"\n")
            read = engine.read_lobster(path)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(["replay-orders", str(path), "--every-ms", "20", "--horizon-ms", "10", "--warmup-ms", "150"])
            path.write_text(lines[0].replace("00,", "50,"))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["replay-orders", str(path)]), 1)
        found = json.loads(output.getvalue())
        placed, stats = engine.replay(times, kinds, identities, sides, prices, sizes, every=20_000, horizon=10_000, quantity=100, warmup=150_000)
        expected = engine.passive_outcomes(placed, stats, 100)
        self.assertEqual((code, len(read[0])), (0, len(messages)+1))
        self.assertEqual((found["book"].pop("hidden_executions"), found["book"].pop("hidden_volume")), (1, 50))
        self.assertGreater(found["orders"], 40)
        for key in ("verdict", "saving_ticks", "fill_rate", "by_queue", "by_pressure"):
            self.assertEqual(found[key], expected[key])


if __name__ == "__main__":
    unittest.main()
