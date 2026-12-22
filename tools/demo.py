"""`make demo` and `make demo-reset`.

demo        Use the demo database (data/demo.db, or VIZHI_DB if set). If it holds no records,
            load samples/sample_logins.csv through the real import path. Then serve the built
            page. Works offline: nothing is fetched from anywhere.
demo reset  Delete the demo database data/demo.db (and its -wal/-shm files). It refuses any
            other path, a VIZHI_DB that names another file, and a link.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEMO_DB = REPO / "data" / "demo.db"
SAMPLE = REPO / "samples" / "sample_logins.csv"
SUFFIXES = ("", "-wal", "-shm")


def _refuse(message: str) -> int:
    print(f"demo-reset refused: {message}", file=sys.stderr)
    return 2


def reset() -> int:
    named = os.environ.get("VIZHI_DB")
    if named is not None and Path(named).absolute() != DEMO_DB:
        return _refuse(f"VIZHI_DB names {named}, which is not the demo database {DEMO_DB}")
    files = [Path(str(DEMO_DB) + suffix) for suffix in SUFFIXES]
    for p in files:
        if p.is_symlink():
            return _refuse(f"{p} is a link; only the demo database file itself is removed")
    removed = []
    for p in files:
        if p.exists():
            p.unlink()
            removed.append(p.name)
    print(f"removed {', '.join(removed)}" if removed else "nothing to remove: no demo database")
    return 0


def demo() -> int:
    sys.path.insert(0, str(REPO))
    from server.db.connection import Role, connect
    from server.ingest import Ingestor
    from server.main import StartupRefused, prepare_database, run

    path = Path(os.environ.get("VIZHI_DB", DEMO_DB))
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        prepare_database(path)
    except StartupRefused as exc:
        print(f"refusing to start: {exc}", file=sys.stderr)
        return 1
    conn = connect(path, Role.CORE)
    try:
        empty = conn.execute("SELECT count(*) FROM event").fetchone()[0] == 0
    finally:
        conn.close()
    if empty:
        out = Ingestor(path).import_csv(SAMPLE.read_bytes(), SAMPLE.name)
        print(f"demo database was empty: loaded {SAMPLE.name}: {out.summary()}")
    os.environ["VIZHI_DB"] = str(path)
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(reset() if sys.argv[1:] == ["reset"] else demo())
