"""Phase 8: the scenario rows and the single changes tried when a scenario stays quiet."""

from __future__ import annotations

from engine.scenario import TEMPLATES, Row, Scenario, account_names, rows, single_changes

S = Scenario("nila", "Chennai", "Istanbul", "2026-12-20 23:50", 15, 3, history_days=2)


def test_rows_follow_the_settings_in_company_time() -> None:
    assert rows(S) == [
        Row("nila", "2026-12-18 10:00", "Chennai", True),
        Row("nila", "2026-12-19 10:00", "Chennai", True),
        Row("nila", "2026-12-20 23:50", "Chennai", True),
        Row("nila", "2026-12-21 00:05", "Istanbul", False),
        Row("nila", "2026-12-21 00:06", "Istanbul", False),
        Row("nila", "2026-12-21 00:07", "Istanbul", False),
        Row("nila", "2026-12-21 00:08", "Istanbul", True),
    ]


def test_accounts_and_no_success() -> None:
    s = Scenario("staff", "Chennai", "Lagos", "2026-12-20 09:00", 0, 1, accounts=3,
                 history_days=0, ends_with_success=False)  # fmt: skip
    assert account_names(s) == ["staff", "staff-2", "staff-3"]
    assert [(r.user, r.success) for r in rows(s)] == [
        ("staff", True), ("staff", False), ("staff-2", True), ("staff-2", False),
        ("staff-3", True), ("staff-3", False),
    ]  # fmt: skip


def test_single_changes_are_smallest_first_and_change_one_setting() -> None:
    ch = single_changes(Scenario("a", "Chennai", "Lagos", "2026-12-20 09:00", 240, 3,
                                 ends_with_success=False))  # fmt: skip
    assert [c.scenario.failed_tries for c in ch["failed_tries"]] == list(range(4, 21))
    assert [c.scenario.gap_minutes for c in ch["gap_minutes"]] == [60, 45, 30, 20, 15, 10, 5,
                                                                   1, 0]  # fmt: skip
    assert ch["ends_with_success"][0].scenario.ends_with_success is True
    night = ch["start"][0].scenario
    assert night.start == "2026-12-20 21:57"  # lands at 02:00 on the 21st, 243 minutes later
    for changes in ch.values():
        for c in changes:
            diff = [k for k in Scenario.__slots__ if getattr(c.scenario, k) !=
                    getattr(Scenario("a", "Chennai", "Lagos", "2026-12-20 09:00", 240, 3,
                                     ends_with_success=False), k)]  # fmt: skip
            assert len(diff) == 1, (c.words, diff)


def test_the_templates() -> None:
    assert [t.key for t in TEMPLATES] == ["takeover", "slow-thief", "many-accounts", "honest-trip"]
    assert [t.honest for t in TEMPLATES] == [False, False, False, True]
