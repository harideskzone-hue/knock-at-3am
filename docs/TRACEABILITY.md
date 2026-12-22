# Traceability

Status is `done` only when the named test passes in `make check`. Everything else is `planned`.
A row marked "(Phase 0 part)" covers only the foundation; the later part has its own `planned` row.
Test paths are under `tests/`. Names with `*` stand for the whole file.

## C-II requirements (blueprint section 2)

| ID | Requirement | Blueprint | Built in | Test | Status |
| --- | --- | --- | --- | --- | --- |
| C-II-1 | 5 failed logins by one user within 10 minutes | 2, 8 | Phase 2 | `contract/test_rule_burst.py::test_boundaries_600s_601s_same_second` | planned |
| C-II-2 | Two far-apart cities within 1 hour | 2, 8 | Phase 2 | `contract/test_rule_two_city.py::test_boundaries_3600s_3601s_delhi_noida` | planned |
| C-II-3 | Successful logins between 1 and 4 a.m. | 2, 8 | Phase 2 | `contract/test_rule_night.py::test_boundaries_0059_0100_0400_0401_failed_never` | planned |
| C-II-4 | One dashboard, worst first, with user, time and reason | 2, 15 | Phase 3 | `e2e/test_alert_centre.py::test_count_equals_independent_count_200_companies` | planned |
| C-II-5 | Fully software | 2, 14, 16 | Phase 3 (demo with Wi-Fi off in Phase 9) | `e2e/test_offline_demo.py::test_whole_demo_with_network_blocked` | planned |
| C-II-6 | Made-up data only | 2, 11, 15 | Phase 1 and 4 | `unit/test_no_real_data.py::test_repository_has_no_real_names_ips_or_logs` | planned |
| C-II-7 | Working demo | 2, 19 | Phase 8 and 9 | `e2e/test_judge_challenge.py::test_judge_scenario_runs_end_to_end` | planned |

## Contracts

| ID | Contract | Blueprint | Built in | Test | Status |
| --- | --- | --- | --- | --- | --- |
| K-1a | Immediate processing: required alerts run on arrival, no waiting (Phase 0 part: none) | 8 (rules run on arrival) | Phase 2 and 3 | `contract/test_arrival.py::test_alert_exists_immediately_after_record_is_stored` | planned |
| K-1b | Immediate processing: 95th percentile under 500 ms at 50 records/s | 11 | Phase 9 | `perf/test_latency.py::test_p95_under_500ms` | planned |
| K-2a | Bits versus points: separate types, mixing is a type error and a runtime error (Phase 0 part) | 10, Appendix A | Phase 0 | `contract/test_bits_vs_points.py` | done |
| K-2b | Bits versus points: rows add to the score; removing one changes it by its stated amount | 10, 17 | Phase 5 | `contract/test_explanations.py::test_removing_a_row_changes_points_by_its_amount` | planned |
| K-3a | Non-zero, normalised probabilities | 10 (Numerical safety) | Phase 5 | `property/test_probabilities.py::test_every_probability_positive_and_sums_to_one` | planned |
| K-3b | Non-finite result stops the learned part, rules keep running | 10 | Phase 5 | `contract/test_ai_cannot_suppress.py::test_nonfinite_score_leaves_rules_running` | planned |
| K-4a | Alert immutability: no score or suppression field, frozen (Phase 0 part) | 8, 12, Appendix A | Phase 0 | `contract/test_alert_immutability.py` | done |
| K-4b | Alert immutability: database refuses UPDATE, DELETE, INSERT OR REPLACE (Phase 0 part) | 12 | Phase 0 | `contract/test_insert_only.py` | done |
| K-4c | Alert immutability: learner role cannot write protected tables (Phase 0 part) | 12 | Phase 0 | `contract/test_learner_role.py` | done |
| K-4d | Alert immutability: audit chain detects change, removal, reordering (Phase 0 part) | 12 | Phase 0 | `unit/test_audit_chain.py` | done |
| K-4e | "AI cannot suppress": learning on, off, broken, nonsense gives identical required alerts | 17 | Phase 5 | `contract/test_ai_cannot_suppress.py::test_required_alerts_identical_in_all_modes` | planned |
| K-5a | Order and replay: OrderKey total order, shuffle-proof (Phase 0 part) | 8, Appendix A | Phase 0 | `property/test_order_key.py` | done |
| K-5b | Order and replay: late records, versioned learned results, checkpoints | 8 | Phase 7 | `property/test_live_equals_batch.py::test_any_arrival_order_gives_same_current_view` | planned |
| K-5c | Order and replay: owner decisions part of ordered history; clock faults held out | 8 | Phase 7 | `contract/test_replay_decisions.py::test_replay_repeats_owner_decisions_exactly` | planned |
| K-4g | Learner allow-list, deny by default, every attack as a named regression (Phase 0 part) | 12 | Phase 0 / Part A | `contract/test_learner_attacks.py`, `contract/test_learner_allow_list.py` | done |
| K-4h | Refuse a newer database; refuse start-up if the schema drifted | 12 | Phase 0 / Part A | `contract/test_startup_guards.py` | done |
| K-6a | Case link strength: four strengths, "verified" needs a stored review (Phase 0 part) | 10, 12 | Phase 0 | `contract/test_human_review.py::test_verified_link_needs_a_review_id`, `contract/test_learner_role.py::test_learner_cannot_forge_a_verified_link_without_a_review` | done |
| K-6b | Case link strength: linking rules (3 accounts, failed logins, 6 hours; successes never linked) | 10 | Phase 6 | `contract/test_case_links.py::test_success_only_colleagues_never_linked` | planned |
| K-6c | Statement labels: "confirmed" only from a human Review whose decision supports its claim (Phase 0 part) | 6, Appendix A | Phase 0 | `contract/test_human_review.py` | done |
| K-6e | Verified link needs a not_them review of the same case; trust needs it_was_them | 10, Appendix A | Phase 0 / Part A | `contract/test_learner_attacks.py::test_attack_link_in_case_b_cannot_use_a_review_of_case_a`, `::test_attack_trust_cannot_come_from_a_not_them_review` | done |
| K-6d | Verified link needs a `not_them` review, in the engine and in the database incl. raw SQL (Phase 0 part) | 10, Appendix A | Phase 0 | `contract/test_human_review.py`, `contract/test_review_meaning_db.py` | done |
| K-4f | Audit anchor: removed last row detected from a saved length and head (Phase 0 part) | 12 | Phase 0 | `unit/test_audit_anchor.py` | done |
| K-9 | Trust: `trust.user_key` must belong to the case the review is about (supervisor ruling R10) | 10, 12 | Phase 7 | `contract/test_trust_belongs_to_the_reviewed_case.py::test_trust_for_a_user_outside_the_reviewed_case_is_refused` | planned |
| K-4i | Learner can never insert a verified link (TEMP trigger), core unaffected, suspected still works, trigger undroppable | 10, 12 | Part A follow-up | `contract/test_learner_verified_link.py` | done |
| K-7 | Slow guessing: detection contract (8 failures in 24 h, must detect / must stay low) | 10 | Phase 5 | `contract/test_slow_guessing.py::test_must_detect_and_must_stay_low_cases` | planned |
| K-8a | Evaluation independence: lab and learner have no route to human reviews (Phase 0 part) | 11, Appendix A | Phase 0 | `contract/test_human_review.py::test_learner_and_evals_code_never_reach_the_human_review_factory` | done |
| K-8b | Evaluation independence: World C opened once, frozen code fingerprint and seeds | 11 | Phase 9 | `contract/test_world_c_freeze.py::test_world_c_runs_once_after_freeze` | planned |
| K-8c | Evaluation independence: scikit-learn and SciPy only in evals/ | 11, 14 | Phase 4 | `unit/test_eval_only_imports.py::test_sklearn_scipy_only_in_evals` | planned |

## Phase 0 foundation tests (brief's list)

| # | Test | Where | Status |
| --- | --- | --- | --- |
| 1 | Raw UPDATE, DELETE, INSERT OR REPLACE fail on every insert-only table | `contract/test_insert_only.py` | done |
| 2 | Protection fails if recursive_triggers is OFF | `contract/test_insert_only.py::test_with_recursive_triggers_off_*` | done |
| 3 | Learner cannot write, drop a trigger or change a PRAGMA | `contract/test_learner_role.py` | done |
| 4 | RequiredAlert immutable, no score or suppression field | `contract/test_alert_immutability.py` | done |
| 5 | Bits plus points errors; rows must sum | `contract/test_bits_vs_points.py` | done |
| 6 | "confirmed" and "verified" need a human review | `contract/test_human_review.py` | done |
| 7 | OrderKey shuffle property | `property/test_order_key.py` | done |
| 8 | Audit chain tamper detection | `unit/test_audit_chain.py` | done |
| 9 | engine/ has no forbidden imports | `unit/test_engine_imports.py` | done |
| 10 | Generated TypeScript types current; stale fails | `contract/test_generated_types.py` | done |
| 11 | Browser: healthy with network blocked; error when server stopped | `e2e/test_health_page.py` | done |
| 12 | Migrations on empty database, safe twice | `contract/test_migrations.py` | done |
| 13 | `make demo` serves the built page under the strict CSP, network blocked | `e2e/test_demo_and_dev.py::test_demo_serves_the_built_page_under_the_strict_policy_with_network_blocked` | done |
| 14 | `make dev` starts both servers, page healthy, stops cleanly | `e2e/test_demo_and_dev.py::test_make_dev_starts_both_servers_page_is_healthy_and_stops_cleanly` | done |
| 15 | Node pin matches in `.nvmrc`, engines and CI; `make` refuses another major | `unit/test_node_pin.py` | done |

## Phase 1 ingestion tests (brief's list)

| # | Test | Where | Status |
| --- | --- | --- | --- |
| 1 | All Part A regressions | `contract/test_learner_attacks.py`, `test_learner_allow_list.py`, `test_learner_verified_link.py`, `test_review_meaning_db.py`, `test_migration_0003.py` | done |
| 2 | Sample file: 5,658 accepted, 0 rejected, 0 unknown | `contract/test_ingest.py::test_sample_file_is_5658_accepted_0_rejected_0_unknown` | done |
| 3 | Every date format, separator and quoting case, good and bad | `unit/test_timeparse.py`, `unit/test_csv_parser.py` | done |
| 4 | accepted + rejected + skipped = records; raw_text exact | `property/test_csv_property.py`, `contract/test_ingest.py::test_every_record_is_accounted_for_and_raw_text_is_exact` | done |
| 5 | Five identical failures in one second are five records | `contract/test_ingest.py::test_five_identical_failures_in_the_same_second_are_five_records` | done |
| 6 | Overlapping files (both options), same file twice, two identical live posts, split-minute exports | `contract/test_ingest.py` (`test_overlap_*`, `test_keep_all_*`, `test_split_minute_*`, `test_same_file_twice_*`, `test_two_identical_live_posts_*`) | done |
| 7 | Kill during an import: database unchanged | `contract/test_ingest_kill.py` | done |
| 8 | Hostile user names are plain text in a real browser | `e2e/test_import_page.py::test_8_hostile_text_is_shown_as_text_and_runs_nothing` | done |
| 9 | Cross-origin writes fail | `contract/test_ingest_api.py` (`test_cross_origin_*`, `test_a_write_without_the_custom_header_fails`, `test_simple_form_posts_*`), `e2e/test_import_page.py::test_9_cross_origin_pages_cannot_write` | done |
| 10 | 100,000 rows in under 30 s; time and peak memory reported | `e2e/test_import_scale.py`, `tools/measure_import.py` | done |
| 11 | Restart keeps all data | `e2e/test_import_page.py::test_11_restarting_the_server_keeps_all_data` | done |
| 12 | Busy database: wait, then 503 "not stored, send again", nothing stored | `contract/test_ingest.py::test_a_busy_database_gives_busy_error_and_stores_nothing`, `contract/test_ingest_api.py::test_a_busy_database_is_503_not_stored_send_again` | done |
| 13 | A live record during a large import waits, is stored, wait reported | `contract/test_ingest.py::test_a_live_record_waits_for_a_long_write_and_is_then_stored`, `e2e/test_import_scale.py` | done |
| 14 | `messy_logins.csv` expected counts (42: 25 / 17 / 0 / 2 unknown) | `contract/test_messy_sample.py` | done |
| 15 | Place matching and seeding; input files pinned by sha256 | `unit/test_places_matching.py`, `contract/test_places_seed.py` | done |
| 16 | Import page: preview, import, skipped warning, same-file refusal | `e2e/test_import_page.py::test_import_flow_shows_counts_rejections_and_skips` | done |

## Phase 1 review, Part A (import fixes)

| # | Test | Where | Status |
| --- | --- | --- | --- |
| A1 | A record is one line: stray quote before a burst, before and after, before 5,000 rows; long line alone; property: a hostile line anywhere changes no other line; end to end before 4,998 rows | `unit/test_csv_hostile_lines.py`, `contract/test_ingest.py::test_a_stray_quote_before_4998_rows_hides_nothing` | done |
| A2 | Skipping a failed login needs an explicit choice (409 with counts, nothing stored; skip / keep-all; page asks) | `contract/test_ingest.py` (`test_a_skip_that_would_drop_*`, `test_keep_all_is_*`, `test_skipping_only_successful_*`), `contract/test_ingest_api.py::test_a_skip_that_would_drop_a_failed_login_is_409_with_the_counts`, `e2e/test_import_page.py::test_the_page_asks_before_skipping_a_failed_login` | done |
| A3 | Invisible and bidi characters rejected in user and city; joiners kept in name, removed from key | `unit/test_csv_hostile_lines.py::test_look_alike_*`, `::test_zero_width_joiners_*` | done |
| A4 | Ambiguous slash dates import day-first with a warning and one example | `unit/test_slash_date_warning.py`, `contract/test_ingest_api.py::test_the_import_result_carries_warnings` | done |
| A5 | Machine recorded: MacBookAir10,1, Apple M1, 8 GB | DECISIONS R15 | done (record, no test) |

## Phase 2 rule guard tests (brief's list)

| # | Test | Where | Status |
| --- | --- | --- | --- |
| 1 | Part A | see the Part A table above | done |
| 2 | Every boundary (600,000 and 3,600,000 ms, ±1; 00:59:59.999, 01:00, 04:00, 04:00:00.001; 4 and 5 failures; 5 in one ms; New Delhi–Noida no, Chennai–Bengaluru yes; failed login at 3 a.m. never; exactly 200 km) for engine and slow checker | `unit/test_rules_boundaries.py` | done |
| 3 | Offsets, near midnight, clock-change zone | `unit/test_rules_boundaries.py` (`test_times_given_with_offsets`, `test_a_burst_across_midnight_*`, `test_a_city_pair_across_midnight`, `test_night_in_a_time_zone_with_clock_changes`) | done |
| 4 | Agreement on 200 generated companies; totals printed and required | `property/test_rules_agreement.py` | done |
| 5 | At once, one by one, shuffled (and two halves) give the same current view | `contract/test_alerts_store.py::test_5_at_once_one_by_one_and_shuffled_give_the_same_current_view` | done |
| 6 | Late record completes a burst, joins two bursts, makes a city pair | `contract/test_alerts_store.py` (`test_a_late_record_*`) | done |
| 7 | Rule engine broken: nothing stored, caller told | `contract/test_alerts_store.py::test_rules_that_fail_store_nothing_and_tell_the_caller`, `contract/test_alerts_api.py::test_7_*` | done |
| 8 | Kill between records and alerts (and before commit), live and import | `contract/test_alerts_safety.py::test_8_kill_between_records_and_alerts_leaves_neither` | done |
| 9 | Learner cannot create, change, hide or block any alert | `contract/test_alerts_safety.py::test_9_*` | done |
| 10 | Quoted-username attack plus a burst raises BURST end to end | `contract/test_alerts_api.py::test_10_*`, `e2e/test_import_page.py::test_the_alerts_table_lists_alerts_newest_first_as_plain_text` | done |
| 11 | The story the rules miss | `unit/test_rules_boundaries.py::test_the_story_the_rules_miss` | done |
| 12 | 100,000 rows with rules under 30 s; 50 live/s for 60 s | `e2e/test_import_scale.py`; `tools/measure_import.py --live-seconds 60` (report) | done |
| 13 | Mutation checks: every limit ±1, every "at most" → "less than" | `tools/mutate_rules.py` (28 of 28 caught) | done (tool) |
| B4 | Same transaction; extensions never change the alert; merged_with once; late_record; audit chain; catch-up twice adds nothing; migration 0004 upgrade | `contract/test_alerts_store.py`, `contract/test_alerts_safety.py::test_start_up_*`, `contract/test_migration_0004.py` | done |
| B6 | Alerts API: filters, paging, newest first, not ranked, detail with original records and notes | `contract/test_alerts_api.py` | done |
