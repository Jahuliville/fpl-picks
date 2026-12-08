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
