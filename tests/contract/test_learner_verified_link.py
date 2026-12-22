"""Ruling R9: the learner may never insert a verified link, even with a matching review.
A TEMP trigger made by the factory (before the authorizer) enforces it for the learner only."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from server.db.connection import Role, connect
from server.db.schema_check import verify_schema

VERIFIED = (
    "INSERT INTO case_link(case_id, strength, reason, user_a, user_b, review_id)"
    " VALUES (1,'verified','r','a','b',1)"
)
SUSPECTED = (
    "INSERT INTO case_link(case_id, strength, reason, user_a, user_b)"
    " VALUES (1,'suspected','r','a','b')"
)


@pytest.fixture
def paths(seeded_path: Path) -> Iterator[Path]:
    core = connect(seeded_path, Role.CORE)
    core.execute(  # review 1 is a real not_them review of 'case-1'
        "INSERT INTO case_file(id, case_key, version, tier, points, tier_reason, status,"
        " is_current) VALUES (1,'case-1',1,'check_today',100,'r','open',1)"
    )
    core.close()
    yield seeded_path


def test_learner_is_refused_a_verified_link_even_with_a_matching_review(paths: Path) -> None:
    learner = connect(paths, Role.LEARNER)
    for sql in (VERIFIED, VERIFIED.replace("INSERT", "INSERT OR REPLACE")):
        with pytest.raises(sqlite3.DatabaseError, match="learner may not"):
            learner.execute(sql)
    learner.close()
    core = connect(paths, Role.CORE)
    assert core.execute("SELECT COUNT(*) FROM case_link").fetchone()[0] == 0
    core.close()


def test_learner_cannot_drop_the_trigger(paths: Path) -> None:
    learner = connect(paths, Role.LEARNER)
    for sql in (
        "DROP TRIGGER learner_no_verified_link",
        "DROP TRIGGER temp.learner_no_verified_link",
        "DROP TRIGGER main.learner_no_verified_link",
    ):
        # "main." finds no such trigger (it is in the temp schema); the others are denied.
        with pytest.raises(sqlite3.DatabaseError, match="not authorized|no such trigger"):
            learner.execute(sql)
    with pytest.raises(sqlite3.DatabaseError, match="learner may not"):
        learner.execute(VERIFIED)  # still in force
    learner.close()


def test_learner_suspected_links_still_work(paths: Path) -> None:
    learner = connect(paths, Role.LEARNER)
    learner.execute(SUSPECTED)
    assert learner.execute("SELECT strength FROM case_link").fetchone()[0] == "suspected"
    learner.close()


def test_core_is_unaffected(paths: Path) -> None:
    core = connect(paths, Role.CORE)
    core.execute(VERIFIED)  # core with a real, matching not_them review may verify
    assert core.execute("SELECT strength FROM case_link").fetchone()[0] == "verified"
    core.close()


def test_a_learner_connection_does_not_change_the_stored_schema(paths: Path) -> None:
    learner = connect(paths, Role.LEARNER)
    learner.close()
    core = connect(paths, Role.CORE)
    assert verify_schema(core) == []
    names = [r[0] for r in core.execute("SELECT name FROM sqlite_master WHERE type='trigger'")]
    assert "learner_no_verified_link" not in names  # it lives in the temp schema only
    core.close()


@pytest.fixture
def two_cases_learner(paths: Path) -> Iterator[sqlite3.Connection]:
    """The supervisor's attack: one not_them review used to link two unrelated people."""
    c = connect(paths, Role.LEARNER)
    yield c
    c.close()


def test_supervisor_attack_one_review_cannot_link_two_unrelated_people(
    two_cases_learner: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.DatabaseError):
        two_cases_learner.execute(
            "INSERT INTO case_link(case_id, strength, reason, user_a, user_b, review_id)"
            " VALUES (1,'verified','same person','alice','bob',1)"
        )
