"""Test 4: RequiredAlert cannot be mutated and has no score or suppression field."""

import dataclasses

import pytest

from engine.alerts import AlertExtension, AlertNote, RequiredAlert, Rule

FORBIDDEN_WORDS = ("score", "tier", "suppress", "hide", "hidden", "rank", "priority", "points")


def make_alert() -> RequiredAlert:
    return RequiredAlert(
        alert_key="BURST|priya|0001",
        rule=Rule.BURST,
        user_key="priya",
        trigger_event_id=7,
        fired_ts=1_700_000_000_000,
        created_at=1_700_000_000_500,
        reason="5 failed logins within 10 minutes",
        params={"count": 5, "window_s": 600},
        rule_version="1",
    )


def test_fields_are_exactly_appendix_a() -> None:
    names = {f.name for f in dataclasses.fields(RequiredAlert)}
    assert names == {
        "alert_key",
        "rule",
        "user_key",
        "trigger_event_id",
        "fired_ts",
        "created_at",
        "reason",
        "params",
        "rule_version",
    }


def test_no_score_tier_or_suppression_field() -> None:
    for f in dataclasses.fields(RequiredAlert):
        assert not any(w in f.name.lower() for w in FORBIDDEN_WORDS), f.name


def test_attribute_assignment_is_refused() -> None:
    alert = make_alert()
    with pytest.raises(dataclasses.FrozenInstanceError):
        alert.reason = "changed"  # type: ignore[misc]


def test_new_attributes_cannot_be_added() -> None:
    alert = make_alert()
    with pytest.raises((AttributeError, TypeError)):
        alert.score = 9  # type: ignore[attr-defined]


def test_params_cannot_be_mutated() -> None:
    alert = make_alert()
    with pytest.raises(TypeError):
        alert.params["count"] = 1  # type: ignore[index]


def test_params_do_not_alias_the_callers_dict() -> None:
    source = {"count": 5}
    alert = RequiredAlert(
        alert_key="k",
        rule=Rule.NIGHT,
        user_key="u",
        trigger_event_id=1,
        fired_ts=0,
        created_at=0,
        reason="r",
        params=source,
        rule_version="1",
    )
    source["count"] = 99
    assert alert.params["count"] == 5


def test_only_extension_and_note_add_to_an_alert() -> None:
    ext = AlertExtension(alert_id=1, seq=2, event_id=9, role="extension", added_at=5)
    note = AlertNote(alert_id=1, kind="late_record", detail="x", created_at=6)
    assert ext.alert_id == note.alert_id == 1
    with pytest.raises(dataclasses.FrozenInstanceError):
        ext.seq = 3  # type: ignore[misc]
    with pytest.raises(ValueError):
        AlertNote(alert_id=1, kind="suppressed", detail="x", created_at=6)
    with pytest.raises(ValueError):
        AlertExtension(alert_id=1, seq=1, event_id=9, role="hidden", added_at=5)


def test_invalid_alert_is_rejected() -> None:
    with pytest.raises(ValueError):
        RequiredAlert(
            alert_key="",
            rule=Rule.BURST,
            user_key="u",
            trigger_event_id=1,
            fired_ts=0,
            created_at=0,
            reason="r",
            params={},
            rule_version="1",
        )
