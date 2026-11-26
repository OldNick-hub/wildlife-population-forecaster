"""Queue-based 50-year wildlife simulation with optional annual harvesting."""

from __future__ import annotations

from collections import deque
import math
from typing import TypedDict

from math_core import build_leslie, mat_vec_mul, power_iter


class SimStep(TypedDict):
    year: int
    pop: list[float]
    total: float
    shares: list[float]
    harv_taken: float


class SimResult(TypedDict):
    mat: list[list[float]]
    eff_mat: list[list[float]]
    lam: float
    vec: list[float]
    history: list[SimStep]


def _effective_harvest_matrix(
    mat: list[list[float]],
    harv: float,  # harv: fraction of chosen age group hunted each year (0..1)
    harv_age: int,
) -> list[list[float]]:
    eff = [list(row) for row in mat]
    eff[harv_age] = [val * (1.0 - harv) for val in eff[harv_age]]
    return eff


def _calc_shares(pop: list[float]) -> tuple[float, list[float]]:
    total = sum(pop)
    if total <= 0.0:
        return 0.0, [0.0 for _ in pop]
    return total, [count / total for count in pop]


def run_sim(
    pop: list[float] | tuple[float, ...],  # pop: starting animal count per age group
    fert: list[float] | tuple[float, ...],  # fert: babies per animal each year
    surv: list[float] | tuple[float, ...],  # surv: survival rate to next age group
    harv: float = 0.0,  # harv: annual harvest rate on harv_age (0.0 to 1.0)
    harv_age: int = 0,  # harv_age: index of harvested age group
    years: int = 50,
) -> SimResult:
    """Step through years in a deque queue, tracking totals, shares, and harvest."""
    if isinstance(years, bool) or not isinstance(years, int) or years < 0:
        raise ValueError(f"years must be a non-negative integer, got {years!r}")
    if not math.isfinite(harv) or harv < 0.0 or harv > 1.0:
        raise ValueError(f"harv must be finite and between 0 and 1, got {harv}")

    mat = build_leslie(fert, surv)
    n = len(mat)

    if len(pop) != n:
        raise ValueError(f"pop length ({len(pop)}) must match age groups ({n})")
    curr_pop = [float(p) for p in pop]
    if any(not math.isfinite(p) or p < 0.0 for p in curr_pop):
        raise ValueError("pop must contain finite non-negative counts")
    if isinstance(harv_age, bool) or not isinstance(harv_age, int) or not (0 <= harv_age < n):
        raise ValueError(f"harv_age must be between 0 and {n - 1}, got {harv_age!r}")

    eff_mat = _effective_harvest_matrix(mat, harv, harv_age)
    lam, vec = power_iter(eff_mat)  # lam, vec: long-term growth rate and stable shares

    total_0, shares_0 = _calc_shares(curr_pop)
    history: list[SimStep] = [
        {
            "year": 0,
            "pop": list(curr_pop),
            "total": total_0,
            "shares": shares_0,
            "harv_taken": 0.0,
        }
    ]

    step_q: deque[int] = deque(range(1, years + 1))  # step_q: pending simulation years
    while step_q:
        yr = step_q.popleft()
        curr_pop = mat_vec_mul(mat, curr_pop)

        harv_taken = curr_pop[harv_age] * harv
        curr_pop[harv_age] = max(0.0, curr_pop[harv_age] - harv_taken)

        total, shares = _calc_shares(curr_pop)
        history.append(
            {
                "year": yr,
                "pop": list(curr_pop),
                "total": total,
                "shares": shares,
                "harv_taken": harv_taken,
            }
        )

    return {
        "mat": mat,
        "eff_mat": eff_mat,
        "lam": lam,
        "vec": vec,
        "history": history,
    }


if __name__ == "__main__":
    pop_0 = [120.0, 80.0, 40.0]
    fert_rates = [0.0, 1.4, 0.9]
    surv_rates = [0.65, 0.55]
    sim_out = run_sim(pop=pop_0, fert=fert_rates, surv=surv_rates, harv=0.10, harv_age=2, years=50)
    print(f"Growth rate (lam): {sim_out['lam']:.6f}")
    print("Stable shares (vec): " + ", ".join(f"{x:.4f}" for x in sim_out["vec"]))
    for row in sim_out["history"]:
        if row["year"] % 10 == 0:
            shares_str = ", ".join(f"{s:.3f}" for s in row["shares"])
            print(f"Year {row['year']:>2} | Total: {row['total']:>9.2f} | Harvest: {row['harv_taken']:>6.2f} | Shares: [{shares_str}]")
