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
| 10 | Quoted-username attack plus a burst raises BURST end to end | `contract/test_alerts_api.py::test_10_*`, `e2e/test_import_page.py::test_the_alert_centre_lists_alerts_as_plain_text_worst_first_or_newest_first` (moved to the Phase 3 alert centre) | done |
| 11 | The story the rules miss | `unit/test_rules_boundaries.py::test_the_story_the_rules_miss` | done |
| 12 | 100,000 rows with rules under 30 s; 50 live/s for 60 s | `e2e/test_import_scale.py`; `tools/measure_import.py --live-seconds 60` (report) | done |
| 13 | Mutation checks: every limit ±1, every "at most" → "less than" | `tools/mutate_rules.py` (28 of 28 caught) | done (tool) |
| B4 | Same transaction; extensions never change the alert; merged_with once; late_record; audit chain; catch-up twice adds nothing; migration 0004 upgrade | `contract/test_alerts_store.py`, `contract/test_alerts_safety.py::test_start_up_*`, `contract/test_migration_0004.py` | done |
| B6 | Alerts API: filters, paging, newest first, not ranked, detail with original records and notes | `contract/test_alerts_api.py` | done |

## Phase 3 first dashboard (brief's list)

| Item | Requirement | Test(s) | Status |
|---|---|---|---|
| A1 | No date crashes an import: a bad date rejects its own row; a live post gets the normal rejection; no field text raises anything but documented errors | `unit/test_extreme_dates.py`, `contract/test_ingest_api.py::test_a1_*`, `property/test_no_crash.py` | done |
| A2a | TWO_CITY by binary search per place | `property/test_rules_agreement.py`, `unit/test_rules_boundaries.py`, `tools/mutate_rules.py` | done |
| A2b | Island reads; only the island evaluated and reconciled; latest-time-before by query | `contract/test_alerts_phase3.py::test_a_live_write_evaluates_only_its_island`, `::test_a_record_that_joins_two_islands_evaluates_both`, `::test_an_island_edge_of_exactly_an_hour_still_joins`, `::test_new_records_of_one_island_evaluate_it_once` | done |
| A2c | Lookup keyed by (rule, pair, record id) | `contract/test_alerts_phase3.py::test_a_record_in_two_city_pairs_extends_both_alerts` | done |
| A2 | Engine = slow checker on 200 companies; island = whole history on 2,000 (gaps 3,600,000 / 3,600,001); shuffled = all at once; all rule mutations caught | `property/test_rules_agreement.py`, `property/test_islands.py`, `contract/test_islands_store.py`, `tools/mutate_rules.py` (37 of 37) | done |
| A2 | Speed targets on the M1 | `tools/measure_attack.py` (report): 20,000 failures 128.9 ms (met); 50,000 office-hours logins 3.8 ms (met); 4,000 night alerts 2.1 ms (met); 50,000 logins with no gap 167.8 ms (**missed**, D55) | partly met |
| A3 | Clock-problem records never make others late | `contract/test_alerts_phase3.py::test_a_future_login_does_not_make_normal_logins_late`, `::test_a_normal_earlier_record_is_still_late` | done |
| A4 | RulesInconsistent through a forged stored alert: nothing stored, documented error, data unchanged | `contract/test_alerts_phase3.py::test_a_forged_alert_stops_the_write_and_changes_nothing` | done |
| B | Order "order-1": facts, levels, order, reasons; slow version first; engine = slow on 200 companies | `reference/test_slow_order_selfcheck.py`, `unit/test_alert_order.py`, `property/test_order_agreement.py` | done |
| B | Sample: High 24 (20 TWO_CITY, 4 BURST), Medium 13 (11 TWO_CITY, 2 NIGHT aishwarya), Low 211; first five suresh, aishwarya, suresh, deepak, sneha | `contract/test_alerts_api_phase3.py::test_sample_levels_match_the_supervisors_count`, `::test_sample_first_five_in_order`, `::test_api_order_equals_the_slow_order_on_the_sample` | done |
| C | `GET /api/alerts`: worst first, sort=newest, filters, paging, counts for the filter | `contract/test_alerts_api_phase3.py::test_worst_first_by_default_and_newest_on_request`, `::test_filters_counts_and_paging` | done |
| C | Under 300 ms on the 18,761-alert DB | `tools/measure_api.py` (report): median 13.7 ms, p95 14.1 ms; after a live write p95 88.9 ms | done (measured) |
| C | Cache never stale | `contract/test_alerts_api_phase3.py::test_the_cache_is_never_stale`, `::test_a_row_added_without_any_audit_still_shows`; mutations "stale cache" | done |
| C | `GET /api/overview` | `contract/test_alerts_api_phase3.py::test_overview_counts_and_dots`, `::test_overview_sentence_names_the_worst`, `::test_dots_use_company_day_and_minute_across_midnight` | done |
| C | `GET /api/stream`: after commit only, closed clients, clean stop | `contract/test_stream.py` | done |
| D1–5 | Overview, Alert centre, Alert detail, Import, Add a login | `e2e/test_phase3_ui.py`, `e2e/test_import_page.py`, screenshots in `review/phase3_screens/` | done |
| D | Alert dot opens its alert (SVG drawing), night band shaded and labelled, filters say what they hide and clear in one click, loading / error / busy (503) states, reduced motion | `e2e/test_phase3_states.py`; canvas clicks in `e2e/test_phase31_ui.py::test_canvas_clicks_open_the_first_five_alerts` | done |
| D | `make demo` offline, loads the sample once; `make demo-reset` touches only the demo DB | `e2e/test_demo_offline.py`, `e2e/test_demo_and_dev.py`, `contract/test_demo_reset.py` | done |
| E2 | API across all pages = slow checker on 200 companies; 10 companies paged in the browser | `contract/test_api_200_companies.py`, `e2e/test_phase3_ui.py::test_ten_companies_paged_through_the_alert_centre_equal_the_api_and_slow_checker` | done |
| E3 | One browser test per brief line | `e2e/test_phase3_ui.py::test_brief_5_failed_logins_in_10_minutes`, `::test_brief_two_far_cities_within_an_hour`, `::test_brief_successful_login_between_1_and_4_am`, `::test_brief_one_dashboard_worst_first_with_user_time_and_reason` | done |
| E4 | Live alert without reload; latency at 50/s for 60 s | `e2e/test_phase3_ui.py::test_a_posted_login_shows_its_alert_without_a_reload`; `tools/measure_live_ui.py` (report) | done |
| E5 | Restart, reconnect, new alert shown | `e2e/test_phase3_ui.py::test_the_page_reconnects_after_a_restart_and_shows_a_new_alert` | done |
| E6 | Original line on screen = file bytes (quotes, Tamil) | `e2e/test_phase3_ui.py::test_the_original_line_on_screen_equals_the_file_bytes` | done |
| E7 | Hostile names run nothing on any new screen | `e2e/test_phase3_ui.py::test_hostile_names_run_nothing_on_any_screen` | done |
| E8 | axe on every screen at both sizes; keyboard path | `e2e/test_phase3_ui.py::test_axe_finds_nothing_on_every_screen_at_both_sizes`, `::test_keyboard_only_overview_to_worst_alert_to_original_line_and_back` | done |
| E9 | `make demo` from a clean clone with the network blocked; `make demo-reset` safety | `e2e/test_demo_offline.py` (run in the clean clone), `contract/test_demo_reset.py` | done |
| E10 | Mutations: order reversed, REPEATS changes level, last page dropped, a rule left out, stream before commit, stale cache | `tools/mutate_phase3.py` (9 of 9 caught, each also by its own test alone) | done (tool) |
| D68 | No request recreates a missing database; plain 500 | `contract/test_missing_database.py`, `e2e/test_health_page.py::test_page_shows_an_error_when_the_database_is_gone` | done |

## Phase 3.1 fixes from the screen review

| Item | Requirement | Test(s) | Status |
|---|---|---|---|
| 1 | Ranking fact with the reason (GUESSED seconds or "between the failures", TOO_FAST km/h, REPEATS above 1), built when read, never stored | `unit/test_explain.py`, `contract/test_alerts_api_phase3.py::test_the_ranking_fact_is_in_the_list_the_overview_and_the_detail`, `::test_the_ranking_fact_is_never_stored`, `e2e/test_phase31_ui.py::test_the_ranking_fact_shows_on_the_overview_the_centre_and_the_detail` | done |
| 2 | Headline "24 High alerts from 6 people. Start with suresh: ...", singular forms, calm sentence without High | `contract/test_alerts_api_phase3.py::test_overview_sentence_names_the_worst`, `::test_headline_singular_forms`, `::test_headline_is_calm_without_high_alerts`, `e2e/test_demo_offline.py` | done |
| 3 | Company time everywhere; a record whose UTC day differs; no UTC on any screen except original lines | `contract/test_alerts_api_phase3.py::test_sample_dates_and_window_are_company_days`, `::test_a_record_whose_utc_day_and_company_day_differ`, `e2e/test_phase31_ui.py::test_dates_tile_and_chart_title_use_company_days`, `::test_a_record_whose_utc_day_is_not_its_company_day`, `::test_no_screen_shows_utc_unless_quoting_an_original_line` | done |
| 4 | Dots spread inside their day by record id, time never moved, normal light, alert dots last and larger | `e2e/test_phase31_ui.py::test_dots_spread_inside_their_day_alert_dots_last_and_larger` | done |
| 4 | Title with exact dates; 30 company calendar days; how many outside; band "1 to 4 a.m." | `contract/test_alerts_api_phase3.py::test_sample_dates_and_window_are_company_days`, `::test_earlier_window_ends_the_day_before_and_counts_both_sides`, `e2e/test_phase31_ui.py::test_dates_tile_and_chart_title_use_company_days`, `::test_the_night_band_is_labelled_in_words` | done |
| 4 | Canvas clicks: first five alerts at 1366 and 390, device scale 1 and 2, after a resize; a normal login opens nothing; overlapping alert dots open the worst; pointer and tooltip | `e2e/test_phase31_ui.py::test_canvas_clicks_open_the_first_five_alerts` (4 cases), `::test_clicking_a_normal_login_opens_nothing_and_overlaps_open_the_worst` | done |
| 4 | "Dots combined" note | `contract/test_alerts_api_phase3.py::test_more_than_6000_logins_are_combined_and_the_note_says_so`, `e2e/test_phase31_ui.py::test_the_dots_combined_note` | done |
| 5 | 1366x768 without scrolling: headline, one row of numbers, small line, chart, all five; 390: "Read these first" right after the headline | `e2e/test_phase31_ui.py::test_wide_layout_fits_without_scrolling`, `::test_narrow_layout_puts_read_these_first_after_the_headline` | done |
| 6 | Detail: each fact once, limits in words, technical details closed, no bracketed plurals, labels, lines, notes, first reason kept | `unit/test_explain.py::test_plain_limits_say_the_rules_in_words`, `::test_why_lines_replace_what_the_fact_already_says`, `contract/test_alerts_api_phase3.py::test_detail_words_have_no_bracketed_plurals`, `::test_detail_of_the_aishwarya_burst`, `::test_detail_of_too_fast_and_repeats`, `::test_medium_and_low_keep_their_order_reasons`, `e2e/test_phase31_ui.py::test_detail_says_each_fact_once_in_plain_words` (both sizes) | done |
| 7 | Earlier imports: files only, totals count files only, live logins one line, one heading | `contract/test_ingest_api.py::test_the_import_list_holds_files_only_and_counts_live_logins_apart`, `e2e/test_phase31_ui.py::test_earlier_imports_lists_files_and_live_logins_as_one_line` | done |
| 8 | Add a login: what the batch buttons do, the result choice for "Send login" only, "then a success" raises High without a reload | `e2e/test_phase31_ui.py::test_add_a_login_says_what_the_buttons_do_and_a_guess_raises_high` | done |
| Mut | Mutations: missing success text, UTC date, canvas hit off by 20 px, live batches listed as files (and the 9 of Phase 3) | `tools/mutate_phase3.py` (13 of 13 caught, each also by its own test alone); `tools/mutate_rules.py` (37 of 37) | done (tool) |

## Final safety fixes (event day)

| # | Requirement | Test | Status |
|---|---|---|---|
| 1 | A mistyped year does not move the Overview window or date range (latest record with no clock problem, FUTURE_MS; only clock problems: the latest one); a line says how many logins have a future date; the login and its alert are stored, counted and listed | `contract/test_alerts_api_phase3.py::test_a_login_in_2062_does_not_move_the_window`, `::test_only_future_records_use_the_latest_one`, `e2e/test_final_safety.py::test_a_login_dated_2062_keeps_the_chart_and_says_so` | done |
| 1b | Add a login asks "This date is outside your data. Send anyway?" for a time more than 1 day ahead or before the first stored login; Cancel sends nothing | `e2e/test_final_safety.py::test_add_a_login_asks_before_sending_a_date_outside_the_data` | done |
| 2 | TOO_FAST from the smallest gap, one walk over two sorted lists; same answer as every pair; 40,000 alternating logins ordered in under 2 s | `contract/test_too_fast_speed.py` (both), `property/test_order_agreement.py` | done (0.27 s, was 20.08 s) |
| 3 | Out-of-range times are 422 in every endpoint that takes one | `contract/test_time_bounds.py` | done |
| 4 | Detail: "Also part of a BURST alert" in plain words, all three rules | `unit/test_explain.py::test_also_part_of_another_rule_in_plain_words`, `contract/test_alerts_api_phase3.py::test_no_detail_why_line_uses_a_rule_code` | done |
| 5 | The exact stage demo from a fresh demo database, Overview open in a second window, no reload | `e2e/test_final_safety.py::test_the_stage_demo` | done |

## Overnight Step A: beyond the three rules (new-country-1)

| # | Requirement | Test | Status |
|---|---|---|---|
| A1 | Rule: 10 logins / 5 days, failures and unknown cities ignored, earlier = (ts_utc, id), one per user and country, arrival order | `unit/test_new_country.py` (12) | done |
| A2 | The sample's exactly 5 (3 uncaught, 2 also in a required alert), text, original line, never stored, 248 unchanged | `contract/test_new_country_api.py` (6) | done |
| A3 | Required alerts, levels and order identical with and without it on 200 companies | `property/test_new_country_independent.py` | done (478 notices, 2,622 alerts) |
| A4 | Overview line and panel, order, link, both sizes, hostile names, paging, axe | `e2e/test_new_country_ui.py` | done |
| A5 | "Play the story" twice, no reload, verdict text | `e2e/test_new_country_ui.py::test_the_story_played_twice` | done |
| A6 | Mutations: 10->9, 5->4, failures as history, notices in the required total | `tools/mutate_phase3.py --only new-country` (4 of 4, each by its own test) | done (tool) |
| A7 | Overview median under 500 ms on the 18,761-alert database | `tools/measure_api.py --out review/measure_api_stepA.txt` | 269.8 ms median, p95 438.3, worst 697.9 |

## Overnight Step B: Phase 8, Judge Challenge

| # | Requirement | Test | Status |
|---|---|---|---|
| B1 | Build a scenario or pick a template (takeover, slow thief, many accounts, honest trip) | `unit/test_scenario.py`, `contract/test_challenge_api.py::test_the_templates_are_the_four_of_the_blueprint` | done |
| B2 | Guess caught or quiet first; Three rules alone beside Vizhi, with reasons; original lines | `e2e/test_challenge_ui.py::test_every_template_by_keyboard` (4) | done |
| B3 | Temporary copy, real import and rules, nothing hard-coded, main records and audit head unchanged | `contract/test_challenge_api.py::test_the_main_records_never_change` | done |
| B4 | If quiet: the smallest single change found by running the rules, or "none was found" | `::test_many_accounts_stay_quiet_and_the_smallest_changes_are_found`, `::test_none_found_is_said_when_no_single_change_is_caught` | done |
| B5 | Honest trips flagged are said plainly | `::test_the_honest_trip_is_flagged...`, e2e honest note | done |
| B6 | 200 random scenarios: rules column equals the slow checker; each run under 2 s | `contract/test_challenge_api.py::test_200_random_scenarios_equal_the_slow_checker` | done (158 caught, 42 quiet, slowest 216 ms) |
| B7 | Keyboard, 390 px, hostile names, axe | `e2e/test_challenge_ui.py` | done |
| B8 | "Five people who have never seen it finish unaided" (blueprint gate) | not testable overnight | not done |

## Overnight Step C: Phase 4, evaluation lab

| # | Requirement | Test | Status |
|---|---|---|---|
| C1 | Made-up companies, labelled attacks, honest travel, VPN, night work, forgotten passwords | `evals/test_evals.py::test_worlds_are_fixed_and_different` | done |
| C2 | World A and World B with different behaviour, separate fixed seeds | same | done |
| C3 | Labels never reach the engine | `::test_records_carry_no_label`, `::test_rankings_do_not_change_when_the_labels_do` | done |
| C4 | order-1, newest first, Isolation Forest (past only), 5 cases a week, precision, recall, 95% company resampling | `::test_the_forest_sees_only_the_past`, `::test_one_command_writes_the_results` | done |
| C5 | One command writes evals/results.json; World C not run, said so | `make eval`; `results.json` "world_C" | done |

## Overnight Step D: Phase 5, learned order

| # | Requirement | Test | Status |
|---|---|---|---|
| D1 | Usual places and hours, smoothed, never zero; sums to 1 | `unit/test_ledger.py::test_probabilities_are_never_zero_and_sum_to_one` | done |
| D2 | Bits for and against; finite for empty history, one login, unknown cities, very old history, 100,000 logins | `::test_bits_are_finite_in_hard_cases`, `::test_100000_logins`, `::test_usual_places_relax_and_strange_ones_do_not` | done |
| D3 | A login uses only earlier records | `::test_a_login_uses_only_earlier_records` | done |
| D4 | Integer points whose shown rows add up exactly; no percentage | `::test_rows_add_up_exactly_and_the_floor_is_shown`, `contract/test_learned_api.py::test_the_detail_rows_add_up_and_say_no_percentage`, e2e | done |
| D5 | Fit on World A tuning seeds only, freeze, score World B once; gate | `evals/fit.py`, `evals/fit.json`, `engine/ledger_weights.py`, `evals/results.json` | done: +2.58 (0.53 to 4.62) |
| D6 | order-1 default; switch; both list the same alerts | `contract/test_learned_api.py` (2), `e2e/test_learned_ui.py` | done |
| D7 | Fewer than 10 earlier logins: still learning | `unit/test_ledger.py::test_still_learning_below_ten_earlier_logins`, `contract/test_learned_api.py::test_still_learning_is_shown` | done |
| D8 | Any error or non-finite number turns learning off with a message; rules continue | `contract/test_learned_api.py::test_a_ledger_error_turns_learning_off_and_the_rules_continue` | done |

## Overnight Step E: Phase 6, cases

| # | Requirement | Test | Status |
|---|---|---|---|
| E1 | One case groups one person's related alerts (within 6 hours) | `unit/test_cases.py` (3), `contract/test_cases_api.py::test_alerts_of_one_person_within_6_hours_are_one_case` | done |
| E2 | Every required alert in exactly one case and still in the Alert centre | `unit/test_cases.py::test_every_alert_is_in_exactly_one_case`, `contract/test_cases_api.py::test_every_required_alert_is_in_exactly_one_case`, `e2e/test_cases_ui.py` | done |
| E3 | Timeline and original lines | `contract/test_cases_api.py::test_a_case_page_has_the_timeline_and_original_lines`, e2e | done |
| E4 | Suspected link: at least 3 accounts, failures, same unfamiliar city, within 6 hours, with its reason | `unit/test_cases.py` (3), `contract/test_cases_api.py` (2) | done |
| E5 | No relationship graph; axe at both sizes | `e2e/test_cases_ui.py::test_axe_on_cases_at_both_sizes` | done |

## Overnight Step F: Phase 7, blind spots and review

| # | Requirement | Test | Status |
|---|---|---|---|
| F1 | Per person, 24 hours by place, caught or quiet, made by running the real engine | `unit/test_blind_spots.py::test_the_rows_and_the_states`, `::test_a_new_person_has_no_notice_yet` | done |
| F2 | Every shown cell tested against the engine | `unit/test_blind_spots.py::test_every_cell_matches_the_engine_on_the_whole_history`, `contract/test_review_api.py::test_the_map_matches_the_engine_cell_by_cell_and_is_fast`, `e2e/test_review_ui.py::test_the_map_shows_the_engine_cells` | done |
| F3 | Under 1 s a person | `unit/test_blind_spots.py::test_under_one_second_for_a_person_with_5000_records`, contract test (every sample person), review/measure_map_stepF.txt | done |
| F4 | Review: it was them, not them, not sure, with undo and audit | `contract/test_review_api.py` (2), `e2e/test_review_ui.py::test_review_and_undo_on_a_case` | done |
| F5 | Reviews never remove or lower a required alert | `contract/test_review_api.py::test_review_undo_and_audit_never_change_an_alert`, e2e | done |
| F6 | K-9: a new country teaches nothing until "it was them"; only the reviewed person | `unit/test_blind_spots.py::test_k9_...`, `contract/test_review_api.py::test_k9_...` | done |
| F7 | axe at both sizes, no sideways scrolling | `e2e/test_review_ui.py::test_axe_on_review_and_map_at_both_sizes` | done |
