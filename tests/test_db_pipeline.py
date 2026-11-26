"""Unit tests for SQLite storage (db.py) and forecasting pipeline (pipeline.py)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pytest

from db import (
    get_species_history,
    init_db,
    list_species,
    save_projection_run,
    upsert_species_model,
)
from pipeline import compare_harvest, forecast_species


def test_init_db_creates_exact_tables_and_foreign_keys() -> None:
    conn = init_db(":memory:")
    try:
        fk_on = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert fk_on == 1

        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert tables == {"species", "age_groups", "leslie_params", "yearly_projections"}
    finally:
        conn.close()


def test_schema_constraints_and_foreign_keys() -> None:
    conn = init_db(":memory:")
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO species (name) VALUES ('   ')")

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO age_groups (species_id, age_index, label, initial_pop) VALUES (999, 0, 'Fawn', 10)"
            )

        sid = upsert_species_model(conn, "Snow Leopard", [10, 5], [0.0, 1.2], [0.6])

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO age_groups (species_id, age_index, label, initial_pop) VALUES (?, 5, 'Bad', -1.0)",
                (sid,),
            )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO leslie_params (species_id, age_index, fertility, survival) VALUES (?, 5, 1.0, 1.5)",
                (sid,),
            )

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO yearly_projections (
                    species_id, run_id, year, harv_age, harv_rate,
                    total_pop, shares_json, lam, survives
                ) VALUES (?, 'r1', 0, 0, 0.2, 100.0, '[1.0]', 1.1, 2)
                """,
                (sid,),
            )
    finally:
        conn.close()


def test_upsert_save_and_query_on_temp_file_db(tmp_path: Path) -> None:
    db_file = tmp_path / "wildlife.db"
    conn = init_db(db_file)
    conn.close()

    sid1 = upsert_species_model(
        db_file,
        name="Asiatic Lion",
        pop=[20.0, 15.0, 10.0],
        fert=[0.0, 1.2, 0.8],
        surv=[0.7, 0.6],
        labels=["Cub", "Subadult", "Adult"],
        description="Initial estimate",
    )
    sid2 = upsert_species_model(
        db_file,
        name="Asiatic Lion",
        pop=[25.0, 15.0, 10.0],
        fert=[0.0, 1.3, 0.8],
        surv=[0.7, 0.6],
        description="Updated census",
    )
    assert sid1 == sid2

    species_rows = list_species(db_file)
    assert len(species_rows) == 1
    assert species_rows[0]["description"] == "Updated census"

    sample_history = [
        {"year": 0, "total": 50.0, "shares": [0.5, 0.3, 0.2]},
        {"year": 1, "total": 55.0, "shares": [0.48, 0.32, 0.20]},
    ]
    run_id = save_projection_run(db_file, sid1, sample_history, lam=1.08, harv_age=2, harv=0.05)

    rows = get_species_history(db_file, sid1, run_id=run_id)
    assert len(rows) == 2
    assert rows[0]["year"] == 0
    assert rows[1]["total_pop"] == 55.0
    assert rows[1]["shares"] == [0.48, 0.32, 0.20]
    assert rows[1]["survives"] is True


def test_pipeline_forecast_50_years_and_compare_harvest(tmp_path: Path) -> None:
    db_file = tmp_path / "forecast.db"
    init_db(db_file).close()

    pop = [120.0, 80.0, 40.0]
    fert = [0.0, 1.4, 0.9]
    surv = [0.65, 0.55]

    # Mild harvest keeps population growing (lam >= 1); heavy harvest drives decline (lam < 1)
    mild = compare_harvest(
        db_file,
        name="Chital",
        pop=pop,
        fert=fert,
        surv=surv,
        harv=0.10,
        harv_age=2,
        years=50,
    )
    assert mild["unharvested"]["survives"] is True
    assert mild["harvested"]["survives"] is True
    assert mild["lam_diff"] < 0.0
    assert mild["survival_changed"] is False

    unharv_rows = get_species_history(db_file, mild["species_id"], mild["unharvested"]["run_id"])
    harv_rows = get_species_history(db_file, mild["species_id"], mild["harvested"]["run_id"])
    assert len(unharv_rows) == 51
    assert len(harv_rows) == 51
    assert np.isclose(unharv_rows[-1]["total_pop"], mild["unharvested"]["final_pop"])

    heavy = compare_harvest(
        db_file,
        name="Chital Heavy",
        pop=pop,
        fert=fert,
        surv=surv,
        harv=0.80,
        harv_age=1,
        years=50,
    )
    assert heavy["unharvested"]["survives"] is True
    assert heavy["harvested"]["lam"] < 1.0
    assert heavy["harvested"]["survives"] is False
    assert heavy["survival_changed"] is True

    direct = forecast_species(db_file, "Chital Direct", pop, fert, surv, harv=0.0, years=50)
    assert np.isclose(direct["final_pop"], direct["unharv_final_pop"], rtol=1e-9)

    zero_pop = forecast_species(db_file, "Zero Pop", [0.0, 0.0, 0.0], fert, surv, harv=0.0, years=10)
    assert zero_pop["lam"] > 1.0
    assert zero_pop["survives"] is False
    assert get_species_history(db_file, zero_pop["species_id"], zero_pop["run_id"])[-1]["survives"] is False

    with pytest.raises(ValueError):
        upsert_species_model(db_file, "Bad Pop", [10.0, float("nan")], [0.0, 1.0], [0.5])
