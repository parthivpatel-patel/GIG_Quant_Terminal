"""Online model weighting, adaptive intervals and offline policy evaluation.

Every sequential output at step ``t`` uses outcomes strictly before ``t``.
Results describe the supplied history; they promote nothing.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import norm

from gig import checks

MAX_STEPS, MAX_MODELS = 5000, 32


def online_weights(losses, loss_bound, *, switch_rate=0., learning_rate=None, max_weight=1.) -> dict:
    """Exponentially weighted model averaging with optional switching between best models.

    Losses lie in ``[0, loss_bound]``, a bound fixed before the data were seen.
    The default learning rate minimizes the worst-case regret bound for a known
    number of steps. ``switch_rate`` shares weight so a model can recover.
    """
    loss = checks.array(losses, "losses", dimensions=2, maximum=MAX_STEPS*MAX_MODELS)
    steps, models = loss.shape
    if models < 2 or models > MAX_MODELS or steps > MAX_STEPS:
        raise ValueError("losses needs 1 to 5000 steps for 2 to 32 models")
    bound = checks.number(loss_bound, "loss_bound", positive=True, high=1e12)
    if loss.min() < 0 or loss.max() > bound:
        raise ValueError("every loss must lie between zero and loss_bound")
    switch = checks.number(switch_rate, "switch_rate", low=0., high=.5)
    cap = checks.number(max_weight, "max_weight", positive=True, high=1.)
    if cap*models < 1:
        raise ValueError("max_weight must allow the weights to sum to one")
    rate = (math.sqrt(8*math.log(models)/steps) if learning_rate is None
            else checks.number(learning_rate, "learning_rate", positive=True, high=100.))
    scaled = loss/bound
    log_weight, path = np.zeros(models), np.empty((steps+1, models))

    def normal(values: np.ndarray) -> np.ndarray:
        weight = np.exp(values-values.max())
        return weight/weight.sum()

    def capped(weight: np.ndarray) -> np.ndarray:
        fixed = np.zeros(models, dtype=bool)
        result = weight.copy()
        while (result > cap+1e-15).any():
            fixed |= result > cap
            free, spare = float(weight[~fixed].sum()), 1-cap*int(fixed.sum())
            rest = weight*spare/free if free > 0 else np.full(models, spare/max(models-int(fixed.sum()), 1))
            result = np.asarray(np.where(fixed, cap, rest))
        return result

    for t in range(steps+1):
        weight = normal(log_weight)
        path[t] = capped(weight)
        if t < steps:
            updated = normal(log_weight-rate*scaled[t])
            shared = (1-switch)*updated+switch*(1-updated)/(models-1)
            log_weight = np.log(np.maximum(shared, 1e-300))
    combined = np.einsum("ij,ij->i", path[:-1], loss)
    totals = loss.sum(axis=0)
    best = int(totals.argmin())
    guarantee = None
    if not switch and cap == 1:
        guarantee = bound*(math.log(models)/rate+rate*steps/8)
    recent = max(1, min(steps, 20))
    return {"method": "EXPONENTIAL_WEIGHTS_FIXED_SHARE", "steps": steps, "models": models, "learning_rate": rate,
            "switch_rate": switch, "weights": path[-1].tolist(), "weight_path": path[:: max(1, steps//100)].tolist(),
            "cumulative_loss": float(combined.sum()), "equal_weight_loss": float(loss.mean(axis=1).sum()),
            "best_model": best, "best_model_loss": float(totals[best]), "model_losses": totals.tolist(),
            "regret": float(combined.sum()-totals[best]), "regret_bound": guarantee,
            "improvement_over_equal": float(loss.mean(axis=1).sum()-combined.sum()),
            "effective_models": float(1/np.sum(path[-1]**2)), "recent_loss": float(combined[-recent:].mean()),
            "timing": "WEIGHTS_USE_LOSSES_STRICTLY_BEFORE_EACH_STEP",
            "assumption_limits": "BOUND_IS_ON_AVERAGED_LOSS_NOT_RETURNS_OUTCOMES_ASSUMED_KNOWN_BEFORE_NEXT_STEP",
            "classification": "MODEL_ESTIMATE"}


def adaptive_intervals(predictions, outcomes, *, coverage=.9, window=100, step_size=.01) -> dict:
    """Sequential prediction intervals whose miss rate is steered to a target.

    The interval at step ``t`` is a quantile of the previous ``window`` absolute
    errors at an adaptive level, following Gibbs and Candes (2021). A plain
    rolling interval on the same errors is reported beside it.
    """
    forecast = checks.array(predictions, "predictions", dimensions=1, maximum=MAX_STEPS, minimum=40)
    actual = checks.array(outcomes, "outcomes", dimensions=1, maximum=MAX_STEPS, minimum=40)
    if actual.shape != forecast.shape:
        raise ValueError("predictions and outcomes must match")
    goal = checks.number(coverage, "coverage", low=.5, high=.99)
    width = checks.integer(window, "window", 20, 1000)
    gamma = checks.number(step_size, "step_size", low=0., high=1.)
    if len(actual) < width+20:
        raise ValueError("at least twenty outcomes must follow the first window")
    error = np.abs(actual-forecast)
    miss, level = 1-goal, 1-goal
    radii, plain, missed = [], [], []

    def radius(past: np.ndarray, alpha: float) -> float:
        rank = math.ceil((len(past)+1)*(1-alpha))
        # A rank past the sample would need an infinite interval; the largest error is reported instead.
        return 0. if rank < 1 else float(np.sort(past)[min(rank, len(past))-1])

    saturated = 0
    for t in range(width, len(actual)):
        past = error[t-width:t]
        saturated += math.ceil((width+1)*(1-level)) > width
        radii.append(radius(past, level))
        plain.append(radius(past, miss))
        out = error[t] > radii[-1]
        missed.append(out)
        level += gamma*(miss-float(out))
    adaptive, fixed = np.array(radii), np.array(plain)
    after = error[width:]
    last = error[-width:]
    n = len(after)
    return {"method": "ADAPTIVE_CONFORMAL_INTERVALS", "target_coverage": goal, "evaluated": n, "window": width,
            "coverage": float(1-np.mean(missed)), "rolling_coverage": float(np.mean(after <= fixed)),
            "coverage_standard_error": math.sqrt(goal*(1-goal)/n), "mean_radius": float(adaptive.mean()),
            "rolling_mean_radius": float(fixed.mean()), "next_radius": radius(last, level), "next_level": level,
            "worst_block_coverage": float(min(1-np.mean(block) for block in np.array_split(np.array(missed), max(1, n//50)))),
            "truncated_intervals": int(saturated),
            "timing": "EACH_INTERVAL_USES_ERRORS_STRICTLY_BEFORE_ITS_OUTCOME",
            "assumption_limits": "LONG_RUN_AVERAGE_COVERAGE_ONLY_NOT_CONDITIONAL_SYMMETRIC_INTERVALS",
            "classification": "MODEL_ESTIMATE"}


def policy_evaluation(rewards, logging_probabilities, target_probabilities, *, action_values=None, logged_action_values=None,
                      confidence=.95, max_importance=None) -> dict:
    """Estimate a target policy's mean reward from another policy's logged decisions.

    Probabilities are those each policy gave the action actually taken.
    ``action_values`` is a reward model's expected value under the target policy
    and ``logged_action_values`` its value for the logged action; together they
    give the doubly robust estimate.
    """
    reward = checks.array(rewards, "rewards", dimensions=1, maximum=20000, minimum=30)
    logged = checks.array(logging_probabilities, "logging_probabilities", dimensions=1, maximum=20000)
    target = checks.array(target_probabilities, "target_probabilities", dimensions=1, maximum=20000)
    if not reward.shape == logged.shape == target.shape:
        raise ValueError("rewards and probabilities must match one to one")
    if logged.min() <= 0 or logged.max() > 1 or target.min() < 0 or target.max() > 1:
        raise ValueError("logged actions need positive logging probability and probabilities at most one")
    level = checks.confidence(confidence)
    weight = target/logged
    clipped = 0
    if max_importance is not None:
        limit = checks.number(max_importance, "max_importance", low=1., high=1e6)
        clipped = int((weight > limit).sum())
        weight = np.minimum(weight, limit)
    if not weight.any():
        raise ValueError("the target policy never takes a logged action")
    n, z = len(reward), float(norm.ppf(.5+level/2))

    def summary(value: float, influence: np.ndarray) -> dict:
        error = float(influence.std(ddof=1)/math.sqrt(n))
        return {"value": value, "standard_error": error, "interval": [value-z*error, value+z*error]}

    plain = weight*reward
    ratio = float(plain.sum()/weight.sum())
    result = {"importance": summary(float(plain.mean()), plain),
              "self_normalized": summary(ratio, weight*(reward-ratio)/weight.mean())}
    if (action_values is None) != (logged_action_values is None):
        raise ValueError("supply both action_values and logged_action_values, or neither")
    if action_values is not None:
        expected = checks.array(action_values, "action_values", dimensions=1, maximum=20000)
        chosen = checks.array(logged_action_values, "logged_action_values", dimensions=1, maximum=20000)
        if not expected.shape == chosen.shape == reward.shape:
            raise ValueError("model values must match the rewards")
        terms = expected+weight*(reward-chosen)
        result["doubly_robust"] = summary(float(terms.mean()), terms)
    effective = float(weight.sum()**2/(weight @ weight))
    primary = result.get("doubly_robust", result["self_normalized"])
    logging_mean = summary(float(reward.mean()), reward)
    return {"method": "OFF_POLICY_EVALUATION", "decisions": n, "estimates": result, "value": primary["value"],
            "standard_error": primary["standard_error"], "logging_policy_value": logging_mean["value"],
            "difference_from_logging": primary["value"]-logging_mean["value"], "effective_sample_size": effective,
            "largest_importance": float(weight.max()), "mean_importance": float(weight.mean()), "clipped_decisions": clipped,
            "overlap_state": "ADEQUATE" if effective >= max(30., .1*n) else "WEAK",
            "confidence": level, "promotion_state": "NOT_ELIGIBLE_OFFLINE_ESTIMATE_ONLY",
            "assumption_limits": "INDEPENDENT_DECISIONS_KNOWN_LOGGING_PROBABILITIES_NO_UNLOGGED_ACTIONS",
            "classification": "MODEL_ESTIMATE"}
