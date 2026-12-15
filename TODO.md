# To-do

Maintained alongside the code. Newest decisions at the top of each section.

## Done

- [x] **Extract push race fixed**: a run that overlaps your push now rebases onto it and retries instead of failing (2026-12-15 13:55 run was rejected). *(2026-12-15)*

- [x] **Debrief bias after calibration**: bias tile, by-position table, season chart and Patterns now judge calibrated numbers (raw alongside); fixtures compared with the 70% xG + 30% goals mix the model predicts. Display only. *(2026-12-15)*

- [x] **Weakened opponents**: opponents missing 15%+ of their attack (injuries, bans, doubts) lower your xG against / raise clean-sheet chance; returns count as gains; ↓/↑ on fixture chips with who's missing. `MODEL_VERSION` 13. *(2026-12-14)*

- [x] **Price-change watch**: rise/fall chance by the next deadline (net transfers, absolute and per owner; refitted each run), tags on cards, My Squad line, Why-buy note. *(2026-12-09)*

- [x] **Squad auto-refresh**: the app kept the URL-saved squad (e.g. Rice, sold in GW14) until *Import* was pressed; it now re-imports from FPL once a new GW has started (`sqgw` stamp). *(2026-12-09)*

- [x] **Chip teams visible**: each chip recommendation shows its team (Chips tab); My Squad shows the chip-week team with *Load the … team* (trial: no FTs, no hits, revertable). *(2026-12-09)*

- [x] **Top-10k plan, step 1: chip strategy**: real Free Hit value (one-week optimal team), use-it-or-lose-it before a half ends (your first-half Free Hit: GW16, +4.6), forecast doubles counted and labelled provisional. `AI_VERSION` 4. *(2026-12-09)*

- [x] **AI vs leader, round 2** (v12): last-season prior in the main model, form/minutes/tough-run sells need 3 GWs of evidence, no hits before GW6. AI replay 767 → 770 with the leader's shape (no hits, WC GW4, TC GW7). `AI_VERSION` 3. *(2026-12-08)*

- [x] **AI vs the leader (54837)**: GW1 pick from last season's points (`player_history_past` now kept by the extract); leader tracked each run (`RIVAL_IDS`) and shown on the AI Squad tab. Tested and rejected: holding the Wildcard back (674 vs 754), attacker-only captaincy (no evidence). `AI_VERSION` 2. *(2026-12-08)*

- [x] **AI Squad tab**: the app's advice followed from GW1 with £100m (transfers via the free-transfer plan, best XI, captain, chips, FPL rules, auto-subs). Early-season fixture reference shrunk (`REF_K`). `MODEL_VERSION` 11. *(2026-12-08)*

- [x] **OR cards**: close-call alternatives shown as a second IN card with their own Try-this-swap button; free-transfer plan and Debrief include them. *(2026-12-08)*

- [x] **Rudoni vs Szoboszlai follow-up** (v9): team-aware xG/xA prior, close-call and fixture notes on recommendations. Decision rules unchanged (alternatives back-tested neutral). *(2026-12-08)*

- [x] **Logic sense check** (`LOGIC.md`): removed a fixture double count (club strength counted in both player rates and the fixture multiplier), relative difficulty for tough-run/compare/Picks score, recent form per GW played, return cut only when unflagged, Debrief play factor aligned, ban cost not shrunk, `UPGRADE_SHRINK` 1.0, poor-form wording. Back-test ranking 0.316 → 0.343. `MODEL_VERSION` 8. *(2026-12-08)*

- [x] **Realistic transfer gains + free-transfer plan (review #4)**: upgrades shrunk ×0.5 ("best of many"), replacements at face value; verdict per recommendation (free transfer / −4 hit / roll; FT worth ~1.5 pts, use-or-lose at 5); plan allocates free transfers; realistic vs actual tracked in Debrief. Model version 7. *(2026-12-08)*
- [x] **Minutes model (review #2)**: back-tested options; adopted hybrid (recent start share × injury-return cut; clean sheets on shrunk 60+ rate). No congestion effect found. Model version 6. *(2026-12-08)*
- [x] **Empirical-Bayes shrinkage + per-position calibration** (statistical review #1): player/team rates shrunk to position/league priors; calibration line per position; thresholds scaled per position. Model version 5. *(2026-12-08)*
- [x] **Penalties & set pieces**: PEN / PEN 2 / PEN (STAND-IN) / SP tags, Compare rows; stand-in taker gets expected penalty points weighted by the first choice's chance of missing (established takers already priced in via xG). Model version 4. *(2026-12-08)*
- [x] **60-minute line**: starts, played 60+ %, subbed before 60', avg mins per start (per match); clean-sheet part of the model scaled by 60+ share; EARLY SUB tag; player clean-sheet chance in Compare; Best XI reasons. Model version 3 (back-test rebuilds). *(2026-12-07)*
- [x] **Compare players** (Player tab): up to 5 per position incl. your squad, side-by-side stats with best per row, projections and fixtures follow the 3 / 5 / 10 setting; Compare button on finder cards. *(2026-12-07)*
- [x] **Fixtures on cards: 3 / 5 / 10** selector (Player tab, My Squad; default 5), grid layout with GW labels for 5+. *(2026-12-07)*
- [x] **P1 calibrated projections**: learned calibration (refit each run, point-in-time in the back-test) applied to all projections; raw predictions still stored; thresholds scaled so decisions are unchanged and gains realistic (predicted +1.20 vs actual +0.92 pts/GW); Calibrated points toggle; suggestion record in Debrief. *(2026-12-07)*
- [x] **Debrief tab & learning loop**: prediction snapshots (live, frozen at deadline) + back-test GW1–14 from point-in-time data; my team via `FPL_TEAM_ID` secret; your week vs our XI/captain vs best possible; suggested vs actual transfers; accuracy (if-starts vs actual, by position, misses, absences, fixtures); season trend, calibration, patterns, settings back-test; `LEARNING.md` with the first findings. *(2026-12-07)*
- [x] **Ban scenarios**: ban cost now from week-by-week forecasts (best XI re-picked each GW, ban landing in each possible week with its chance) instead of a fixed bench "cover"; scenarios panel on recommendations (keep / sign, no ban / sign, banned GWx; expected & worst case). Real data: Calafiori → De Cuyper +21.0 expected over 5 GWs, worst case +17.1 (banned GW16, Van Hecke in). Suggestions cached. *(2026-12-07)*
- [x] **Ban risk in transfers**: projections cut by expected yellow-card ban cost over the horizon, after cover from your bench; applies to both sides of a transfer; BAN % in the candidates table. Real data: Calafiori → De Cuyper still wins after a 72% ban chance (7.5 vs 3.6 pts/GW; best ban-free option Muharemović 6.0). *(2026-12-07)*
- [x] **Real-data check & fixes**: ratings now blend 70% team xG with 30% goals (`XG_WEIGHT`); goals alone made Brighton's defence elite and captained Vuskovic over Haaland. Added Coventry–Villa and Hull–Leeds derbies. Checked GW15 Best XI for team 596480: 4-3-3, C Haaland, V Vuskovic. *(2026-12-07)*
- [x] **Housekeeping**: players CSV once a day, monthly roll-up of daily snapshots, stale CSVs deleted; season-end history reset documented. *(2026-12-07)*
- [x] **Extract every 6 hours** (`17 */6 * * *`) and **CSV copies** of all data in `data/csv/*.csv.gz` (readable without pyarrow; unchanged tables aren't re-committed). *(2026-12-07)*
- [x] **Step 4: History**: team strength rebuilt after every gameweek from results (Trend column ▲▼ over the last 3 GWs, and a Team strength over time chart on Fixtures, defaulting to your squad's clubs); daily player snapshot in the extract (`extract/history.py` → `data/history/players/YYYY-MM-DD.parquet`: price, status, news, chance of playing, form, transfers in/out); Player tab → Player history: price chart (per GW from FPL, daily from snapshots), points per GW, injury & availability news timeline. *(2026-12-07)*
- [x] **Step 3: Derbies**: rivalry list (`DERBIES`, matched on full club names so promoted clubs work); in a derby, expected goals are pulled `DERBY_PULL` (30% × intensity) towards an even game, which lowers the favourite's win and clean-sheet chance and raises difficulty; DERBY tag on players (tooltip: which derby, card risk, ban warning); DERBY marker and full tooltips on the fixture grid; derby named in Best XI reasons. *(2026-12-07)*
- [x] **Step 2: Best XI, captain & bench** (My Squad): pitch view of the best XI for the next GW (valid formation, max 5 DEF / 5 MID / 3 FWD), C and V badges, bench in auto-sub order (backup GK last), top 3 captain options with reasons, closest bench call flagged, hover any player for why. Uses the team-strength model per position. Also fixed: a player whose team blanks was dropped from the chip planner instead of scoring 0 (Free Hit undercounted blanks). *(2026-12-07)*
- [x] **Form tooltips & provisional results**: hover any W/D/L badge (league table and Team form & strength) for GW, score, opponent (H/A) and date. Results count from full time (`finished_provisional`), not only once FPL confirms bonus. *(2026-12-07)*
- [x] **Step 1: team-strength model**: attack/defence home & away from results, recent 6 weighted 2×; per-fixture expected goals, clean-sheet and win chance; own difficulty replaces FPL FDR; position-weighted projections; Team form & strength table. *(2026-12-07)*
- [x] **Yellow/red cards & ban risk**: card icons with counts on player rows and cards; 1 YELLOW FROM BAN tag (5 by club game 19, 10 by 32, 15 by season end); finder toggle and sort by cards; Yellows/Reds in the full table; warning tags moved to their own line. *(2026-12-04)*
- [x] **Step 4: chip planner** (Chips tab): chips left per half (from FPL or ticked), recommended GW per chip with reason and runner-up (one chip per GW), first-half expiry warning, GW-by-GW XI/bench/captain/blank/double table for your squad. *(2026-12-04)*
- [x] **Fix: app crash in Blanks & doubles** (TypeError on NA): cup matches against non-PL clubs have blank team ids; `cup_status()` now compares them NA-safely. Tests now use the real nullable id type. *(2026-12-04)*
- [x] **Step 3: blank & double predictor** (Fixtures tab): confirmed blanks/doubles and unscheduled fixtures from FPL; predicted blanks from the Carabao final and FA Cup QF/SF weekends with each club's chance from its cup progress; predicted doubles in the forecast replay slots; your squad's exposure per GW. *(2026-12-04)*
- [x] **Fix: Haaland (£15.6m) hidden**: both max-price sliders (Filters and Player finder) were capped at £15.5m; now £20m, or higher automatically if any player costs more. *(2026-12-04)*
- [x] **Cup data confirmed** (4 Dec 16:30 UTC run): Carabao Cup 34, Champions League 40, Europa League 24, Conference League 6, FA Cup 0 (PL clubs enter in January), no errors. The same 104 matches as the earlier run, so the Champions League was in the data before; the app's 1-hour data cache was the likely reason it didn't show. *(2026-12-04)*
- [x] **Fix: Champions League games missing**: the extract dropped the whole competition on one parsing error; now skips only bad items and records per-competition counts and errors in `_run_metadata.json` (shown on the Fixtures tab). App data cache now refreshes on every new extract. **ROTATION RISK** flag for regular starters with a midweek game before the next-but-one deadline. *(2026-12-04)*
- [x] **Step 2: fixture congestion**: +CC QF / +UCL LP markers in the fixture grid, MIDWEEK line on player cards, tag on compact rows, Cup & European games schedule on the Fixtures tab. Information only for now. *(2026-12-04)*
- [x] **Cup extract verified live** (4 Dec 15:57 UTC run): 104 cup/European matches involving PL clubs, 34 round windows, all 20 ESPN clubs matched to FPL. *(2026-12-04)*
- [x] **Cup & European fixtures extract** (step 1 of chip planning): FA Cup, Carabao Cup, Champions/Europa/Conference League from ESPN's free feed into `cup_fixtures` and `cup_rounds`, matched to FPL clubs and FPL gameweeks; runs inside the daily extract. *(2026-12-04)*
- [x] **Import squad from FPL team ID**: players and bank from FPL's public API; ID saved in the URL. *(2026-12-04)*
- [x] **Revert / keep trial swaps**: TRYING banner, ↩ Revert to my squad, ✓ Keep as my squad; URL always holds the real squad. *(2026-12-04)*
- [x] **Free transfers & planned transfers**: FT input (rolls +1 per GW, max 5, minus real transfers via FPL history; WC/FH weeks free); stats show free, planned and points hit; try buttons say "2 of 3 free" or "−4 hit". *(2026-12-04)*
- [x] **Explain missing players** (Barnes absent from King's options): Top candidates table now includes the strongest ineligible players with the exact reason (bank shortfall, 3-per-club, flag, starts); watch list shows the same table. *(2026-12-04)*
- [x] **Start-based minutes** (Rudoni over Barnes for King): likelihood of playing = share of GWs with 60+ mins (1–59 = half) instead of minutes ÷ 90, which penalised 70-minute regulars like Barnes ~25%. *(2026-12-04)*
- [x] **Recommendations per position** (GK, DEF, MID, FWD): needed first, else an optional upgrade for the weakest projected starter, else "No transfer worth making"; **Top candidates checked** table on each card shows why each candidate did or didn't win. *(2026-12-04)*
- [x] **Fix: current-GW scores missing from form** (Van Hecke's 0): form window is now each player's last N played GWs, including the current GW before FPL marks it finished; per-GW points boxes follow the same window. *(2026-12-04)*
- [x] **Haul-proof recommendations** (King → Lewis-Potter was driven by one 16-pt GW): robust form (best and worst GW dropped), consistency (GWs with 5+ pts), underlying expected-points model (xG, xA, clean sheets, bonus, def con, saves, goals conceded); projection = 50% model + 35% robust form + 15% season pts/match; FPL form no longer used in decisions; pick score form uses robust form; "Also considered" alternatives on each card. Checked against King/Lewis-Potter/Barnes numbers: Barnes recommended, Lewis-Potter rejected. *(2026-12-04)*
- [x] **Like-for-like recommendations** (after King → Ayari looked like a sideways move): projected points per GW from recent form, season pts/match, FPL form, fixtures and likelihood of playing; replacement needs +1.0 pts/GW (or 25%), +0.5 underlying (so fixtures alone never count), clear wins on 3 of 5 stats with real margins, and no big drop in form. *Why buy* is now an X vs Y comparison; card header shows the projected gain. *(2026-12-04)*
- [x] **Fix: goals/assists/bonus/def con showing –**. The data has them (checked `players.parquet`); Streamlit Cloud was keeping an old copy of `app/picks.py` after the push. The app now reloads `picks.py` on every run. *(2026-12-04)*
- [x] **Card spacing fix**: shorter labels, column/row gaps, labels truncate instead of overlapping; OUT/IN rows aligned on recommendation cards. *(2026-12-04)*
- [x] **Goals, assists, bonus, defensive contributions** on every card (season totals; last N on hover); keepers show CS, saves, bonus, conceded. *(2026-12-04)*
- [x] **Player finder** (Player tab): filters for name, position, team, max price, min goals/assists/FPL form/score, available only; sort options; results as player cards with Add to My Squad; Show more paging; per-player charts kept in an expander. *(2026-12-04)*
- [x] **Recommendation cards**: OUT vs IN stat-strip cards side by side with ▲/▼ differences, reasons, cost and bank after; "Try this swap in My Squad" button (app only). **No limit** on number of recommendations. *(2026-12-04)*
- [x] **Stat strip cards in My Squad** (picked from 3 layouts on the design canvas): labelled Score / FPL form / Pts/GW / xGI/90, Last N points row, Next 3 fixture chips. *(2026-12-04)*
- [x] **Red/yellow flags** with hover tooltip: issue, chance of playing, expected return GW and games likely missed (parsed from FPL news). Replaces the DOUBT label. *(2026-12-04)*
- [x] **Exact form in My Squad**: FPL form, pts/GW, points in each of the last N GWs, minutes. *(2026-12-04)*
- [x] **Form fix (e.g. Rice at 1.8 pts/GW not flagged)**: percentiles now against regular starters only; poor form = under 3.0 pts/GW or bottom 35%; form-based sells need a replacement 1.5+ pts/GW better; candidates with most positives (form + fixtures) preferred; replacements no longer clash between suggestions; low form shown in red. *(2026-12-04)*
- [x] **My Squad layout**: vertical list per position with ✕ remove buttons and a search-to-add box. Replaces the multiselect chips, which hid earlier entries. The separate "Your squad" section is merged into this list. *(2026-12-04)*
- [x] **Bank-based budget**: enter money in the bank and transfers are checked as incoming ≤ outgoing + bank, so a squad worth over £100m (e.g. £101.9m + £0.6m) works. Bank is saved in the URL too. *(2026-12-04)*
- [x] **Reasoned transfers**: only players with a reason to sell; replacements need +10 score and 2+ positives. Each shows *Why sell* / *Why buy*; up to 5, injured or doubtful first; watch list; "save the transfer" if none. Backup keeper and £4.5m-or-cheaper bench picks only flagged when unavailable. *(2026-12-04)*
- [x] **Home/away labels**: fixtures show `CHE (H)` (home, caps) and `che (A)` (away, lower case) everywhere: dots, grids, full table. *(2026-12-04)*
- [x] **Premier League table**: calculated from finished fixtures (P W D L GD Pts, last-5 form). Shown next to the fixture grid; league position is shown beside each team in the grids and in fixture tooltips. *(2026-12-04)*
- [x] **My Squad tab**: pick 15 (2 GKP / 5 DEF / 5 MID / 3 FWD), budget (default £100.0m), max 3 per club. Shows squad value, bank and rule breaches. The squad is saved in the page URL, so bookmark it. *(2026-12-04)*
- [x] **Transfer suggestions**: single-transfer upgrades for each position. Each one keeps the squad within budget and the club limit, uses only available players above the Filters minutes setting, and is ranked by score gain (score includes fixtures over the chosen horizon). *(2026-12-04)*
- [x] Scout Report design (theme + custom CSS/HTML). *(2026-12-03)*
- [x] Password gate for public deployment. *(2026-12-03)*
- [x] Streamlit app v1: Picks, Player, Fixtures tabs. *(2026-12-03)*
- [x] Daily GitHub Actions extract → Parquet in `data/`. *(2026-12-03)*

## Top-10k plan (agreed 2026-12-09)

- [x] 1. Second-half chip strategy around blanks/doubles.
- [x] 2. Captaincy record vs alternatives (app 68 vs your 72, level; attacker-only 60: rule kept); ownership shown on cards, captain options and Why buy; ownership now recorded daily. *(2026-12-09)*
- [ ] Price watch: check live hit rate against the daily snapshots after 2–3 weeks (flags at 30%+: how many moved?).
- [ ] 2b. Once a few weeks of ownership history exist: test an ownership-aware captain/transfer rule (rank gain = points × (1 − ownership)).
- [ ] 3. Next season: judge the early-season logic live from GW1; AI target = top-10k pace.
- [ ] Re-plan chips when FPL confirms blanks/doubles (Carabao Cup final, FA Cup QF/SF); forecasts now: blank GW30/33, double GW32/35.

## To check (after deploy)

- [ ] **FWD calibration & clean-sheet confidence** (from 2026-12-15 review): after GW18, check FWD calibrated bias (own line since GW12) and CS probability bands. Any fix must not double-count the DEF/GKP calibration lines.

- [ ] **Weakened opponents, review after GW18**: for fixtures marked ↓, compare the opponent's actual xG with the model's (adjusted vs unadjusted) and defenders'/keepers' points vs projection. Keep only if the adjusted numbers are closer; refit `ABSENCE_CARRY` / `ABSENCE_MIN` with the extra weeks (and test returns once any qualify).

- [ ] Push and run before the GW15 deadline (Sat 12 Dec 13:30) so the AI replays under v12; after that its history is fixed.
- [ ] Chip timing: Bench Boost and Triple Captain still go to "the best fixtures week" on noisy early projections; test a minimum GW or a margin over the median week.
- [ ] After the next run: `player_history_past` (~2,000 rows) and `rivals/history` appear; the AI replays GW1 on last season's points: compare its GW1 (was 17) and total (was 754) with the leader's 61 / 1,028. Then try last season's points as the early-season prior in the main model too (P2), back-tested on GW2–6.
- [ ] AI Squad after the next run: `data/ai_squad/gw01–gw15.json` appear (log: "AI squad wrote GWs …"); the tab shows ~754 through GW14 vs your 811 (from the local replay); GW15 team and prediction look sensible.

- [ ] **Add the `FPL_TEAM_ID` secret**, run the workflow: `data/my_team/` and `data/predictions/` appear; Debrief → Your week fills in.
- [ ] Watch Debrief → Our transfer suggestions so far; revisit `MIN_XP_GAIN` at ~40+ calibrated suggestions (LEARNING.md). P2 (early-season shrinkage) before next August. P3 (fixture damping) done in the sense check (0.25, team-relative).
- [ ] After the next extract run: a file appears in `data/history/players/` and `player_snapshot` in `_run_metadata.json` row counts; Player history shows a daily price point and news from then on.
- [ ] Derbies: every real rivalry in this season's league is marked (check promoted clubs' names match); tune `DERBY_PULL` or a pair's intensity in `DERBIES` if they look too strong or weak.
- [ ] Best XI & captain with your real squad: captain and bench order look sensible; closest-call note useful. Tune `CAPTAIN_OPTIONS`, `CLOSE_CALL`.
- [ ] Team form & strength table looks right against the real season (e.g. a side on a losing run rated down); difficulty colours feel sensible vs FPL's. Tune `RECENT_WEIGHT`, `MDR_STEP`, `POS_MIX` if not.
- [ ] Chips tab: chips you've played are read correctly from FPL; recommended weeks look sensible for your squad.
- [ ] Blanks & doubles: the Carabao final lands in the GW forecasters call BGW30 and the FA Cup semis in BGW33; if not, check the PL fixtures that weekend.
- [ ] UCL games appear in the app (GW14 column, MIDWEEK lines, ROTATION RISK flags).
- [ ] Import works from Streamlit Cloud (FPL can block some cloud servers; if so, the app shows an error and manual entry still works).
- [ ] Free transfers roll forward correctly at the next deadline.
- [ ] King: Barnes-type upgrades recommended, Lewis-Potter / Ayari-type sideways moves not. Tune `MARGINS` / `MIN_XP_GAIN` / `BLEND` if too strict or too loose.
- [ ] Flag tooltips show on hover in the deployed app, and return GWs match the FPL site.
- [ ] My Squad: squad survives a page refresh via the bookmarked URL.
- [ ] Recommended transfers and reasons look sensible against your real squad; tune thresholds if too many or too few.
- [ ] League table matches the official table (it's calculated, not fetched).

## Next ideas

- [ ] **Scheduled runs unreliable** (1–2 a day instead of 4): consider an external trigger (e.g. a free cron service calling `workflow_dispatch`) or an hourly schedule that skips when nothing changed.
- [ ] Re-check with live weeks (LEARNING.md): `UPGRADE_SHRINK` (1.0 since v8), `FT_VALUE` (a week's best upgrade earned median +4 over its horizon in v8, so 1.5 may be low), `FIXTURE_DAMP`, return cut, start correction, transfer thresholds.
- [ ] After the v10 deploy: King → Rudoni **or** Szoboszlai shows both cards; try each swap and revert. Check three cards fit your screen (they stack on narrow ones). Track Rudoni vs Szoboszlai in Debrief over GW15–19 as a live test of relative vs absolute fixtures.
- [ ] Team value: the leader gained £4.9m by GW14 (the AI £0.6m). A price-change signal (net transfers) could time buys before rises.
- [ ] Optional cap on signings' ban risk (e.g. "avoid signings with >60% ban chance") if the expected-cost approach feels too relaxed.
- [ ] Rotation risk (cup/European congestion) as a small projection cut rather than only a tag.
- [ ] Season end: decide whether to reset `data/` git history (see README → Housekeeping).
- [ ] Decide whether midweek games should lower projected points (rotation risk), once we've seen how it plays out.
- [ ] Selling prices (FPL only refunds half of any rise) need a logged-in FPL session; not possible with public endpoints. Budget checks use current prices.
- [ ] Two-transfer planner, including −4 point hits.
- [ ] Fixture-only ranking option (ignore form) for long-term planning.
- [ ] Tune score weights (`WEIGHTS` in `app/picks.py`).
- [ ] Your key metrics: *to be added*.
