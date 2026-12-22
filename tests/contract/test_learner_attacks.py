"""Part A5: every attack the supervisor ran as LEARNER, as a named regression test."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from server.db.connection import Role, connect

DENIED = "not authorized"


@pytest.fixture
def learner(seeded_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(seeded_path, Role.LEARNER)
    yield conn
    conn.close()


@pytest.fixture
def core_conn(seeded_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(seeded_path, Role.CORE)
    yield conn
    conn.close()


def one(conn: sqlite3.Connection, sql: str, params: tuple[object, ...] = ()) -> object:
    row = conn.execute(sql, params).fetchone()
    return None if row is None else row[0]


def add_alert(conn: sqlite3.Connection, key: str, rule: str = "NIGHT") -> None:
    conn.execute(
        "INSERT INTO alert(alert_key, rule, user_key, trigger_event_id, fired_ts, created_at,"
        " reason, params_json, rule_version) VALUES (?,?,'priya',1,1,1,'r','{}','1')",
        (key, rule),
    )


def test_attack_unique_index_on_alert_rule_cannot_be_created(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection
) -> None:
    with pytest.raises(sqlite3.DatabaseError, match=DENIED):
        learner.execute("CREATE UNIQUE INDEX one_night ON alert(rule)")
    assert one(core_conn, "SELECT name FROM sqlite_master WHERE name='one_night'") is None
    add_alert(core_conn, "NIGHT|a")  # the next NIGHT alerts still go through
    add_alert(core_conn, "NIGHT|b")
    assert one(core_conn, "SELECT COUNT(*) FROM alert WHERE rule='NIGHT'") == 2


def test_attack_place_coordinates_cannot_be_changed(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection
) -> None:
    for sql in (
        "UPDATE place SET lat = 0, lon = 0",
        "INSERT INTO place(city, country, lat, lon) VALUES ('X','Y',1,1)",
        "DELETE FROM place",
        "INSERT OR REPLACE INTO place(id, city, country, lat, lon) VALUES (1,'X','Y',1,1)",
    ):
        with pytest.raises(sqlite3.DatabaseError, match=DENIED):
            learner.execute(sql)
    assert tuple(core_conn.execute("SELECT city, lat, lon FROM place").fetchone()) == (
        "Chennai",
        13.08,
        80.27,
    )


def test_attack_setting_values_cannot_be_changed(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection
) -> None:
    core_conn.execute("INSERT INTO setting(key, value, changed_at) VALUES ('tz','Asia/Kolkata',1)")
    for sql in (
        "UPDATE setting SET value='UTC'",
        "INSERT OR REPLACE INTO setting(key, value, changed_at) VALUES ('tz','UTC',2)",
        "INSERT INTO setting(key, value, changed_at) VALUES ('far_km','1',2)",
        "DELETE FROM setting",
    ):
        with pytest.raises(sqlite3.DatabaseError, match=DENIED):
            learner.execute(sql)
    assert one(core_conn, "SELECT value FROM setting WHERE key='tz'") == "Asia/Kolkata"


def test_attack_trust_cannot_come_from_a_not_them_review(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection
) -> None:
    sql = (
        "INSERT INTO trust(user_key, place_id, valid_from, valid_to, review_id)"
        " VALUES ('priya',1,1,2,?)"
    )
    with pytest.raises(sqlite3.DatabaseError, match=DENIED):  # the learner may not touch trust
        learner.execute(sql, (1,))
    with pytest.raises(sqlite3.DatabaseError, match="it_was_them"):  # nor may anyone use not_them
        core_conn.execute(sql, (1,))
    assert one(core_conn, "SELECT COUNT(*) FROM trust") == 0
    core_conn.execute(
        "INSERT INTO review(id, case_key, decision, note, reviewer, ts)"
        " VALUES (5,'case-1','it_was_them','trip','Owner',1)"
    )
    core_conn.execute(sql, (5,))  # a real "it was them" review works
    assert one(core_conn, "SELECT COUNT(*) FROM trust") == 1
    with pytest.raises(sqlite3.DatabaseError, match="it_was_them"):
        core_conn.execute("UPDATE trust SET review_id = 1")


def make_two_cases(core_conn: sqlite3.Connection) -> None:
    for i, key in ((1, "case-A"), (2, "case-B")):
        core_conn.execute(
            "INSERT INTO case_file(id, case_key, version, tier, points, tier_reason, status,"
            " is_current) VALUES (?,?,1,'check_today',100,'r','open',1)",
            (i, key),
        )
    core_conn.execute(
        "INSERT INTO review(id, case_key, decision, note, reviewer, ts)"
        " VALUES (7,'case-A','not_them','taken over','Owner',1)"
    )


VERIFY = (
    "INSERT INTO case_link(case_id, strength, reason, user_a, user_b, review_id)"
    " VALUES (?,'verified','r','a','b',7)"
)


@pytest.mark.parametrize("role", [Role.CORE, Role.LEARNER])
def test_attack_link_in_case_b_cannot_use_a_review_of_case_a(seeded_path: Path, role: Role) -> None:
    core = connect(seeded_path, Role.CORE)
    make_two_cases(core)
    conn = core if role is Role.CORE else connect(seeded_path, Role.LEARNER)
    with pytest.raises(sqlite3.DatabaseError, match="same case|learner may not"):
        conn.execute(VERIFY, (2,))  # case-B with a review of case-A
    assert one(core, "SELECT COUNT(*) FROM case_link") == 0
    if role is Role.CORE:
        conn.execute(VERIFY, (1,))  # case-A with its own review is fine for core
        assert one(core, "SELECT COUNT(*) FROM case_link") == 1
    else:  # R9: never for the learner, even for the right case
        with pytest.raises(sqlite3.DatabaseError, match="learner may not"):
            conn.execute(VERIFY, (1,))
        core.execute(VERIFY, (1,))
    # and the link cannot be moved to case-B afterwards
    with pytest.raises(sqlite3.DatabaseError):
        core.execute("UPDATE case_link SET case_id = 2")
    core.close()
    conn.close()


def test_attack_case_link_and_case_file_rows_cannot_be_deleted(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection
) -> None:
    make_two_cases(core_conn)
    core_conn.execute(
        "INSERT INTO case_link(case_id, strength, reason, user_a, user_b)"
        " VALUES (1,'suspected','r','a','b')"
    )
    for sql in ("DELETE FROM case_link", "DELETE FROM case_file", "DELETE FROM case_member"):
        with pytest.raises(sqlite3.DatabaseError, match=DENIED):
            learner.execute(sql)
    assert one(core_conn, "SELECT COUNT(*) FROM case_link") == 1
    assert one(core_conn, "SELECT COUNT(*) FROM case_file") == 2


def test_attack_replace_cannot_overwrite_or_delete_learned_rows(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection
) -> None:
    """INSERT OR REPLACE and upsert are deletes and updates in disguise."""
    make_two_cases(core_conn)
    before = [tuple(r) for r in core_conn.execute("SELECT * FROM case_file ORDER BY id")]
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        learner.execute(
            "INSERT OR REPLACE INTO case_file(id, case_key, version, tier, points, tier_reason,"
            " status, is_current) VALUES (1,'case-A',1,'act_now',999,'forged','open',1)"
        )
    with pytest.raises(sqlite3.DatabaseError, match=DENIED):
        learner.execute(
            "INSERT INTO case_file(id, case_key, version, tier, points, tier_reason, status,"
            " is_current) VALUES (1,'case-A',1,'act_now',999,'forged','open',1)"
            " ON CONFLICT(id) DO UPDATE SET points = 999"
        )
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        learner.execute(
            "INSERT OR REPLACE INTO case_file(case_key, version, tier, points, tier_reason,"
            " status, is_current) VALUES ('case-A',1,'act_now',999,'forged','open',1)"
        )
    assert [tuple(r) for r in core_conn.execute("SELECT * FROM case_file ORDER BY id")] == before


def test_attack_indexes_cannot_be_dropped(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection
) -> None:
    for sql in ("DROP INDEX event_user_ts", "REINDEX", "ANALYZE"):
        with pytest.raises(sqlite3.DatabaseError, match=DENIED):
            learner.execute(sql)
    assert one(core_conn, "SELECT name FROM sqlite_master WHERE name='event_user_ts'")


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE evil(x)",
        "CREATE TEMP TABLE evil(x)",
        "CREATE VIEW evil AS SELECT 1",
        "CREATE INDEX evil ON assessment(version)",
        "CREATE TABLE evil AS SELECT * FROM event",
        "CREATE VIRTUAL TABLE evil USING fts5(x)",
    ],
)
def test_attack_tables_views_and_indexes_cannot_be_created(
    learner: sqlite3.Connection, core_conn: sqlite3.Connection, sql: str
) -> None:
    with pytest.raises(sqlite3.DatabaseError):
        learner.execute(sql)
    assert one(core_conn, "SELECT COUNT(*) FROM sqlite_master WHERE name='evil'") == 0


def test_attack_cannot_rewrite_learned_columns_other_than_is_current(
    learner: sqlite3.Connection,
) -> None:
    learner.execute(
        "INSERT INTO assessment(event_id, version, model_version, place_bits, time_bits,"
        " points_json, low_pts, high_pts, quality, caused_by, is_current)"
        " VALUES (1,1,'m1',2.5,-1.0,'[]',100,300,'low','arrival',1)"
    )
    learner.execute("UPDATE assessment SET is_current = 0")  # allowed: this is how versions move
    with pytest.raises(sqlite3.DatabaseError, match=DENIED):
        learner.execute("UPDATE assessment SET place_bits = 0")
    with pytest.raises(sqlite3.DatabaseError, match=DENIED):
        learner.execute("UPDATE assessment SET is_current = 0, high_pts = 0")
