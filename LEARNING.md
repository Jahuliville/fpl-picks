# Learning log

How the model gets better week by week. Each gameweek: open the **Debrief** tab, read *Season & learning*, and
record here what we saw, what we propose and what was decided. Claude reads this file at the start of a model
review, so it's the memory of what's been tried.

## Rules

- **One gameweek is mostly noise.** A player either hauls or blanks. Change a setting only on several weeks of
  consistent evidence: the *Patterns* list (needs 3+ GWs in the same direction) or the *Settings back-tested* table.
- **Nothing changes automatically.** Proposals are written here and agreed before any code changes.
- **Measure before and after.** Every change notes the back-test numbers it was judged on, so it can be undone.

## Measures (Debrief tab)

- **Average miss (MAE):** average gap between predicted and actual points, per player per GW. Lower is better.
- **Bias:** average (actual − predicted). + means we were too low.
- **Ranking:** correlation of predicted vs actual (1 = perfect order). This drives picks and captains.
- **Calibration slope:** actual ≈ a + b × predicted. b = 1 is perfect; b < 1 means high predictions are too high
  and low ones too low, so projected *gains* are overstated even if the order is right.
- Player points are scored as *predicted points if he starts* vs actual, for players who played 60+ minutes.
  Absences are scored separately (live weeks only; back-tested weeks have no injury flags).

---

## 2026-12-07 · Baseline from the back-test (GW3–14)

**Setup:** predictions rebuilt for GW1–14 from the data available before each deadline. GW1 has no data, and
GW2 only one match, so judged on GW3–14.

**Baseline (regulars, start share ≥ 80%, 1,701 starts):** average miss 2.70, bias −0.01, ranking 0.15, slope 0.21.

**Findings**
1. **The 70% xG blend is right.** Back-test: xG weight 0.7 gives ranking 0.133 / MAE 2.57 vs goals-only 0.114 /
   2.75. Keeps the change made today.
2. **Predictions are far too spread out (slope ~0.2, stable all season: 0.17 / 0.27 / 0.22 for GW3–5 / 6–9 /
   10–14).** Players we predict 8+ average 4.9; under 3 average 3.5. The order is right but the size of
   differences is ~5× too big, so transfer gains like "+21 over 5 GWs" are overstated.
3. **A learned calibration helps out of sample.** Fitted on past GWs only and applied to the next: lower error
   in 7 of 9 weeks (MAE 2.57 → 2.46). Slope barely moves week to week.
4. **Fixture damping helps a little:** halving the fixture swing gives MAE 2.57 → 2.47, ranking unchanged
   (0.133 → 0.130). Not the main cause of the spread.
5. **The form/season/model blend hardly matters:** every mix tested gives ranking 0.123–0.135.
6. **Early-season extremes:** in GW3 the model predicted 20.5 for a keeper and 17.4 for a defender after two
   games. Small samples need more shrinkage early on.

**Proposals (pending decision)**
- **P1: calibrate projections.** Apply the learned calibration (refitted weekly) to projected points everywhere.
  Picks and captains are unchanged, since the order is the same, but gains become realistic. The transfer
  thresholds (`MIN_XP_GAIN` 1.0 pts/GW and so on) were set on the uncalibrated scale and would need re-tuning
  on the back-test at the same time, or far fewer transfers would clear them.
- **P2: early-season shrinkage.** Pull player rates and team ratings harder towards average while samples are
  small (first ~6 GWs). Low priority mid-season; matters next August.
- **P3: fixture damping 0.5.** Small MAE gain, no ranking cost. Low priority; revisit after P1.

**Decision (2026-12-07): P1 adopted; P2 and P3 deferred.** Details in the next entry.

---

## 2026-12-07 · P1 applied: calibrated projections

**What changed**
- Projections everywhere (Picks, Best XI, captain, transfers, ban scenarios, chips) use
  *expected = a × chance of playing × fixtures + b × raw*, with a and b refitted each run from all stored
  predictions before the next GW (`debrief.fit_calibration`; needs 300+ regular starts; slope must be ≥ 0.05).
  Sidebar → Filters → *Calibrated points* switches it off to compare.
- Stored predictions stay **raw**, so the calibration keeps being learned. Each back-tested plan uses only the
  calibration known before that GW (slope ran 0.17–0.25 from GW5).
- Current fit (GW3–14, 1,701 regular starts): actual ≈ 3.02 + 0.225 × predicted.

**Thresholds: kept the same decisions, on purpose.** Two pieces of evidence disagreed:
- 154 "any squad player → his best replacement" pairs (GW3–13): break-even at a raw predicted gain of ~3.6
  pts/GW, which argues for much stricter rules.
- Our 25 actual suggestions (GW5–14, all starting from a player with a reason to sell) earned **+0.93 pts/GW
  each, 56–60% won** under the current rules. Stricter rules dropped several that paid off (Gonzalo → Barry +4.4,
  King → Gomez +2.0, Wissa → Kostoulas +2.4).
- 25 is too few to tighten on, so the absolute thresholds (`MIN_XP_GAIN`, `MIN_BASE_GAIN`, `CLOSE_CALL`) scale with
  the slope and the % rule uses the slope-scaled raw projection. **Same transfers qualify; the gains shown are
  now realistic:** predicted +1.20 vs actual +0.92 pts/GW (raw had predicted +4.31).
- GW15 with calibration: same four transfers (King → Szoboszlai +1.9, Calafiori → De Cuyper +1.7, Rogers →
  Gibbs-White +0.4, N.Jackson → Calvert-Lewin +0.6), captain Haaland, vice now Wirtz (100% starts) over Vuskovic.

**Watch:** Debrief → *Our transfer suggestions so far* (by predicted-gain band). If the under-0.5 band keeps
losing over ~40+ suggestions, raise `MIN_XP_GAIN`; if it keeps winning, leave it.

**Also learned:** realised transfer gains are small (best bands ~+0.2–0.3 pts/GW for ordinary upgrades), so a −4
hit almost never pays for an upgrade; replacing injured/non-starting players is where transfers clearly pay.

---

## 2026-12-07 · Model change: clean sheets need 60 minutes

**Change:** the underlying model's clean-sheet part now scales with how often he plays 60+ (p60, per match)
instead of the blended appearance share. Before, a start subbed at 55' counted as half a game for everything,
clean sheet included; FPL gives no clean-sheet points before 60'. EARLY SUB tag and minutes rows added for
visibility. `MODEL_VERSION` 3, so the back-test rebuilds on the next run.

**Effect:** small and targeted. Only players with sub-60 starts lose clean-sheet credit (e.g. Calafiori 2.43 → 2.33
underlying pts/GW; 5 regular starters league-wide have 2+ early subs in their last 5). **Watch** the debrief's DEF and
GKP bias over the next few weeks to see whether it moves.

---

## 2026-12-08 · Statistical review and penalties

**Review verdict:** the framework is sound (attack/defence Poisson team model with home/away, shrinkage, recency
and xG; point-in-time back-test; out-of-sample calibration; binomial ban risk). Main weaknesses, in order:
1. Player rates estimated from small samples, the root of the slope ~0.2. Fix: **empirical-Bayes shrinkage** of
   per-90 rates towards position/team averages by minutes, plus **per-position calibration** (one slope for all
   positions is crude).
2. **Minutes** is the biggest error source: model start probability and expected minutes properly, shrunk to the
   season rate, with congestion and injury-return effects.
3. **Transfers:** the "best of many" effect overstates the chosen candidate's gain (back-test: predicted +1.20,
   actual +0.92 pts/GW), and the option value of banking a free transfer is ignored.
4. Score ranking quality (rank correlation, captain top-3 hit rate), since decisions are rankings.
Lower priority: low-score correction for 0–0/1–1 (clean-sheet calibration already good, 27% predicted vs 28% actual),
exponential recency decay, bookmaker odds (best external predictor, but needs a data source). The derby effect is
a prior belief: too few derbies to validate.
Realistic ceiling: single-GW ranking correlation ~0.15 for starters is typical for FPL. The aim is a better
ranking over several weeks.

**Penalties: done, smaller than first thought.** FPL's xG already includes penalties taken, and per-match xG
can't separate them (of 112 match rows with xG ≥ 0.74, 41 were non-takers' open play), so established takers
are already priced in. Added: the stand-in gets expected penalty points when the first choice may not play
(e.g. Gyökeres with Saka out; Schade 0.39/match with Thiago starting ~30%), plus PEN/SP tags and Compare rows.
`MODEL_VERSION` 4.

---

## 2026-12-08 · Shrinkage and per-position calibration (review #1)

**Empirical-Bayes shrinkage** of player and team rates towards position/league averages (`EB_STRENGTH` 1).
Back-test GW3–14, all starters, by strength 0 / 0.5 / 1 / 2 / 4:
- average miss 2.575 / 2.477 / 2.439 / 2.403 / 2.375
- ranking 0.133 / 0.130 / 0.129 / 0.126 / 0.120
- slope 0.195 / 0.230 / 0.252 / 0.277 / 0.302

By phase (regulars, off vs on): GW3–6 ranking 0.155 vs 0.160, miss 2.94 vs 2.66; GW7–10 0.229 vs 0.227; GW11–14
0.047 vs 0.040. **Neutral for ranking, clearly better on error, especially early season.** Small samples were not
the main cause of the over-spread (the slope only rose 0.20 → 0.25); the correction layer still does most of that
work. Adopted at 1 (also covers P2, early-season shrinkage). Shown form/season figures and transfer rules unchanged.

**Per-position calibration**: GKP 3.32 + 0.10×, DEF 2.76 + 0.30×, MID 2.89 + 0.26×, FWD 3.10 + 0.38× (pooled 2.86 +
0.28×). Out of sample, per-position beat pooled in 8 of 9 weeks (MAE 2.462 → 2.453). Adopted; thresholds scale by
each position's slope. **Finding: the model has almost no signal for keepers (slope 0.10).** A keeper's points
are mostly the clean-sheet lottery, so treat keeper picks as cheap and fixture-driven.

**Transfers (watch):** suggestions GW5–14 under model 5: 23, predicted +1.34 vs actual +0.78 pts/GW, 52% won (model 2:
25, +1.20 vs +0.92, 60%). Within noise (±0.4 on ~24 suggestions), but the overstatement is the "best of many" effect,
which is review item #4. GW15 plan unchanged (same four transfers, captain Haaland). `MODEL_VERSION` 5.

---

## 2026-12-08 · Minutes model (review #2)

**Evidence (GW1–14, 3,770 player-matches of players who'd started before):**
- **Start chance:** the last 5 matches blended with the season rate (k = 3) beat either alone (Brier 0.1793 vs 0.1824
  last-5), but it's overconfident at both ends (predicted 100% → 90% actual; 14% → 32%). Correction
  0.24 + 0.64× gives Brier 0.188 → 0.176.
- **60+ given a start:** a player's own record predicts *worse* than the position average (Brier 0.079 vs 0.065):
  early subs are mostly match-specific. Shrunk hard (k = 20) to DEF 94%, FWD 93%, MID 91%, GKP 100%. The EARLY SUB
  tag stays as information; it's weak as a predictor.
- **Congestion: no effect.** Regulars started 86.6% around midweek cup/European games vs 84.9% otherwise. The
  ROTATION tag is information only; no projection cut.
- **Injury returns: strong.** Regulars who missed their last 2 matches started 20% of the next (58% predicted).

**What ranked best** (unconditional expected points vs actual, 4,038 player-GWs):

| Version | Ranking | Rank corr | AUC for 60+ |
|---|---|---|---|
| Current (recent start share) | 0.313 | 0.405 | 0.765 |
| Full model with start correction | 0.296 | 0.381 | 0.743 |
| Full model, no correction | 0.310 | 0.403 | 0.768 |
| **Hybrid: current × return cut, shrunk 60+ for clean sheets** | **0.316** | **0.414** | **0.769** |

The better-calibrated start chances ranked *worse*: lifting every fringe player to a 24%+ start chance pushes
good-but-benched players up. Calibration and ranking are different goals, and ranking drives the decisions.
**Adopted: hybrid**, return cut 0.5 (0.35 was marginally better but includes players still injured, whom live
flags already catch). `MODEL_VERSION` 6. GW15 plan unchanged.

**Re-check once live data builds up:** refit the return cut and start correction using weeks *with* injury flags.

---

## 2026-12-08 · Transfers: "best of many" and the value of a free transfer (review #4)

**Evidence (GW5–13, 133 squad player → best affordable replacement pairs, calibrated projections):**
- Replacing a player who's out or not starting (6 pairs): predicted +4.43 vs actual +4.69 pts/GW. Accurate, no shrink.
- Upgrading a player who's playing (127): predicted +0.51 vs actual +0.11, i.e. actual ≈ −0.06 + 0.34 × predicted.
  Picking the top of ~60 noisy projections overstates the winner.
- Our actual 23 suggestions (each from a player with a reason to sell): projected +1.32, actual +0.78 (0.59×).
- A week's best upgrade delivered ~+1.6 pts over its horizon (median +1.0, range −14 to +18: very noisy).

**Adopted:** `UPGRADE_SHRINK` 0.5 (between 0.34 and 0.59), replacements at face value; `FT_VALUE` 1.5 pts (in line
with the usual FPL rule of thumb); a −4 hit needs a realistic total ≥ 5.5. Season check: realistic +0.45 at 0.34
(under), projected +1.32 (over), actual +0.78, hence 0.5. Each card's headline is now the realistic gain with a
verdict, and a free-transfer plan allocates transfers. GW15: King → Szoboszlai always (+9.4, treated as a
replacement since King's a fitness doubt); Calafiori → De Cuyper with a 2nd free transfer (+4.5); N.Jackson →
Calvert-Lewin with a 3rd (+1.7); Rogers → Gibbs-White not worth one (+0.9). `MODEL_VERSION` 7.

**Watch:** Debrief → suggestions, realistic vs actual. Refit `UPGRADE_SHRINK` once there are ~40+ suggestions.

**Review complete** (items 1–4 plus penalties). Remaining ideas are low priority or need live weeks: low-score
correction, exponential recency, bookmaker odds, and refitting the minutes/return parameters with injury-flag data.

## 2026-12-08 · Fix: stale cached results after a model change

After the transfer update, My Squad crashed with `KeyError: 'real_total'`. Streamlit keys `st.cache_data` on the cached function's own source and arguments; `_suggestions` hadn't changed, and the data run hadn't either, so it served a table computed by the previous model (no `real_total`). All three model caches (suggestions, calibration, debrief scoring) are now keyed on the data run **plus a hash of `picks.py` and `debrief.py`**, so any model change invalidates them automatically, with no manual version bump.

## 2026-12-08 · Sense check of the whole logic (MODEL_VERSION 8)

Traced data → team strength → fixtures → projection → calibration → line-up/transfers/chips → debrief, looking
for anything counted twice or working against something else. Full logic now in `LOGIC.md`. Back-test GW3–14,
every player with a start (unconditional points):

| Variant | Ranking (corr) | Rank corr | Slope | Avg miss | Top-50 actual | Bias |
|---|---|---|---|---|---|---|
| v7 (fixtures vs league average, full swing) | 0.316 | 0.414 | 0.53 | 2.04 | 4.05 | +0.04 |
| No fixture effect at all (control) | 0.341 | 0.439 | 0.72 | 1.98 | 4.05 | +0.08 |
| Fixtures vs the club's own played fixtures, full swing | 0.321 | 0.408 | 0.63 | 2.02 | 3.90 | +0.05 |
| … 25% of the swing | 0.344 | 0.437 | 0.73 | 1.98 | 4.08 | +0.07 |
| **v8: … 25% + recent form per GW played** | **0.343** | **0.435** | **0.74** | **1.99** | **4.07** | **+0.02** |

**Findings and fixes:**
1. **Fixture double count (the big one).** The fixture multiplier compared each fixture's xG and clean-sheet
   chance with the *league-average* fixture. Those include the club's own strength, which is already in its
   players' xG, form and clean-sheet rate, so strong clubs' players were boosted twice and weak clubs' cut twice.
   That's most of the "model is over-spread" problem calibration was absorbing (if-starts slope 0.28 → 0.48).
   Now vs the fixtures the club has already played (`FIXTURE_REF` "team"), with 25% of the swing (`FIXTURE_DAMP`;
   0.5 was P3's earlier finding). With no fixture effect at all, results are about as good, so the fixture signal
   is real but small at this stage of the season.
2. **Tough run = weak team.** Fixture ease (sell reason, transfer compare, Picks score) used the same strength-laden
   difficulty: correlation 0.92 with team strength, so Everton/Coventry/Palace/Ipswich/United regulars were always
   "tough run". Now relative difficulty (opponent and venue vs the club's usual). The fixture colours are unchanged.
3. **Minutes counted twice in recent form.** 53% of history rows are 0-minute GWs; recent form averaged them in,
   then the projection multiplied by chance of playing again. Projection now uses form over GWs he played
   (`FORM_PER_APP`); shown form and transfer rules unchanged. Bias +0.07 → +0.02, ranking neutral.
4. **Return cut + injury flag** both applied to flagged returners. The return cut now applies only to unflagged
   players (back-test unaffected: no historic flags).
5. **Stored "if he starts"** divided by start share only, not the projection's own chance of playing (return cut).
   Now uses `play` from the projection, so calibration is fitted on the scale it's applied on.
6. **Realistic gain** shrank the yellow-card ban cost along with the projection. Only the projection is shrunk now.
7. **`UPGRADE_SHRINK` 0.5 → 1.0.** Refit after 1–3: 127 squad → best replacement pairs (calibrated) +0.50
   projected vs +0.74 actual; our 29 calibrated suggestions +1.08 vs +1.93; all 39 suggestions earned +1.16
   pts/GW (v7: 23 earned +0.78). The over-statement came from the double count, not "best of many". Noisy: refit
   at 40+ live suggestions. Also: a week's best upgrade earned median +4 (mean +9.4, n=9) over its horizon, so
   `FT_VALUE` 1.5 may be cautious; left as is until there are live weeks.
8. Wording: "poor form … bottom 55%" (flat 3.0 rule fired) now names the rule.

**Checked, consistent:** calibration fitted and applied on the same scale; each source shrunk once (EB) and
calibrated once; penalties once (stand-in only); clean sheets via 60+ only; ban cost subtracted once; stored
predictions raw, plans calibrated as at the time; caches keyed on code.

**GW15 under v8:** calibration GKP 2.75 + 0.27×, DEF 2.25 + 0.45×, MID 2.35 + 0.41×, FWD 2.17 + 0.61×.
Captain Haaland, vice Evanilson, XI 54.6 (3-4-3). Suggested: King → Rudoni (+1.96/GW; Szoboszlai qualifies),
Calafiori → De Cuyper (+1.92), N.Jackson → Calvert-Lewin (+1.06), Rogers → Gibbs-White (+0.54), Raya → Verbruggen
(+0.43, new: Arsenal's double-counted strength had been propping Raya up).

**Watch:** `FIXTURE_DAMP` in the tuning grid each week (now 0 / 0.25 / 0.5 / 1.0); `UPGRADE_SHRINK` and `FT_VALUE`
with live suggestions.

## 2026-12-08 · Rudoni (COV) over Szoboszlai (LIV)? (MODEL_VERSION 9)

**Question:** why Rudoni (COV: AVL, bou, CHE, BRE, liv) over Szoboszlai (LIV: LEE, TOT, hul, avl, COV)?

**Why the model prefers him:**
- His own output is at least as good: xGI/90 0.47 vs 0.46, 69 pts in 14 vs 52 in 12, robust form 6.7 vs 6.0.
- Coventry's next five aren't harder than what they've already faced (ARS, MCI, TOT, MUN, LEE away). Three are at
  home, where Coventry's attack rates 0.95 vs 0.67 away, and Villa (def_A 1.22) and Chelsea (1.11) concede a lot.
  Relative difficulty: COV 3.1, LIV 2.9 (3.0 = usual). Coventry's model xG for the run is 1.33/match vs their
  1.18 so far; Liverpool's is 1.75 vs 1.88.

| Variant | Rudoni xp | Szoboszlai xp | Back-test ranking |
|---|---|---|---|
| v8 | 5.12 | 4.72 | 0.343 |
| Team-aware xG/xA prior | 5.09 | 4.77 | 0.343 |
| + home/away shrink 6 (10: same) | 5.07 | 4.76 | 0.344 |
| Full fixture swing (team-relative) | 5.33 | 4.68 | 0.321 |
| v7 (league reference, double count) | 4.54 | 5.47 | 0.316 |

Only the double count flips it, so forcing Szoboszlai ahead would re-introduce that error. The data can't separate
the sound alternatives.

**Adopted:**
- `TEAM_PRIOR` 1.0: xG/xA shrink towards the position average × team attack. It's a better prior for small samples,
  not a double count (it only weighs k/(n+k)), and neutral in back-test. Rudoni 5.07, Szoboszlai 4.76 raw.
- Close-call note: when the next option is within `CLOSE_CALL` (0.5 × slope ≈ 0.24 pts/GW), *Why buy* names it.
  Rudoni vs Szoboszlai is 0.13 calibrated.
- Fixture note: when the colour (absolute, includes the club's own strength) and the relative run differ by 0.5+,
  *Why buy* explains it. This was the visible contradiction: cards show absolute difficulty, the rules use relative.
- `SHRINK_VENUE` unchanged (no evidence). Decision rules unchanged; both notes are text only.

**Live test:** Rudoni vs Szoboszlai over GW15–19 (and generally whether tough-looking but "normal-for-them" runs
hold up). If relative fixtures under-rate absolute difficulty across many players, `FIXTURE_DAMP` in the tuning grid
will show it.

## 2026-12-08 · Close calls as an OR card (MODEL_VERSION 10)

The close-call note became a second IN card (OUT → IN **or** IN), each with its own *Try this swap*. It's
presentation only: the same rule (`CLOSE_CALL` × slope, ~0.24 pts/GW) picks the alternative, the verdict and
free-transfer plan apply to both, and the alternative isn't reserved (the card notes when he's also another
player's pick or alternative). Plans store `alt_in` and the Debrief scores it (*Or*, *Since: or*), so over time
we can see whether the model's narrow favourite beats the alternative more often than chance. GW15: King → Rudoni
or Szoboszlai, Calafiori → De Cuyper or Mukiele, N.Jackson → Calvert-Lewin or Barry, Rogers → Gibbs-White or
Szoboszlai, Raya → Verbruggen (no close alternative).

## 2026-12-08 · AI Squad, and an early-season fixture fix (MODEL_VERSION 11)

**AI Squad** (`app/ai_squad.py`): the app's own advice followed from GW1 with £100m. GW1 is picked on price ×
fixtures (no data); from GW2 it follows the free-transfer plan, Best XI/captain and chip planner, point-in-time.

**Found on the way: a one-game fixture blow-up.** With "fixtures vs those already played", after GW1 the reference
is a single match, so a fixture factor could hit the 2.5× ceiling. At GW2 defenders projected 7.8 from a base of
3.1, the AI's Wildcard XI predicted 134 pts and GW3–4 took 20 pts of hits. Fix: the reference is shrunk towards the
club's whole-season fixture average, 4 matches' worth (`REF_K`). GW2 top projection 7.9 → 6.9 (sane); back-test
GW3–14 unchanged (ranking 0.343, average miss 1.99 vs 2.00).

**Replay (GW1–14, real data):** AI 754 vs your 811. GW1 17 (blind pick, 5 of the XI didn't play); Wildcard GW2
(the chip planner's "many needed transfers" rule), Triple Captain GW7 (Haaland, 73), one −4 hit (GW4); otherwise
mostly one transfer a week. GW15: captain Haaland, predicted 57, Evanilson and Gibbs-White in.

**Watch:** the AI's live weeks (with injury flags) vs its replayed ones; whether the GW2 Wildcard-on-one-game
habit is sensible (it follows the chip planner's rebuild rule, which might want a minimum number of GWs played).

## 2026-12-08 · AI Squad vs the overall leader (54837) (AI_VERSION 2)

**Leader (GW1–14):** 1,028 pts, #1 overall. No hits all season. Chips: Bench Boost GW1, Free Hit GW3, Wildcard GW4
(after 3 GWs of data), Triple Captain GW7. Few transfers after that (1–3 a week, rolling to make doubles).
Team value £104.9m. Captain this week: Szoboszlai. GW14 squad shares only Haaland, Groß and Tavernier with the AI's.

| | GW1–4 | GW5–14 | Total |
|---|---|---|---|
| Leader | 348 | 680 | 1,028 |
| AI | 185 (−163) | 569 (−111) | 754 |
| You | 308 (−40) | 503 (−177) | 811 |

**Tested:**
- **Holding the Wildcard back** until GW3–5 (like the leader's GW4): worse, 674 vs 754. With a poor GW1 squad, the
  quick GW2 rebuild was right. Not adopted.
- **Captaincy:** the AI captained defenders 5 times, and its captains lost 65 pts vs the best in its XI (hindsight).
  Evidence check, top-10 predicted per position GW5–14: defenders scored 4.35 vs 4.75 predicted; among the top 5
  each week, defenders scored *more* than predicted (5.6 vs 5.1) and forwards less (5.0 vs 5.6). No case for
  ruling defenders out. Kept: captain = highest expected points.

**Adopted:**
- **The real gap is GW1 (blind price pick, 17 pts).** The extract now keeps FPL's `history_past` (past PL seasons per
  player; it was already downloaded and dropped). GW1 uses last season's points/38 (it counts appearances),
  trusted fully from 1,800 minutes and blended with price below. Takes effect when the next run fetches the data
  and the AI replays (`AI_VERSION` 2).
- **Benchmark:** the leader's public history is fetched each run (`RIVAL_IDS`) and charted against the AI and you.

**Next:** after the data lands, compare the replayed GW1–4. Then test last season's points as the early-season prior
in the main model (TODO P2). A price-rise signal for team value is a later idea.

## 2026-12-08 · AI vs the leader, round 2 (MODEL_VERSION 12, AI_VERSION 3)

After the GW1 fix (GW1 17 → 43, total 754 → 767) the AI was still 261 behind the leader. Diagnosis on the replay:
- **Not injuries:** only 4 AI starters didn't play all season (yours: 1).
- **The GW2 Wildcard** threw away 14 of 15 sensible GW1 players for one-game wonders. Its "rebuild now" trigger
  counted 6 "needed" transfers, all *tough run* sells (Arsenal, City, Brentford) based on team ratings from one match.
- **Hits:** 12 AI hits across replays, all GW2–4: projected +10.5 pts over 5 GWs, actual **−5.9** (before the −4).
  Free transfers: projected +6.0, actual +3.5. The leader took none.

**Adopted (all also change the app's own advice):**
1. **Last-season prior** (`LAST_SEASON_PRIOR`): the shrinkage pulls towards his own last PL season (pts per appearance,
   xG/xA per 90, weighted 90s/(90s+10)), else the position average, and the start share mixes in last season's
   start rate for the first 8 GWs. Back-test GW2–6: each week's top-30 projected scored 4.57 vs 4.38; later GWs
   unchanged.
2. **Evidence before selling** (`MIN_GWS_JUDGE` 3): form, minutes and tough-run reasons need 3 GWs; injuries and
   blanks count at once.
3. **No hits before GW6** (`HIT_FROM_GW`).

**Replay (GW1–14):** 770 (no hits, Wildcard GW4, Bench Boost GW5, Triple Captain GW7), vs 752 with the same rules
and no prior. Leader 1,028, you 823.

**Caveats:**
- One season replayed is one noisy path: a small rule change alters an early decision and everything after it, so
  totals move ±50. Only rules with evidence beyond the replay total were adopted (projection back-test, the hit
  record). A partial gate (form/minutes only) or gates without the hit rule scored 703–764; not used.
- The remaining gap (~14 pts/GW from GW5) is player selection: projections explain ~1/8 of the week-to-week
  variance in points (correlation 0.34). The leader is #1 of millions, a hindsight outlier; a sound target for the
  AI is to beat you consistently and finish in the top few percent, not to match #1.

## 2026-12-09 · Top-10k plan, step 1: chips (AI_VERSION 4)

Goal agreed: top-10k finish. Step 1 was the remaining chips (you: first-half Free Hit; all four second-half chips).

**Found:**
- **Free Hit would have expired unused.** It was only suggested when 2+ players blank, and none do in GW15–19, so
  it said "hold" until it was lost after GW19.
- **Free Hit was valued only as a blank shortfall.** Now: the best one-week team the budget can buy (shared integer
  programme, moved from ai_squad into picks) minus your XI, both with captain. Worked out for weeks with
  forecast/confirmed blanks or doubles and a half's last 5 weeks (about 2s in the app, cached).
- **Forecast doubles were invisible in the reasons.** They're weighted by chance (~23% for GW32), so never ">1.5
  fixtures"; the text said "no double gameweek", though they were why the week was picked. Now expected counts
  (`blank_exp`, `double_exp`), labelled provisional.

**Your plan now (GW15):**
- Free Hit 1: GW16 (+4.6 vs your XI; use it or lose it by GW19).
- Free Hit 2: GW30 (forecast blank, +8.6).
- Wildcard 2: GW31.
- Bench Boost 2: GW32 (forecast double, bench 15.4).
- Triple Captain 2: GW35 (forecast double, Haaland 6.3).

All second-half weeks are provisional until FPL confirms the blanks and doubles.

**Not tested on outcomes:** this season has no blanks or doubles yet, so there's no back-test. The logic follows
the chip values directly (points over an ordinary week).

## 2026-12-09 · Chip teams visible

Each chip recommendation now shows its team: Free Hit = the best squad for that GW alone; Wildcard = the best for
5 GWs from that week; Bench Boost and Triple Captain = your line-up that week. My Squad offers *Load the … team* on the
week itself, as a revertable trial. The Free Hit value and the Free Hit team come from the same function
(`chip_squad`), so the team shown is the one the value was worked out on. GW16 (your squad): Free Hit 58.4 pts vs your
usual XI's 53.8, keeping Haaland, Wirtz, Groß and Evanilson.

## 2026-12-09 · Top-10k plan, step 2: captaincy and ownership

**Captaincy (your actual squads, GW3–14, captain points counted once):**

| Rule | Points |
|---|---|
| Your captains | 72 |
| App (highest expected) | 68 |
| Attackers only | 60 |
| Hindsight best | 126 |

The app agreed with you 6 of 12 weeks. That's level within noise, so the rule is kept and attacker-only rejected.
The hindsight gap (54) is mostly unpredictable hauls: defenders' 12–15 pointers and João Pedro's 12.

**Ownership:** only current ownership exists; daily snapshots didn't record it, so nothing can be back-tested yet.
Added as information only:
- *x% own* on cards, an *Own* column in captain options and a rank note when captaining away from a template player.
- Differential/template notes in *Why buy*. Rudoni 3.9% vs Szoboszlai 17.7% for the King → OR card; Haaland 77%,
  De Cuyper 52%.
- Snapshots now record `selected_by_percent`, so an ownership-aware rule can be tested later (TODO 2b).

## 2026-12-09 · Price-change watch

Goal: team value (the leader is +£4.9m). Data: each player's match history has price, net transfers and owners per
GW (7,911 player-GWs), plus daily snapshots from 7 Dec.

**Findings (fit GW2–9, test GW10–13; change by the next deadline):**
- Absolute net transfers predict rises better than net / owners: over 200k net in → 57% rose; 50–200k → 35%;
  over 200k net out → 53% fell.
- A first model on net + owners ranked well (rise AUC 0.98) but learned "popular players rise". Raya at +702 net
  got 33%, Haaland at +43k (8.7M owners) 64%. Rejected.
- **Adopted:** direction-only features, log(net in) and log(net in as % of owners), each side fitted on players
  moving that way. Rise AUC 0.96, 66% of 30%+ flags rose; fall AUC 0.78, 48% of flags fell. Checks: Raya 1%,
  Haaland 18%, Barnes +219k 54%.

**Live (9 Dec, mid-window):**
- Rises: Barnes 54%, Wirtz 51%, Calvert-Lewin 50%.
- Falls: Barcola 43%, N.Jackson 25%, Rogers 23%.

Information only; decisions unchanged. Track the hit rate against the snapshots (TODO).

## 2026-12-14 · Weakened opponents (MODEL_VERSION 13)

**Question:** do we account for an opponent missing key players (injuries, bans)? Before: no. Ratings only
see absences after the matches are played.

**Design checks (no double counting):**
- Importance = share of the club's xG + xA in the same weighted matches as the ratings.
- Penalty xG left out for the first-choice taker, since someone else takes them.
- Only opponent-facing numbers change. References and the club's own ratings stay put.

**Evidence (point-in-time GW7–14; regulars, ≥4 starts in 6, who didn't play counted as absent):**
- Clubs missing 15%+ of their attack made 14% less xG than forecast; with ≥30% missing, 29% less (n=4).
- Small absences (2–15%) ran *above* forecast (noise), so the threshold is 15%.
- Team-xG error 0.682 → 0.670 (MSE). The threshold was chosen on the same weeks, so this is optimistic.
- Player points: no measurable change (MAE 2.005 vs 2.008 for players facing a weakened club; corr +0.001).
- Returns: none qualified in GW7–14 (short absences stay inside the ratings' matches).

**Decision:** shipped (James's call) as logically sound and harmless, mainly for the ↓ fixture marker. Review
after a few more GWs (TODO).

**GW15 live:** SUN (Le Fée, Brobbey, Xhaka, Meunier out; attack −17%), LIV (−10%), FUL (−8%). E.g. NFO v SUN
clean sheet 31% → 38%.

## 2026-12-15 · "Under-predicted 5 GWs running": raw, already corrected

**Question:** the GW15 debrief said points were under-predicted in each of the last 5 GWs (+0.35/player) and
team xG by 0.20 per side. Is the model missing a drift?

**Finding: no.**
- The debrief scored the *raw* model. Raw bias has been +0.2 to +0.6 every week since GW3, with no drift.
- The calibration intercept (~2.1) absorbs it. Put through the calibration the app had before each deadline,
  bias GW12–15 was −0.14, −0.08, −0.02, +0.06.
- Team xG: the model predicts 70% xG + 30% goals, and goals have run below xG this season (1.37 v 1.51 per
  side). Against that mix the gap is smaller (0.15 over GW11–15). Goals GW11–15 were 1.46 v 1.42 predicted;
  clean sheets 26.0% v 26.6%.

**Watching (no change):**
- FWD calibrated bias since its own line (GW12): −0.07, −0.34, +0.14, +1.55 (N.Jackson 20). About 40 matches.
- Clean-sheet probabilities are over-confident at both ends (<15% predicted: 32% kept; 35–50%: 21%; 260
  team-matches). A separate CS calibration would double-count: the DEF/GKP calibration lines (slopes 0.51 /
  0.41) already shrink CS-driven points.
- Actual xG above forecast every week since GW10; RECENT_WEIGHT 1–3 back-tests the same, so no change.

**Changed (display only):** bias after calibration (tile, by position, chart, Patterns); fixtures table
compares with the 70/30 mix. Calibration fit verified identical (GW16: 2.072 + 0.491 × predicted, n 1,698).
No MODEL_VERSION bump.

