-- Migration 0003: close the holes found when the learner role was attacked.

-- 1. A verified link needs a not_them review OF THE SAME CASE (replaces the 0002 triggers).
DROP TRIGGER case_link_verified_needs_not_them_insert;
DROP TRIGGER case_link_verified_needs_not_them_update;
CREATE TRIGGER case_link_verified_needs_not_them_insert BEFORE INSERT ON case_link
WHEN NEW.strength = 'verified' AND NOT EXISTS (
    SELECT 1 FROM review r JOIN case_file c ON c.id = NEW.case_id
    WHERE r.id = NEW.review_id AND r.decision = 'not_them' AND r.case_key = c.case_key
)
BEGIN
    SELECT RAISE(ABORT, 'a verified link needs a review whose decision is not_them, from the same case');
END;
CREATE TRIGGER case_link_verified_needs_not_them_update BEFORE UPDATE ON case_link
WHEN NEW.strength = 'verified' AND NOT EXISTS (
    SELECT 1 FROM review r JOIN case_file c ON c.id = NEW.case_id
    WHERE r.id = NEW.review_id AND r.decision = 'not_them' AND r.case_key = c.case_key
)
BEGIN
    SELECT RAISE(ABORT, 'a verified link needs a review whose decision is not_them, from the same case');
END;

-- 2. Trust (an owner-confirmed trip) needs a review whose decision is it_was_them.
CREATE TRIGGER trust_needs_it_was_them_insert BEFORE INSERT ON trust
WHEN NOT EXISTS (SELECT 1 FROM review WHERE id = NEW.review_id AND decision = 'it_was_them')
BEGIN
    SELECT RAISE(ABORT, 'trust needs a review whose decision is it_was_them');
END;
CREATE TRIGGER trust_needs_it_was_them_update BEFORE UPDATE ON trust
WHEN NOT EXISTS (SELECT 1 FROM review WHERE id = NEW.review_id AND decision = 'it_was_them')
BEGIN
    SELECT RAISE(ABORT, 'trust needs a review whose decision is it_was_them');
END;

-- 3. Skipped duplicates are counted apart from bad rows (Phase 1).
ALTER TABLE import_batch ADD COLUMN rows_skipped INTEGER NOT NULL DEFAULT 0;

-- 4. Learned rows are only ever added (old versions stay; only is_current moves).
--    INSERT OR REPLACE deletes the old row without the authorizer seeing a DELETE, so the tables
--    the learner may insert into refuse deletes outright. Needs recursive_triggers ON, as always.
CREATE TRIGGER assessment_never_deleted BEFORE DELETE ON assessment
BEGIN SELECT RAISE(ABORT, 'assessment rows are never deleted: DELETE refused'); END;
CREATE TRIGGER case_file_never_deleted BEFORE DELETE ON case_file
BEGIN SELECT RAISE(ABORT, 'case_file rows are never deleted: DELETE refused'); END;
CREATE TRIGGER case_member_never_deleted BEFORE DELETE ON case_member
BEGIN SELECT RAISE(ABORT, 'case_member rows are never deleted: DELETE refused'); END;
CREATE TRIGGER case_alert_never_deleted BEFORE DELETE ON case_alert
BEGIN SELECT RAISE(ABORT, 'case_alert rows are never deleted: DELETE refused'); END;
CREATE TRIGGER case_link_never_deleted BEFORE DELETE ON case_link
BEGIN SELECT RAISE(ABORT, 'case_link rows are never deleted: DELETE refused'); END;
CREATE TRIGGER learning_state_never_deleted BEFORE DELETE ON learning_state
BEGIN SELECT RAISE(ABORT, 'learning_state rows are never deleted: DELETE refused'); END;
CREATE TRIGGER checkpoint_never_deleted BEFORE DELETE ON checkpoint
BEGIN SELECT RAISE(ABORT, 'checkpoint rows are never deleted: DELETE refused'); END;
CREATE TRIGGER blind_spot_never_deleted BEFORE DELETE ON blind_spot
BEGIN SELECT RAISE(ABORT, 'blind_spot rows are never deleted: DELETE refused'); END;
