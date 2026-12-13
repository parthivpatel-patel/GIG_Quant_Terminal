"""Research target turnover. No fills or executed liquidity are inferred."""
from decimal import ROUND_DOWN, Decimal, localcontext
from fractions import Fraction

REBALANCE_POLICY = "SUBSET_OF_SCREENED_LOTS_V1"
POLICY = "MANDATORY_REDUCTIONS_FIRST_V1"


def _signed(rows: list[dict]) -> dict[str, Fraction]:
    return {r["instrument_id"]: Fraction(r["target_notional"]) * (1 if r["side"] == "buy" else -1)
            for r in rows}


def _distance(a: dict[str, Fraction], b: dict[str, Fraction]) -> Fraction:
    return sum((abs(a.get(k, Fraction()) - b.get(k, Fraction())) for k in a.keys() | b.keys()), Fraction())


def constrain_targets(rows: list[dict], previous: list[dict], nav: Decimal, lot: int,
                      cap: Decimal | None) -> tuple[list[dict], Decimal, bool] | None:
    """Spend on required exits and cuts first. Only scale remaining additions.

    Each new signed target lies between zero and its screened, capped proposal.
    A prior holding never supplies eligibility, a price or a new risk limit.
    """
    prior, wanted = _signed(previous), _signed(rows)
    distance = _distance(prior, wanted)
    denominator = 2 * Fraction(nav)
    if cap is None or distance <= Fraction(cap) * denominator:
        ratio = distance / denominator
        return rows, Decimal(ratio.numerator) / Decimal(ratio.denominator), False
    budget = Fraction(cap) * denominator
    anchor = {k: (min(abs(prior[k]), abs(v)) * (1 if v > 0 else -1)
                  if k in prior and v * prior[k] > 0 else Fraction())
              for k, v in wanted.items()}
    mandatory = _distance(prior, anchor)
    if mandatory > budget:
        return None
    share = (budget - mandatory) / (distance - mandatory)
    result = []
    for row in rows:
        key = row["instrument_id"]
        value = abs(anchor[key] + share * (wanted[key] - anchor[key]))
        with localcontext() as ctx:
            ctx.rounding = ROUND_DOWN
            ctx.prec = 38
            amount = Decimal(value.numerator) / Decimal(value.denominator)
        units = int(Fraction(amount) / Fraction(row["reference_price"]) / lot) * lot
        if units:
            result.append({**row, "quantity": str(units), "target_notional": str(amount),
                           "turnover_blended": True})
    # Dropping a sub-lot holding can force additional liquidation.
    used = _distance(prior, _signed(result))
    if not result or used > budget:
        return None
    ratio = used / denominator
    return result, Decimal(ratio.numerator) / Decimal(ratio.denominator), True


def allocation_eligible(size: dict) -> bool:
    """Keep older blends replayable without authorizing a new simulation."""
    request = size["request"]
    if request.get("materialized_from") and request.get("source_guard") != REBALANCE_POLICY:
        return False
    return not request.get("size_turnover_cap_applied") or request.get("turnover_policy") == POLICY
