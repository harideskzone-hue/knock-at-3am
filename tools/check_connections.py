"""Fail if any code outside server/db/connection.py creates a database connection."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ALLOWED = Path("server/db/connection.py")
SKIP_DIRS = {".venv", "node_modules", ".git", "__pycache__", ".mypy_cache", ".ruff_cache", "dist"}
DB_MODULES = {"sqlite3", "apsw", "aiosqlite", "sqlite_utils", "pysqlite3", "sqlalchemy", "duckdb"}


def check_source(source: str, filename: str) -> list[str]:
    problems: list[str] = []
    for node in ast.walk(ast.parse(source, filename)):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in DB_MODULES - {"sqlite3"}:
                    problems.append(f"{filename}:{node.lineno}: imports {a.name}")
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".")[0]
            if top in DB_MODULES - {"sqlite3"}:
                problems.append(f"{filename}:{node.lineno}: imports {node.module}")
            if top == "sqlite3" and any(a.name in ("connect", "Connection") for a in node.names):
                problems.append(f"{filename}:{node.lineno}: imports sqlite3 connection creator")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "connect"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in {"sqlite3", "sqlite", "dbapi2"}
        ):
            problems.append(f"{filename}:{node.lineno}: creates a connection with sqlite3.connect")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "Connection"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "sqlite3"
        ):
            problems.append(f"{filename}:{node.lineno}: creates a sqlite3.Connection directly")
    return problems


def scan_repo(root: Path) -> list[str]:
    problems: list[str] = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if SKIP_DIRS & set(rel.parts) or rel == ALLOWED:
            continue
        problems += check_source(path.read_text(), str(rel))
    return problems


def main() -> int:
    problems = scan_repo(Path(__file__).resolve().parents[1])
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
