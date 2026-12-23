# Overnight run, 23 Dec 2026 (India time)

Started 04:50 from event-final (75e0e0b); main fast-forwarded to event-final. Stop time 11:30.
Machine: MacBookAir10,1, Apple M1, 8 GB. Each step: full `make check`, offline `make demo`
(network blocked by tools/no_network.sb, 248 alerts read back), `make demo-reset`, then commit
and tag.

## Step A: beyond the three rules (tag event-b, ac45dc6) - PASSED

- new-country-1 in `engine/new_country.py`; notices computed when read, never stored, never
  counted. Sample: exactly the supervisor's five (ashok Singapore 91, ramesh Istanbul 117,
  priya Minsk 84 uncaught; suresh Amsterdam 121, aishwarya Istanbul 78 also in a required
  alert). No difference to report.
- Tests: make check 936 passed. 200 companies: 478 notices, 2,622 required alerts identical
  with and without it. Mutations 4 of 4 caught, each by its own test
  (review/mutations_stepA.txt).
- API timing (review/measure_api_stepA.txt, 18,761 alerts): Overview median 269.8 ms, p95
  438.3 ms, worst 697.9 ms (before Step A: median 230.1 ms). The first version sent all 34,334
  notices of that database and had a median of 1,384 ms; the Overview now sends 20 and pages
  the rest (D84).
- ../hack-ready: clone of event-b, make setup exit 0, make demo 248 alerts, server stopped.
- Incomplete: nothing in the step's list.

## Step B: Phase 8, Judge Challenge (tag phase8) - PASSED

- Screen `#/challenge` ("Judge challenge" in the menu): four templates or your own settings,
  a guess before Run, "Three rules alone" beside "Vizhi" with levels and reasons, original
  lines, and if quiet the smallest single change found by running the rules (D87 to D89).
- Results on the sample: takeover caught by both (BURST High, TWO_CITY High); slow thief quiet
  for the rules, caught by Vizhi (new country); many accounts quiet for both, with 3 single
  changes found in 7 runs (5 failed tries; a 60-minute gap; ending with a success); honest
  trip flagged by Vizhi, and the page says it is a false alarm.
- Tests: make check 957 passed. 200 random scenarios equal the slow checker (158 caught, 42
  quiet, slowest run 216 ms). One run takes 32 to 58 ms on the sample.
- Incomplete: the blueprint's gate "five people who have never seen it finish unaided" cannot be
  run overnight. "Records arrive live" is not animated: the run returns all at once (about 40
  ms). The blind-spot cell is Step F's.

## Step C: Phase 4, evaluation lab (tag phase4) - PASSED (results are weak and reported as measured)

- `make eval` (= `uv run python -m evals.run`) writes `evals/results.json` in 100 s: 200
  made-up companies per world, top 5 cases read a week in weeks 2 to 4, 95% intervals from
  1,000 resamples of whole companies. Code fingerprint 8631cfef7480c0d4.
- World A (119,736 records, 600 attacks): order-1 finds 59.7% of attacks (55.5 to 63.5),
  visible recall 75.0%, precision 33.6%; newest first 59.5% (55.8 to 63.3), precision 33.0%;
  Isolation Forest 53.3% (49.5 to 57.2), precision 33.3%.
- World B (140,988 records, 581 attacks; night shifts, more VPN): order-1 finds only 13.3% (10.3
  to 16.3), precision 2.7%; newest first 4.5%; Isolation Forest 54.9% (50.7 to 59.0),
  precision 28.5%. The night-shift and VPN alerts fill the 5 weekly reads in World B. These
  numbers are far below the blueprint's design-study figures and the 95% goals.
- World C is not run (no separate author); results.json says so. Both worlds have one author,
  so World B is not independent.
- Isolation Forest is written in plain Python (D92): scikit-learn and numpy are not installed.
- Tests: make check 963 passed; tests/evals (6). Honest note: these tests were written together with the code, not
  each one failing first.

## Step D: Phase 5, learned order (tag phase5) - PASSED THE GATE (narrowly)

- Weights fitted on World A tuning seed 20261001 only: place 1, time 2, speed 0, failures 2
  (evals/fit.json), frozen in engine/ledger_weights.py before World B was scored once.
- Gate on World B: learned order 15.8% of attacks found at 5 cases a week (12.8 to 19.0)
  against order-1 13.3% (10.3 to 16.3); difference +2.58 points, 95% interval +0.53 to +4.62,
  above zero. World A (reported seed): 63.8% against 59.7%, difference +4.17 (2.33 to 6.17).
  The gain is small; in World B both are far below the Isolation Forest (54.9%), because the
  learned order can only re-rank the required alerts.
- In the product: Alert centre switch "Fixed rules | Learned order" (order-1 default), points
  column (whole hundredths shown as 12.34), "still learning" under 10 earlier logins, detail
  rows that add up; learning turns off with a message on any error.
- Timing on 100,000 records / 18,761 alerts (review/measure_learned_stepD.txt): first learned
  request 1,269 ms (ledger built), then median 142 ms.
- Tests: make check 983 passed.
- Not built (D94): crowd and slow-guessing points, case bonus, evidence quality, uncertainty
  range, tiers. Tests were written with the code, not each failing first.

## Step E: Phase 6, cases (tag phase6) - PASSED

- Cases screen and case page; GET /api/cases and /api/cases/{id}; computed when read.
- Sample: 248 alerts in 121 cases (23 with a High alert); one suspected link: 25 accounts
  failing from Minsk within 48 minutes on 2026-12-11 (the planted password spray).
- Every required alert in exactly one case (tested on the sample and 500 random alerts).
- Tests: make check 996 passed. Offline demo 248 (24/13/211); demo-reset ok.
- Not built (D97): case notes, case-level review.

## Step F: Phase 7, blind spots and review (tag phase7) - PASSED

- Person page with the blind-spot map (GET /api/people/{key}); review buttons It was them /
  Not them / Not sure with undo on the case page; migration 0005 adds insert-only review_undo.
- Every shown cell equals a whole-history run of the real engine (unit: 6 random histories;
  API: every eighth sample person, every cell; browser: one person, every cell).
- Map timing: sample, every person under 1 s; 100,000-record database, 50 people: median
  37 ms, worst 62 ms (review/measure_map_stepF.txt); one person with 5,000 records: 269 ms.
- Reviews and undo leave every alert's id, level and order-1 place unchanged (tested); each
  is in the audit chain. K-9 tested in the engine and through the API (ravi and uma).
- Tests: make check 1,015 passed. Offline demo 248 (24/13/211); demo-reset ok.
- Not built: trust expiry, "smallest change that would be caught", roles (D98-D100).

## Step G: Phase 9, final check (tag overnight-final) - PASSED

Started at 06:13 IST, not 10:30, because A to F were done (D101).
- make check in a clean clone of 598b6ee: setup exit 0, 1,016 passed.
- Offline make demo three times with reset between, and three times on one database without
  reset: 248 each time (24/13/211) (review/overnight_demo3.txt).
- Mutations: rules 37 of 37 caught; phase 3 17 of 17 caught (one anchor moved to the Phase 5
  line, same mutation) (review/overnight_mutate_*.txt).
- axe and sideways scrolling on 11 screens at 1366x768 and 390 px: 22 of 22 clean
  (review/overnight_screens/report.txt). Looking at the screenshots found four problems, all
  fixed (D101); make check after the fixes: 1,016 passed.
- API on the 18,761-alert database: first request after start 32.3 ms, repeated median 14.3 ms,
  right after a live write median 99.3 ms, overview median 267.5 ms (p95 351.7, worst 676.0)
  (review/overnight_measure_api.txt). Live: 3,000 records at 50/s, all on screen, p95 261 ms
  (goal 500) (review/overnight_measure_live_ui.txt).
- demo-reset refuses another VIZHI_DB and a link, leaves the target, and says when there is
  nothing to remove (review/overnight_demo_reset.txt).
- docs/DEMO.md written.

## Still incomplete after the run

- Phase 5 (D94): crowd and slow-guessing points, case bonus, evidence quality, uncertainty
  range, tiers. The learned order's gain is small (+2.6 points on World B) and both orders are
  far below the Isolation Forest on World B (13-16% against 55%).
- Phase 6 (D97): case notes; no relationship graph (as asked).
- Phase 7 (D98-D100): trust expiry, roles (map shown to everyone, made-up data only), the
  smallest change that would be caught; new-country logins in no required alert cannot be
  released.
- Tests in Steps C to F were written together with the code, not each seen failing first,
  except the link-time test in Step G.
