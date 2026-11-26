"""Tests for the stdlib HTTP API bridge (api.py)."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from api import get_species_catalog, make_handler, seed_if_empty


def test_seed_and_api_roundtrip(tmp_path: Path) -> None:
    db_file = tmp_path / "api_test.db"
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<h1>Wildlife Forecaster</h1>", encoding="utf-8")

    seed_if_empty(db_file)
    catalog = get_species_catalog(db_file)
    assert len(catalog) == 3

    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(db_file, dist_dir=dist_dir))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{port}/") as resp:
            assert "Wildlife Forecaster" in resp.read().decode("utf-8")

        with urlopen(f"http://127.0.0.1:{port}/api/species") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert len(data["species"]) == 3

        body = json.dumps(
            {
                "name": "Spotted Deer",
                "pop": [120, 80, 40],
                "fert": [0.0, 1.4, 0.9],
                "surv": [0.65, 0.55],
                "harv": 0.15,
                "harv_age": 2,
                "years": 50,
                "labels": ["Fawn", "Subadult", "Adult"],
            }
        ).encode("utf-8")
        req = Request(
            f"http://127.0.0.1:{port}/api/simulate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req) as resp:
            sim = json.loads(resp.read().decode("utf-8"))
            assert len(sim["unharvested"]["history"]) == 51
            assert len(sim["harvested"]["history"]) == 51
            assert sim["lam_diff"] < 0.0

        bad_req = Request(
            f"http://127.0.0.1:{port}/api/simulate",
            data=b'{"name": "Bad", "pop": [10], "fert": [-1], "surv": []}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as exc:
            urlopen(bad_req)
        assert exc.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
