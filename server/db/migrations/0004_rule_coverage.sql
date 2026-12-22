-- Phase 2: which records each rule version has checked, and indexes for alert lookups.
-- Insert-only: a range is added when its records are checked, never changed or removed.
CREATE TABLE rule_coverage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_version TEXT NOT NULL CHECK (length(trim(rule_version)) > 0),
    from_event_id INTEGER NOT NULL CHECK (from_event_id >= 1),
    to_event_id INTEGER NOT NULL CHECK (to_event_id >= from_event_id),
    covered_at INTEGER NOT NULL
);
CREATE INDEX rule_coverage_version ON rule_coverage(rule_version, from_event_id, to_event_id);
CREATE INDEX alert_user_rule ON alert(user_key, rule, rule_version);
CREATE INDEX alert_event_event ON alert_event(event_id);
CREATE INDEX alert_note_alert ON alert_note(alert_id, kind);

CREATE TRIGGER rule_coverage_no_update BEFORE UPDATE ON rule_coverage
BEGIN
    SELECT RAISE(ABORT, 'rule_coverage is insert-only: UPDATE refused');
END;
CREATE TRIGGER rule_coverage_no_delete BEFORE DELETE ON rule_coverage
BEGIN
    SELECT RAISE(ABORT, 'rule_coverage is insert-only: DELETE refused');
END;
