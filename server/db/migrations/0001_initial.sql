-- VIZHI schema v1 (blueprint section 12). Times are UTC milliseconds (INTEGER).

-- REFERENCE
CREATE TABLE place (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    city TEXT NOT NULL,
    country TEXT NOT NULL,
    lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon REAL NOT NULL CHECK (lon BETWEEN -180 AND 180)
);
CREATE TABLE place_alias (
    alias TEXT PRIMARY KEY,
    place_id INTEGER NOT NULL REFERENCES place(id)
);
CREATE TABLE eval_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code_sha TEXT NOT NULL,
    model_sha TEXT NOT NULL,
    world TEXT NOT NULL,
    seeds TEXT NOT NULL,
    frozen_at INTEGER,
    metrics_json TEXT NOT NULL
);
CREATE TABLE setting (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    changed_at INTEGER NOT NULL
);

-- INSERT ONLY: facts
CREATE TABLE import_batch (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    rows_ok INTEGER NOT NULL CHECK (rows_ok >= 0),
    rows_bad INTEGER NOT NULL CHECK (rows_bad >= 0),
    imported_at INTEGER NOT NULL
);
CREATE TABLE event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES import_batch(id),
    line_no INTEGER NOT NULL CHECK (line_no >= 1),
    raw_text TEXT NOT NULL,
    order_key TEXT NOT NULL UNIQUE,
    user_key TEXT NOT NULL,
    user_name TEXT NOT NULL,
    ts_utc INTEGER NOT NULL CHECK (ts_utc >= 0),
    received_at INTEGER NOT NULL,
    city_raw TEXT NOT NULL,
    place_id INTEGER REFERENCES place(id),
    success INTEGER NOT NULL CHECK (success IN (0, 1)),
    event_id TEXT UNIQUE,
    ip TEXT,
    device_id TEXT,
    session_id TEXT
);
CREATE INDEX event_user_ts ON event(user_key, ts_utc);
CREATE TABLE rejected_row (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES import_batch(id),
    line_no INTEGER NOT NULL CHECK (line_no >= 1),
    raw_text TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE alert (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_key TEXT NOT NULL UNIQUE,
    rule TEXT NOT NULL CHECK (rule IN ('BURST', 'TWO_CITY', 'NIGHT')),
    user_key TEXT NOT NULL,
    trigger_event_id INTEGER NOT NULL REFERENCES event(id),
    fired_ts INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    reason TEXT NOT NULL,
    params_json TEXT NOT NULL,
    rule_version TEXT NOT NULL
);
CREATE TABLE alert_event (
    alert_id INTEGER NOT NULL REFERENCES alert(id),
    seq INTEGER NOT NULL CHECK (seq >= 0),
    event_id INTEGER NOT NULL REFERENCES event(id),
    role TEXT NOT NULL CHECK (role IN ('trigger', 'extension')),
    added_at INTEGER NOT NULL,
    PRIMARY KEY (alert_id, seq)
);
CREATE TABLE alert_note (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id INTEGER NOT NULL REFERENCES alert(id),
    kind TEXT NOT NULL CHECK (kind IN ('merged_with', 'late_record')),
    detail TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
-- The only source of "confirmed"
CREATE TABLE review (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_key TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('it_was_them', 'not_them', 'not_sure')),
    note TEXT NOT NULL,
    reviewer TEXT NOT NULL CHECK (length(trim(reviewer)) > 0),
    ts INTEGER NOT NULL
);
CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    detail TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);

-- VERSIONED: learned output. New versions are added; is_current moves.
CREATE TABLE assessment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES event(id),
    version INTEGER NOT NULL,
    model_version TEXT NOT NULL,
    place_bits REAL NOT NULL,
    time_bits REAL NOT NULL,
    points_json TEXT NOT NULL,
    low_pts INTEGER NOT NULL,
    high_pts INTEGER NOT NULL,
    quality TEXT NOT NULL CHECK (quality IN ('high', 'medium', 'low')),
    caused_by TEXT NOT NULL,
    is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
    UNIQUE (event_id, version)
);
CREATE TABLE case_file (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_key TEXT NOT NULL,
    version INTEGER NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('act_now', 'check_today', 'for_the_record')),
    points INTEGER NOT NULL,
    tier_reason TEXT NOT NULL,
    status TEXT NOT NULL,
    is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
    UNIQUE (case_key, version)
);
CREATE TABLE case_member (
    case_id INTEGER NOT NULL REFERENCES case_file(id),
    event_id INTEGER NOT NULL REFERENCES event(id),
    PRIMARY KEY (case_id, event_id)
);
CREATE TABLE case_alert (
    case_id INTEGER NOT NULL REFERENCES case_file(id),
    alert_id INTEGER NOT NULL REFERENCES alert(id),
    PRIMARY KEY (case_id, alert_id)
);
CREATE TABLE case_link (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL REFERENCES case_file(id),
    strength TEXT NOT NULL
        CHECK (strength IN ('same_person', 'suspected', 'supported', 'verified')),
    reason TEXT NOT NULL,
    user_a TEXT NOT NULL,
    user_b TEXT NOT NULL,
    place_id INTEGER REFERENCES place(id),
    review_id INTEGER REFERENCES review(id),
    -- "verified" needs a real review; no other strength may carry one
    CHECK ((strength = 'verified') = (review_id IS NOT NULL))
);
CREATE TABLE learning_state (
    event_id INTEGER NOT NULL REFERENCES event(id),
    version INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('learned', 'held', 'confirmed', 'rejected')),
    PRIMARY KEY (event_id, version)
);
CREATE TABLE checkpoint (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    through_order_key TEXT NOT NULL,
    model_version TEXT NOT NULL,
    state_blob BLOB NOT NULL,
    sha256 TEXT NOT NULL
);
CREATE TABLE trust (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_key TEXT NOT NULL,
    place_id INTEGER NOT NULL REFERENCES place(id),
    valid_from INTEGER NOT NULL,
    valid_to INTEGER NOT NULL,
    review_id INTEGER NOT NULL REFERENCES review(id),
    CHECK (valid_to > valid_from)
);
CREATE TABLE blind_spot (
    user_key TEXT NOT NULL,
    checkpoint_id INTEGER NOT NULL REFERENCES checkpoint(id),
    place_class TEXT NOT NULL,
    context TEXT NOT NULL,
    hour INTEGER NOT NULL CHECK (hour BETWEEN 0 AND 23),
    tier TEXT NOT NULL CHECK (tier IN ('act_now', 'check_today', 'for_the_record', 'quiet')),
    PRIMARY KEY (user_key, checkpoint_id, place_class, context, hour)
);

-- Layer 1 of 3: insert-only triggers (blueprint section 12).
-- Needs PRAGMA recursive_triggers=ON on every connection, or INSERT OR REPLACE slips past
-- the delete trigger. The connection factory sets it. schema_migration is protected the same
-- way by migrate.py, because it exists before this file runs.
CREATE TRIGGER import_batch_no_update BEFORE UPDATE ON import_batch
BEGIN
    SELECT RAISE(ABORT, 'import_batch is insert-only: UPDATE refused');
END;
CREATE TRIGGER import_batch_no_delete BEFORE DELETE ON import_batch
BEGIN
    SELECT RAISE(ABORT, 'import_batch is insert-only: DELETE refused');
END;
CREATE TRIGGER event_no_update BEFORE UPDATE ON event
BEGIN
    SELECT RAISE(ABORT, 'event is insert-only: UPDATE refused');
END;
CREATE TRIGGER event_no_delete BEFORE DELETE ON event
BEGIN
    SELECT RAISE(ABORT, 'event is insert-only: DELETE refused');
END;
CREATE TRIGGER rejected_row_no_update BEFORE UPDATE ON rejected_row
BEGIN
    SELECT RAISE(ABORT, 'rejected_row is insert-only: UPDATE refused');
END;
CREATE TRIGGER rejected_row_no_delete BEFORE DELETE ON rejected_row
BEGIN
    SELECT RAISE(ABORT, 'rejected_row is insert-only: DELETE refused');
END;
CREATE TRIGGER alert_no_update BEFORE UPDATE ON alert
BEGIN
    SELECT RAISE(ABORT, 'alert is insert-only: UPDATE refused');
END;
CREATE TRIGGER alert_no_delete BEFORE DELETE ON alert
BEGIN
    SELECT RAISE(ABORT, 'alert is insert-only: DELETE refused');
END;
CREATE TRIGGER alert_event_no_update BEFORE UPDATE ON alert_event
BEGIN
    SELECT RAISE(ABORT, 'alert_event is insert-only: UPDATE refused');
END;
CREATE TRIGGER alert_event_no_delete BEFORE DELETE ON alert_event
BEGIN
    SELECT RAISE(ABORT, 'alert_event is insert-only: DELETE refused');
END;
CREATE TRIGGER alert_note_no_update BEFORE UPDATE ON alert_note
BEGIN
    SELECT RAISE(ABORT, 'alert_note is insert-only: UPDATE refused');
END;
CREATE TRIGGER alert_note_no_delete BEFORE DELETE ON alert_note
BEGIN
    SELECT RAISE(ABORT, 'alert_note is insert-only: DELETE refused');
END;
CREATE TRIGGER review_no_update BEFORE UPDATE ON review
BEGIN
    SELECT RAISE(ABORT, 'review is insert-only: UPDATE refused');
END;
CREATE TRIGGER review_no_delete BEFORE DELETE ON review
BEGIN
    SELECT RAISE(ABORT, 'review is insert-only: DELETE refused');
END;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is insert-only: UPDATE refused');
END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is insert-only: DELETE refused');
END;
