"""Forecasting pipeline tying together math_core, sim_queue, and db."""

from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Any

from db import get_species_history, init_db, list_species, save_projection_run, upsert_species_model
from math_core import build_leslie, mat_pow, mat_vec_mul, power_iter
from sim_queue import run_sim


def forecast_species(
    db: str | Path | sqlite3.Connection,
    name: str,
    pop: list[float] | tuple[float, ...],  # pop: starting animals per age group
    fert: list[float] | tuple[float, ...],  # fert: babies per animal each year
    surv: list[float] | tuple[float, ...],  # surv: survival rate to next age
    harv: float = 0.0,  # harv: annual harvest rate (0..1)
    harv_age: int = 0,
    years: int = 50,
    labels: list[str] | tuple[str, ...] | None = None,
    description: str = "",
    run_id: str | None = None,
) -> dict[str, Any]:
    """Run a simulation, verify unharvested matrix power, and save to SQLite."""
    species_id = upsert_species_model(db, name, pop, fert, surv, labels=labels, description=description)

    mat = build_leslie(fert, surv)
    mat_n = mat_pow(mat, years)
    unharv_final_pop = sum(mat_vec_mul(mat_n, [float(p) for p in pop]))

    sim = run_sim(pop=pop, fert=fert, surv=surv, harv=harv, harv_age=harv_age, years=years)
    lam = sim["lam"]  # lam: effective growth rate with harvest
    vec = sim["vec"]  # vec: long-run age group shares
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
    """Save and compare unharvested vs. harvested forecasts."""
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
            f"No-harvest lam={comp['unharvested']['lam']:.4f} survives={comp['unharvested']['survives']} "
            f"| Harvested lam={comp['harvested']['lam']:.4f} survives={comp['harvested']['survives']}"
        )
        print("Saved rows:", len(get_species_history(conn, comp["species_id"], comp["harvested"]["run_id"])))
    finally:
        conn.close()
