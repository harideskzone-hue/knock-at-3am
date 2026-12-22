"""Fail if engine/ imports anything outside a small pure-computation allowlist."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ALLOWED = frozenset(
    {
        "__future__",
        "abc",
        "bisect",  # pure stdlib binary search (TWO_CITY, Phase 3 A2a)
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "fractions",
        "functools",
        "hashlib",
        "itertools",
        "json",
        "math",
        "numbers",
        "operator",
        "re",
        "types",
        "typing",
        "unicodedata",
        "zoneinfo",
        "engine",
    }
)
FORBIDDEN_CALLS = frozenset({"open", "__import__", "exec", "eval", "compile", "input"})


def check_source(source: str, filename: str) -> list[str]:
    problems: list[str] = []
    tree = ast.parse(source, filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED:
                    problems.append(f"{filename}:{node.lineno}: forbidden import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                problems.append(f"{filename}:{node.lineno}: use absolute 'engine.' imports")
            elif (node.module or "").split(".")[0] not in ALLOWED:
                problems.append(f"{filename}:{node.lineno}: forbidden import {node.module}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in FORBIDDEN_CALLS
        ):
            problems.append(f"{filename}:{node.lineno}: forbidden call {node.func.id}()")
    return problems


def scan_engine(engine_dir: Path) -> list[str]:
    problems: list[str] = []
    for path in sorted(engine_dir.rglob("*.py")):
        problems += check_source(path.read_text(), str(path))
    return problems


def main() -> int:
    problems = scan_engine(Path(__file__).resolve().parents[1] / "engine")
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
