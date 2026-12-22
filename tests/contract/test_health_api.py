"""GET /api/health, loopback-only binding, and the strict content security policy."""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.config import HOST, VERSION
from server.db.migrate import expected_schema_version
from server.main import uvicorn_config

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(db_path), base_url="http://127.0.0.1") as c:
        yield c


def test_health_reports_version_schema_and_database(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {
        "version": VERSION,
        "schema_version": expected_schema_version(),
        "database": {"status": "ok", "detail": None},
    }


def test_health_reports_a_missing_database_as_an_error(tmp_path: Path) -> None:
    app = create_app(tmp_path / "missing.db")
    with TestClient(app, base_url="http://127.0.0.1") as c:
        res = c.get("/api/health")
    assert res.status_code == 503
    body = res.json()
    assert body["database"]["status"] == "error"
    assert "missing" in body["database"]["detail"]
    assert body["schema_version"] is None
    assert body["version"] == VERSION
    assert not (tmp_path / "missing.db").exists(), "a health check must not create the database"


def test_health_reports_an_unmigrated_database_as_an_error(tmp_path: Path) -> None:
    from server.db.connection import Role, connect

    path = tmp_path / "empty.db"
    connect(path, Role.CORE).close()
    with TestClient(create_app(path), base_url="http://127.0.0.1") as c:
        res = c.get("/api/health")
    assert res.status_code == 503
    assert res.json()["schema_version"] == 0
    assert "migrat" in res.json()["database"]["detail"]


def test_version_matches_pyproject() -> None:
    data = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert data["project"]["version"] == VERSION


def test_server_listens_on_loopback_only() -> None:
    assert HOST == "127.0.0.1"
    assert uvicorn_config(Path("x.db")).host == "127.0.0.1"
    for path in (REPO / "server").rglob("*.py"):
        assert "0.0.0.0" not in path.read_text(), path  # noqa: S104


def test_other_host_names_are_refused(client: TestClient) -> None:
    res = client.get("/api/health", headers={"Host": "evil.example"})
    assert res.status_code == 400


def test_content_security_policy_is_strict(client: TestClient) -> None:
    csp = client.get("/api/health").headers["content-security-policy"]
    directives = {d.split()[0]: d.split()[1:] for d in csp.split(";") if d.strip()}
    assert directives["default-src"] == ["'none'"]
    for name in ("script-src", "style-src", "connect-src", "img-src", "font-src"):
        assert directives[name] == ["'self'"], name
    assert directives["base-uri"] == ["'none'"]
    assert directives["form-action"] == ["'none'"]
    assert directives["frame-ancestors"] == ["'none'"]
    for bad in ("unsafe-inline", "unsafe-eval", "http:", "https:", "*", "data:"):
        assert bad not in csp, bad


def test_other_security_headers(client: TestClient) -> None:
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["cache-control"] == "no-store"


def test_api_docs_are_off_because_they_load_scripts_from_a_cdn(client: TestClient) -> None:
    for path in ("/docs", "/redoc"):
        assert client.get(path).status_code == 404


def test_openapi_schema_describes_health(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()
    assert "/api/health" in schema["paths"]
    assert {"HealthResponse", "DatabaseStatus"} <= set(schema["components"]["schemas"])
