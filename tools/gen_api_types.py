"""Generate web/src/api/{openapi.json,schema.d.ts} from the FastAPI app.

    python tools/gen_api_types.py            write the files
    python tools/gen_api_types.py --check    fail if the committed files are stale

TypeScript API types are always generated from the server's schema, never handwritten.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / "web"
API_DIR = WEB / "src" / "api"
FILES = ("openapi.json", "schema.d.ts")


def build_openapi() -> str:
    from server.app import create_app

    schema = create_app(Path("unused.db"), web_dist=None).openapi()
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def generate(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    spec = out_dir / "openapi.json"
    spec.write_text(build_openapi())
    subprocess.run(
        [
            "pnpm",
            "--dir",
            str(WEB),
            "exec",
            "openapi-typescript",
            str(spec),
            "-o",
            str(out_dir / "schema.d.ts"),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def check(committed: Path = API_DIR) -> list[str]:
    """Names of committed files that are missing or differ from a fresh generation."""
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp)
        generate(fresh)
        problems: list[str] = []
        for name in FILES:
            target = committed / name
            if not target.is_file():
                problems.append(f"{name}: missing")
            elif target.read_text() != (fresh / name).read_text():
                problems.append(f"{name}: stale")
        return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--dir", type=Path, default=API_DIR)
    args = parser.parse_args()
    if args.check:
        problems = check(args.dir)
        for p in problems:
            print(f"generated API types out of date: {p}. Run `make gen`.")
        return 1 if problems else 0
    generate(args.dir)
    print(f"wrote {', '.join(FILES)} in {args.dir}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(REPO))
    sys.exit(main())
