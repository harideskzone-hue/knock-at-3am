-- A "verified" link rests on a human review, and only a review whose decision is not_them
-- ("confirmed takeover") can support it. it_was_them and not_sure never can.
-- Enforced here because a CHECK constraint cannot look at another table. `review` is insert-only,
-- so a stored decision can never be changed afterwards. Applies to every role and to raw SQL.
CREATE TRIGGER case_link_verified_needs_not_them_insert BEFORE INSERT ON case_link
WHEN NEW.strength = 'verified'
    AND COALESCE((SELECT decision FROM review WHERE id = NEW.review_id), '') <> 'not_them'
BEGIN
    SELECT RAISE(ABORT, 'a verified link needs a review whose decision is not_them');
END;
CREATE TRIGGER case_link_verified_needs_not_them_update BEFORE UPDATE ON case_link
WHEN NEW.strength = 'verified'
    AND COALESCE((SELECT decision FROM review WHERE id = NEW.review_id), '') <> 'not_them'
BEGIN
    SELECT RAISE(ABORT, 'a verified link needs a review whose decision is not_them');
END;
