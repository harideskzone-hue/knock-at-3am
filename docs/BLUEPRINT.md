# Vizhi blueprint for C-II

**Version 1.0, frozen**

Dec 22, 2026 · @Hari

## 1. Executive summary

**Vizhi (விழி, “eye” and “stay awake”) reads a small company’s login records, raises every alert the brief requires, and tells the owner which case to check first and why. It also shows what it cannot see.**

The opening insight: the brief’s three rules can miss the brief’s own story. If Priya logs in from Chennai at 3 p.m. and her account is used from Bucharest at 6 p.m., there are no failed logins, the gap is over an hour, and it is not night. Nothing fires.

Four decisions define the design:

1. **Rules decide what is flagged. Learning decides what is read first.** Learned scores can never hide, delete or edit a required alert.
2. **Evidence is counted in bits, for and against,** then turned into priority points in a separate step that the screen shows.
3. **Alerts become cases.** People tried from the same unfamiliar place are linked. In our design study this one step roughly doubled what an owner catches when reading three cases a week.
4. **The blind-spot map** tests hypothetical logins for each person and shows the hours and places where a stolen password would stay quiet.

**Status on 22 December 2026:** design, plus throwaway experiments. The product is not built. Every figure below comes from made-up data and is labelled with its source.

## 2. Problem statement mapping

| C-II requirement | How Vizhi meets it | Acceptance test |
| --- | --- | --- |
| 5 failed logins by one user within 10 minutes | Sliding window per user on event time, both ends inclusive. One alert per burst, which grows | 5 failures in exactly 600 s fires; 601 s does not; 5 rows in the same second fire |
| Two far-apart cities within 1 hour | Compare with every login in the past hour, not only the last. Far apart = 200 km or more, adjustable | 3,600 s fires; 3,601 s does not; New Delhi and Noida do not |
| Successful logins between 1 and 4 a.m. | Every success from 01:00:00 to 04:00:00 in the company’s time zone, one alert each | 00:59:59 no, 01:00:00 yes, 04:00:00 yes, 04:00:01 no; a failed login never |
| One dashboard, worst first, with user, time and reason | Alert centre lists every alert; those three fields are always visible | Displayed count equals an independent count, on 200 generated companies |
| Fully software | Runs on one laptop with no hardware or cloud | Demo works with Wi-Fi off |
| Made-up data only | Built-in generators; every screen says the data is made up | No real names, IPs or logs in the repository |
| Working demo | Live replay and Judge Challenge | A judge’s own scenario runs end to end |

Two choices the brief leaves open are ours, and both appear in settings: **200 km** as “far apart” (Chennai to Bengaluru counts, New Delhi to Noida does not), and **inclusive** boundaries. Failed logins count towards the two-city rule but rank lower.

## 3. Research findings

| Finding | What it means for Vizhi |
| --- | --- |
| Credential abuse was the first way in for 13% of breaches in [Verizon’s 2026 report](https://www.verizon.com/business/resources/Td15/reports/2026-dbir-data-breach-investigations-report.pdf), but appeared at some stage in 39% | The problem is real. Do not claim stolen passwords are the top entry route; that is now software flaws, at 31% |
| A [LinkedIn-led study](https://dev.ndss-symposium.org/wp-content/uploads/2017/09/who-are-you-statistical-approach-measuring-user-authenticity.pdf) scored logins by comparing how likely they are for an attacker and for the user, and needed no labelled attacks for the base score | This is the basis for our evidence ledger |
| The same study found users with little history harder to protect, and left baseline poisoning for later work | Cold start and poisoning get their own tests |
| A [study of 31.3 million login attempts](https://arxiv.org/pdf/2206.15139) found most settings settle after one past login, but strong attackers need about 4 to 18 or more | Show how much history backs each judgement |
| [Password spraying](https://attack.mitre.org/techniques/T1110/003/) can be as slow as one try per account per day | Count accounts per place over 24 hours, not only failures per account |
| [Online anomaly detectors can be poisoned](https://jmlr.org/papers/v13/kloft12b.html), but outside constraints bound what the attacker gains | Suspicious logins are held back from learning |
| False alarms, not missed attacks, are the [limiting factor](https://www.profsandhu.com/cs6393_s20/p186-axelsson.pdf) when attacks are rare | Measure by reading effort, not by accuracy |
| A detector’s [zones of blindness can be mapped](https://cs.fit.edu/~pkc/id/related/tan-ieeesp02.pdf) (Tan and Maxion, 2002) | The academic root of our blind-spot map. We cite it and do not claim to have invented the concept |
| A [small published test](https://dev.to/systemdesignsimple/login-anomaly-detection-why-our-3-am-alarm-was-mostly-wrong-3koc) of a fixed 1 to 5 a.m. rule had 1.9% precision | Night alerts must stay visible but be ranked |

## 4. Existing solutions compared

| Product | What it does well | Barrier for a small company |
| --- | --- | --- |
| [Microsoft Entra ID Protection](https://learn.microsoft.com/en-us/entra/id-protection/concept-identity-protection-risks) | Unfamiliar sign-ins, unlikely travel, password spray | Those checks need P2 licences. “New country” and “impossible travel” run offline and need extra Defender or E5 licences. New users have at least five days of learning with the unfamiliar sign-in check off |
| [Microsoft Sentinel](https://learn.microsoft.com/en-us/azure/sentinel/identify-threats-with-entity-behavior-analytics) behaviour analytics | Compares a user with their past, peers and organisation; gives a 0 to 10 investigation priority | Included with Sentinel, but Sentinel and its stored data are billed. Depends on connecting Microsoft or other cloud sources |
| [Splunk UBA](https://help.splunk.com/en/security-offerings/splunk-user-behavior-analytics/install-and-upgrade/5.4.3/introduction/system-requirements-for-splunk-uba) | Broad behaviour analytics | At least 16 CPU cores and 64 GB RAM per node, on separate hardware. The standalone product [loses support on 31 January 2027](https://help.splunk.com/en/security-offerings/splunk-user-behavior-analytics/release-notes/5.4.6/additional-resources) and moves into Enterprise Security Premier |
| [Elastic Security](https://www.elastic.co/docs/reference/security/prebuilt-rules/rules/integrations/anthropic/initial_access_anthropic_impossible_travel_login) | Ready-made rules; one travel rule uses 1,000 km and 800 km/h | That rule runs hourly and needs IP addresses. Its notes say VPNs inflate speed, and a there-and-back trip may not alert |
| [Wazuh](https://documentation.wazuh.com/current/quickstart.html) | Open source, wide coverage | A Linux server with 4 vCPU and 8 GB RAM for up to 25 agents. Version 5.0 [ships no frequency rules](https://documentation.wazuh.com/current/proof-of-concept-guide/detect-brute-force-attack.html); you configure a monitor to count failures |

These products see far more than logins: devices, IP addresses, files. Vizhi is not a replacement for them. It is for the company in the brief, which has a login file and nobody reading it.

## 5. Research gap

Three gaps remain for that company.

1. **Four fields only.** Published methods and products lean on IP address, device or browser. The brief gives user, time, city and success.
2. **No statement of blindness.** The product pages we read describe what is detected. None offers a per-person map of what would be missed. This is what we found in those pages, not proof that no product has it.
3. **Reading effort.** A small team can read a few cases a week, not hundreds of alerts. Results are rarely reported in that unit.

## 6. Final proposed solution

Vizhi is a local web application with five parts:

- **Rule guard:** the three required rules, exact and always on.
- **Evidence ledger:** a learned score per login, with a reason for every point.
- **Case builder:** joins alerts about one person, or about several people tried from the same unfamiliar place.
- **Blind-spot map:** the hours and places where each account is unprotected.
- **Judge Challenge:** anyone can write an attack and see the result, including misses.

**Four kinds of statement stay separate on every screen:**

| Label | Meaning | Example |
| --- | --- | --- |
| Observed | Copied from a record | “Line 4,812: priya, Bucharest, 18:04, success” |
| Calculated | Arithmetic on records | “6,178 km from the last login, 3 hours earlier” |
| Suspected | A judgement by Vizhi | “This does not fit Priya’s pattern” |
| Confirmed | Said by a person, never by Vizhi | “Owner marked as a takeover” |

## 7. Signature innovation: the two-sided watchman

**Other tools tell you what they saw. Vizhi also tells you where it is blind.**

The **blind-spot map** asks, for each person: “If someone had this password, when and from where could they log in without being ranked for a check?” It scores hypothetical logins for 24 hours, several kinds of place, and two situations (a recent login or none). Cells that stay quiet are the blind spot.

A trial on one made-up company of 40 people, using the study’s alert line of 7, gave this for the 34 office workers and showed why it matters:

| Where the thief logs in from | Quiet hours out of 24 |
| --- | --- |
| The person’s own city | 24 by score; the required night rule still covers 3 of them |
| A city colleagues use | 11 |
| Another Indian city | 8.5 |
| Abroad | 8.5 |

The last row was a **fault in our own scoring**. A daytime login from abroad, with no recent local login, scored 6.3 to 6.7 for one employee, just under the line of 7. Ordinary tests had missed it, because their attacks looked different. The map turned an unknown weakness into a requirement.

**Three things follow from it:**

1. **Coverage guarantees.** A first successful login from a new country, for anyone with 5 or more normal logins, must reach “Check today” at every hour. The build fails if one cell is quiet.
2. **Honest advice.** Login records can’t separate a thief who uses the owner’s city and hours. The map says so and recommends a second factor such as an OTP for that person.
3. **Missed-detection analysis.** When a judge beats Vizhi, it shows the cell the attack fell in, the nearest change that would have been caught, and which extra data would help.

**What is new and what is not.** Mapping a detector’s blindness is known in research, and so are likelihood-ratio login scores. Our contribution is joining them: a per-person map, from four plain fields, that drives build tests and security advice for a small company.

## 8. System architecture

```text
Login records -> Check and order -> Record store
Record store -> Rule guard, Evidence ledger, Personal profiles
Personal profiles -> Evidence ledger, Blind-spot map
Rule guard -> Dashboard            (direct path: never through a learned score)
Rule guard, Evidence ledger -> Case builder -> Priority and reasons -> Dashboard
Blind-spot map -> Dashboard
Owner reviews on the dashboard -> Personal profiles
```

The direct path is the compliance guarantee: required alerts go straight to the dashboard. The learned parts add order and context beside them.

**How awkward data is handled**

| Situation | Behaviour |
| --- | --- |
| Missing or corrupted field | Row is set aside with its line number and reason, and counted on screen. Never dropped silently |
| Identical rows in one file | Kept. Five failures in the same second are real evidence |
| Same file imported twice | Detected by file fingerprint and refused. With an optional event ID, repeats are removed one by one |
| Out-of-order records | Every record is processed on arrival, with no waiting. Late records are corrected afterwards by the replay contract below |
| Time zones | One company time zone, default India. Times with their own offset are converted. Times without one are taken as company time, and the screen says so |
| Unknown city | Shown as “not on our map”. Distance rules can’t run on it, and the alert centre says so |
| Legitimate travel | A believable journey adds no speed evidence. The owner can confirm a trip for a set time |
| VPN use | If a person regularly uses both cities, the learned speed evidence is zero. The required two-city alert still appears |
| Night-shift worker | Their night logins still raise required alerts, but rank low because the hour is normal for them |
| New person | Learned evidence is scaled down and marked “still learning”. Required rules work from the first login |

**Order and replay contract**

1. **One order for everything.** Records sort by event time, then by content (user, city, success), then by a counter for identical records. Identical records are interchangeable, so arrival order never affects the final view.
2. **Rules run on arrival.** They look at stored records around the new record’s own time, on both sides, so a late record can complete an old burst or city pair.
3. **Late records never cancel a required alert.** All three rules can only gain matches when a record is added. If two bursts turn out to be one, both alerts stay and an insert-only note links them.
4. **Learned results are versioned.** A late record restores the last checkpoint before it and replays **all** people from there, because company habits and many-account evidence cross people. Checkpoints are daily. A record older than the oldest checkpoint causes a full rebuild.
5. **Old versions stay.** The screen shows the current assessment and says “updated because a late record arrived”.
6. **Owner decisions are part of the ordered history** and take effect from the time they were made, so a replay repeats them exactly.
7. **Final check:** once replay finishes, a live feed in any order must give the same learned state and the same current view of required alerts as a single import: the same records flagged by the same rules, grouped the same way. Stored alert rows may differ, because originals are kept and joined by notes.
8. **Clock faults:** a live record more than 5 minutes in the future still runs through the rules, but is held out of learning and shown as a data problem.

**What the four fields allow, and what needs more**

| Capability | Four fields | Needs optional data |
| --- | --- | --- |
| Required rules, new country, travel speed, slow guessing, odd hours | Yes |  |
| Many accounts tried from one place | Yes, by **city** | One **IP address** makes the link much stronger |
| Same city, new device | No | Device ID |
| VPN or proxy recognition | No | IP address and a reputation list |
| Stolen session with no new login | No | Session or activity logs |
| What the thief did afterwards | No | File or mail activity logs |

## 9. Choosing the AI/ML approach

**Decision: a personal statistical profile with a likelihood-ratio score, updated one login at a time, plus case linking.** It learns without labelled attacks, explains itself exactly, and runs on a laptop.

| Approach | Verdict | Reason |
| --- | --- | --- |
| Personal behaviour profile | **Core** | Removing place evidence cut attacks found from 79% to 64% (World A) and 73% to 56% (World B) at three cases a week |
| Adaptive statistics with fading memory | **Core** | Old habits fade with a 45-day half-life, so the profile follows real change |
| Online learning | **Core** | Updates per login; no retraining job |
| Graph linking of cases | **Core, simple form** | Linking by shared unfamiliar place raised attacks found from 34% to 79% (A) and 37% to 73% (B) at three cases a week |
| Uncertainty on the score | **Core** | Needed to say “not enough history” honestly |
| Isolation Forest | **Comparison only** | Found 48% to 54% at five cases a week, against 82% to 84%, and its score has no natural reason to show |
| Light ensemble | **Not planned** | Added only if it beats the ledger on tuning data by more than the confidence interval |
| Sequence models (LSTM, transformer) | **Rejected** | A few logins per person per day and no labels. The useful sequences are already covered by exact rules |
| Graph neural networks | **Rejected** | [Published login-graph work](https://arxiv.org/pdf/2105.13442) needs source and destination machines, which our records don’t have |
| Language model or chatbot | **Rejected** | Sentences can be built exactly from the evidence. A model could invent facts, and usernames could carry hidden instructions |

One honest surprise: a learned “failed password” score **added nothing** beyond rule 1 in our tests and slightly hurt, so it was removed.

## 10. Mathematics and risk scoring

**Profile.** For person *u*, each clean successful login adds 1 to its hour and its city. Every count fades by half in 45 days.

```text
V = every city on the map, plus one entry OTHER for unknown places
n(..) = faded counts of clean logins, half-life 45 days;  M(..) = the same for the whole company

Company habits, never zero:
  m(country g)   = (M(g) + 10 / number_of_countries) / (M + 10)
  m(city c | g)  = (M(c) + 3 / cities_in_g) / (M(g) + 3)
  m(hour h)      = (M(h) + 1) / (M + 24)

Personal habits, backed by company habits, K = 4:
  P(g | u)       = (n(u,g) + K * m(g)) / (n(u) + K)
  P(c | g, u)    = (n(u,c) + K * m(c | g)) / (n(u,g) + K)
  P(c | u)       = P(g | u) * P(c | g, u)
  P(h | u)       = (smooth(u,h) + K * m(h)) / (n(u) + K)
                   smooth = 1/2 of hour h + 1/4 of each neighbour, wrapping at midnight

Stranger:
  Q(c) = 0.3 * m(g) * m(c | g) + 0.7 / |V|        Q(h) = 1/24
```

The stranger model says: 30% of attackers appear near the company (a local proxy, VPN or insider) and 70% come from anywhere, with every city on the map equally likely. The 30% is an assumption, tested by ablation and shown in settings.

**Evidence, in bits.** One bit means “twice as likely from a stranger as from this person”. Negative bits are reasons to relax.

```text
STEP 1  Evidence in bits (true log-likelihood ratios, never clipped, always stored)
  place_bits = log2( Q(c) / P(c | u) )
  time_bits  = log2( Q(h) / P(h | u) )

STEP 2  Priority points (a ranking scale, not a likelihood)
  place_pts = w_place * limit(place_bits, -6, +8) * history_factor
  time_pts  = w_time  * limit(time_bits,  -6, +8) * history_factor
  speed_pts, crowd_pts, slow_pts, rule_pts = fitted weights * measured facts
  login_pts = max(0, place + time + speed + crowd + slow) + rule_pts

STEP 3  Tier, including any policy raise
```

**Every adjustment is shown.** An explanation lists the raw bits, the limit if it applied, the history factor, the weight, the points, any amount added by the floor at zero, and any policy raise such as “Raised to Check today: first login from a new country”. Points are stored as whole hundredths, so the rows add up exactly.

**Numerical safety.** Every probability above is greater than zero and each set sums to 1. Tests check both for empty history, one login, unknown cities, very old history and 100,000 logins. Any result that is not a finite number stops the learned part and leaves the required rules running.

**What the study used.** The results in section 11 come from an earlier form that added bits and hand-set values on one scale, and divided the probability of a new country by 10. Swapping in the two-level place model above changed attacks found at five cases a week from 83.1% to 84.7% (A) and 82.8% to 80.7% (B), on 40 tuning companies each. Those shifts are small against the intervals. The separate points step still has to be fitted and tested.

**Status of the constants.** Speed, crowd and rule values were set by hand on tuning data. That is acceptable for a study and not for the final claim. Phase 5 replaces them with weights fitted on tuning worlds only, one non-negative weight per kind of evidence, then freezes them.

**No double counting.** Each kind of evidence contributes once per login. A case takes its strongest login plus at most 3 points for each extra *different* kind of evidence, not a sum of repeats.

**Four separate outputs**

| Output | Question it answers | How it is made |
| --- | --- | --- |
| Behaviour score | How unlike this person is it? | place + time, in bits |
| Priority | What should I read first? | Tier, then case score, then newest |
| Evidence quality | How good is the data behind it? | High, medium or low, from amount of history, known city, clean time order, number of evidence kinds |
| Uncertainty | How much could the score move? | 5% to 95% range from resampling the profile counts (Dirichlet, 200 draws) |

**One set of tiers, used everywhere**

| Tier | Rule |
| --- | --- |
| **Act now** | Low end of the range is above the upper line **and** at least two kinds of evidence; or repeated failures followed by success from an unfamiliar place |
| **Check today** | Score above the lower line; or first success from a new country |
| **For the record** | Every other required alert. Always visible, never deleted |

The two lines are set on tuning worlds so that a typical company gets at most five cases a week above the lower line. They are then frozen.

The score is **never** shown as a percentage or “chance of compromise”. It has not been calibrated on real incidents.

**Protection against poisoning.** Logins fall into four states: learned, held, confirmed, rejected. A suspicious login is *held* and teaches nothing. A new city in the same country is released after four clean days. **A new country is released only by the owner.** Rejected logins are removed by rebuilding the profile from the record store.

In a trial where a thief logged in daily from abroad, the study’s guard still flagged 74% of accounts on day 4, against 0% with no guard. But it accepted the thief on day 5, because it released any place after four days. The owner-only rule for countries closes that hole.

**Slow password guessing: detection contract**

| Item | Definition |
| --- | --- |
| Status | A learned signal. It is not one of the required alerts and is never presented as one |
| Count | Failed logins for one person in the past 24 hours, and in the past 7 days, excluding failures already in a rule 1 burst |
| Expected | That person’s own failure rate, blended with the company rate (gamma-Poisson) |
| Fires when | At least 8 failures in 24 hours **and** a count this high is rarer than a limit set on tuning worlds |
| History needed | 7 days for a personal rate. Before that it uses the company rate and evidence quality is “low” |
| Harmless pattern | Failures from the usual city at nearly equal gaps suggest a device with an old saved password. Labelled as such and ranked lower, never hidden |
| Must detect | 10 failures over 10 hours; 12 over 20 hours; 5 failures spaced just outside 10 minutes repeated twice |
| Must stay low | A forgotten password, password-expiry day, a stale phone retrying every hour |
| Cannot detect | One try a day on one account. Shown on the blind-spot map |
| Keep or cut | Reported separately by pattern and place. Its points stay only if they improve results on tuning worlds |

The study’s slow attacks all came from abroad, so the two-city rule often caught them. **Slow guessing from the person’s own city has not been tested yet**, and gets its own test family.

**Case links have strengths**

| Link | Needs | Effect |
| --- | --- | --- |
| Same person | Alerts within 6 hours | One case |
| Suspected shared source | At least 3 accounts with **failed** logins from a city new to each of them, within 6 hours | A group read together. Each person keeps their own tier and reasons |
| Supported | The same optional IP address or device ID as well | Stronger wording, still not proof |
| Verified | A person confirms it | Only then does the screen say “linked” |

Colleagues who only log in **successfully** from the same new city are never linked as an attack; that is usually a team trip. In a trial on 40 tuning companies per world, the earlier looser linking joined unrelated people in 25% (A) and 29% (B) of pairs. This rule cut that to 1.3% and 1.8%. Attacks found at five cases a week went from 83.1% to 82.8% (A) and 82.8% to 80.1% (B).

**Cost.** Each login is constant-time work plus that person’s last 24 hours. Memory grows with people and the places they use, not with the length of the log.

## 11. Data generation and evaluation

### Audit of the first results

The earlier headline (63% to 86% caught, 217 to 7 false alarms) was directionally right and **not a fair comparison**. Do not use it in the pitch.

| Weakness | Effect | Fix |
| --- | --- | --- |
| All rule alerts were counted against only Vizhi’s top alerts | Made rules look about 30 times noisier | Compare at the same number of cases read |
| Same author and generator for tuning and testing | Unseen seeds, but not unseen behaviour | Add independent worlds |
| Rules had no ranking | A weak opponent | Rank rules by severity |
| Isolation Forest saw the whole month before scoring | Unfair in its favour | Give it only the past |
| Counted alerts, not cases | One attack on 15 people counted 15 times | Count linked cases |
| No confidence intervals | Differences could be luck | Resample by company, 95% intervals |

### Fairer results from the design study

Share of all planted attacks found when reading five cases a week, including attacks nobody could see (design study, 200 unseen made-up companies per world, 22 December 2026):

| System | World A | World B |
| --- | --- | --- |
| Three rules, ranked by severity | 36.1% | 46.9% |
| Isolation Forest | 53.7% | 48.4% |
| First prototype, hand-set points | 79.7% | 76.6% |
| Proposed ledger plus rules | 83.7% | 81.5% |

The 95% intervals for the proposed design are 82.8 to 84.5% (A) and 80.5 to 82.5% (B). World B was written later, with a different structure and four attack types the first prototype never saw.

**Where it is weak:** a stolen password used at night from the person’s own city was found 72% (A) and 41% (B) of the time within that budget. A thief copying the person’s city and hours: 0% and 2%.

**Against the 95% target:** at a fixed study score of 7, precision was 79% and 81%, and recall on visible attacks was 85% and 73%, giving F1 of 0.82 and 0.77. **The 95% goals are not met today.** They stay as goals for a defined subset, and we report whatever we measure.

### Final evaluation plan

- **World A:** the existing generator, for tuning.
- **World B:** the second generator. It was used in tuning too, so it is no longer independent.
- **World C:** built by a teammate who has not worked on the detector, from a behaviour description only. They keep the generator private and share only its fingerprint until the detector is frozen. Opened once. If nobody is available, a separate Claude Code session builds it and we call it “separately generated”, not independent.
- **Held-out attack families:** at least three appear only in World C.
- **Hard harmless cases:** night shifts, VPNs, trips abroad, a team offsite, password-expiry day, people who move city, automated accounts.
- **“Visible” is defined before the run:** an attack is visible if at least one of its records differs from the person’s past 30 days in city, hour band, speed, failures or shared source. Everything else is reported as “not visible”, never left out.
- **Freeze:** commit the code fingerprint, seeds and metrics before opening World C. One run. Any later change needs a new world.

| Measure | Goal | Read so far |
| --- | --- | --- |
| Required rules against an independent checker | 100% | Prototype passed its boundary tests; product not built |
| Precision and recall, visible attacks | 95% each | 79 to 81% and 73 to 85% |
| F1, visible attacks | 0.95 | 0.77 to 0.82 |
| Attacks found at 3 and 5 cases a week | Beat ranked rules, intervals not overlapping | Met in both study worlds at 5 |
| Displayed evidence matches original records | 100% | Not built |
| Reasons add up to the score, and removing one changes it by its stated bits | 100% | Not built |
| 95th percentile, record received to alert on screen | Under 500 ms at 50 records a second | Not measured end to end |
| Batch of 100,000 records on a MacBook Air M1 | Under 30 s | The study script took 1.1 s for 101,751 records on our test server, not on an M1 |
| New-country guarantee | 0 quiet cells | Failing in the study; fixed by the tier rule above |

Also reported: the share of wrongly linked people (goal: under 5% of pairs), slow guessing by pattern and place, every attack family separately, all systems at the same reading effort, PR-AUC, ROC-AUC (with a warning that rare attacks flatter it), false-positive and false-negative rates, Precision@K, Recall@K, results by attack type, by days of history, and under poisoning.

**Ablations:** remove each evidence kind, the case linking, the rule evidence, the guard, the fading memory and the uncertainty range, one at a time. Anything that doesn’t help is cut.

## 12. Database schema

SQLite in write-ahead mode, one file, one company. Times are stored as UTC milliseconds plus the company time zone.

```sql
-- INSERT ONLY: facts. No update, delete or replace, ever.
import_batch(id, file_name, sha256 UNIQUE, rows_ok, rows_bad, imported_at)
event(id, batch_id, line_no, raw_text, order_key UNIQUE, user_key, user_name, ts_utc,
      received_at, city_raw, place_id NULL, success, event_id NULL UNIQUE,
      ip NULL, device_id NULL, session_id NULL)
rejected_row(id, batch_id, line_no, raw_text, reason)
alert(id, alert_key UNIQUE, rule CHECK(rule IN ('BURST','TWO_CITY','NIGHT')),
      user_key, trigger_event_id, fired_ts, created_at, reason, params_json, rule_version)
alert_event(alert_id, seq, event_id, role CHECK(role IN ('trigger','extension')), added_at)
alert_note(id, alert_id, kind CHECK(kind IN ('merged_with','late_record')), detail, created_at)
review(id, case_key, decision, note, reviewer, ts)      -- the only source of "confirmed"
audit_log(id, ts, actor, action, target, detail, prev_hash, hash)

-- VERSIONED: learned output. New versions are added; is_current moves.
assessment(id, event_id, version, model_version, place_bits, time_bits, points_json,
           low_pts, high_pts, quality, caused_by, is_current)
case_file(id, case_key, version, tier, points, tier_reason, status, is_current)
case_member(case_id, event_id)   case_alert(case_id, alert_id)
case_link(case_id, strength CHECK(strength IN ('same_person','suspected','supported','verified')),
          reason, user_a, user_b, place_id NULL, review_id NULL)
learning_state(event_id, version, state CHECK(state IN ('learned','held','confirmed','rejected')))
checkpoint(id, through_order_key, model_version, state_blob, sha256)
trust(user_key, place_id, valid_from, valid_to, review_id)
blind_spot(user_key, checkpoint_id, place_class, context, hour, tier)

-- REFERENCE
place(id, city, country, lat, lon)   place_alias(alias, place_id)
eval_run(id, code_sha, model_sha, world, seeds, frozen_at, metrics_json)
setting(key, value, changed_at)
```

**Protecting required alerts takes three layers:**

1. **Triggers** refuse update and delete on every insert-only table. `recursive_triggers` must be on for every connection: without it, SQLite’s `INSERT OR REPLACE` overwrites a protected row without firing the delete trigger. We reproduced this.
2. **Separate connections.** The learned part opens the database with an authoriser that denies all writes to alert and record tables.
3. **Hash chain.** Alerts and extensions are chained in the audit log, so tampering outside the app is detectable.

A burst grows by adding `alert_event` rows, and corrections are added as `alert_note` rows. The original alert never changes. Someone who controls the computer can still replace the whole file; the chain makes that visible only if a recent hash was saved elsewhere. Clearing demo data starts a new file.

## 13. API architecture

| Endpoint | Purpose |
| --- | --- |
| `POST /api/imports` | Upload a CSV; returns accepted and rejected rows with reasons |
| `POST /api/events` | Add one or many live records |
| `GET /api/stream` | Server-sent events: new alerts, case changes, counters |
| `GET /api/overview` | Totals by tier, records read, data problems |
| `GET /api/alerts` | Every required alert, worst first; filter by rule, person, date |
| `GET /api/cases` and `/api/cases/{id}` | Case list; one case with evidence, timeline, links |
| `GET /api/cases/{id}/graph` | People, places and alerts as nodes and links |
| `POST /api/cases/{id}/review` | “It was them”, “Not them”, “Not sure” |
| `GET /api/events/{id}` | The original line, exactly as received |
| `GET /api/people/{key}` | Profile, learning states, blind-spot map |
| `POST /api/lab/scenarios` | Run a judge’s scenario in a sandbox copy; returns rules-only and Vizhi results side by side |
| `POST /api/lab/explain-miss` | Why it was quiet, and the nearest change that would be caught |
| `GET /api/evaluation` | Latest frozen results with intervals |
| `GET /api/health` | Version, queue length, latency |

Every response follows a typed schema, generated into TypeScript for the frontend. Lab runs never touch the main records.

## 14. Technology stack

| Part | Choice | Why |
| --- | --- | --- |
| Engine and API | Python 3.12, FastAPI, NumPy | You know it, and judges can read it |
| Storage | SQLite | No server to install |
| Live updates | Server-sent events | One-way updates are all we need |
| Frontend | React, TypeScript, Vite | Mature and fast |
| Charts and graph | D3 for scales and layout, drawn as SVG or canvas | Full control, works offline |
| Tests | pytest, Hypothesis, Vitest, Playwright | Unit, random-input and browser tests |
| Evaluation only | scikit-learn, SciPy | Isolation Forest and metrics; not shipped in the core |
| Packaging | One start command; Docker optional | Demo safety |

The engine is a plain Python package with no web or database imports, so the same code runs live, in the lab and in evaluation. The JavaScript prototype already written is kept only as a second opinion for testing the rules.

## 15. UI and UX specification

Light theme, calm and dense like a good instrument panel. One accent colour for “Act now”; grey for “For the record”. Tamil name in the header; the owner can switch key case messages to Tamil after a native-speaker check.

| Screen | What it shows | Done when |
| --- | --- | --- |
| **Overview** | One sentence (“2 cases need you now”), and every login as a dot by day and hour, with 1 to 4 a.m. shaded | A new viewer names the worst case in 10 seconds |
| **Alert centre** | All required alerts, worst first: user, time, reason, rule, tier | Count matches the database; sort and filter by keyboard |
| **Case page** | Timeline, for-and-against bars that add up to the score, range, evidence quality, what is missing, question to ask | Every statement carries one of the four labels |
| **Relationship graph** | People, places and alerts in the case; each link states its reason | Under 60 nodes; larger cases are grouped |
| **Evidence explorer** | Original lines with line numbers and highlighted fields | Text identical to the file |
| **Person page** | Usual hours and places, learned and held logins | Shows “still learning” when true |
| **Blind-spot map** | 24 hours by place, quiet cells marked, with advice. The detailed map is for the security reviewer role and the made-up-data lab only, since it would also help an attacker | Matches the engine cell by cell |
| **Judge Challenge** | See below | A first-time user finishes in 60 seconds |
| **Performance** | Frozen results, intervals, goals missed as well as met | Reads the results file; no typed-in numbers |
| **Review** | It was them, Not them, Not sure, with undo | Every action is in the audit log |

### Judge Challenge

1. **Build it.** Choose a person, city, time, failed tries and gap, or start from a template: takeover, slow guessing, many accounts, honest business trip.
2. **Predict.** The judge guesses “caught” or “quiet” before running it.
3. **Watch.** Records arrive live. Two columns show **Three rules alone** and **Vizhi**.
4. **Inspect.** Open the original lines and the reasons.
5. **If quiet:** see the blind-spot cell, the smallest change that would be caught, and the data or control that would close it.

Nothing is hard-coded: scenarios go through the same import path as real files. A random seed button makes a company nobody has rehearsed.

All screens must meet WCAG AA contrast, work by keyboard, and fit 1366 × 768 (projector) and 390 px (phone).

## 16. Security and privacy

| Risk | Control |
| --- | --- |
| Hostile text in a username or city (script injection) | Text is always shown as text; strict content security policy; tested with attack strings |
| Spreadsheet formulas in exported files | Cells starting with `=`, `+`, `-` or `@` are neutralised |
| Oversized or broken files | Limits on size, line length and columns; read as a stream |
| Someone on the network opening the dashboard | Listens on this computer only by default. Network use needs a login and HTTPS |
| An insider deleting evidence | Insert-only records and a hash-chained log. Tampering is detectable, not impossible |
| Baseline poisoning | Held states, owner-only release for new countries |
| Watching employees too closely | Login data only, 180-day retention by default, no productivity scores |

Indian rules matter for the pitch. CERT-In’s 2022 directions require covered organisations, including companies, to [report listed incidents within 6 hours](https://www.khaitanco.com/sites/default/files/2022-04/Ergo_30042022.pdf) of noticing them and to keep logs for 180 days. Unauthorised access is on the list. Vizhi can prepare the timeline; it doesn’t file the report. Have someone qualified confirm the current rules before relying on this.

## 17. Testing strategy

- **Rule contract tests:** every boundary in section 2, written before the rule code.
- **Second checker:** a slow, simple rule checker written separately. It must agree on 200 generated companies.
- **Random-input tests:** shuffled order, duplicates, odd characters, daylight-saving offsets, empty files.
- **“AI cannot suppress” test:** run with learning on, off, broken and returning nonsense. Required alerts must be identical.
- **Live equals batch:** any arrival order, including late records, gives the same current view as one import once replay finishes.
- **Explanation tests:** reasons add up exactly; removing one changes the points by its stated amount, allowing for the floor; quotes match the file.
- **Blind-spot gate:** the coverage guarantees in section 7.
- **Browser tests:** import, triage, review, challenge, offline.
- **Performance tests** on the MacBook itself, with the workload written down.

Every push runs all of these except the MacBook tests.

## 18. Roadmap and acceptance gates

The architecture is frozen at version 1.0. Changes need a written reason in the project’s decision log. Each phase is one Claude Code prompt. The next prompt is issued only after the gate passes.

| Phase | Builds | Gate |
| --- | --- | --- |
| **0. Foundation** | Repository, contracts, tests, continuous integration | One command runs the app and tests; schemas agreed |
| **1. Ingestion** | Import, validation, places, time handling, record store | Every bad row reported; 100,000 rows import; originals byte-identical |
| **2. Rule guard** | Three rules, alerts, second checker | 100% agreement on 200 companies; all boundaries pass |
| **3. First dashboard** | Overview, alert centre, evidence, live stream | **Submission-safe:** the whole brief is met |
| **4. Evaluation lab** | Worlds A and B, baselines, metrics, intervals | Reproduces from one command; baselines run |
| **5. Evidence ledger** | Profiles, scores, uncertainty, reasons | Beats ranked rules on tuning worlds; explanation tests pass |
| **6. Cases** | Linking, tiers, case page, graph | Linking ablation confirmed; wrong merges reported |
| **7. Integrity and blind spots** | Held states, rebuild, map, guarantees | 0 quiet new-country cells; poisoning test passes; map under 1 s a person |
| **8. Judge Challenge** | Scenario builder, side-by-side, miss analysis | Five people who have never seen it finish unaided |
| **9. Freeze and final** | World C once, performance on the M1, polish, rehearsal | Results published as measured; demo works offline three times running |

**If time runs short:** phases 0 to 3 satisfy the brief. Phases 5 to 8 win the round. Cut in this order: relationship graph, Tamil messages, performance screen. Never cut the rule tests, the frozen evaluation or the challenge.

The event date is not in the brief we have, so the phases have no dates yet.

## 19. Demonstration strategy

**Elevator pitch (30 seconds).** “Last week a small company lost files because nobody read its login records. We followed the problem statement’s three rules exactly, then tried them on the story in that same statement. They stayed silent. Vizhi is the watchman that speaks up. It runs every rule, tells the owner which case to check first and why, and is honest enough to show where it is blind.”

**One-line value:** *Every required alert, the right one first, and no pretending.*

| Time | On screen | Say |
| --- | --- | --- |
| 0:00 | Priya’s takeover, three rules only: silent | “This is the story in the brief. All three rules are on. Nothing.” |
| 0:30 | Same records in Vizhi, live: alert appears | “First login from Romania. Here are the reasons for and against.” |
| 1:00 | Alert centre | “Every required alert is still here. The AI only changes the order.” |
| 1:25 | Night-shift worker at 2 a.m. beside a first-ever 2 a.m. login | “Same rule, different person, different priority.” |
| 1:50 | Judge Challenge | “Please try to get past it.” |
| 2:40 | Blind-spot map | “You found a quiet cell. We already show it. This is where you need an OTP.” |
| 3:00 | Measured results | “Unseen made-up companies, and these are the goals we missed.” |

Keep a recorded backup of the same run, and rehearse with Wi-Fi off.

## 20. Limitations and mitigations

| Limitation | What we do |
| --- | --- |
| A thief using the person’s own city and hours looks normal | Say so; blind-spot map; recommend a second factor |
| Login records don’t show what happened after | State it; ready for file and mail logs later |
| City from an IP address can be wrong, especially on mobile networks | Record the city as given, lower evidence quality, ask before accusing |
| Results come from data we made | Independent World C; no claims about real companies |
| The first days have little history | Rules work from login one; learned part says “still learning” |
| The owner can confirm a wrong login | Trust expires, is logged and can be undone |
| Two honest people in the same new city can be linked | Show the link reason; one click to split |

**Feasibility.** No licence fees, paid services or GPU are needed. The company supplies one computer and a login export. Later links: Google Workspace, Microsoft Entra or Okta sign-in logs; asking for an extra check through the identity provider; tickets to an incident tool. Any automatic lockout would need the owner’s approval, since a wrong one stops someone working.

## 21. Judge questions

**Isn’t this just three if-statements?**\
The rules are. They must be exact. The AI learns each person and decides reading order. In our study, that and case linking found 82 to 84% of attacks in five cases a week, against 36 to 47% for the same rules ranked by severity.

**Why no deep learning or language model?**\
A person makes a few logins a day and we have no labelled attacks. We compared Isolation Forest and it did worse. A language model could invent a reason; ours are computed.

**Can the AI hide an alert?**\
No. The database refuses edits and deletes on required alerts, the learned part has no permission to write to them, and a test runs the system with the AI broken.

**You made the data and the detector. Why believe the numbers?** Don’t believe them as real-world accuracy. Believe the comparison: same data, same reading effort, unseen companies, intervals shown. World C is written without seeing the detector.

**Why is one attack type at zero?**\
It leaves no trace in user, time, city and success. Anyone claiming to catch it from these fields should explain how.

**Won’t VPN users flood you?**\
They still raise the required alert, as the brief demands. If both cities are normal for them, it ranks low.

**Can a thief train it slowly?**\
Suspicious logins are held out of learning, and a new country needs the owner’s yes. A thief who starts from the person’s own city could still shift the hours slowly. That is on the map as a blind spot.

**How is it different from Microsoft?**\
Microsoft sees far more and is better if you have it. Its new-country and impossible-travel checks need premium licences. We work from a login file.

**What does a score of 14 mean?**\
It is priority points, for deciding what to read first. It is not a probability. Behind it we also show evidence in bits for place and time, where one bit means twice as typical of our assumed stranger as of this person.

**What would you do next?**\
Run beside a real company’s records, with consent, and measure again.

## 22. Critical self-evaluation

**My score for the blueprint today: 82 out of 100.** This is one reviewer’s judgement, using weights I chose because the brief gives none. No document can earn 100: the last 18 points need a working product and measured results.

| Criterion | Weight | Now | What earns the rest |
| --- | --- | --- | --- |
| Meets the brief | 20 | 17 | Phase 3 running with 100% rule agreement |
| Innovation | 20 | 18 | Blind-spot map working live |
| Technical depth and soundness | 20 | 17 | Fitted weights; ablations in the product |
| Evidence and honesty | 15 | 11 | World C, opened once |
| Demo and usability | 15 | 10 | Five outsiders finish the challenge |
| Feasibility and impact | 10 | 9 | M1 timings; one conversation with a small-company owner |

**Weaknesses that remain**

1. The 95% precision and recall goals may not be reachable from four fields. If so, we show the real figures.
2. World C will still be made-up data by our team, however carefully separated.
3. Several constants are still hand-set until Phase 5.
4. The points step, tier rules, uncertainty range, slow-guessing contract and replay contract are specified but not yet tested.
5. Nine phases may be too many for the time available. The cut order in section 18 protects the result.

## Appendix A. Field contracts

These settle the exact fields for Phase 0. Section 12 remains the source for table columns.

| Contract | Fields |
| --- | --- |
| LoginEvent | `user_name`, `user_key` (trimmed, lower case), `ts_utc` (milliseconds), `city_raw`, `place_id` or none, `success`, `raw_text`, `batch_id`, `line_no`, `received_at`, `order_key`; optional `event_id`, `ip`, `device_id`, `session_id` |
| RejectedRow | `batch_id`, `line_no`, `raw_text`, `reason` |
| RequiredAlert | `alert_key`, `rule`, `user_key`, `trigger_event_id`, `fired_ts`, `created_at`, `reason`, `params` (rule limits used), `rule_version` |
| AlertExtension | `alert_id`, `seq`, `event_id`, `role`, `added_at` |
| AlertNote | `alert_id`, `kind`, `detail`, `created_at` |
| Review | `case_key`, `decision` (`it_was_them`, `not_them`, `not_sure`), `note`, `reviewer`, `ts` |
| OrderKey | `ts_utc`, `user_key`, `city_raw`, `success`, then `occurrence` (0, 1, 2 for identical records), compared in that order |

**Who counts as a human reviewer.** Version 1 runs on one computer without accounts. The reviewer types a name once in settings, and only the review endpoint, called from the review screen, can create a Review. The learned part and the evaluation lab have no route to it. This records who claimed to review; it doesn't prove identity. Real sign-in is needed before any network use.

**Meaning of a decision.** `not_them` is what the screen calls "confirmed takeover". `it_was_them` allows the login to be learned. `not_sure` changes nothing.

**Alert key.** Rule, user key and the order key of the triggering record, so the same trigger can't create two alerts.

**Audit log.** Core writes it. It is append-only like the other fact tables, and its hash covers the previous hash and every field of the row.

## Sources

Facts from products were read on their official pages in December 2026 and can change. Links sit beside each claim. The Verizon, Axelsson, and Tan and Maxion sources were checked from search extracts, not read in full; open them before quoting them to judges.

Study figures come from throwaway scripts run on 22 December 2026: 200 unseen companies in each of two made-up worlds, 1,000 resamples for intervals, 100 companies for poisoning, and one company for the blind-spot trial.
