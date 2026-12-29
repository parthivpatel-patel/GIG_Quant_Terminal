"""Order-by-order market replay that asks what a passive order would have done.

The book is rebuilt from add, cancel and execute messages with exact price-time priority. At regular times one hypothetical
buy joins the best bid and one hypothetical sell joins the best ask. Each keeps its real place in the queue: everything
resting at that moment is ahead, and later arrivals are behind. An execution of an order behind it, or at a worse price,
would have reached it first, so that volume fills it.

``backend="python"`` is the reference. ``backend="native"`` runs the C++20 kernel, which must give the same integers.
"""

from __future__ import annotations

import ctypes
import math
import sysconfig
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
from scipy import stats as distributions

from gig import checks

ADD, CANCEL, EXECUTE, HIDDEN = 0, 1, 2, 3
KINDS = {"ADD": ADD, "CANCEL": CANCEL, "EXECUTE": EXECUTE}
SIDES = {"BUY": 0, "SELL": 1}
NONE = -2**63
MAX_MESSAGES = 20_000_000
MAX_PLACEMENTS = 200_000
COLUMNS = ("time", "side", "price", "ahead", "opposite", "bid_depth", "ask_depth", "bid", "ask", "arrival", "until", "end_bid", "end_ask",
           "filled", "first_fill", "complete", "still_ahead")
STATS = ("adds", "cancels", "executions", "hidden_executions", "unknown_orders", "executed_volume", "hidden_volume", "out_of_turn",
         "away_from_best", "crossed_book", "most_orders", "orders_at_end", "last_bid", "last_ask", "skipped_no_two_sided_book",
         "unfinished_at_end")
_ERRORS = {1: "unsupported replay settings", 2: "messages must be in time order", 3: "too many hypothetical orders",
           4: "sizes must be positive and sides and kinds supported", 5: "an order identity is added while still resting",
           6: "a message disagrees with the side or price of its order", 7: "a message removes more than the order has left",
           8: "the replay ran out of memory"}


@lru_cache(maxsize=1)
def _load():
    directory = Path(__file__).resolve().parents[1]/"native"
    suffix = sysconfig.get_config_var("EXT_SUFFIX") or ".so"
    path = next((directory/name for name in ("_replay.so", "_replay"+suffix) if (directory/name).is_file()), None)
    if path is None:
        return None
    library = ctypes.CDLL(str(path))
    wide, narrow, count = ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_int8), ctypes.POINTER(ctypes.c_size_t)
    library.gig_order_replay.argtypes = [ctypes.c_size_t, wide, narrow, wide, narrow, wide, wide, ctypes.c_size_t, *[ctypes.c_int64]*4,
                                         wide, ctypes.c_size_t, count, wide, count]
    library.gig_order_replay.restype = ctypes.c_int
    return library


def available() -> bool:
    try:
        return _load() is not None
    except (OSError, AttributeError):
        return False


def _refuse(code: int, row: int) -> ValueError:
    return ValueError(f"{_ERRORS.get(code, 'order replay failed')} (message {row+1})" if code not in (1, 3, 8) else _ERRORS[code])


def _native(columns: tuple[np.ndarray, ...], levels: int, first: int, every: int, horizon: int, quantity: int, capacity: int):
    library = _load()
    if library is None:
        raise RuntimeError("C++20 replay library unavailable; install a compiled wheel or run scripts/build_native.py")
    pointers = [column.ctypes.data_as(ctypes.POINTER(ctypes.c_int8 if column.dtype == np.int8 else ctypes.c_int64)) for column in columns]
    placed, stats = np.zeros((capacity, len(COLUMNS)), np.int64), np.zeros(len(STATS), np.int64)
    written, bad = ctypes.c_size_t(), ctypes.c_size_t()
    wide = ctypes.POINTER(ctypes.c_int64)
    code = library.gig_order_replay(len(columns[0]), *pointers, levels, first, every, horizon, quantity, placed.ctypes.data_as(wide), capacity,
                                    ctypes.byref(written), stats.ctypes.data_as(wide), ctypes.byref(bad))
    if code:
        raise _refuse(code, bad.value)
    return placed[:written.value], stats


def _reference(columns: tuple[np.ndarray, ...], levels: int, first: int, every: int, horizon: int, quantity: int, capacity: int):
    books: tuple[dict, dict] = ({}, {})  # price -> {arrival row: size left}, oldest first
    live: dict[int, tuple[int, int, int]] = {}
    stats, rows = dict.fromkeys(STATS, 0), []
    alive: list[list[int]] = []
    start, last = first, int(columns[0][-1])

    def best(side: int) -> int:
        return (min(books[1]) if side else max(books[0])) if books[side] else NONE

    def two_sided() -> bool:
        return bool(books[0] and books[1]) and best(0) < best(1)

    def fill(row: list[int], amount: int, at: int) -> None:
        taken = min(quantity-row[13], amount)
        if taken > 0:
            row[14] = at if row[13] == 0 else row[14]
            row[13] += taken
            row[15] = at if row[13] == quantity else NONE

    def advance(until: int, arrival: int) -> None:
        nonlocal start, alive
        while True:
            if alive and alive[0][10] <= start:
                if alive[0][10] >= until:
                    return
                for row in alive:
                    row[11], row[12] = best(0), best(1)
                rows.extend(alive)
                alive = []
                continue
            if start >= until:
                return
            if two_sided():
                if len(rows)+2 > capacity:
                    raise _refuse(3, arrival)
                bid, ask = best(0), best(1)
                top = [sum(books[0][bid].values()), sum(books[1][ask].values())]
                near = [sum(sum(books[side][price].values()) for price in sorted(books[side], reverse=side == 0)[:levels]) for side in (0, 1)]
                alive = [[start, side, (bid, ask)[side], top[side], top[1-side], *near, bid, ask, arrival, start+horizon, NONE, NONE, 0, NONE, NONE,
                          top[side]] for side in (0, 1)]
            else:
                stats["skipped_no_two_sided_book"] += 1
            start += every

    before = None
    for i, (time, kind, identity, side, price, size) in enumerate(zip(*(column.tolist() for column in columns), strict=True)):
        if before is not None and time < before:
            raise _refuse(2, i)
        before = time
        advance(time, i)
        if size <= 0 or side not in (0, 1) or kind not in (ADD, CANCEL, EXECUTE, HIDDEN):
            raise _refuse(4, i)
        if kind == HIDDEN:
            stats["hidden_executions"] += 1
            stats["hidden_volume"] += size
            continue
        worse = (lambda row, at=price: at < row[2]) if side == 0 else (lambda row, at=price: at > row[2])
        if kind == ADD:
            if identity in live:
                raise _refuse(5, i)
            live[identity] = (i, side, price)
            books[side].setdefault(price, {})[i] = size
            if alive and (price <= alive[0][2] if side else price >= alive[1][2]):
                fill(alive[1-side], size, time)
            stats["adds"] += 1
            stats["crossed_book"] += bool(books[0] and books[1]) and not two_sided()
            stats["most_orders"] = max(stats["most_orders"], len(live))
            continue
        executed = kind == EXECUTE
        stats["executions" if executed else "cancels"] += 1
        stats["executed_volume"] += size if executed else 0
        if identity not in live:
            stats["unknown_orders"] += 1
            if executed and alive and worse(alive[side]):
                fill(alive[side], size, time)
            continue
        place, own_side, own_price = live[identity]
        if (own_side, own_price) != (side, price):
            raise _refuse(6, i)
        level = books[side][price]
        if size > level[place]:
            raise _refuse(7, i)
        if executed:
            stats["away_from_best"] += best(side) != price
            stats["out_of_turn"] += next(iter(level)) != place
        if alive:
            row = alive[side]
            if price == row[2] and place < row[9]:
                row[16] -= size
            elif executed and (price == row[2] or worse(row)):
                fill(row, size, time)
        level[place] -= size
        if not level[place]:
            del level[place], live[identity]
            if not level:
                del books[side][price]
    advance(last+1, len(columns[0]))
    stats.update(unfinished_at_end=int(bool(alive)), orders_at_end=len(live), last_bid=best(0), last_ask=best(1))
    return np.array(rows, np.int64).reshape(-1, len(COLUMNS)), np.array([stats[name] for name in STATS], np.int64)


def replay(times, kinds, identities, sides, prices, sizes, *, every: int, horizon: int, quantity: int, warmup: int = 0, levels: int = 5,
           backend: str = "auto") -> tuple[np.ndarray, np.ndarray]:
    """Return the hypothetical orders (``COLUMNS``) and the book counts (``STATS``) as integers. ``auto`` uses C++ when it is built."""
    if any(np.asarray(values).dtype.kind not in "iu" for values in (times, kinds, identities, sides, prices, sizes)):
        raise ValueError("order messages must hold whole numbers")
    columns = tuple(np.ascontiguousarray(values, dtype=kind) for values, kind in
                    zip((times, kinds, identities, sides, prices, sizes), (np.int64, np.int8, np.int64, np.int8, np.int64, np.int64), strict=True))
    count = len(columns[0])
    if any(column.ndim != 1 or len(column) != count for column in columns) or not 1 <= count <= MAX_MESSAGES:
        raise ValueError(f"1 to {MAX_MESSAGES} messages with matching columns required")
    if (np.abs(columns[0]) > 2**62).any() or (np.abs(columns[4]) > 2**53).any() or (columns[5] > 2**38).any():
        raise ValueError("message times, prices or sizes exceed the supported range")
    every, horizon, quantity = (checks.integer(value, name, 1, 2**53) for value, name in ((every, "every"), (horizon, "horizon"), (quantity, "quantity")))
    warmup, levels = checks.integer(warmup, "warmup", 0, 2**53), checks.integer(levels, "levels", 1, 100)
    if horizon > every:
        raise ValueError("horizon cannot exceed the time between orders, so that no two orders on one side overlap")
    span = int(columns[0][-1])-int(columns[0][0])
    capacity = 2*(max(0, span-warmup)//every+1)
    if capacity > MAX_PLACEMENTS:
        raise ValueError("too many hypothetical orders for the record; leave more time between them")
    if backend not in ("auto", "python", "native"):
        raise ValueError("backend must be auto, python or native")
    run = _native if backend == "native" or backend == "auto" and available() else _reference
    return run(columns, levels, int(columns[0][0])+warmup, every, horizon, quantity, capacity)


def read_lobster(path: str | Path, *, tick: int = 100) -> tuple[np.ndarray, ...]:
    """Columns of a LOBSTER message file: seconds, type, order id, size, price in 1/10000 and direction of the resting order.

    Cross trades and trading halts are left out. Times become nanoseconds after midnight and prices become ticks.
    """
    import pandas as pd

    tick = checks.integer(tick, "tick", 1, 10**9)
    frame = pd.read_csv(path, header=None, usecols=range(6), nrows=MAX_MESSAGES+1,
                        dtype={0: np.float64, **dict.fromkeys(range(1, 6), np.int64)})
    if len(frame) > MAX_MESSAGES:
        raise ValueError(f"at most {MAX_MESSAGES} messages are supported")
    seconds, kind, identity, size, price, direction = (frame[k].to_numpy() for k in range(6))
    if not np.isfinite(seconds).all() or (seconds < 0).any() or (seconds > 172_800).any():
        raise ValueError("message times must be seconds after midnight")
    if not np.isin(kind, range(1, 8)).all():
        raise ValueError("unsupported message type")
    kept = kind <= 5
    if not np.isin(direction[kept], (-1, 1)).all():
        raise ValueError("message direction must be 1 or -1")
    if (price[kept & (kind != 5)] % tick).any():
        raise ValueError("a displayed price is not a whole number of ticks")
    return (np.rint(seconds[kept]*1e9).astype(np.int64), np.array([0, ADD, CANCEL, CANCEL, EXECUTE, HIDDEN], np.int8)[kind[kept]], identity[kept],
            (direction[kept] == -1).astype(np.int8), price[kept]//tick, size[kept])


def _share(hits: int, count: int) -> dict[str, Any]:
    """A share with its 95% Wilson interval."""
    if not count:
        return {"fill_rate": None, "low": None, "high": None}
    z = NormalDist().inv_cdf(.975)
    share, scale = hits/count, 1+z*z/count
    middle, half = (share+z*z/(2*count))/scale, z*math.sqrt(share*(1-share)/count+z*z/(4*count*count))/scale
    return {"fill_rate": share, "low": max(0., middle-half) if hits else 0., "high": min(1., middle+half) if hits < count else 1.}


def _groups(value: np.ndarray, labels: tuple[str, ...], edges: list[float], full: np.ndarray, drift: np.ndarray) -> list[dict[str, Any]]:
    where = np.searchsorted(edges, value, side="left")
    return [{"group": label, "orders": int((where == k).sum()), **_share(int(full[where == k].sum()), int((where == k).sum())),
             "move_after_fill": float(drift[(where == k) & full].mean()) if (full & (where == k)).any() else None} for k, label in enumerate(labels)]


def passive_outcomes(placed: np.ndarray, stats: np.ndarray, quantity: int) -> dict[str, Any]:
    """Compare joining the queue, then crossing for what is left, with crossing at once. Prices are in ticks."""
    counts = {name: None if value == NONE else int(value) for name, value in zip(STATS, stats, strict=True)}
    column = {name: placed[:, k] for k, name in enumerate(COLUMNS)}
    known = (column["end_bid"] != NONE) & (column["end_ask"] != NONE) if len(placed) else np.zeros(0, bool)
    known = np.repeat(known[::2] & known[1::2], 2)
    column = {name: values[known] for name, values in column.items()}
    orders = len(column["time"])
    report = {"orders": orders, "decision_times": orders//2, "orders_without_a_closing_quote": int((~known).sum()), "book": counts,
              "book_state": "INCOMPLETE" if counts["unknown_orders"] else "COMPLETE", "trading_approved": False}
    if orders < 40:
        return {**report, "verdict": "TOO_FEW_ORDERS", "reason": "At least 20 decision times with a two-sided book are needed.", "by_queue": [], "by_pressure": []}
    sign, middle = np.where(column["side"] == 0, 1., -1.), (column["bid"]+column["ask"])/2
    share, full = column["filled"]/quantity, column["filled"] == quantity
    far, end_far = (np.where(column["side"] == 0, column[a], column[b]) for a, b in (("ask", "bid"), ("end_ask", "end_bid")))
    passive = sign*(share*column["price"]+(1-share)*end_far-middle)
    crossing = sign*(far-middle)
    drift = sign*((column["end_bid"]+column["end_ask"])/2-column["price"])
    saving = (crossing-passive).reshape(-1, 2).mean(axis=1)
    count, mean = len(saving), float(saving.mean())
    half = float(distributions.t.ppf(.975, count-1)*saving.std(ddof=1)/math.sqrt(count))
    verdict = "WAITING_COST_LESS" if mean-half > 0 else "CROSSING_COST_LESS" if mean+half < 0 else "NO_CLEAR_DIFFERENCE"
    cuts = [float(value) for value in np.quantile(column["ahead"], [.25, .5, .75])]
    pressure = np.where(column["side"] == 0, 1, -1)*(column["bid_depth"]-column["ask_depth"])/(column["bid_depth"]+column["ask_depth"])
    waits = (column["complete"]-column["time"])[full]
    return {**report, "verdict": verdict,
            "reason": {"WAITING_COST_LESS": "Joining the queue and crossing later for the rest cost less than crossing at once.",
                       "CROSSING_COST_LESS": "Crossing at once cost less than joining the queue and crossing later for the rest.",
                       "NO_CLEAR_DIFFERENCE": "The record does not separate waiting from crossing at once."}[verdict],
            "saving_ticks": mean, "saving_low": mean-half, "saving_high": mean+half, "waiting_cost_ticks": float(passive.mean()),
            "crossing_cost_ticks": float(crossing.mean()), **_share(int(full.sum()), orders), "average_share_filled": float(share.mean()),
            "typical_wait": float(np.median(waits)) if len(waits) else None,
            "move_after_fill": float(drift[full].mean()) if full.any() else None,
            "move_when_not_filled": float(drift[~full].mean()) if (~full).any() else None,
            "by_queue": _groups(column["ahead"], ("Shortest queue", "Shorter", "Longer", "Longest queue"), cuts, full, drift),
            "by_pressure": _groups(pressure, ("Book leans against", "Balanced", "Book leans with"), [-1/3, 1/3], full, drift)}


def order_replay(messages, *, every, horizon, quantity, warmup=0, levels=5) -> dict[str, Any]:
    """Replay ``[time, "ADD", id, "BUY" or "SELL", price, size]`` and ``[time, "CANCEL" or "EXECUTE", id, size]`` rows."""
    if not isinstance(messages, list) or not 2 <= len(messages) <= 50_000:
        raise ValueError("2 to 50000 order messages required")
    rows: list[tuple[int, ...]] = []
    known: dict[int, tuple[int, int]] = {}
    for number, message in enumerate(messages, 1):
        kind = message[1] if isinstance(message, list) and len(message) in (4, 6) else None
        if kind not in KINDS or (kind == "ADD") != (len(message) == 6):
            raise ValueError(f"message {number} is not a supported add, cancel or execute row")
        time, identity = (checks.integer(message[k], name, 0, 2**53) for k, name in ((0, "time"), (2, "order identity")))
        size = checks.integer(message[-1], "size", 1, 2**38)
        if kind == "ADD":
            if message[3] not in SIDES:
                raise ValueError(f"message {number} needs a BUY or SELL side")
            known[identity] = SIDES[message[3]], checks.integer(message[4], "price", 1, 2**53)
        elif identity not in known:
            raise ValueError(f"message {number} names an order that was never added")
        rows.append((time, KINDS[kind], identity, *known[identity], size))
    quantity = checks.integer(quantity, "quantity", 1, 2**38)
    placed, stats = replay(*zip(*rows, strict=True), every=every, horizon=horizon, quantity=quantity, warmup=warmup, levels=levels)
    if stats[STATS.index("unknown_orders")]:
        raise ValueError("a message names an order that no longer rests")
    return {"messages": len(rows), **passive_outcomes(placed, stats, quantity)}
