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
