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

**Decision:** _pending_
