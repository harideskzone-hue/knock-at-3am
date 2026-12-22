"""Test 6: 'confirmed' and 'verified' cannot be created without a human review."""

import ast
from pathlib import Path

import pytest

from engine.links import CaseLink, LinkStrength
from engine.review import Decision, Review
from engine.statements import Statement, StatementLabel

REPO = Path(__file__).resolve().parents[2]


def human_review(decision: Decision = Decision.NOT_THEM, review_id: int | None = 3) -> Review:
    return Review.from_human_action(
        case_key="case-1",
        decision=decision,
        note="checked with Priya",
        reviewer="Owner",
        ts=1_700_000_000_000,
        review_id=review_id,
    )


def test_review_cannot_be_constructed_directly() -> None:
    with pytest.raises(PermissionError):
        Review(case_key="c", decision=Decision.NOT_THEM, note="", reviewer="x", ts=1)


def test_review_rejects_a_forged_gate() -> None:
    with pytest.raises(PermissionError):
        Review(case_key="c", decision=Decision.NOT_THEM, note="", reviewer="x", ts=1, gate=object())


def test_review_needs_a_named_reviewer() -> None:
    with pytest.raises(ValueError):
        Review.from_human_action(
            case_key="c", decision=Decision.NOT_THEM, note="", reviewer="  ", ts=1
        )


def test_confirmed_statement_needs_a_stored_review() -> None:
    with pytest.raises(ValueError):
        Statement(label=StatementLabel.CONFIRMED, text="Owner marked as a takeover", review=None)
    unsaved = human_review(review_id=None)
    with pytest.raises(ValueError):
        Statement.confirmed("Owner marked as a takeover", unsaved)


def test_confirmed_statement_rejects_a_fake_review() -> None:
    class FakeReview:
        id = 1
        decision = Decision.NOT_THEM

    with pytest.raises(TypeError):
        Statement(label=StatementLabel.CONFIRMED, text="x", review=FakeReview())  # type: ignore[arg-type]


def test_not_sure_does_not_confirm_anything() -> None:
    with pytest.raises(ValueError):
        Statement.confirmed("x", human_review(Decision.NOT_SURE))


def test_confirmed_statement_from_a_human_review() -> None:
    st = Statement.confirmed("Owner marked as a takeover", human_review())
    assert st.label is StatementLabel.CONFIRMED
    assert st.review is not None and st.review.id == 3


def test_other_labels_must_not_carry_a_review() -> None:
    for label in (StatementLabel.OBSERVED, StatementLabel.CALCULATED, StatementLabel.SUSPECTED):
        assert Statement(label=label, text="t", review=None).label is label
        with pytest.raises(ValueError):
            Statement(label=label, text="t", review=human_review())


def test_verified_link_needs_a_review_id() -> None:
    with pytest.raises(ValueError):
        CaseLink(strength=LinkStrength.VERIFIED, reason="r", user_a="a", user_b="b")
    with pytest.raises(ValueError):
        CaseLink(strength=LinkStrength.VERIFIED, reason="r", user_a="a", user_b="b", review_id=0)
    link = CaseLink.verified_by(human_review(), reason="r", user_a="a", user_b="b")
    assert link.strength is LinkStrength.VERIFIED and link.review_id == 3


def test_verified_by_refuses_an_unsaved_or_not_sure_review() -> None:
    with pytest.raises(ValueError):
        CaseLink.verified_by(human_review(review_id=None), reason="r", user_a="a", user_b="b")
    with pytest.raises(ValueError):
        CaseLink.verified_by(human_review(Decision.NOT_SURE), reason="r", user_a="a", user_b="b")


def test_other_strengths_exist_and_carry_no_review() -> None:
    assert {s.value for s in LinkStrength} == {"same_person", "suspected", "supported", "verified"}
    for s in (LinkStrength.SAME_PERSON, LinkStrength.SUSPECTED, LinkStrength.SUPPORTED):
        CaseLink(strength=s, reason="r", user_a="a", user_b="b")
        with pytest.raises(ValueError):
            CaseLink(strength=s, reason="r", user_a="a", user_b="b", review_id=1)


def test_learner_and_evals_code_never_reach_the_human_review_factory() -> None:
    """The learned part and the lab have no route to creating a Review (Appendix A)."""
    offenders: list[str] = []
    for folder in ("evals", "server/learner"):
        for path in (REPO / folder).rglob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                names = set()
                if isinstance(node, ast.Attribute):
                    names.add(node.attr)
                if isinstance(node, ast.Name):
                    names.add(node.id)
                if isinstance(node, ast.ImportFrom):
                    names.update(a.name for a in node.names)
                if {"from_human_action", "Review"} & names or (
                    isinstance(node, (ast.Import, ast.ImportFrom))
                    and "engine.review" in ast.unparse(node)
                ):
                    offenders.append(f"{path.relative_to(REPO)}:{getattr(node, 'lineno', 0)}")
    assert offenders == []
