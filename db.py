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

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS species (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS age_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id) ON DELETE CASCADE,
    age_index INTEGER NOT NULL CHECK (age_index >= 0),
    label TEXT NOT NULL CHECK (length(trim(label)) > 0),
    initial_pop REAL NOT NULL CHECK (initial_pop >= 0),
    UNIQUE (species_id, age_index)
);

CREATE TABLE IF NOT EXISTS leslie_params (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    species_id INTEGER NOT NULL REFERENCES species(id) ON DELETE CASCADE,
    age_index INTEGER NOT NULL CHECK (age_index >= 0),
    fertility REAL NOT NULL CHECK (fertility >= 0),
    survival REAL NOT NULL DEFAULT 0.0 CHECK (survival >= 0 AND survival <= 1),
    UNIQUE (species_id, age_index)
);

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
    conn = sqlite3.connect(path_str)  # conn: SQLite connection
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
    """Create the 4 database tables and enable foreign keys."""
    conn = _open_conn(db_path)
    conn.executescript(_SCHEMA_SQL)
    conn.commit()
    return conn


def upsert_species_model(
    db: str | Path | sqlite3.Connection,
    name: str,
    pop: list[float] | tuple[float, ...],  # pop: starting animals per age group
    fert: list[float] | tuple[float, ...],  # fert: babies per animal each year
    surv: list[float] | tuple[float, ...],  # surv: survival rate to next age
    labels: list[str] | tuple[str, ...] | None = None,
    description: str = "",
) -> int:
    """Save or update a species, its age groups, and its Leslie parameters."""
    build_leslie(fert, surv)
    n = len(fert)
    if len(pop) != n:
        raise ValueError(f"pop length ({len(pop)}) must match age groups ({n})")
    if any(not math.isfinite(p) or p < 0.0 for p in pop):
        raise ValueError("pop must contain finite non-negative counts")

    age_labels = list(labels) if labels is not None else [f"Age {i}" for i in range(n)]
    if len(age_labels) != n:
        raise ValueError(f"labels length ({len(age_labels)}) must match age groups ({n})")

    with _use_conn(db) as conn:
        cur = conn.cursor()  # cur: SQLite cursor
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
        # Last age group has no next class, so store survival as 0.0.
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
    lam: float,  # lam: asymptotic growth rate
    harv_age: int = 0,
    harv: float = 0.0,  # harv: annual harvest fraction (0..1)
    run_id: str | None = None,
) -> str:
    """Store all yearly steps of one projection run."""
    if not math.isfinite(lam) or lam < 0.0:
        raise ValueError(f"lam must be finite and non-negative, got {lam}")
    if not math.isfinite(harv) or harv < 0.0 or harv > 1.0:
        raise ValueError(f"harv must be finite and between 0 and 1, got {harv}")

    rid = run_id or uuid.uuid4().hex[:12]
    final_total = float(history[-1]["total"]) if history else 0.0
    survives = 1 if (lam >= 1.0 and final_total > 0.0) else 0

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
        rows = cur.execute("SELECT id, name, description, created_at FROM species ORDER BY id ASC").fetchall()
    return [dict(r) for r in rows]
