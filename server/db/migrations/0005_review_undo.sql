-- Phase 7: undoing a review is a new row, never a change. Insert-only.
CREATE TABLE review_undo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id INTEGER NOT NULL UNIQUE REFERENCES review(id),
    reviewer TEXT NOT NULL CHECK (length(trim(reviewer)) > 0),
    ts INTEGER NOT NULL
);
CREATE INDEX review_case_key ON review(case_key, id);

CREATE TRIGGER review_undo_no_update BEFORE UPDATE ON review_undo
BEGIN
    SELECT RAISE(ABORT, 'review_undo is insert-only: UPDATE refused');
END;
CREATE TRIGGER review_undo_no_delete BEFORE DELETE ON review_undo
BEGIN
    SELECT RAISE(ABORT, 'review_undo is insert-only: DELETE refused');
END;
