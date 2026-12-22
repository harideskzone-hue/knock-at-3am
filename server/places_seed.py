"""Load the place reference tables from data_seed/. Never changes a coordinate."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from engine.places import PlaceMatcher, PlaceRow
from server.config import REPO_ROOT

SEED_DIR = REPO_ROOT / "data_seed"


class PlaceSeedError(RuntimeError):
    pass


def _read(seed_dir: Path) -> tuple[list[tuple[str, str, float, float]], list[tuple[str, str]]]:
    with (seed_dir / "places.csv").open(newline="", encoding="utf-8") as fh:
        places = [
            (r["city"], r["country"], float(r["lat"]), float(r["lon"])) for r in csv.DictReader(fh)
        ]
    with (seed_dir / "place_aliases.csv").open(newline="", encoding="utf-8") as fh:
        aliases = [(r["alias"], r["city"]) for r in csv.DictReader(fh)]
    return places, aliases


def seed_places(conn: sqlite3.Connection, seed_dir: Path = SEED_DIR) -> bool:
    """Load the seed into an empty table. If rows exist they must equal the seed, or this
    refuses (a changed coordinate is never silently accepted). Returns True if it loaded."""
    places, aliases = _read(seed_dir)
    have = conn.execute("SELECT count(*) FROM place").fetchone()[0]
    if have == 0:
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.executemany("INSERT INTO place(city, country, lat, lon) VALUES (?,?,?,?)", places)
            ids = {r["city"]: r["id"] for r in conn.execute("SELECT id, city FROM place")}
            conn.executemany(
                "INSERT INTO place_alias(alias, place_id) VALUES (?,?)",
                [(a, ids[c]) for a, c in aliases],
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return True
    stored = [
        (r["city"], r["country"], r["lat"], r["lon"])
        for r in conn.execute("SELECT city, country, lat, lon FROM place ORDER BY id")
    ]
    stored_alias = sorted(
        (r["alias"], r["city"])
        for r in conn.execute(
            "SELECT a.alias, p.city FROM place_alias a JOIN place p ON p.id = a.place_id"
        )
    )
    if stored != places or stored_alias != sorted(aliases):
        raise PlaceSeedError(
            "the place tables in the database differ from data_seed/; "
            "refusing to guess which is right"
        )
    return False


def load_matcher(conn: sqlite3.Connection) -> PlaceMatcher:
    rows = [PlaceRow(r["id"], r["city"], r["country"]) for r in conn.execute("SELECT * FROM place")]
    aliases = [(r["alias"], r["place_id"]) for r in conn.execute("SELECT * FROM place_alias")]
    return PlaceMatcher(rows, aliases)
