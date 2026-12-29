"""Authored order flow and a small matching engine, for examples, benchmarks and checking the replay. Never market data."""
from __future__ import annotations

import math
import random
from bisect import bisect_left, insort
from typing import Any


def authored_flow(count: int, *, seed: int = 0, tick_move: float = .04) -> list[tuple]:
    """Order instructions that depend on a drifting reference price only, so adding an order never changes what arrives next."""
    draw, reference, time = random.Random(seed), 10_000., 0
    flow: list[tuple] = []
    for identity in range(1, count+1):
        time += 1+int(-math.log(1-draw.random())*2000)
        reference += tick_move*(1 if draw.random() < .5 else -1)
        kind, side = draw.random(), draw.randrange(2)
        if identity <= 60 or kind < .52:
            offset = 1+int(-math.log(1-draw.random())*2.5)
            flow.append((time, "LIMIT", identity, side, round(reference)+(offset if side else -offset), draw.randrange(1, 9)*100))
        elif kind < .9:
            flow.append((time, "CANCEL", identity-1-int(draw.random()**2*min(identity-1, 160))))
        else:
            flow.append((time, "MARKET", side, draw.randrange(1, 13)*100))
    return flow


def match(flow: list[tuple], *, extra: tuple[int, int, int, int] | None = None) -> tuple[list[list[Any]], list[tuple[int, int]]]:
    """Run instructions through price-time priority and return the public messages.

    ``extra`` is ``(before instruction, side, price, size)``: one more resting order. Its fills come back separately and it
    never appears in the messages.
    """
    books: tuple[dict[int, list[list[int]]], dict[int, list[list[int]]]] = ({}, {})
    prices: tuple[list[int], list[int]] = ([], [])
    resting: dict[int, tuple[int, int, list[int]]] = {}
    messages: list[list[Any]] = []
    fills: list[tuple[int, int]] = []

    def rest(identity: int, side: int, price: int, size: int) -> None:
        if price not in books[side]:
            books[side][price] = []
            insort(prices[side], price)
        order = [identity, size]
        books[side][price].append(order)
        resting[identity] = side, price, order

    def remove(side: int, price: int, order: list[int]) -> None:
        books[side][price].remove(order)
        del resting[order[0]]
        if not books[side][price]:
            del books[side][price]
            prices[side].pop(bisect_left(prices[side], price))

    def take(time: int, side: int, size: int, limit: int | None) -> int:
        """Trade against the resting ``side``."""
        while size and prices[side]:
            price = prices[side][0 if side else -1]
            if limit is not None and (price > limit if side else price < limit):
                break
            order = books[side][price][0]
            traded = min(size, order[1])
            if order[0]:
                messages.append([time, "EXECUTE", order[0], traded])
            else:
                fills.append((time, traded))
            order[1] -= traded
            size -= traded
            if not order[1]:
                remove(side, price, order)
        return size

    for place, (time, kind, *rest_of) in enumerate(flow):
        if extra is not None and place == extra[0]:
            rest(0, *extra[1:])
        if kind == "LIMIT":
            identity, side, price, size = rest_of
            left = take(time, 1-side, size, price)
            if left:
                rest(identity, side, price, left)
                messages.append([time, "ADD", identity, ("BUY", "SELL")[side], price, left])
        elif kind == "MARKET":
            take(time, 1-rest_of[0], rest_of[1], None)
        elif rest_of[0] in resting:
            side, price, order = resting[rest_of[0]]
            messages.append([time, "CANCEL", order[0], order[1]])
            remove(side, price, order)
    return messages, fills
