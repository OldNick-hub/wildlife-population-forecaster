"""Local HTTP API connecting the frontend to the Leslie pipeline and SQLite."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import sqlite3
from typing import Any
from urllib.parse import parse_qs, urlparse

from db import get_species_history, init_db, list_species, upsert_species_model
from math_core import build_leslie
from pipeline import compare_harvest

DEFAULT_DB = Path(os.environ.get("WILDLIFE_DB", Path(__file__).parent / "wildlife.db"))
DIST_DIR = Path(__file__).parent / "frontend" / "dist"

SEED_SPECIES: list[dict[str, Any]] = [
    {
        "name": "Spotted Deer",
        "description": "Fast-growing forest deer herd",
        "labels": ["Fawn", "Subadult", "Adult"],
        "pop": [120.0, 80.0, 40.0],
        "fert": [0.0, 1.4, 0.9],
        "surv": [0.65, 0.55],
    },
    {
        "name": "Bengal Tiger",
        "description": "Territorial big cat sensitive to adult hunting",
        "labels": ["Cub", "Juvenile", "Subadult", "Adult"],
        "pop": [18.0, 14.0, 12.0, 22.0],
        "fert": [0.0, 0.0, 1.1, 2.1],
        "surv": [0.65, 0.75, 0.85],
    },
    {
        "name": "Asian Elephant",
        "description": "Slow-growing herd with long adult lives",
        "labels": ["Calf", "Juvenile", "Prime Adult"],
        "pop": [24.0, 32.0, 56.0],
        "fert": [0.0, 0.35, 1.25],
        "surv": [0.82, 0.88],
    },
]


def seed_if_empty(db_path: str | Path | sqlite3.Connection) -> None:
    """Create tables and add default animal presets when the database is empty."""
    conn = init_db(db_path) if not isinstance(db_path, sqlite3.Connection) else db_path
    owns = not isinstance(db_path, sqlite3.Connection)
    try:
        if not list_species(conn):
            for sp in SEED_SPECIES:
                upsert_species_model(
                    conn,
                    name=sp["name"],
                    pop=sp["pop"],
                    fert=sp["fert"],
                    surv=sp["surv"],
                    labels=sp["labels"],
                    description=sp["description"],
                )
    finally:
        if owns:
            conn.close()


def get_species_catalog(db_path: str | Path | sqlite3.Connection) -> list[dict[str, Any]]:
    """Return every species with its starting counts, rates, and recent runs."""
    owns = not isinstance(db_path, sqlite3.Connection)
    conn = sqlite3.connect(str(db_path)) if owns else db_path
    conn.row_factory = sqlite3.Row
    try:
        species_rows = list_species(conn)
        cur = conn.cursor()
        out: list[dict[str, Any]] = []
        for sp in species_rows:
            sid = sp["id"]
            ages = [
                dict(r)
                for r in cur.execute(
                    "SELECT age_index, label, initial_pop FROM age_groups WHERE species_id = ? ORDER BY age_index",
                    (sid,),
                ).fetchall()
            ]
            params = [
                dict(r)
                for r in cur.execute(
                    "SELECT age_index, fertility, survival FROM leslie_params WHERE species_id = ? ORDER BY age_index",
                    (sid,),
                ).fetchall()
            ]
            runs = [
                dict(r)
                for r in cur.execute(
                    """
                    SELECT run_id, MAX(year) AS max_year, harv_age, harv_rate, lam, survives,
                           MAX(CASE WHEN year = (SELECT MAX(y2.year) FROM yearly_projections y2 WHERE y2.species_id = yearly_projections.species_id AND y2.run_id = yearly_projections.run_id) THEN total_pop END) AS final_pop
                    FROM yearly_projections
                    WHERE species_id = ?
                    GROUP BY run_id
                    ORDER BY MAX(id) DESC
                    LIMIT 8
                    """,
                    (sid,),
                ).fetchall()
            ]
            out.append(
                {
                    **sp,
                    "labels": [a["label"] for a in ages],
                    "pop": [a["initial_pop"] for a in ages],
                    "fert": [p["fertility"] for p in params],
                    "surv": [p["survival"] for p in params[:-1]],
                    "runs": runs,
                }
            )
        return out
    finally:
        if owns:
            conn.close()


def run_and_store_comparison(
    db_path: str | Path | sqlite3.Connection,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Run no-hunting vs. hunting comparison, save both, and return full data."""
    name = str(payload.get("name", "")).strip()
    if not name:
        raise ValueError("Species name is required")

    pop = [float(x) for x in payload["pop"]]
    fert = [float(x) for x in payload["fert"]]
    surv = [float(x) for x in payload["surv"]]
    harv = float(payload.get("harv", 0.0))
    harv_age = int(payload.get("harv_age", 0))
    years = int(payload.get("years", 50))
    labels = [str(x) for x in payload["labels"]] if payload.get("labels") is not None else None
    description = str(payload.get("description", ""))

    comp = compare_harvest(
        db_path,
        name=name,
        pop=pop,
        fert=fert,
        surv=surv,
        harv=harv,
        harv_age=harv_age,
        years=years,
        labels=labels,
        description=description,
    )
    sid = comp["species_id"]
    unharv_hist = get_species_history(db_path, sid, comp["unharvested"]["run_id"])
    harv_hist = get_species_history(db_path, sid, comp["harvested"]["run_id"])

    return {
        **comp,
        "mat": build_leslie(fert, surv),
        "unharvested": {**comp["unharvested"], "history": unharv_hist},
        "harvested": {**comp["harvested"], "history": harv_hist},
    }


def make_handler(db_path: str | Path, dist_dir: Path = DIST_DIR) -> type[BaseHTTPRequestHandler]:
    resolved_dist = dist_dir.resolve()

    class WildlifeAPIHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, data: Any) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, req_path: str) -> bool:
            if not resolved_dist.is_dir():
                return False
            rel = req_path.lstrip("/") or "index.html"
            candidate = (resolved_dist / rel).resolve()
            if not candidate.is_relative_to(resolved_dist) or not candidate.is_file():
                # SPA fallback for non-asset routes
                if "." in Path(rel).name:
                    return False
                candidate = resolved_dist / "index.html"
                if not candidate.is_file():
                    return False
            ctype, _ = mimetypes.guess_type(str(candidate))
            body = candidate.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return True

        def do_OPTIONS(self) -> None:
            self._send_json(HTTPStatus.NO_CONTENT, {})

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/health":
                self._send_json(HTTPStatus.OK, {"ok": True})
                return
            if parsed.path == "/api/species":
                self._send_json(HTTPStatus.OK, {"species": get_species_catalog(db_path)})
                return
            if parsed.path == "/api/history":
                qs = parse_qs(parsed.query)
                if "species_id" not in qs:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "species_id is required"})
                    return
                sid = int(qs["species_id"][0])
                rid = qs["run_id"][0] if "run_id" in qs else None
                self._send_json(HTTPStatus.OK, {"history": get_species_history(db_path, sid, rid)})
                return
            if not parsed.path.startswith("/api/") and self._send_static(parsed.path):
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/api/simulate":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                payload = json.loads(raw.decode("utf-8"))
                result = run_and_store_comparison(db_path, payload)
                self._send_json(HTTPStatus.OK, result)
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def log_message(self, format: str, *args: Any) -> None:
            return

    return WildlifeAPIHandler


def serve(
    host: str | None = None,
    port: int | None = None,
    db_path: str | Path = DEFAULT_DB,
) -> None:
    bind_host = host or os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    bind_port = port if port is not None else int(os.environ.get("PORT", "8000"))
    seed_if_empty(db_path)
    server = ThreadingHTTPServer((bind_host, bind_port), make_handler(db_path))
    print(f"Wildlife API running on http://{bind_host}:{bind_port} (db: {db_path})")
    server.serve_forever()


if __name__ == "__main__":
    serve()
