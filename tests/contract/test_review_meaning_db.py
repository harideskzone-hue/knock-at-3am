"""Fix 1 in the database: a verified link needs a review whose decision is not_them,
including through raw SQL, for the core role and the learner role."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from server.db.connection import Role, VizhiConnection, connect

LINK = (
    "INSERT INTO case_link(case_id, strength, reason, user_a, user_b, review_id)"
    " VALUES (1,'verified','r','a','b',?)"
)


@pytest.fixture(params=[Role.CORE, Role.LEARNER])
def conn(request: pytest.FixtureRequest, seeded_path: Path) -> Iterator[sqlite3.Connection]:
    core = connect(seeded_path, Role.CORE)
    core.execute(
        "INSERT INTO review(id, case_key, decision, note, reviewer, ts)"
        " VALUES (2,'case-1','it_was_them','fine','Owner',1),"
        "        (3,'case-1','not_sure','unsure','Owner',2)"
    )
    core.execute(
        "INSERT INTO case_file(id, case_key, version, tier, points, tier_reason, status,"
        " is_current)"
        " VALUES (1,'case-1',1,'check_today',100,'r','open',1)"
    )
    core.close()
    c = connect(seeded_path, request.param)
    yield c
    c.close()


def test_verified_link_with_a_not_them_review_is_accepted_for_core_only(
    conn: sqlite3.Connection,
) -> None:
    assert isinstance(conn, VizhiConnection)
    if conn.role is Role.LEARNER:  # R9
        with pytest.raises(sqlite3.DatabaseError, match="learner may not"):
            conn.execute(LINK, (1,))
        assert conn.execute("SELECT COUNT(*) FROM case_link").fetchone()[0] == 0
    else:
        conn.execute(LINK, (1,))  # review 1 is not_them
        assert conn.execute("SELECT COUNT(*) FROM case_link").fetchone()[0] == 1


@pytest.mark.parametrize("review_id", [2, 3])
def test_verified_link_with_it_was_them_or_not_sure_is_refused(
    conn: sqlite3.Connection, review_id: int
) -> None:
    with pytest.raises(sqlite3.DatabaseError, match="not_them|learner may not"):
        conn.execute(LINK, (review_id,))
    with pytest.raises(sqlite3.DatabaseError, match="not_them|learner may not"):
        conn.execute(LINK.replace("INSERT", "INSERT OR REPLACE"), (review_id,))
    assert conn.execute("SELECT COUNT(*) FROM case_link").fetchone()[0] == 0


def test_verified_link_without_or_with_a_missing_review_is_refused(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute(LINK, (None,))
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute(LINK, (999,))


@pytest.fixture
def core_conn(seeded_path: Path, conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    c = connect(seeded_path, Role.CORE)
    yield c
    c.close()


def test_the_learner_cannot_upgrade_a_link_at_all(
    seeded_path: Path, core_conn: sqlite3.Connection
) -> None:
    """Only core may change an existing link (the learner may only move is_current)."""
    core_conn.execute(
        "INSERT INTO case_link(case_id, strength, reason, user_a, user_b)"
        " VALUES (1,'suspected','r','a','b')"
    )
    learner = connect(seeded_path, Role.LEARNER)
    with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
        learner.execute("UPDATE case_link SET strength='verified', review_id=1 WHERE id=1")
    learner.close()
    assert core_conn.execute("SELECT strength FROM case_link").fetchone()[0] == "suspected"


@pytest.mark.parametrize("review_id", [2, 3])
def test_an_existing_link_cannot_be_upgraded_to_verified_with_the_wrong_review(
    core_conn: sqlite3.Connection, review_id: int
) -> None:
    conn = core_conn
    conn.execute(
        "INSERT INTO case_link(case_id, strength, reason, user_a, user_b)"
        " VALUES (1,'suspected','r','a','b')"
    )
    with pytest.raises(sqlite3.DatabaseError, match="not_them"):
        conn.execute(
            "UPDATE case_link SET strength='verified', review_id=? WHERE id=1", (review_id,)
        )
    assert conn.execute("SELECT strength FROM case_link").fetchone()[0] == "suspected"
    conn.execute("UPDATE case_link SET strength='verified', review_id=1 WHERE id=1")
    assert conn.execute("SELECT strength FROM case_link").fetchone()[0] == "verified"


def test_a_review_cannot_be_rewritten_to_change_its_meaning(seeded_path: Path) -> None:
    core = connect(seeded_path, Role.CORE)
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        core.execute("UPDATE review SET decision='not_them' WHERE id=1")
    core.close()
