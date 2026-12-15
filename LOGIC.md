# How FPL Picks works: the full logic in plain English

This is the end-to-end logic as of `MODEL_VERSION` 12 (8 Dec 2026). Setting names are in
`code` so each step can be found in `app/picks.py` or `app/debrief.py`. `LEARNING.md` has the evidence
behind each choice; `README.md` has the app and data details.

The flow: **data → team strength → fixture outlook → player projection → calibration → line-up, transfers,
chips → stored predictions → debrief → learning.** Each piece of evidence is counted once, at one point.

## 1. Data

Every 6 hours a GitHub Action pulls FPL's public API: players, teams, gameweeks, fixtures, and every
player's match-by-match history. Your own team (picks, transfers, chips) comes in via the team ID held in a
GitHub secret. Cup and European fixtures come from ESPN. A daily snapshot of every player (price, injury
news) builds a history. CSV copies are written alongside the Parquet files.

## 2. Team strength (how good each club is)

- From this season's league matches, each club gets an **attack** and **defence** rating, overall and
  **home / away**, where 1.00 = league average.
- "Goals" here are a blend: **70% expected goals, 30% actual goals** (`XG_WEIGHT`). xG predicts better;
  actual goals keep it honest.
- The **last 6 matches count double** (`RECENT_WEIGHT`), so form matters.
- Small samples are pulled back: home/away towards the club's overall rating, overall towards average
  (`SHRINK_VENUE`, `SHRINK_OVERALL`).
- Form (W/D/L) and the league table always use real results.

## 3. Each fixture

- **Expected goals for** = average goals for a home (or away) side × my attack × their defence. Against
  works the same way.
- **Derbies** pull both sides towards an even game (30% of the gap at full intensity, `DERBY_PULL`).
- **Weakened opponents** (`team_absences`, `ABSENCE_*`): when a club is missing regulars (injured, suspended,
  or doubtful next GW weighted by their chance of missing), its expected goals *against you* drop. A player's
  importance is his share of the club's xG + xA in the same matches and weights the ratings use (penalty xG
  left out for the first-choice taker), so nothing is counted twice: players already missing from those
  matches are already in the rating. Only applied when the net change is at least 15% of the club's attack
  (`ABSENCE_MIN`); 45% of it carries through (`ABSENCE_CARRY`), capped at −60% / +40%. Out players fade back
  over 3 GWs unless FPL gives a return date. A regular back after 2+ missed games adds his output back (only
  ever as a gain). Applied before the derby pull. Only the opponent-facing numbers change (your xG against,
  clean sheet, win chance, difficulty); the weakened club's own attack/ratings and the reference values
  (what's normal for a club) are untouched. No defensive version: missing defenders showed no effect.
  Point-in-time back-tests have no injury flags, so it's off there. Fixtures show **↓ WEAK** (weakened) or **↑ BOOST**
  (strengthened); hover lists who's missing or back.
- From those: **clean-sheet chance** (e^−xG against), **win chance** (Poisson scorelines) and a
  **difficulty 1–5**. That difficulty is the fixture colour you see; it includes how good the club itself
  is, so it answers "how likely is this club to do well here?".
- A second, **relative difficulty** (3 = a normal fixture *for that club*) measures only the opponent and
  venue. That's what "a tough run" means in sell reasons, transfer comparisons and the Picks score, because
  a club's own quality is already in its players' numbers.

## 4. Player projection (points per gameweek, next N GWs)

**a. What he scores when he plays.** A blend of three views, each per match he plays:

| Share | Source | What it is |
|---|---|---|
| 50% | Underlying model | 2 appearance pts + xG/90 × goal pts + xA/90 × 3 + team clean-sheet rate × CS pts + bonus/match + def-con hit rate × 2 + saves/3 (GK) − goals conceded/2 (GK/DEF) |
| 35% | Recent form | last N GWs **he played**, best and worst dropped, so one haul can't dominate |
| 15% | Season pts/match | |

Every rate is **shrunk towards a sensible average** in proportion to how little evidence there is
(empirical Bayes, `EB_K`): player rates towards a starting assumption, his **own last Premier League season**
(points, xG and xA per 90, weighted by how much he played then, `LAST_SEASON_PRIOR`), else his position's average (for
xG and xA, the average *at a club with his team's attack*, `TEAM_PRIOR`); team rates towards the league's,
recent form towards his own season rate. A player with 3 good games doesn't look like a superstar. The
numbers you see on cards are the real, unshrunk ones.

**b. Will he play?** His start share over recent GWs (60+ mins = 1, a sub appearance = ½; in the first 8 GWs
mixed with last season's start rate, fading out), halved if he
missed his last 2 games but isn't flagged (`RETURN_FACTOR`). If he is flagged, FPL's chance of playing is
used instead, never both. Clean-sheet points only count with the **chance of 60+ minutes**.

**c. Fixtures.** Each upcoming fixture is compared with the fixtures that club has **already played**, by
position: forwards follow the team's expected goals, defenders and keepers mostly the clean-sheet chance
(`POS_MIX`). Only a quarter of the swing is used (`FIXTURE_DAMP` 0.25), which back-tested best. A blank
counts 0 and a double counts twice. Early in the season "the fixtures already played" are few (after GW1, just one),
so that reference is blended with the club's whole-season fixture average, 4 matches' worth (`REF_K`).

**d. Penalties.** An established taker's penalties are already in his xG. If a club's first-choice taker
may miss out, the next taker inherits penalty points in proportion to that chance.

**Projection = (a) × (b) × (c) + penalty stand-in.**

## 5. Calibration (keeping the numbers honest)

Models spread players further apart than reality does. Every run the app fits, **per position**, how our
past predictions compared with what happened (regular starters, GW3 onwards, point-in-time):

**calibrated = intercept × chance of playing × fixtures + slope × raw projection.**

Current lines: GKP 2.75 + 0.27×, DEF 2.23 + 0.46×, MID 2.37 + 0.40×, FWD 2.14 + 0.62×. The model is now
much less over-spread than before (pooled slope 0.48, up from about 0.25). Raw predictions are always
stored, so calibration keeps re-learning. Transfer thresholds are scaled by the same slope, so the rules
stay equally strict on either scale. The **Calibrated points** toggle switches the display.

## 6. Best XI and captain

For the next GW, each squad player's projection is set against that GW's own fixtures (0 for a blank, ~2
for a double, predicted blanks and doubles weighted by their chance). The best valid formation (1 GK, 3–5
DEF, 2–5 MID, 1–3 FWD) is picked; captain = highest, vice = next. Close calls between bench and XI are flagged.

## 7. Transfers

1. **Reason to sell:** injured or doubtful; a blank; and, once there are 3+ GWs of evidence (`MIN_GWS_JUDGE`),
   starting under 60%, poor form (under 3.0 pts/GW, or bottom 35% of regular starters at his position) or a
   tough run (relative fixtures, bottom 30%). Bench
   fodder (≤ £4.5m) and the backup keeper only count if unavailable. If a position has no reason, its
   weakest starter is checked as an *optional* upgrade.
2. **Replacement**, compared like for like: same position, available, playing regularly, affordable from
   the bank, max 3 per club. It must:
   - add at least **+1.0 pts/GW or +25%** of the outgoing player's projection (× the position's slope),
     after yellow-card ban risk on both sides;
   - add at least **+0.5 pts/GW ignoring fixtures**, so fixtures alone never justify a move;
   - be **clearly better on 3+** of: form, consistency, season pts/match, underlying model, relative
     fixtures, xGI/90;
   - not be worse by 0.5+ on form, season or the model.

   An injured or out player only needs the gain. The largest gain is chosen, and each replacement is used once.
   **Close call ("OR"):** if the next qualifying option is within the model's margin (`CLOSE_CALL`, 0.5 pts ×
   the calibration slope, ~0.24 now), it's shown as a second IN card: OUT → IN **or** IN, each with its own
   *Try this swap* button. It isn't reserved, so it can also be another player's pick; the card says so. **Fixture note:** when a
   run's colour (which includes the club's own strength) differs from how it compares with what that club has
   already faced, *Why buy* says so, since the second is what the projection uses. Both are text only.
3. **Ban risk:** booking rate (shrunk to 0.15/90) gives the chance of reaching the next yellow threshold in
   time to serve a ban within the horizon. The cost is worked out week by week, re-picking the best XI with
   him banned in each possible week. That cost is subtracted once, from the projection.
4. **Realistic gain and the free-transfer plan:** the headline is the realistic gain per GW
   (`UPGRADE_SHRINK`, now 1.0: calibrated gains have held up in the back-test). Transfers are allocated
   best-first: use a free transfer if the realistic total over the horizon is ≥ 1.5 pts (`FT_VALUE`, about
   what a banked transfer is worth) or you're at the 5-transfer cap; take a −4 only if it's ≥ 5.5 and it's
   GW6 or later (`HIT_FROM_GW`: early hits lost points); otherwise roll.

## 8. Picks tab score

A quick ranking within each position: 35% robust form, 25% xGI/90, 25% relative fixture ease, 15% start
share, as percentiles against regular starters; flagged players halved. It's a browsing aid. Decisions
(line-up, transfers) use the projection.

## 9. Chips

Each GW's best XI total is projected for your squad, with forecast blanks and doubles (cup clashes) weighted
by their chance. Free Hit value is how much the best one-week team your budget can buy beats yours; it's suggested
when 2+ of your players are expected to blank and it gains 4+ points, or, in a half's last 5 weeks, in the best
remaining week, because an unused chip is lost (use it or lose it). Bench Boost goes to the week your bench scores
most and Triple Captain to your captain's best week, which forecast doubles usually win (labelled provisional
until FPL confirms them); Wildcard the week before your Bench Boost week, or now if the transfers needed
are 2+ more than your free ones. One chip per GW, within each half-season's chip set. Each recommendation shows
its team: Free Hit = best squad for that GW alone; Wildcard = best squad for the 5 GWs from it; Bench Boost and
Triple Captain = your line-up that week. On the week itself, My Squad offers to load the Free Hit or Wildcard team.

## 9b. Ownership (information only)

Every player card shows the % of FPL managers who own him; transfer reasons call out differentials (under 10%)
and template picks (30%+), and the captain options show ownership with a rank note when you'd captain away from a
heavily owned player. Decisions still use expected points only: captaincy by expected points matched your own
captains over GW3–14 (68 vs 72, level within noise), and ownership history starts now (daily snapshots) for testing.

## 9c. Price-change watch (information only)

From this season's match history, a model learns how net transfers in (or out), absolute and as a share of a
player's owners, lead to a price change by the next deadline; it's refitted every run. Cards show a rise/fall tag
from 30%, My Squad lists your players at risk, and transfer reasons note a likely rise ("buying sooner keeps the
£0.1m"). Out of sample it caught rises well (66% of flags rose) and falls moderately (48%). It never changes a
transfer decision: it's about team value, not points.

## 10. Debrief and learning

- Every run stores next GW's predictions (raw), fixture forecasts and the plan for your squad; they freeze
  at the deadline.
- Past GWs are **back-tested** from the data as it was before each deadline (no injury flags before the
  daily snapshots).
- Scoring compares predicted points *if he starts* with actual points for players who played 60+, which is
  like for like. Absences are scored separately.
- Bias is judged **after calibration** (each GW through the calibration fitted on earlier GWs only), as the
  app decides on calibrated numbers; raw bias is shown too. Team forecasts are compared with the same
  70% xG + 30% goals mix the ratings predict, not xG alone.
- Each new GW: calibration refits, alternative settings are back-tested (`TUNING_GRID`), and suggestions
  are tracked (realistic vs actual). Nothing changes automatically: decisions go in `LEARNING.md`, and
  `MODEL_VERSION` rebuilds back-tested files when the logic changes.

## 11. AI Squad (the app following its own advice)

A simulated manager (`app/ai_squad.py`, run by the extract, stored in `data/ai_squad/`):
- **GW1:** £100m, no match data yet, so the squad is picked on last Premier League season's points per GW (known
  before the season; blended with price for players with under 1,800 minutes last season or new to the league) ×
  FPL's fixture difficulty, by an exact optimiser (2/5/5/3, max 3 per club, budget; best XI + captain, bench 10%).
- **From GW2:** using only what was known before each deadline (and the calibration known then), it makes the
  recommended transfers the free-transfer plan says to make (free, or a −4 hit when worth it), best realistic total
  first, re-running the recommendations after each one. It then takes the Best XI, bench order, captain and vice.
- **Chips** when the Chips tab names this GW. Wildcard and Free Hit rebuild the squad with the optimiser (Free Hit
  on that GW's points only, then reverts); Bench Boost counts the bench; Triple Captain ×3.
- **FPL rules:** 1 free transfer a week (max 5, kept on Wildcard/Free Hit weeks), selling price = purchase + half
  any rise, auto-subs (bench order, formation, keeper for keeper), vice-captain if the captain doesn't play.
- **Limits:** replayed weeks had no injury flags; live weeks see them. The tab also tracks the overall leader (54837). Played GWs are final, and the
  next GW updates until its deadline. Replayed weeks are rebuilt when `MODEL_VERSION` changes, until the first live week.

## What the sense check found and fixed (MODEL_VERSION 8)

| # | Overlap | Effect | Fix |
|---|---|---|---|
| 1 | Fixture multiplier measured against the *league-average* fixture, so a club's own strength counted twice (it's already in its players' xG, form and clean-sheet rate) | Strong teams' players inflated, weak teams' deflated; predictions over-spread (slope 0.28) | Fixtures vs the club's own played fixtures, 25% of the swing. Back-test: ranking 0.316 → 0.343, slope 0.53 → 0.74, average miss 2.04 → 1.99 |
| 2 | "Tough run" sell reasons, fixture comparisons and the Picks score used a difficulty that includes the club's own strength (correlation 0.92 with team strength) | Weak teams' players were always "tough run"; strong teams' never | Relative difficulty (opponent and venue only) |
| 3 | Recent form averaged over all club GWs, including games he missed, then multiplied by chance of playing | Minutes discounted twice on 35% of the blend | Form over GWs he played. Bias +0.07 → +0.02 |
| 4 | Injury-return cut stacked on FPL's injury flag | Flagged returners counted down twice | Return cut only when unflagged |
| 5 | Stored "if he starts" figures ignored the return cut | Calibration fitted on a slightly different scale | Uses the projection's own chance of playing |
| 6 | Realistic-gain discount also discounted the yellow-card ban cost | Ban cost understated | Discount applies to the projection only (moot at 1.0) |
| 7 | Upgrade discount 0.5 fitted on the over-spread model | With 1–3 fixed, calibrated upgrades delivered +0.74 vs +0.50 projected (suggestions +1.93 vs +1.08) | `UPGRADE_SHRINK` 1.0 |
| 8 | "Poor form … bottom 55%" wording | Contradictory reason text | Names the rule that fired |

**Follow-up (v9, Rudoni vs Szoboszlai):** Rudoni (COV) led Szoboszlai (LIV) despite tougher-looking fixtures
because he has outscored him (69 pts in 14 vs 52 in 12, same xGI/90), and Coventry's next five are no harder
than what they've already faced. Only v7's double count put Szoboszlai ahead. Back-tested alternatives (team-aware
prior, stronger home/away shrinkage, more fixture swing) were all neutral (ranking 0.343–0.344), so the decision
logic stands. Adopted the team-aware xG/xA prior (sound, neutral, narrows the gap), the close-call note and the
fixture note. (v10: the close call became a second IN card, see section 7.)

Checked and consistent: calibration fitted and applied on the same scale; each source shrunk once (EB),
then calibrated once; penalties counted once; clean sheets only via 60+ minutes; ban cost subtracted once;
stored predictions raw, plans calibrated as shown at the time; caches keyed on the model code.

**Known simplifications (not changed):**
- Transfer projections use confirmed fixtures only; predicted blanks and doubles feed the line-up and chips.
- The Picks score and the projection are separate rankings by design.
- Calibration is fitted on players who played 60+, which slightly lifts every projection equally; this
  doesn't change comparisons.
- Impact subs' 60-minute chance is slightly overstated; it only affects the clean-sheet part for rarely
  picked players.
