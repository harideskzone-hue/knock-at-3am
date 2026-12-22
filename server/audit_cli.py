"""Print the audit chain's length and head hash, and verify against a saved pair.

    python -m server.audit_cli head
    python -m server.audit_cli verify [--length N --head HASH]

Save the `head` output somewhere the database's owner cannot edit. `verify` with that pair then
also catches a removed last row. Exit codes: 0 intact, 1 tampering found, 2 usage or missing file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from engine.audit import GENESIS, check_anchor, find_break
from server.config import database_path
from server.db.audit import read_all
from server.db.connection import Role, connect


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audit_cli", description=__doc__)
    parser.add_argument("--db", type=Path, default=None, help="database file (default: VIZHI_DB)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("head", help="print length and head hash")
    verify = sub.add_parser("verify", help="check the chain, and a saved length and head")
    verify.add_argument("--length", type=int)
    verify.add_argument("--head")
    args = parser.parse_args(argv)
    if args.command == "verify" and (args.length is None) != (args.head is None):
        parser.error("--length and --head must be given together")

    path: Path = args.db or database_path()
    if not path.is_file():
        print(f"error: database file not found: {path}", file=sys.stderr)
        return 2
    conn = connect(path, Role.CORE)
    try:
        rows = read_all(conn)
    finally:
        conn.close()
    head = rows[-1].hash if rows else GENESIS

    if args.command == "head":
        print(f"length={len(rows)} head={head}")
        return 0

    problem = find_break(rows)
    if problem is None and args.length is not None:
        try:
            problem = check_anchor(rows, args.length, args.head)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    if problem:
        print(f"BROKEN at position {problem.position}: {problem.reason}")
        return 1
    note = (
        ""
        if args.length is not None
        else " (no saved anchor given: a removed last row would not show)"
    )
    print(f"ok: chain intact, length={len(rows)} head={head}{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
