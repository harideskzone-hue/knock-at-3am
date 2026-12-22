"""LoginEvent and RejectedRow validation (Appendix A)."""

import dataclasses

import pytest

from engine.events import LoginEvent, RejectedRow
from engine.ordering import OrderKey


def make(**over: object) -> LoginEvent:
    base: dict[str, object] = dict(
        user_name=" Priya ",
        ts_utc=1_700_000_000_000,
        city_raw="Chennai",
        success=True,
        user_key="priya",
        raw_text="Priya,2026-01-01T10:00,Chennai,success",
        batch_id=1,
        line_no=2,
        received_at=1_700_000_000_100,
        order_key=OrderKey(1_700_000_000_000, "priya", "Chennai", True, 0),
    )
    base.update(over)
    return LoginEvent(**base)  # type: ignore[arg-type]


def test_optional_fields_default_to_none() -> None:
    e = make()
    assert (e.ip, e.device_id, e.session_id, e.event_id, e.place_id) == (None,) * 5


def test_optional_fields_are_accepted() -> None:
    e = make(ip="10.0.0.1", device_id="d1", session_id="s1", event_id="e1", place_id=4)
    assert e.ip == "10.0.0.1"


def test_user_key_must_be_trimmed_lower_case_user_name() -> None:
    with pytest.raises(ValueError):
        make(user_key="Priya")


def test_blank_required_fields_are_rejected() -> None:
    with pytest.raises(ValueError):
        make(user_name="  ", user_key="")
    with pytest.raises(ValueError):
        make(city_raw="", order_key=OrderKey(1_700_000_000_000, "priya", "", True, 0))
    with pytest.raises(TypeError):
        make(success=1)
    with pytest.raises(ValueError):
        make(ip="  ")


def test_order_key_must_match_the_record() -> None:
    with pytest.raises(ValueError):
        make(order_key=OrderKey(1, "priya", "Chennai", True, 0))


def test_event_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        make().success = False  # type: ignore[misc]


def test_rejected_row_needs_a_reason_and_a_line() -> None:
    assert RejectedRow(batch_id=1, line_no=3, raw_text="bad,,", reason="missing city").line_no == 3
    with pytest.raises(ValueError):
        RejectedRow(batch_id=1, line_no=3, raw_text="x", reason=" ")
    with pytest.raises(ValueError):
        RejectedRow(batch_id=1, line_no=0, raw_text="x", reason="r")
