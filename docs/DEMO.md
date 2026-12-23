# VIZHI demo guide

Made-up data only. Everything runs on this computer at 127.0.0.1; nothing is sent anywhere.

## Start

```
make setup        # once: Python and web packages (needs Node 26, see .nvmrc)
make demo         # builds the page, loads samples/sample_logins.csv, serves http://127.0.0.1:8765
```

Open http://127.0.0.1:8765. The Overview must say **24 High alerts from 6 people. Start with
suresh: Chennai and Amsterdam within 46 minutes.**, and the Alert centre **248** alerts:
24 High, 13 Medium, 211 Low. If either number is different, stop and reset (below).

## Reset (stop the server first)

1. Stop the server: Ctrl+C in the terminal running `make demo`.
2. `make demo-reset` removes `data/demo.db` (it refuses any other database and any link).
3. `make demo` again: a fresh load gives 248 again.

## The meera steps (two windows: Overview, and Add a login)

Open the Overview in one window and **Add a login** in a second. For each step type user
`meera`, the city and the time, then press the button shown.

| Step | City | Time | Button | What the Overview shows |
|---|---|---|---|---|
| a | Chennai | 2026-12-21 09:45 | Send login | "No alert was raised"; still **All 248 alerts** |
| b | Istanbul | 2026-12-21 10:00 | Send 5 failed logins | **All 250 alerts**: two new Medium |
| c | Istanbul | 2026-12-21 10:05 | Send login | both become **High**, places 1 and 2; the headline names meera |
| d | Istanbul | 2026-12-22 02:30 | Send login | **All 251 alerts**: one new Low (night login) |
| e | | | Alert centre, user filter `meera` | **Showing 1-3 of 3** |

The Overview never reloads; it updates live. This is the stage-demo test
(`tests/e2e/test_final_safety.py`), which passes after every step of the overnight run.

## The story (about 3 minutes)

1. **The three rules** (Overview): fixed, visible rules: burst of failed logins, two far-apart
   cities, night login. Every alert says why, with the original line exactly as received.
2. **meera** (above): an attack caught live, in under a second.
3. **Beyond the three rules** (Overview link): logins from a new country that no rule caught.
4. **Cases**: each person's alerts grouped, with a timeline; the Minsk password spray shows as
   one *suspected* link of 25 accounts, with its reason. Every alert is still in the Alert centre.
5. **Learned order** (Alert centre switch "Fixed rules | Learned order"): the same 248 alerts,
   ranked by points from each person's usual places and hours. Open an alert: the rows add up to
   the points. It is a ranking scale, not a chance of an attack. On made-up World B it found
   2.6 points more attacks than the fixed order (95% interval +0.5 to +4.6): a small gain.
6. **Blind-spot map** (a case page, "Blind-spot map for ..."): where a stolen password would stay
   quiet. Own city, own hours: quiet, and the rules cannot fix that; a one-time code can.
7. **Review** (a case page): It was them / Not them / Not sure, with undo, all in the audit log.
   A review never removes or lowers an alert. "It was them" lets a new country teach that person
   only.
8. **Judge challenge**: a judge builds an attack, guesses caught or quiet, and runs it through
   the real engine on a temporary copy. The four templates:
   - **Takeover**: both columns Caught (burst of failed logins and two far-apart cities, both
     High); the new-country notice says it is also in a required alert.
   - **Slow thief**: three rules Quiet; Vizhi Caught by the new-country notice.
   - **Many accounts**: three rules Quiet; Vizhi Caught as a **suspected shared source**:
     4 accounts with failed logins from Lagos within minutes. It is labelled "Suspected", never
     proof, and raises no alert. With 2 accounts it stays quiet (a link needs at least 3), and
     the page lists the smallest single change that would be caught.
   - **Honest business trip**: three rules Quiet; Vizhi flags it, and the page says this is a
     false alarm that asking the person closes.

## How well it works (made-up worlds)

From `uv run python -m evals.full_product`: 200 made-up companies per world, seeds never used for
tuning, five cases read a week, a case counts only if at least half its records belong to the
attack.

| | Required rules only | Isolation Forest | Vizhi |
|---|---|---|---|
| World A: attacks found | 59.0% | 53.8% | 74.0% |
| World A: precision | 35.0% | 33.2% | 38.0% |
| World B: attacks found | 12.6% | 53.3% | 63.1% |
| World B: precision | 2.5% | 27.6% | 12.5% |

Say it plainly: in World B the Isolation Forest is more precise. Both worlds have one author, so
this is not independent.

## If something fails

- **Port 8765 in use**: `VIZHI_PORT=8010 make demo`, then open that port.
- **Numbers are not 248 / 24 / 13 / 211**: stop the server, `make demo-reset`, `make demo`.
- **"Connection lost, reconnecting…"**: the server stopped; look at its terminal, start it again.
  Data already loaded stays.
- **The server refuses to start (schema or database message)**: stop, `make demo-reset`, start.
- **Learned order says "Learned order is off: …"**: the fixed rules continue unchanged; carry
  on with Fixed rules.
- **Everything else**: the safe demo is the `event-final` tag, already set up in `../hack-final`:
  `cd ../hack-final && make demo`.
