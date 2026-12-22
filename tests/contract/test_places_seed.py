"""B1: the place tables load from data_seed/, coordinates untouched; the seed files are pinned."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import pytest

from server.db.connection import Role, connect
from server.places_seed import PlaceSeedError, load_matcher, seed_places

REPO = Path(__file__).resolve().parents[2]
PINNED = {
    "data_seed/places.csv": "ba61ae131032921a37d45c34537e20743fca80ab158e0b38439deebbb423b3d6",
    "data_seed/place_aliases.csv": (
        "622008e248c51062a58cddae0666ec7fc3a36cd70f517ebbe8bbbc7175d0aa18"
    ),
    "samples/sample_logins.csv": "bb98d050fee3738a24162777be7b690902b3b775f670e0148376615a165c7253",
}


@pytest.mark.parametrize("name", list(PINNED))
def test_input_files_are_unchanged(name: str) -> None:
    assert hashlib.sha256((REPO / name).read_bytes()).hexdigest() == PINNED[name]


def test_loads_every_place_and_alias_with_exact_coordinates(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    try:
        assert seed_places(conn) is True
        rows = conn.execute("SELECT city, country, lat, lon FROM place ORDER BY id").fetchall()
        with (REPO / "data_seed/places.csv").open(newline="", encoding="utf-8") as fh:
            src = list(csv.DictReader(fh))
        assert len(rows) == 136 == len(src)
        for got, want in zip(rows, src, strict=True):
            assert (got["city"], got["country"]) == (want["city"], want["country"])
            assert (got["lat"], got["lon"]) == (float(want["lat"]), float(want["lon"]))
        assert conn.execute("SELECT count(*) FROM place_alias").fetchone()[0] == 22
        assert (
            load_matcher(conn).match("Bangalore")
            == conn.execute("SELECT id FROM place WHERE city='Bengaluru'").fetchone()[0]
        )
    finally:
        conn.close()


def test_seeding_twice_is_harmless_and_a_changed_table_is_refused(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    try:
        assert seed_places(conn) is True
        assert seed_places(conn) is False
        conn.execute("UPDATE place SET lat = lat + 0.01 WHERE city = 'Chennai'")
        with pytest.raises(PlaceSeedError, match="differ"):
            seed_places(conn)
    finally:
        conn.close()
