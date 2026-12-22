"""B3 storage: tests 2, 4, 5, 6, busy database, future records, audit, counts."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import pytest

from engine.csvparse import parse_csv
from server import ingest as ing
from server.db import audit
from server.db.connection import Role, connect
from server.ingest import (
    BusyError,
    DuplicateFile,
    EventConflict,
    FileRefused,
    Ingestor,
    LiveRejected,
    OverlapChoiceNeeded,
)
from server.places_seed import seed_places

REPO = Path(__file__).resolve().parents[2]
HEAD = "user,time,city,success\n"
NOW = 1_800_000_000_000  # a fixed "now" so the future check is exact


@pytest.fixture
def ingestor(db_path: Path) -> Ingestor:
    conn = connect(db_path, Role.CORE)
    try:
        seed_places(conn)
    finally:
        conn.close()
    return Ingestor(db_path, clock=lambda: NOW)


def rows(path: Path, sql: str, *args: object) -> list[sqlite3.Row]:
    conn = connect(path, Role.CORE)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def count(path: Path, table: str) -> int:
    return int(rows(path, f"SELECT count(*) FROM {table}")[0][0])


# ---- test 2: the real sample ------------------------------------------------------------------
def test_sample_file_is_5658_accepted_0_rejected_0_unknown(ingestor: Ingestor) -> None:
    data = (REPO / "samples" / "sample_logins.csv").read_bytes()
    out = ingestor.import_csv(data, "sample_logins.csv")
    assert (out.records, out.rows_ok, out.rows_bad, out.rows_skipped, out.unknown_city) == (
        5658,
        5658,
        0,
        0,
        0,
    )
    assert count(ingestor.db_path, "event") == 5658
    assert count(ingestor.db_path, "rejected_row") == 0


# ---- test 4 at storage level: counts add up and raw_text is the exact original -----------------
def test_every_record_is_accounted_for_and_raw_text_is_exact(ingestor: Ingestor) -> None:
    data = (REPO / "samples" / "messy_logins.csv").read_bytes()
    out = ingestor.import_csv(data, "messy_logins.csv")
    assert out.rows_ok + out.rows_bad + out.rows_skipped == out.records == 42
    text = data.decode("utf-8")
    for r in rows(ingestor.db_path, "SELECT raw_text, line_no FROM event"):
        assert r["raw_text"] in text
    for r in rows(ingestor.db_path, "SELECT raw_text, line_no, reason FROM rejected_row"):
        assert r["raw_text"] in text and r["reason"]
    stored = rows(ingestor.db_path, "SELECT line_no, raw_text FROM event ORDER BY line_no")
    parsed = parse_csv(data)
    assert [(r["line_no"], r["raw_text"]) for r in stored] == sorted(
        (x.line_no, x.raw_text) for x in parsed.rows
    )


def test_five_identical_failures_in_the_same_second_are_five_records(ingestor: Ingestor) -> None:
    text = HEAD + "ravi,2026-01-02 10:00:00,Chennai,false\n" * 5
    out = ingestor.import_csv(text.encode(), "five.csv")
    assert out.rows_ok == 5
    keys = [r[0] for r in rows(ingestor.db_path, "SELECT order_key FROM event ORDER BY id")]
    assert len(set(keys)) == 5
    assert [k.split("\x1f")[-1] for k in keys] == [f"{i:010d}" for i in range(5)]


# ---- places -----------------------------------------------------------------------------------
def test_unknown_city_is_kept_with_no_place_and_counted(ingestor: Ingestor) -> None:
    text = HEAD + "a,2026-01-02 10:00,Atlantis,true\nb,2026-01-02 10:01,Chennai,true\n"
    out = ingestor.import_csv(text.encode(), "c.csv")
    assert (out.rows_ok, out.unknown_city) == (2, 1)
    got = {r["city_raw"]: r["place_id"] for r in rows(ingestor.db_path, "SELECT * FROM event")}
    assert got["Atlantis"] is None and got["Chennai"] is not None


# ---- same file twice, one transaction, audit ---------------------------------------------------
def test_same_file_twice_is_refused_naming_the_first_import(ingestor: Ingestor) -> None:
    data = (HEAD + "a,2026-01-02 10:00,Chennai,true\n").encode()
    first = ingestor.import_csv(data, "one.csv")
    with pytest.raises(DuplicateFile) as exc:
        ingestor.import_csv(data, "renamed.csv")
    assert exc.value.earlier_batch_id == first.batch_id
    assert "one.csv" in str(exc.value) and str(first.batch_id) in str(exc.value)
    assert count(ingestor.db_path, "event") == 1 and count(ingestor.db_path, "import_batch") == 1


def test_refused_files_write_nothing(ingestor: Ingestor) -> None:
    for data in (b"", b"a,b\n1,2\n", (HEAD + "a,12/25/2026 10:00,Chennai,true\n").encode()):
        with pytest.raises(FileRefused):
            ingestor.import_csv(data, "bad.csv")
    assert (
        count(ingestor.db_path, "import_batch") == 0 and count(ingestor.db_path, "audit_log") == 0
    )


def test_one_audit_row_per_import_in_the_same_transaction(ingestor: Ingestor) -> None:
    data = (HEAD + "a,2026-01-02 10:00,Chennai,true\n").encode()
    out = ingestor.import_csv(data, "one.csv")
    log = rows(ingestor.db_path, "SELECT action, target, detail FROM audit_log")
    assert len(log) == 1 and log[0]["action"] == "import"
    assert log[0]["target"] == f"import_batch:{out.batch_id}" and "one.csv" in log[0]["detail"]
    conn = connect(ingestor.db_path, Role.CORE)
    try:
        assert audit.verify(conn) is None
    finally:
        conn.close()


def test_dry_run_reports_without_writing(ingestor: Ingestor) -> None:
    data = (HEAD + "a,2026-01-02 10:00,Chennai,true\nb,bad,Chennai,true\n").encode()
    out = ingestor.import_csv(data, "p.csv", dry_run=True)
    assert (out.rows_ok, out.rows_bad, out.dry_run, out.batch_id) == (1, 1, True, None)
    assert count(ingestor.db_path, "event") == 0 and count(ingestor.db_path, "audit_log") == 0
    ingestor.import_csv(data, "p.csv")  # the real import still works afterwards


# ---- test 6: overlapping files ----------------------------------------------------------------
def csv_of(*lines: str) -> bytes:
    return (HEAD + "\n".join(lines) + "\n").encode()


def test_overlap_k_copies_in_file_m_in_database_adds_max_0_k_minus_m(ingestor: Ingestor) -> None:
    row = "ravi,2026-01-02 10:00,Chennai,false"
    ingestor.import_csv(csv_of(row, row), "first.csv")  # m = 2
    out = ingestor.import_csv(
        csv_of(row, row, row, row, "z,2026-01-02 10:05,Chennai,true"), "b.csv", overlap="skip"
    )
    assert (out.rows_ok, out.rows_skipped, out.rows_bad) == (3, 2, 0)  # k=4, m=2: add 2, plus z
    assert count(ingestor.db_path, "event") == 2 + 3
    skipped = rows(ingestor.db_path, "SELECT line_no, reason FROM rejected_row ORDER BY id")
    assert [(r["line_no"], r["reason"]) for r in skipped] == [
        (2, "already imported"),
        (3, "already imported"),
    ]
    ordkeys = [
        r[0]
        for r in rows(
            ingestor.db_path, "SELECT order_key FROM event WHERE user_name='ravi' ORDER BY id"
        )
    ]
    assert [k.split("\x1f")[-1] for k in ordkeys] == [f"{i:010d}" for i in range(4)]  # continues


def test_fewer_copies_than_the_database_adds_nothing(ingestor: Ingestor) -> None:
    row = "ravi,2026-01-02 10:00,Chennai,false"
    ingestor.import_csv(csv_of(row, row, row), "first.csv")
    out = ingestor.import_csv(
        csv_of(row, "q,2026-01-02 10:01,Chennai,true"), "b.csv", overlap="skip"
    )
    assert (out.rows_ok, out.rows_skipped) == (1, 1)


def test_keep_all_stores_every_copy(ingestor: Ingestor) -> None:
    row = "ravi,2026-01-02 10:00,Chennai,false"
    ingestor.import_csv(csv_of(row, row), "first.csv")
    out = ingestor.import_csv(csv_of(row, row, row), "b.csv", overlap="keep_all")
    assert (out.rows_ok, out.rows_skipped) == (3, 0)
    assert count(ingestor.db_path, "event") == 5


def test_split_minute_exports_with_no_seconds_show_the_skipped_count(ingestor: Ingestor) -> None:
    """Two exports split in the middle of one minute. Times have no seconds, so three failed
    logins in one minute look identical. The skipped count is shown, never hidden, and the
    keep-all option stores them."""
    fail = "ravi,2026-01-02 10:00,Chennai,false"
    export_a = csv_of(fail, fail, "x,2026-01-02 09:59,Chennai,true")  # first half of the minute
    export_b = csv_of(fail, "y,2026-01-02 10:01,Chennai,true")  # a third failure, 2nd half
    ingestor.import_csv(export_a, "a.csv")
    preview = ingestor.import_csv(export_b, "b.csv", dry_run=True)
    assert preview.rows_skipped == 1 and preview.rows_skipped_failed == 1
    assert preview.needs_choice is True  # a failed login would be skipped: the owner decides
    assert "failed" in preview.summary().lower() and "1" in preview.summary()
    with pytest.raises(OverlapChoiceNeeded) as exc:  # Part A2: never decided for the owner
        ingestor.import_csv(export_b, "b.csv")
    assert (exc.value.rows_skipped, exc.value.rows_skipped_failed) == (1, 1)
    assert count(ingestor.db_path, "event") == 3  # nothing from export_b was stored
    kept = ingestor.import_csv(export_b, "b.csv", overlap="keep_all")
    assert kept.rows_skipped == 0
    fails = rows(ingestor.db_path, "SELECT count(*) FROM event WHERE user_key='ravi'")[0][0]
    assert fails == 3  # nothing lost with keep-all: three real failures are all stored


def test_disjoint_exports_with_distinct_times_skip_nothing(ingestor: Ingestor) -> None:
    ingestor.import_csv(csv_of("a,2026-01-02 10:00:01,Chennai,false"), "a.csv")
    out = ingestor.import_csv(csv_of("a,2026-01-02 10:00:02,Chennai,false"), "b.csv")
    assert (out.rows_ok, out.rows_skipped) == (1, 0)


def test_rows_with_event_ids_are_not_overlap_skipped_by_content(ingestor: Ingestor) -> None:
    a = "ravi,2026-01-02 10:00,Chennai,false,e-1"
    b = "ravi,2026-01-02 10:00,Chennai,false,e-2"
    head = "user,time,city,success,event_id\n"
    ingestor.import_csv((head + a + "\n").encode(), "a.csv")
    out = ingestor.import_csv((head + b + "\n").encode(), "b.csv")
    assert (out.rows_ok, out.rows_skipped) == (1, 0)


def test_repeated_event_id_same_content_is_skipped_different_is_rejected(
    ingestor: Ingestor,
) -> None:
    head = "user,time,city,success,event_id\n"
    ingestor.import_csv((head + "a,2026-01-02 10:00,Chennai,true,e-1\n").encode(), "a.csv")
    out = ingestor.import_csv(
        (
            head + "a,2026-01-02 10:00,Chennai,true,e-1\na,2026-01-02 10:09,Chennai,true,e-1\n"
        ).encode(),
        "b.csv",
    )
    assert (out.rows_ok, out.rows_skipped, out.rows_bad) == (0, 1, 1)
    reasons = {r["reason"] for r in rows(ingestor.db_path, "SELECT reason FROM rejected_row")}
    assert "already imported" in reasons
    assert any("event_id" in r for r in reasons)


# ---- live records -----------------------------------------------------------------------------
LIVE = {"user": "Ravi", "time": "2026-01-02T10:00:00Z", "city": "Chennai", "success": False}


def test_two_identical_live_posts_are_both_stored(ingestor: Ingestor) -> None:
    a = ingestor.store_live([LIVE])
    b = ingestor.store_live([LIVE])
    assert a.event_ids != b.event_ids and count(ingestor.db_path, "event") == 2
    fps = [r[0] for r in rows(ingestor.db_path, "SELECT sha256 FROM import_batch")]
    assert len(set(fps)) == 2 and all(f.startswith("live:") for f in fps)
    assert count(ingestor.db_path, "audit_log") == 2


def test_live_event_id_replay_returns_the_stored_record_and_a_conflict_is_refused(
    ingestor: Ingestor,
) -> None:
    item = {**LIVE, "event_id": "e-77"}
    first = ingestor.store_live([item])
    again = ingestor.store_live([item])
    assert again.event_ids == first.event_ids and again.duplicates == [True]
    assert count(ingestor.db_path, "event") == 1 and count(ingestor.db_path, "import_batch") == 1
    with pytest.raises(EventConflict):
        ingestor.store_live([{**item, "city": "Madurai"}])
    assert count(ingestor.db_path, "event") == 1


def test_live_batches_are_all_or_nothing(ingestor: Ingestor) -> None:
    with pytest.raises(LiveRejected) as exc:
        ingestor.store_live([LIVE, {**LIVE, "time": "not a time"}])
    assert "item 2" in str(exc.value)
    assert count(ingestor.db_path, "event") == 0 and count(ingestor.db_path, "import_batch") == 0


def test_live_validation_matches_the_csv_rules(ingestor: Ingestor) -> None:
    for bad in (
        {**LIVE, "user": ""},
        {**LIVE, "success": "maybe"},
        {**LIVE, "city": ""},
        {**LIVE, "user": "a\x07b"},
        {k: v for k, v in LIVE.items() if k != "city"},
        {**LIVE, "surprise": 1},
    ):
        with pytest.raises(LiveRejected):
            ingestor.store_live([bad])
    assert count(ingestor.db_path, "event") == 0


# ---- clock problems ----------------------------------------------------------------------------
def test_records_more_than_five_minutes_in_the_future_are_stored_and_flagged(
    ingestor: Ingestor, db_path: Path
) -> None:
    from datetime import UTC, datetime

    def iso(ms: int) -> str:
        return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    out = ingestor.store_live(
        [
            {**LIVE, "time": iso(NOW + 299_000)},  # within 5 minutes: fine
            {**LIVE, "time": iso(NOW + 301_000)},  # beyond: flagged but stored
        ]
    )
    assert len(out.event_ids) == 2 and out.clock_problems == 1
    flagged = rows(db_path, "SELECT count(*) FROM event WHERE ts_utc > received_at + 300000")
    assert flagged[0][0] == 1


# ---- busy database -----------------------------------------------------------------------------
def test_a_busy_database_gives_busy_error_and_stores_nothing(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    seed_places(conn)
    holder = connect(db_path, Role.CORE)
    holder.execute("BEGIN IMMEDIATE")  # another connection holds the write lock
    try:
        ingestor = Ingestor(db_path, clock=lambda: NOW, write_timeout=0.3)
        started = time.monotonic()
        with pytest.raises(BusyError, match="not stored, send again"):
            ingestor.store_live([LIVE])
        assert 0.25 < time.monotonic() - started < 3
        with pytest.raises(BusyError):
            ingestor.import_csv(csv_of("a,2026-01-02 10:00,Chennai,true"), "x.csv")
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert count(db_path, "event") == 0
    conn.close()
    assert Ingestor(db_path, clock=lambda: NOW).store_live([LIVE]).event_ids  # recovers


def test_a_live_record_waits_for_a_long_write_and_is_then_stored(db_path: Path) -> None:
    conn = connect(db_path, Role.CORE)
    seed_places(conn)
    conn.close()
    release = threading.Event()
    started = threading.Event()

    def hold() -> None:
        def hook() -> None:
            started.set()
            release.wait(10)

        Ingestor(db_path, clock=lambda: NOW, before_commit=hook).import_csv(
            csv_of("a,2026-01-02 10:00,Chennai,true"), "big.csv"
        )

    t = threading.Thread(target=hold)
    t.start()
    assert started.wait(10)
    threading.Timer(0.6, release.set).start()
    begin = time.monotonic()
    out = Ingestor(db_path, clock=lambda: NOW, write_timeout=30).store_live([LIVE])
    waited = time.monotonic() - begin
    t.join()
    assert out.event_ids and 0.4 < waited < 5
    assert count(db_path, "event") == 2


def test_module_exports_what_the_api_needs() -> None:
    assert hasattr(ing, "ImportOutcome") and hasattr(ing, "LiveOutcome")


# ---- Part A1 end to end: a stray quote can never hide the rows after it ------------------------
def test_a_stray_quote_before_4998_rows_hides_nothing(ingestor: Ingestor) -> None:
    rows = "".join(
        f"u{i % 40},2026-01-0{1 + i % 5} {i % 24:02d}:{i % 60:02d}:{(i * 7) % 60:02d},Chennai,"
        f"{'false' if i % 3 else 'true'}\n"
        for i in range(4998)
    )
    out = ingestor.import_csv((HEAD + '"\n' + rows).encode(), "quote.csv", overlap="keep_all")
    assert (out.rows_ok, out.rows_bad) == (4998, 1)
    assert count(ingestor.db_path, "event") == 4998


# ---- Part A2: skipping a failed login needs an explicit choice ----------------------------------
FAIL_ROW = "ravi,2026-01-02 10:00,Chennai,false"
OK_ROW = "ana,2026-01-02 10:00,Chennai,true"


def test_a_skip_that_would_drop_a_failed_login_stores_nothing_until_chosen(
    ingestor: Ingestor,
) -> None:
    ingestor.import_csv(csv_of(FAIL_ROW), "a.csv")
    again = csv_of(FAIL_ROW, OK_ROW)
    with pytest.raises(OverlapChoiceNeeded) as exc:
        ingestor.import_csv(again, "b.csv")
    e = exc.value
    assert (e.records, e.rows_skipped, e.rows_skipped_failed) == (2, 1, 1)
    assert "failed" in str(e) and "skip" in str(e) and "keep" in str(e)
    assert count(ingestor.db_path, "event") == 1 and count(ingestor.db_path, "import_batch") == 1
    assert count(ingestor.db_path, "audit_log") == 1
    skipped = ingestor.import_csv(again, "b.csv", overlap="skip")
    assert (skipped.rows_ok, skipped.rows_skipped, skipped.rows_skipped_failed) == (1, 1, 1)


def test_keep_all_is_the_other_explicit_choice(ingestor: Ingestor) -> None:
    ingestor.import_csv(csv_of(FAIL_ROW), "a.csv")
    out = ingestor.import_csv(csv_of(FAIL_ROW, OK_ROW), "b.csv", overlap="keep_all")
    assert (out.rows_ok, out.rows_skipped) == (2, 0)


def test_skipping_only_successful_logins_needs_no_choice(ingestor: Ingestor) -> None:
    ingestor.import_csv(csv_of(OK_ROW), "a.csv")
    out = ingestor.import_csv(csv_of(OK_ROW, FAIL_ROW), "b.csv")
    assert (out.rows_ok, out.rows_skipped, out.rows_skipped_failed, out.needs_choice) == (
        1,
        1,
        0,
        False,
    )


def test_an_unknown_overlap_choice_is_refused(ingestor: Ingestor) -> None:
    with pytest.raises(ValueError, match="overlap"):
        ingestor.import_csv(csv_of(OK_ROW), "a.csv", overlap="maybe")  # type: ignore[arg-type]
