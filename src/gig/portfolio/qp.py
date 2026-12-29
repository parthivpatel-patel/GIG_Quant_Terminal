"""Dense primal-dual interior-point solver for bounded convex quadratic programs.

Minimize ``x'Px/2 + q'x`` subject to ``Ax = b`` and ``Gx <= h``. A point is
returned only when primal feasibility, stationarity and the complementarity
gap all pass; otherwise the function raises and states whether the constraints
themselves are infeasible.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
from scipy.linalg import LinAlgError, LinAlgWarning, lu_factor, lu_solve
from scipy.optimize import linprog

MAX_VARIABLES = 1024
FEASIBILITY = 1e-8
OPTIMALITY = 1e-8


@dataclass(frozen=True)
class Solution:
    x: np.ndarray
    objective: float
    equality_multipliers: np.ndarray
    inequality_multipliers: np.ndarray
    duality_gap: float
    stationarity: float


def _step(value: np.ndarray, change: np.ndarray) -> float:
    falling = change < 0
    return min(1., float((-value[falling]/change[falling]).min())) if falling.any() else 1.


def solve(p: np.ndarray, q: np.ndarray, a: np.ndarray, b: np.ndarray, g: np.ndarray, h: np.ndarray) -> Solution:
    n, equal, unequal = len(q), len(b), len(h)
    if n > MAX_VARIABLES or not unequal:
        raise ValueError("the program exceeds its variable limit or has no inequality")
    if not all(np.isfinite(part).all() for part in (p, q, a, b, g, h)):
        raise ValueError("the program must be finite")
    scale = max(float(np.abs(p).max()), float(np.abs(q).max()), 1e-300)
    cost, slope = p/scale, q/scale
    x, y = np.zeros(n), np.zeros(equal)
    slack = np.maximum(h-g @ x, 1.)
    dual = np.ones(unequal)
    system = np.zeros((n+equal, n+equal))
    bound = 1+max(float(np.abs(b).max()) if equal else 0., float(np.abs(h).max()))
    for _ in range(100):
        stationary = cost @ x+slope+a.T @ y+g.T @ dual
        primal = a @ x-b
        inside = g @ x+slack-h
        gap = float(slack @ dual)
        infeasible = max(float(np.abs(primal).max()) if equal else 0., float(np.abs(inside).max()))
        size = 1+abs(float(.5*x @ cost @ x+slope @ x))
        if infeasible <= .1*FEASIBILITY*bound and np.abs(stationary).max() <= .1*OPTIMALITY and gap <= .1*OPTIMALITY*size:
            break
        weight = dual/slack
        system[:n, :n] = cost+(g.T*weight) @ g
        system[:n, :n][np.diag_indices(n)] += 1e-13
        system[:n, n:], system[n:, :n] = a.T, a
        system[n:, n:] = -1e-13*np.eye(equal)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", LinAlgWarning)
                factor = lu_factor(system, check_finite=True)
        except (LinAlgError, LinAlgWarning, ValueError):
            break

        def direction(centre: np.ndarray, factor=factor, stationary=stationary, primal=primal, inside=inside,
                      weight=weight, slack=slack, dual=dual):
            right = np.r_[-stationary-g.T @ (weight*inside-centre/slack), -primal]
            step = lu_solve(factor, right, check_finite=False)
            step += lu_solve(factor, right-system @ step, check_finite=False)
            dx = step[:n]
            ds = -inside-g @ dx
            return dx, step[n:], ds, -(centre+dual*ds)/slack

        _, _, ds, dz = direction(slack*dual)
        affine = float((slack+_step(slack, ds)*ds) @ (dual+_step(dual, dz)*dz))
        centring = (max(affine, 0.)/gap)**3*gap/unequal if gap > 0 else 0.
        dx, dy, ds, dz = direction(slack*dual+ds*dz-centring)
        if not all(np.isfinite(part).all() for part in (dx, dy, ds, dz)):
            break
        length = .995*min(_step(slack, ds), _step(dual, dz))
        x, y, slack, dual = x+length*dx, y+length*dy, slack+length*ds, dual+length*dz
    violation = max(float(np.abs(a @ x-b).max()) if equal else 0., float((g @ x-h).max()), 0.)
    stationarity = float(np.abs(cost @ x+slope+a.T @ y+g.T @ dual).max())
    gap = float(np.maximum(h-g @ x, 0.) @ dual)
    size = 1+abs(float(.5*x @ cost @ x+slope @ x))
    if (not np.isfinite(x).all() or violation > FEASIBILITY*bound or stationarity > OPTIMALITY
            or gap > OPTIMALITY*size or dual.min() < 0):
        check = linprog(np.zeros(n), A_ub=g, b_ub=h, A_eq=a if equal else None, b_eq=b if equal else None,
                        bounds=(None, None), method="highs")
        raise ValueError("the constraints are infeasible" if check.status == 2 else "no verified optimum was found")
    return Solution(x, float(.5*x @ p @ x+q @ x), y*scale, dual*scale, gap*scale, stationarity*scale)
