"""Forecasting pipeline tying together math_core, sim_queue, and db."""

from __future__ import annotations

import math
from pathlib import Path
import sqlite3
from typing import Any

from db import get_species_history, init_db, list_species, save_projection_run, upsert_species_model
from math_core import build_leslie, mat_pow, mat_vec_mul, power_iter
from sim_queue import run_sim


def _validate_forecast_inputs(
    pop: list[float] | tuple[float, ...],
    harv: float,
    harv_age: int,
    years: int,
) -> None:
    """Stop invalid population, hunting, age, or year inputs before simulation."""
    if not pop or any(not math.isfinite(float(p)) or float(p) < 0.0 for p in pop):
        raise ValueError("pop must contain finite non-negative counts")
    if not math.isfinite(harv) or harv < 0.0 or harv > 1.0:
        raise ValueError("harv must be finite and between 0 and 1")
    if not isinstance(harv_age, int) or isinstance(harv_age, bool):
        raise ValueError("harv_age must be an integer")
    if harv_age < 0 or harv_age >= len(pop):
        raise ValueError("harv_age must point to an existing age group")
    if not isinstance(years, int) or isinstance(years, bool) or years < 0:
        raise ValueError("years must be a non-negative integer")


def forecast_species(
    db: str | Path | sqlite3.Connection,
    name: str,
    pop: list[float] | tuple[float, ...],
    fert: list[float] | tuple[float, ...],
    surv: list[float] | tuple[float, ...],
    harv: float = 0.0,
    harv_age: int = 0,
    years: int = 50,
    labels: list[str] | tuple[str, ...] | None = None,
    description: str = "",
    run_id: str | None = None,
) -> dict[str, Any]:
    """Run a simulation, verify unharvested matrix power, and save to SQLite."""
    _validate_forecast_inputs(pop, harv, harv_age, years)

    species_id = upsert_species_model(
        db, name, pop, fert, surv, labels=labels, description=description
    )

    mat = build_leslie(fert, surv)
    mat_n = mat_pow(mat, years)
    # This is the baseline population after the same number of years with no hunting.
    unharv_final_pop = sum(mat_vec_mul(mat_n, [float(p) for p in pop]))

    sim = run_sim(
        pop=pop, fert=fert, surv=surv, harv=harv, harv_age=harv_age, years=years
    )
    lam = sim["lam"]  # Long-term growth rate after applying the selected hunting rate.
    vec = sim["vec"]  # Long-term share of the population in each age group.
    base_lam, base_vec = (lam, vec) if harv == 0.0 else power_iter(mat)
    final_pop = sim["history"][-1]["total"]
    survives = lam >= 1.0 and final_pop > 0.0

    saved_run_id = save_projection_run(
        db,
        species_id=species_id,
        history=sim["history"],
        lam=lam,
        harv_age=harv_age,
        harv=harv,
        run_id=run_id,
    )

    return {
        "species_id": species_id,
        "run_id": saved_run_id,
        "lam": lam,
        "vec": vec,
        "survives": survives,
        "final_pop": final_pop,
        "base_lam": base_lam,
        "base_vec": base_vec,
        "unharv_final_pop": unharv_final_pop,
        "history": sim["history"],
    }


def compare_harvest(
    db: str | Path | sqlite3.Connection,
    name: str,
    pop: list[float] | tuple[float, ...],
    fert: list[float] | tuple[float, ...],
    surv: list[float] | tuple[float, ...],
    harv: float,
    harv_age: int = 0,
    years: int = 50,
    labels: list[str] | tuple[str, ...] | None = None,
    description: str = "",
) -> dict[str, Any]:
    """Save and compare forecasts with and without hunting."""
    _validate_forecast_inputs(pop, harv, harv_age, years)

    # Run the same species model twice so hunting is the only changed setting.
    unharv = forecast_species(
        db, name, pop, fert, surv,
        harv=0.0, harv_age=harv_age, years=years,
        labels=labels, description=description,
    )
    harv_run = forecast_species(
        db, name, pop, fert, surv,
        harv=harv, harv_age=harv_age, years=years,
        labels=labels, description=description,
    )

    # A negative lam_diff means hunting lowered the long-term growth rate.
    return {
        "species_id": harv_run["species_id"],
        "unharvested": {
            "run_id": unharv["run_id"],
            "lam": unharv["lam"],
            "vec": unharv["vec"],
            "survives": unharv["survives"],
            "final_pop": unharv["final_pop"],
        },
        "harvested": {
            "run_id": harv_run["run_id"],
            "lam": harv_run["lam"],
            "vec": harv_run["vec"],
            "survives": harv_run["survives"],
            "final_pop": harv_run["final_pop"],
        },
        "lam_diff": harv_run["lam"] - unharv["lam"],
        "survival_changed": harv_run["survives"] != unharv["survives"],
    }


if __name__ == "__main__":
    conn = init_db(":memory:")
    try:
        comp = compare_harvest(
            conn,
            name="Spotted Deer",
            pop=[120.0, 80.0, 40.0],
            fert=[0.0, 1.4, 0.9],
            surv=[0.65, 0.55],
            harv=0.15,
            harv_age=2,
            years=50,
            labels=["Fawn", "Subadult", "Adult"],
            description="Forest deer herd",
        )
        print("Species:", list_species(conn))
        print(
            f"No-hunt lam={comp['unharvested']['lam']:.4f} "
            f"survives={comp['unharvested']['survives']} "
            f"| Hunted lam={comp['harvested']['lam']:.4f} "
            f"survives={comp['harvested']['survives']}"
        )
        print(
            "Saved rows:",
            len(get_species_history(conn, comp["species_id"], comp["harvested"]["run_id"])),
        )
    finally:
        conn.close()
