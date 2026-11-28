"""SQLite storage for wildlife species, Leslie parameters, and yearly runs."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sqlite3
from typing import Any
import uuid

from math_core import build_leslie

# These four tables keep the model inputs and forecast results separate.
# Foreign keys connect each age group, parameter set, and projection to its species.
_SCHEMA_SQL = """
-- One row per wildlife species.
CREATE TABLE IF NOT EXISTS species (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Starting population for each age group of a species.
CREATE TABLE IF NOT EXISTS age_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id) ON DELETE CASCADE,
    age_index INTEGER NOT NULL CHECK (age_index >= 0),
    label TEXT NOT NULL CHECK (length(trim(label)) > 0),
    initial_pop REAL NOT NULL CHECK (initial_pop >= 0),
    UNIQUE (species_id, age_index)
);

-- Fertility and survival values used to build the Leslie matrix.
CREATE TABLE IF NOT EXISTS leslie_params (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id) ON DELETE CASCADE,
    age_index INTEGER NOT NULL CHECK (age_index >= 0),
    fertility REAL NOT NULL CHECK (fertility >= 0),
    survival REAL NOT NULL DEFAULT 0.0 CHECK (survival >= 0 AND survival <= 1),
    UNIQUE (species_id, age_index)
);

-- One row per species, simulation run, and forecast year.
-- harv_rate is the fraction removed by hunting; total_pop is the remaining population.
CREATE TABLE IF NOT EXISTS yearly_projections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id) ON DELETE CASCADE,
    run_id TEXT NOT NULL CHECK (length(trim(run_id)) > 0),
    year INTEGER NOT NULL CHECK (year >= 0),
    harv_age INTEGER NOT NULL CHECK (harv_age >= 0),
    harv_rate REAL NOT NULL CHECK (harv_rate >= 0 AND harv_rate <= 1),
    total_pop REAL NOT NULL CHECK (total_pop >= 0),
    shares_json TEXT NOT NULL,
    lam REAL NOT NULL CHECK (lam >= 0),
    survives INTEGER NOT NULL CHECK (survives IN (0, 1)),
    UNIQUE (species_id, run_id, year)
);
"""


def _open_conn(db_path: str | Path) -> sqlite3.Connection:
    path_str = str(db_path)
    if path_str != ":memory:" and not path_str.startswith("file:"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path_str)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def _use_conn(db: str | Path | sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    owns = not isinstance(db, sqlite3.Connection)
    conn = _open_conn(db) if owns else db
    if not owns:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        if owns:
            conn.close()


def init_db(db_path: str | Path = ":memory:") -> sqlite3.Connection:
    """Create the four database tables and enable foreign keys."""
    conn = _open_conn(db_path)
    conn.executescript(_SCHEMA_SQL)
    conn.commit()
    return conn


def upsert_species_model(
    db: str | Path | sqlite3.Connection,
    name: str,
    pop: list[float] | tuple[float, ...],
    fert: list[float] | tuple[float, ...],
    surv: list[float] | tuple[float, ...],
    labels: list[str] | tuple[str, ...] | None = None,
    description: str = "",
) -> int:
    """Save or update a species, its age groups, and its Leslie parameters."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must not be empty")

    # Reject invalid values before saving anything to the database.
    if any(not math.isfinite(float(p)) or float(p) < 0.0 for p in pop):
        raise ValueError("pop must contain finite non-negative counts")
    if any(not math.isfinite(float(f)) or float(f) < 0.0 for f in fert):
        raise ValueError("fert must contain finite non-negative values")
    if any(not math.isfinite(float(s)) or float(s) < 0.0 or float(s) > 1.0 for s in surv):
        raise ValueError("surv values must be finite and between 0 and 1")

    build_leslie(fert, surv)
    n = len(fert)
    if len(pop) != n:
        raise ValueError(f"pop length ({len(pop)}) must match age groups ({n})")
    if len(surv) not in (n - 1, n):
        raise ValueError("surv must have one value per transition between age groups")

    age_labels = list(labels) if labels is not None else [f"Age {i}" for i in range(n)]
    if len(age_labels) != n:
        raise ValueError(f"labels length ({len(age_labels)}) must match age groups ({n})")
    if any(not isinstance(label, str) or not label.strip() for label in age_labels):
        raise ValueError("each age label must be a non-empty string")

    with _use_conn(db) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO species (name, description)
            VALUES (?, ?)
            ON CONFLICT(name) DO UPDATE SET description = excluded.description
            """,
            (name, description),
        )
        row = cur.execute("SELECT id FROM species WHERE name = ?", (name,)).fetchone()
        species_id = int(row["id"])

        cur.execute("DELETE FROM age_groups WHERE species_id = ?", (species_id,))
        cur.execute("DELETE FROM leslie_params WHERE species_id = ?", (species_id,))

        cur.executemany(
            "INSERT INTO age_groups (species_id, age_index, label, initial_pop) VALUES (?, ?, ?, ?)",
            [(species_id, i, age_labels[i], float(pop[i])) for i in range(n)],
        )

        # The final age group has no next group, so its stored survival value is zero.
        surv_padded = [float(s) for s in surv] + [0.0]
        cur.executemany(
            "INSERT INTO leslie_params (species_id, age_index, fertility, survival) VALUES (?, ?, ?, ?)",
            [(species_id, i, float(fert[i]), surv_padded[i]) for i in range(n)],
        )
    return species_id

def save_projection_run(
    db: str | Path | sqlite3.Connection,
    species_id: int,
    history: list[Any],
    lam: float,
    harv_age: int = 0,
    harv: float = 0.0,
    run_id: str | None = None,
) -> str:
    """Store all yearly steps of one projection run."""
    if not math.isfinite(lam) or lam < 0.0:
        raise ValueError(f"lam must be finite and non-negative, got {lam}")
    if not math.isfinite(harv) or harv < 0.0 or harv > 1.0:
        raise ValueError(f"harv must be finite and between 0 and 1, got {harv}")
    if not isinstance(harv_age, int) or isinstance(harv_age, bool) or harv_age < 0:
        raise ValueError("harv_age must be a non-negative integer")

    rid = run_id or uuid.uuid4().hex[:12]
    final_total = float(history[-1]["total"]) if history else 0.0
    survives = 1 if (lam >= 1.0 and final_total > 0.0) else 0

    # Store each year's population and age shares with the hunting settings used.
    rows = [
        (
            species_id,
            rid,
            int(step["year"]),
            harv_age,
            float(harv),
            float(step["total"]),
            json.dumps([float(s) for s in step["shares"]]),
            float(lam),
            survives,
        )
        for step in history
    ]
    for row in rows:
        if row[2] < 0 or not math.isfinite(row[5]) or row[5] < 0:
            raise ValueError("year and total population must be non-negative and finite")
        shares = json.loads(row[6])
        if any(not math.isfinite(value) or value < 0.0 for value in shares):
            raise ValueError("age shares must be finite and non-negative")

    with _use_conn(db) as conn:
        cur = conn.cursor()
        cur.executemany(
            """
            INSERT INTO yearly_projections (
                species_id, run_id, year, harv_age, harv_rate,
                total_pop, shares_json, lam, survives
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    return rid

def get_species_history(
    db: str | Path | sqlite3.Connection,
    species_id: int,
    run_id: str | None = None,
) -> list[dict[str, Any]]:
    """Read saved yearly projections for a species."""
    with _use_conn(db) as conn:
        cur = conn.cursor()
        if run_id is not None:
            rows = cur.execute(
                """
                SELECT * FROM yearly_projections
                WHERE species_id = ? AND run_id = ?
                ORDER BY year ASC
                """,
                (species_id, run_id),
            ).fetchall()
        else:
            rows = cur.execute(
                """
                SELECT * FROM yearly_projections
                WHERE species_id = ?
                ORDER BY id ASC
                """,
                (species_id,),
            ).fetchall()

    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["shares"] = json.loads(item["shares_json"])
        item["survives"] = bool(item["survives"])
        out.append(item)
    return out


def list_species(db: str | Path | sqlite3.Connection) -> list[dict[str, Any]]:
    """List all saved species ordered by id."""
    with _use_conn(db) as conn:
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT id, name, description, created_at FROM species ORDER BY id ASC"
        ).fetchall()
    return [dict(r) for r in rows]
