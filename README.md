# FPL Picks

> **How it all works, in plain English: [`LOGIC.md`](LOGIC.md).** Evidence and decisions: [`LEARNING.md`](LEARNING.md).

Personal Fantasy Premier League dataset and app for identifying week-by-week player picks.

## Architecture

```
FPL public API ──► GitHub Actions (scheduled) ──► extract/fpl_extract.py ──► data/*.parquet (committed)
                                                                                   │
                                                                                   ▼
                                                                  Streamlit Community Cloud app
```

- **Source:** public FPL API (`https://fantasy.premierleague.com/api/`), no auth required.
- **Extract:** Python script, full refresh each run (overwrite). Scheduled every 6 hours (00:17, 06:17, 12:17, 18:17 UTC; GitHub can start them hours late or skip them) and runnable on demand from the Actions tab. Runs never overlap (`concurrency`), and if anything was pushed while a run was going, it rebases its data commit onto that and retries (up to 3×); a data file changed on both sides keeps the run's fresher copy. Your code pushes are untouched, since the run only commits `data/`. Current-season history is rebuilt from the API every time, so no snapshotting is needed.
- **Storage:** Parquet files in `data/`, committed to the (private) repo.
- **App:** Streamlit, reads `data/` directly.

## Repo layout

```
fpl-picks/
├── .github/workflows/extract.yml   # every 6 hours + manual trigger
├── extract/fpl_extract.py          # API → Parquet (+ gzipped CSV copies)
├── extract/cup_extract.py          # FA Cup, Carabao, European fixtures (ESPN)
├── extract/history.py              # daily player snapshot
├── extract/my_team.py              # my FPL team per GW (needs FPL_TEAM_ID secret)
├── app/debrief.py                  # predictions, back-test, accuracy, tuning (Debrief tab)
├── app/ai_squad.py                 # AI Squad: the app's advice followed from GW1 with £100m (AI Squad tab)
├── LEARNING.md                     # weekly learning log: findings, proposals, decisions
├── data/                           # output tables; data/csv/ = CSV copies; data/history/ = snapshots
├── app/streamlit_app.py            # UI: Picks, My Squad, Player, Fixtures, Chips, Debrief, AI Squad tabs
├── app/picks.py                    # scoring, standings, squad rules (no Streamlit dependency)
├── .streamlit/config.toml          # theme
├── TODO.md                         # to-do list
└── requirements.txt
```

## Data model

| Table | Grain | Key | Joins |
|---|---|---|---|
| `players` | player (current snapshot) | `player_id` | `team_id` → teams |
| `teams` | team | `team_id` | |
| `gameweeks` | gameweek | `gameweek` | |
| `fixtures` | fixture | `fixture_id` | `team_h_id`, `team_a_id` → teams; `gameweek` → gameweeks |
| `player_gw_history` | player × fixture played (this season) | `player_id`, `fixture_id` | → players, fixtures; `opponent_team_id` → teams |
| `cup_fixtures` | FA Cup / Carabao Cup / Champions League / Europa League / Conference League match | `event_id` | `home_team_id`, `away_team_id` → teams (null if not a PL club); `fpl_gw_window` = FPL GW whose deadline window contains the kickoff |
| `cup_rounds` | competition × round | `competition`, `round` | round date windows from the feed |

Notes:
- `price` = `now_cost / 10` (£m). In `player_gw_history`, it is the price at that gameweek.
- Double gameweeks produce two history rows for the same `gameweek`, so aggregate by `gameweek` when needed.
- Fixture difficulty: `team_h_difficulty` / `team_a_difficulty` (1–5) in `fixtures`.
- Numeric strings from the API (form, xG, xA, ICT etc.) are converted to numbers.
- Nested list/dict columns (e.g. fixture `stats`) are dropped.

## API endpoints used

| Endpoint | Used for |
|---|---|
| `bootstrap-static/` | players, teams, gameweeks |
| `fixtures/` | all season fixtures and difficulty |
| `element-summary/{player_id}/` | per-player gameweek history (`history`) |

**Cup & European fixtures** (`extract/cup_extract.py`, run from `fpl_extract.py`): ESPN's public feed, no key, base `site.api.espn.com/apis/site/v2/sports/soccer`. The scoreboard **rejects date ranges**, so fixtures come per club: `eng.1/teams` (ESPN ids of the 20 PL clubs), then for each competition slug (`eng.fa`, `eng.league_cup`, `uefa.champions`, `uefa.europa`, `uefa.europa.conf`) and club, `{slug}/teams/{id}/schedule` (results, with correct statuses and winners) and `…/schedule?fixture=true` (upcoming). The default `{slug}/scoreboard` gives the round calendar. About 200 requests. Teams are matched to FPL clubs by name (aliases + fuzzy); `_run_metadata.json` records `cup_espn_clubs`, `cup_unmatched_clubs`, `cup_by_competition` (matches per competition) and `cup_errors` (what went wrong, if anything); the Fixtures tab shows the same. A malformed match or calendar is skipped, never the whole competition. The feed is unofficial and can change. If this part fails, the FPL tables are still written. Backup source if ESPN changes: TheSportsDB free API (FA Cup 4482, EFL Cup 4570, Champions League 4480).

## Limitations

- Per-gameweek history covers the **current season only**. Previous seasons are available from the API as totals only. Per-gameweek archives are available from the community repo `vaastav/Fantasy-Premier-League` if needed later.
- Players who leave the Premier League drop out of the API, along with their history.
- The API is unofficial and undocumented, so its fields can change between seasons.

## Run locally

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
python extract/fpl_extract.py
```

A run makes about 700 API calls (one per player for history). Expect 1–2 minutes.

## App

Streamlit app in the Scout Report design (`.streamlit/config.toml` + custom CSS in `app/streamlit_app.py`).

| Tab | What it shows |
|---|---|
| Picks | Top players per position by pick score, easiest fixture runs, full sortable table |
| My Squad | Your 15 (2/5/5/3, max 3 per club, budget default £100.0m), value and bank, single-transfer suggestions per position |
| Player | Player finder: filter by name, position, team, max price, min goals, min assists, min FPL form, min score, available only; sort by score, form, pts/GW, goals, assists, bonus, def con, xGI/90 or price. Results as player cards (24 at a time, Show more) with Add to My Squad. Expander for one player's points and xGI by gameweek |
| Fixtures | Fixture difficulty grid with league positions, cup & European games, blanks & doubles, and the Premier League table |
| Chips | Chip planner: chips left per half, recommended GW for each, and a GW-by-GW table for your squad |
| AI Squad | The app following its own advice since GW1 (£100m): total vs yours, running-total chart, this week's AI team and prediction, season table (points, captain, chips, hits, transfers) |

**Flags**: red = injured, suspended or unavailable (0% chance); yellow = doubtful (25/50/75%). Hover the flag for the FPL news, chance of playing, and, when the news gives a date ("Expected back 20 Dec", "Suspended until 3 Jan"), the expected return gameweek and games likely missed (worked out from GW deadlines in `gameweeks`). `availability()` in `app/picks.py`.

**Explanations** (how a figure is worked out, how to read a table) sit behind a **? How this works** line: hover on desktop, tap on mobile. *Filters → Show explanations* shows them all in full. Fixtures flagged **↓ WEAK** (on cards and the fixture grid) face an opponent missing key attackers; **↑ BOOST** = getting them back; hover for who. In code: a note with class `sr-note sr-x` is collapsed by `html()` (`help_html()`); decision information (free-transfer plan, verdicts, trial status, chip changes, captain/rank notes, empty states) stays in plain view.

**Player cards (Stat strip design)**, used in Picks, My Squad, recommendations and the Player finder: name and flag, then team, position, price and ownership on the row below; row 1 **Score · Form (FPL) · Pts/GW · xGI/90** (form and pts/GW red when poor); row 2 season totals **Goals · Assists · Bonus · Def con** (keepers: **CS · Saves · Bonus · Conceded**), hover for the last-N figure; shows – if the API doesn't supply a stat (e.g. `defensive_contribution`); **Last N** exact points per GW (green 6+, red 2 or fewer, – = no game); **Next 3** fixture chips with full labels (`bou (A)`) coloured by difficulty, hover for league position, expected goals, clean-sheet and win chance. FPL form = FPL's average points per match over the last 30 days. On the Picks tab the cards also show cup-match and rotation tags.

**Cup & European congestion** (information only, not used in projections yet): from `cup_fixtures`, upcoming FA Cup (FAC), Carabao Cup (CC), Champions/Europa/Conference League (UCL/UEL/UECL) games for PL clubs, with round codes (R3, R4, QF, SF, F, LP = league phase, PO = play-off, L1/L2 = legs). Shown as **+CC QF**-style markers in the fixture grid cell of the FPL GW whose deadline window contains the match; a **MIDWEEK** line on player cards and a **+UCL** tag on Picks-tab cards for games before the deadline of GW next+3 (hover for full details); and a **Cup & European games** schedule on the Fixtures tab. **ROTATION RISK** (amber) flags regular starters (started 80%+ of recent GWs) whose club plays a cup/European game before the deadline after next; hover for the match. `team_cup_games()` in `app/picks.py`.

**Blanks & doubles** (Fixtures tab; `blank_double_outlook()` in `app/picks.py`):
- *Confirmed*: from FPL's fixture list, teams with 0 (blank) or 2+ (double) fixtures in a GW, plus postponed fixtures with no date yet.
- *Predicted blanks*: for each cup date in `CLASH_EVENTS` (Carabao Cup final Sun 21 Mar 2027; FA Cup quarter-finals Sat 3 Apr and semi-finals Sat 24 Apr 2027), the PL fixtures that weekend. If none, no clash. A fixture blanks if either club is involved; chance = places at that stage ÷ teams left in the club's current round, equal odds (`cup_status()` reads each club's cup results from `cup_fixtures`; before PL clubs enter the FA Cup, all 20 are at the Third Round, 64 teams).
- *Predicted doubles*: the same chance, in the slot the published 2026-27 forecasts expect (`replay_gws`: GW32 after the Carabao final, GW35/36 after the FA Cup semis), until FPL confirms the reschedule.
- *Your squad*: players affected per GW (confirmed count, plus the expected number from predictions). When 10+ clubs share the same chance (e.g. the FA Cup hasn't started for PL clubs), one summary chip is shown.
- Also lists each clash's GW and fixtures at risk, and the PL clubs still in each domestic cup with their chance of reaching the clash stage.

**Compare players** (top of the Player tab): pick a position and up to 5 players (★ = your squad, listed first; **Add my …s** adds your own; **Compare** on any finder card adds that player). Side-by-side table: price, projected points over the next 3 / 5 / 10 GWs (total and per GW; follows *Fixtures on cards*, calibrated when on), starts, recent form, FPL form, season and underlying pts/match, xGI/90, goals/assists/bonus/def con (keepers: clean sheets, saves, bonus, conceded), yellow cards, ban risk, and the next fixtures as a compact grid (CAPS = home, lower = away). Best value per row in green (lowest for cards, ban risk, goals conceded); flags and tags (derby, rotation, ban) under each name.

**Minutes model** (`minutes_model()`, `minutes_cols()`, `MINUTES_MODEL = "hybrid"`): the chance of playing in projections = recent start share (60+ = 1, under 60 = ½) × **injury-return cut** (`RETURN_FACTOR` 0.5 if he missed his last 2 matches) × FPL's injury-flag chance. Clean sheets use the chance of 60+ = that × his **60+-given-a-start rate, shrunk hard to his position's** (k = 20 starts: DEF 94%, FWD 93%, MID 91%, GKP 100%). Back-tested choices: a full model (start-chance blend + correction) was better calibrated but ranked worse, so it's kept off; **no congestion cut**, since regulars started as often around midweek cup/European games (86.6% vs 84.9%), so the ROTATION tag is information only. Displayed Starts / 60+ % / EARLY SUB stay as actual history.

**Penalties & set pieces** (`penalty_standin()`): FPL lists each club's penalty, corner/indirect free-kick and direct free-kick order. An established taker's penalties are **already in his xG** (FPL's expected_goals include penalties taken), so no bonus is added for him; xG is only given per match, so past penalties can't be separated out. What history can't see is a **change of taker**: the next available regular on the penalty order gets `PEN_RATE` (0.14 penalties per team per match) × `PEN_XG` (0.79) × goal points per match, weighted by the chance the first choice isn't playing (1 if injured, ~0 if nailed). Tags: **PEN** (1st choice), **PEN 2**, **PEN (STAND-IN)** (with the points added), **SP** (first choice on corners/indirect or direct free kicks). Compare players has *Penalty order* and *Set pieces* rows.

**Minutes & the 60-minute line**: clean-sheet points (GKP 4, DEF 4, MID 1) and the 2nd appearance point need 60+ minutes, stoppage time excluded; a player subbed off after 60 keeps his clean sheet even if his team concedes later. From the per-match history (`recent_form`), over his last N played GWs: **starts**, **p60** (share of his club's matches he played 60+), **early_off** (starts where he went off before 60) and **start_mins** (average minutes per start). `minutes_share` (60+ = 1, 1–59 = ½) still drives the chance of playing; the model's clean-sheet part now scales with **p60**, so a defender often hooked before 60 gets less clean-sheet credit. An orange **EARLY SUB** tag shows when he's been subbed before 60 in 2+ starts (`EARLY_SUB_MIN`; hover for the games and minutes). Compare players shows Starts (x of y), Played 60+ mins, Subbed before 60', Avg mins per start and **Clean sheet chance, next GW** (club clean-sheet chance × his p60). Best XI reasons flag keepers, defenders and midfielders who reach 60 in under 80% of games.

**Fixtures on cards**: a *Fixtures on cards* selector (3 / 5 / 10, default 5) on the Player tab and My Squad sets how many upcoming fixtures every player card shows (shared across tabs, separate from the projection horizon in Filters). 3 shows inline chips; 5 and 10 show a grid of 5 per row with the gameweek on each chip, so doubles and blanks stay readable.

**Bookings**: yellow/red card icons with season counts (`yellow_cards`, `red_cards` from FPL) next to player names, shown when a player has any. A red **1 YELLOW FROM BAN** tag (hover for details) appears when one more booking triggers a ban under the 2026/27 rules (`YELLOW_BANS` in `app/picks.py`): 5 yellows within the club's first 19 PL matches = 1-match ban; 10 by the 32nd = 2 matches; 15 by season end = 3 matches. Bans are served in the PL only. Club matches played are counted from FPL's finished fixtures. Player finder: *1 yellow from ban* toggle and sort by yellow/red cards; the full table on Picks shows both. Warning tags (ban, rotation risk, cup game) sit on their own line under the name.

Fixture labels: `CHE (H)` = home (caps), `che (A)` = away (lower case). Colour = difficulty 1 (easy) to 5 (hard) from the team-strength model below; hover for expected goals, clean-sheet and win chance, and FPL's own rating.

## Team-strength model (`team_strength()` / `fixture_model()` in `app/picks.py`)

Replaces FPL's fixture difficulty rating (FDR) everywhere: grids, chips, projections, transfer reasons, chip planner.

- **Ratings** from this season's finished league matches: attack = goals scored, defence = goals conceded, each vs the league average for that venue (1.00 = average), overall and split **home / away**. "Goals" here = `XG_WEIGHT` (70%) **team expected goals** + 30% actual goals. Team xG per match is the sum of each side's players' `expected_goals` in `player_gw_history` (`with_team_xg()`). After 14 GWs actual goals are noisy (per match they correlate only ~0.5 with xG): on goals alone Brighton's defence rated 0.50 and Brentford 2nd overall; on the blend they're 0.80 and 8th. Form (W/D/L, PPG) and the league table always use real results.
- **Form**: each team's last `RECENT_MATCHES` (6) count `RECENT_WEIGHT` (2×) as much as older matches. A team on a losing run is rated lower even if its next opponent looks easy.
- **Small samples**: home/away ratings are pulled towards the team's overall rating (`SHRINK_VENUE` = 3 matches' worth), and that towards average (`SHRINK_OVERALL` = 2).
- **Per fixture**: expected goals for = league home (or away) average × my attack at that venue × opponent's defence at theirs; against likewise. Clean-sheet chance = e^(−xG against); win chance from Poisson scorelines.
- **Difficulty** = 3 − (xG for − xG against) / `MDR_STEP` (0.9), clipped to 1–5. FPL's rating is kept as `fpl_fdr`. This is the colour shown; it includes the club's own strength.
- **Relative difficulty** (`rel_fdr`, `avg_rel_fdr`): the same, vs the club's usual (its average over fixtures played), so opponent and venue only (3 = a normal fixture for them). Used for "tough run" sell reasons, the fixtures comparison in transfers and the Picks fixtures score, since a club's own quality is already in its players' numbers.
- **Projections**: each position takes a mix (`POS_MIX`) of team attack (xG vs the fixtures that club has already played, `FIXTURE_REF` = "team"), clean-sheet chance (likewise) and a flat part, with `FIXTURE_DAMP` (0.25) of the swing: GKP 0/70/30, DEF 30/50/20, MID 60/10/30, FWD 75/0/25 (%). So a defender gains from a clean-sheet-friendly fixture and a forward from a high-scoring one.
- **Derbies** (`DERBIES`, `DERBY_PULL`): each rivalry has an intensity (1.0 for the big ones such as Merseyside, North London, Manchester, Tyne–Wear; 0.5–0.8 for lesser London, Midlands, North-West, Coventry–Villa and Yorkshire (Hull–Leeds) ones). In a derby both sides' expected goals are pulled `DERBY_PULL` × intensity (30% at 1.0) of the way towards an even game; total goals are unchanged. So the favourite's edge and home advantage count for less, and win chance, clean-sheet chance and difficulty follow. Clubs are matched on normalised full names, so a pair applies whenever both are in the league. Players whose next fixture is a derby get a **DERBY** tag (hover: which derby, bookings ~30% higher, ban warning if 1 yellow away); the fixture grid marks derbies and every cell now has a tooltip.
- Falls back to FPL's FDR if there are no results yet (start of season).
- Fixtures tab: **Team form & strength** table (last 6, PPG, attack and defence home/away). Hover any W/D/L for GW, score, opponent and date.
- A result counts from full time (`finished_provisional`); FPL only sets `finished` once bonus is confirmed.

**League table** is calculated from finished fixtures in `fixtures.parquet` (the API's own table fields aren't reliable). Ties are sorted by points, goal difference, goals scored, then name.

**Import from FPL**: enter your FPL team ID (the number in your Points page URL, `…/entry/<ID>/event/…`) and press *Import my squad*. The app fetches your 15 players and bank from FPL's public API (`entry/<ID>/`, `entry/<ID>/event/<GW>/picks/`, `entry/<ID>/history/`) for the current GW; if a Free Hit was played, the previous GW's squad is used. Transfers for a future deadline aren't public until it passes, so re-import after the deadline. Selling prices aren't public (they need a login), so budget checks use current prices.

**Ownership** (`selected_by_percent`, % of all FPL managers): shown on every player card (*x% own*), as an *Own* column in the Best XI captain options, and in transfer *Why buy* (*differential* under `OWN_DIFF` 10%, *template pick* from `OWN_TEMPLATE` 30%). When your captain isn't the most-owned XI player and that player is template, a *Rank* note says captaining away from him gains rank only if your captain outscores him. Information only: no decision uses ownership yet (no history to back-test it). Daily snapshots now record ownership for that.

**Price-change watch** (`price_model()`, `price_outlook()` in `app/picks.py`; information only): the chance of a rise or fall before the next deadline from this window's net transfers (`transfers_in_event − transfers_out_event`), absolute and as a share of the player's owners. A logistic regression refitted every run from the season's match history (price, `transfers_balance`, `selected` per GW). No net transfers in = no rise chance (out for falls). Back-test (fit GW2–9, test GW10–13): rises AUC 0.96, 66% of players at 30%+ rose; falls AUC 0.78, 48% at 30%+ fell. Shown as **▲ PRICE RISE x%** / **▼ PRICE FALL x%** tags on cards from `PRICE_FLAG` 30% (hover for net transfers so far), a **Price watch** line in My Squad for your players, and a note in transfer *Why buy*. Chances firm up as the window goes on.

**Auto-refresh**: the saved squad in the URL is stamped with the GW it was saved in (`sqgw`). When the app opens in a later GW and your team ID is known, it re-imports your squad from FPL automatically (a message says so), so transfers made in FPL show up without pressing *Import*. A squad you saved yourself in the current GW (*Keep as my squad*) is left alone; old links without the stamp refresh once.

**Free transfers**: enter yours once (e.g. 3). Saved in the URL with the GW it applies to; each new GW adds 1 (max 5). With a team ID, the transfers you made in FPL each GW are taken off first (Wildcard/Free Hit weeks don't use any). Stats row shows **Free transfers · Transfers planned · Points hit** (−4 per transfer beyond the free ones).

**Trying swaps**: *Try this swap* on a recommendation applies it in the app only and shows a **TRYING** banner (swaps, free transfers used, any hit). **↩ Revert to my squad** restores the squad and bank from before the first try; **✓ Keep as my squad** makes them your saved squad and takes them off your free transfers (use after doing them in FPL). The URL always keeps your real squad, never a trial.

**My Squad** lists each position vertically (score, price, fixtures), with ✕ to remove a player and a search box underneath to add one (disabled once the position is full). The squad is saved in the page URL (`?squad=<player ids>&bank=<£m>&ft=<free transfers>&ftgw=<GW>&fpl_id=<ID>`), so bookmark the page to keep it. Enter your money **in the bank** as shown in FPL. Squad value can be over £100m: only the bank limits a transfer (incoming price ≤ outgoing price + bank).

**Recommended transfers** (`transfer_suggestions` in `app/picks.py`) are reasoned single transfers, not one per player:

1. **Reason to sell** (any of): injured, doubtful or suspended; starting under 60% of the last N GWs (60+ mins = a start, 1–59 = half); form under 3.0 pts/GW **or** in the bottom 35% of regular starters in the position; relative fixtures in the bottom 30% (opponent and venue vs the club's usual), or a blank. Backup keepers and bench picks at £4.5m or less are only flagged when unavailable.
2. **Replacement, compared like for like with the player going out**: same position, available, at least 60% of minutes (or the Filters setting), affordable from the bank, max 3 per club, and:
   - **Projected points** (`xp`) at least **+1.0 pts/GW or +25%** over the fixture horizon.
     - *Underlying model* (`model_ppm`, expected pts per match if he plays, from season rates): 2 + xG/90 × goal pts (GKP/DEF 6, MID 5, FWD 4) + xA/90 × 3 + team clean-sheet rate × CS pts (GKP/DEF 4, MID 1) + bonus per match + share of games reaching the def-con threshold (DEF 10, MID/FWD 12) × 2 + saves/3 (GKP) − team goals conceded per game ÷ 2 (GKP/DEF).
     - *Robust recent form* (`pts_trim`): last-N points with the single best and worst GW dropped, so one haul (e.g. 2, 3, 1, **16**, 3) can't inflate it. Shown and used by the transfer rules per club GW; the projection uses the same over GWs he played (`pts_trim_app`, `FORM_PER_APP`), since it applies the chance of playing separately.
     - *Projection* = (50% model + 35% robust form + 15% season pts/match) × fixture multiplier (team-strength model by position, × fixtures/horizon; see below) × likelihood of playing (**start share**: GWs with 60+ mins count fully, 1–59 half, so a 70-minute regular is 100%). FPL form is shown but not used (it's haul-prone too).
   - **Underlying output** (projection ignoring fixtures, `xp_base`) at least **+0.5 pts/GW**, so easier fixtures alone never justify a transfer.
   - **Clearly better on at least 3** of: robust form (+0.8), consistency (1+ more GWs with 5+ pts), season pts/match (+0.7), underlying model (+0.5), fixtures (relative difficulty 0.5 lower), xGI/90 (+0.10, not keepers).
   - **Not worse by 0.5+** on robust form, season pts/match or the underlying model.
   - If the outgoing player is injured or ≤25% to play, only the projection gain is required.
3. **One section per position (GK, DEF, MID, FWD).** *Needed* = a player with a reason to sell. If a position has none, an *Optional* upgrade for your weakest projected starter there (bench picks excluded) is shown if one qualifies; otherwise "No transfer worth making". Extra recommendations for a position sit in an expander. Each card (and each watch-list player) has a **Top candidates checked** table (projection, model, robust form, season pts/match, difficulty, xGI/90 and status: recommended / qualifies / suggested for another player / why it failed). It also lists the strongest players at that position that were **not eligible**, with the reason: not enough in the bank ("needs £0.7m, you have £0.6m"), already 3 from that club, flagged, or not starting enough.
   The replacement with the **largest projected gain** is chosen; each replacement is used once. **No cap**. Injured or doubtful players come first. *Why buy* lists the projection and every stat where the replacement is better (X vs Y), plus anything it's worse on, a **fixture note** when the run's colour (includes the club's own strength) differs from how it compares with what the club has already faced (what the projection uses), and, when the next qualifying option is within the model's margin (`CLOSE_CALL` × calibration slope), an **OR card**: OUT → IN **or** IN · ALTERNATIVE, the alternative with its own card, deltas vs the outgoing player, projected and realistic gain, cost, bank after and *Why buy*, plus a *Try* button for each (both apply the swap the same way; *Revert* works for either). The alternative isn't reserved, so the card notes when he's also the pick, or the alternative, for another player (he can only come in once). The verdict and free-transfer plan cover both (the plan lists "X → A or B"); Debrief shows the alternative's points too (*Or*, *Since: or*). **Also considered** lists the next 3 qualifying replacements with their projected gain.
4. Each recommendation is a **comparison card**: OUT and IN stat-strip cards side by side (score, FPL form, pts/GW, xGI/90 with ▲/▼ differences on the IN side; last N points; next 3 fixtures), with *Why sell* and *Why buy*. Each is a standalone single transfer ("bank after" assumes only that one). **Try this swap in My Squad** applies it in the app only (squad and bank), so you can review before doing it in FPL. Players with a reason to sell but no qualifying replacement go on a **Watch list**. If nothing qualifies, the app says to save the transfer.

**Ban risk in transfers** (`ban_outlook()`, `ban_loss_per_gw()`): both the outgoing player and every candidate have their projection cut by the expected cost of a yellow-card ban over the fixture horizon, so a ban-prone signing must still clear every threshold and selling a player about to be banned gets credit.
- Booking rate = yellows per 90, shrunk towards a typical 0.15 per 90 over 5 matches (`YELLOW_PRIOR_RATE`, `YELLOW_PRIOR_GAMES`), × how often he starts.
- Chance of a ban = chance of reaching the next threshold (`YELLOW_BANS`) before the club's cut-off match, early enough in the horizon for the ban to be served inside it (binomial over his remaining matches).
- **Cost = week-by-week scenarios** (`ban_scenarios()`, `ban_schedule()`): for the squad with him in it, the best XI and captain are re-picked for every GW in the horizon (a) with no ban and (b) with the ban landing in each possible week, i.e. the match after his threshold booking, each with its chance. So the cover is whoever is actually best that week, not a fixed bench player. Cost per GW = (no-ban total − expected total) ÷ horizon. Only candidates who could still clear the gain test are priced (speed), and results are cached per data version, squad and settings. Without fixtures context (or a part-built squad) it falls back to the simple method: matches missed × (his pts − best bench player's) ÷ horizon.
- **Ban scenarios panel** on any recommendation whose signing has ≥10% ban chance: XI points per GW for *keep*, *sign, no ban* and *sign, banned GWx* (who comes in, chance), the missed week in red, plus expected and worst-case gain vs keeping.
- Recommendation reasons state it, e.g. *"but ban risk: 1 yellow from a 1-match ban, ~72% chance within the next 5 games; −0.8 pts/GW expected (worst: banned GW16, −7.8 pts, Van Hecke in)"*; the candidates table shows **BAN %** next to the cut projection. Notes appear from a 10% chance up (`BAN_NOTE_MIN`); smaller risks still count in the maths.

Thresholds are constants at the top of the squad section in `app/picks.py` (`SELL`, `MIN_XP_GAIN`, `MIN_XP_GAIN_PCT`, `MIN_BASE_GAIN`, `MIN_WINS`, `MARGINS`, `MAX_WORSE`, `FDR_MULT` (fallback only), `BLEND`, `GOAL_PTS`, `CS_PTS`, `DC_THRESHOLD`, `RETURN_PTS`, `ALTERNATIVES`, `MAX_SUGGESTIONS` = None for no cap, `BENCH_FODDER_PRICE`). Prices are current prices, not FPL selling prices.

## Best XI & captain (My Squad; `gw_lineup()` in `app/picks.py`)

Shown once all 15 players are in, for the next GW (trial transfers included).

- **Expected points** = underlying pts/GW (`xp_base`: model + robust form + season, × start share and chance of playing) × that GW's multiplier for the player's position from the team-strength model (`POS_MIX`; doubles add, blanks score 0, predicted blanks/doubles weighted by their chance).
- **XI**: best valid formation (1 GK, 3–5 DEF, 2–5 MID, 1–3 FWD). **Captain** = highest expected points in the XI, **vice** = next; top `CAPTAIN_OPTIONS` (3) listed with reasons (fixture, clean-sheet chance or team xG and win chance, form, starts, chance of playing).
- **Bench** best first (FPL auto-subs in bench order), backup GK last. **Closest call** shown if a benched player is within `CLOSE_CALL` (0.5) pts of a starter he could replace.
- The chip planner uses the same per-GW points.

## CSV copies

Every extract run also writes a gzipped CSV copy of each parquet file to `data/csv/` (same names and folders, e.g. `data/csv/players.csv.gz`, `data/csv/history/players/2026-12-07.csv.gz`), so the data can be read without a parquet library: `pd.read_csv("data/csv/players.csv.gz")`. The app still reads the parquet files.

## Housekeeping

Files in `data/` and `data/csv/` are **overwritten** each run (same names), so the working folder doesn't grow, apart from the daily snapshots. What grows is **git history**, which keeps every committed version: about 0.35 MB per run on a quiet day, 0.6 MB after matches. To keep that down:

- **Unchanged data isn't recommitted**: parquet output is deterministic and the CSV gzip timestamp is fixed, so a table that hasn't changed gives identical bytes.
- **`players` CSV once a day** (`CSV_DAILY_ONLY`): it's the only table that changes every run (transfer counts). Its parquet, which the app reads, is always current. Tracked in `data/csv/_exported.json`.
- **Snapshot roll-up** (`history.compact_snapshots()`): once a month ends, its daily snapshot files become one `data/history/players/YYYY-MM.parquet` (one row per player per day; a late re-run for a day replaces it). The app reads monthly and daily files together.
- **No stale CSVs**: a CSV whose parquet no longer exists is deleted.
- Counts per run in `_run_metadata.json`: `csv_written`, `csv_skipped`, `csv_removed`, `months_rolled`, `daily_files_removed`.
- **Season end (manual, optional)**: expect a few hundred MB of history per season. To reset it, squash `data/` history once the season is over (e.g. start a fresh orphan branch from the current files, or archive the repo and start a new one). Not automated, since it rewrites git history.

## History

Nothing is stored that can be rebuilt; only what FPL overwrites is snapshotted.

- **Team strength over time** (`strength_history()`): the team-strength model re-run on the results available after each finished gameweek, so the whole season is covered from day one. Fixtures tab: **Trend** column in Team form & strength (change in overall rating, attack ÷ defence, over the last 3 GWs; hover for the numbers) and a **Team strength over time** chart (overall, attack or defence; defaults to your squad's clubs).
- **Daily player snapshot** (`extract/history.py`, run by the daily extract): price, status, news, chance of playing, FPL form, ep_next, total points, transfers in/out this GW, price change this GW. One file per UTC day in `data/history/players/YYYY-MM-DD.parquet` (~25 KB; a re-run the same day overwrites it), so git doesn't store a growing file every day. A failure here never stops the main extract.
- **Player tab → Player history** (pick a player from the current filter results): price over time (per GW from FPL's own history, plus daily points once snapshots exist), points per gameweek, and an **injury & availability news** timeline (each day status or news changed).

## AI Squad (AI Squad tab; `app/ai_squad.py`)

A simulated manager that does what the app recommends, from GW1 with £100m, under FPL's rules. Built by the extract after the predictions (it uses their point-in-time calibration) and stored as `data/ai_squad/gw_XX.json` (squad with purchase prices, bank, free transfers, transfers, hits, chip, XI, bench order, captain, vice, predicted points). Points are scored from `player_gw_history` with auto-subs and vice-captain cover.
- **GW1**: no match data, so the squad is picked on **last Premier League season's points per GW** (`player_history_past`, FPL's `history_past`, known before the season; trusted fully from `PAST_FULL_MINS` 1,800 minutes, blended with a price figure below that, so players new to the league use price, `GW1_PPG`) × FPL fixture difficulty, by an exact integer programme (`optimise_squad`, scipy `milp`).
- **GW2 on**: point-in-time data (`debrief.as_of`), the transfers the free-transfer plan says to make (best realistic total first, recommendations re-run after each), Best XI and captain, and chips in the week the chip planner names. Wildcard / Free Hit use the optimiser; Free Hit reverts the next week.
- Rules: 1 FT/GW (max 5, kept on Wildcard/Free Hit), −4 hits, selling price = purchase + half any rise (rounded down), max 3 per club, `MAX_TRANSFERS_GW` 4 cap.
- Played GWs are final; the next GW is rewritten each run until its deadline. Replayed (back-tested) GWs are rebuilt from GW1 when `MODEL_VERSION` changes, but only until the first live GW exists.
- Limits: replayed weeks had no injury flags (as in the back-test).
- `AI_VERSION` (in `ai_squad.py`): bump when the AI's own logic changes; replayed weeks are rebuilt like a `MODEL_VERSION` change.
- **Benchmark**: `extract/my_team.py` → `RIVAL_IDS` (public FPL IDs; 54837 = overall #1 after GW14) are fetched each run to `data/rivals/history.parquet` and `chips.parquet`; the tab shows each one's total and rank and adds them to the chart.

## Debrief (Debrief tab; `app/debrief.py`)

Looks back at a finished gameweek (default: the latest one with all matches played) and over the season.

- **Predictions are stored** every extract run in `data/predictions/`: each player's predicted points for the next GW (and *if he starts*), each fixture's predicted xG, clean-sheet and win chance, and a plan for your squad (best XI, captain, vice, transfer suggestions). Rewritten until the deadline, then frozen; the next GW takes over.
- **Back-test:** any past GW without stored predictions is rebuilt from the data available before its deadline (`as_of()`: results, per-match history, season totals and prices as they were). Injury flags weren't recorded before the daily snapshots, so back-tested weeks score only players who played.
- **Your team** (`extract/my_team.py`): picks, captain, points, bank, transfers and chips per GW from the FPL API. The team ID comes from the **`FPL_TEAM_ID` repository secret** (Settings → Secrets and variables → Actions), not from the repo.
- **Sections:** *Your week* (your points, what our XI and captain would have scored with your actual 15, best possible in hindsight, bench points); *Transfers* (what we suggested and what you did: points in vs out that GW and since); *How close we were* (average miss, bias, ranking, by position, biggest misses, players expected to play who didn't, fixtures predicted vs actual); *Season & learning* (trend chart, calibration table, consistent patterns, back-tested settings).
- **Scoring:** predicted points *if he starts* vs actual, for players who played 60+ minutes. That compares like with like, since projections already discount the chance of not playing.
- **Bias after calibration** (`add_calibrated()`, display only): each GW's predictions put through the calibration the app had before that deadline (fitted on earlier GWs; a position's own line where it has one). That's the bias that matters, as the app decides on calibrated numbers; the raw bias is shown alongside (the raw model runs about 0.3 low every week, which calibration corrects). The bias tile, the by-position table, the season chart and the *Patterns* warnings use it. Calibration and tuning still learn from the raw columns (`pts_gw`, `error`). **Actual mix** in the fixtures table = 70% team xG + 30% goals, the basis the ratings and *Pred xG* use, so the team comparison is like for like.
- **Tuning** (`tune()`, `maybe_tune()`): when a new GW completes, the extract back-tests alternative settings one at a time (`TUNING_GRID`: `FIXTURE_DAMP`, `XG_WEIGHT`, `RECENT_WEIGHT`, `BLEND`) and stores `data/debrief/tuning.parquet`. Nothing changes automatically: proposals and decisions go in **`LEARNING.md`**.
- `FIXTURE_DAMP` (in `picks.py`, now 0.25) scales how much of a fixture's swing vs the club's usual fixture reaches projections.
- **Our transfer suggestions so far**: every suggestion in the stored plans, predicted vs actual gain per GW since, by predicted-gain band. The evidence for moving the transfer thresholds.

## Realistic transfer gains & the free-transfer plan (`realistic_gain()`, `ft_plan()`)

Picking the best of ~60 noisy projections can overstate the winner ("best of many"), so upgrades on a player who's playing are multiplied by `UPGRADE_SHRINK`; replacements of a player who's out or not starting are taken at face value. Only the projection part is shrunk, not the yellow-card ban cost.
- Review #4 (model v7): calibrated upgrades delivered 0.34–0.59× their projection, so 0.5.
- Sense check (model v8): that over-statement came mainly from the fixture double count. With it fixed, 127 squad upgrades delivered +0.74 vs +0.50 projected and our 29 calibrated suggestions +1.93 vs +1.08, so **`UPGRADE_SHRINK` 1.0** (face value). Refit with live weeks.

Each recommendation's headline number is the **realistic gain per GW** (projected shown in the small print), with a verdict:
- **USE A FREE TRANSFER:** realistic total over the horizon ≥ `FT_VALUE` (1.5 pts, roughly what a week's best upgrade delivered), or any gain when you're at the 5 free-transfer cap (use it or lose it)
- **WORTH A −4 HIT:** realistic total ≥ 4 + 1.5
- **ROLL THE TRANSFER:** otherwise

A **free-transfer plan** above the list allocates your remaining free transfers to the best realistic totals first. Plans store the realistic gain, and the debrief compares it with what happened.

## Shrinkage & calibrated projections (`picks.eb()`, `picks.set_calibration()`, `debrief.fit_calibration()`)

**Empirical-Bayes shrinkage** (`EB_STRENGTH`, `EB_K`): small samples give extreme rates, so each rate is pulled towards a prior: *shrunk = (his total + prior × k) / (his games + k)*. Player per-90 xG and xA (k = 6 × 90 mins) shrink towards his **position's average × his team's attack rating** (`TEAM_PRIOR` 1.0: a midfielder at a strong attack is expected to create more); per-match bonus, saves and def-con rate (k = 6 apps) towards the **position's average**. Team clean-sheet and conceded rates (k = 4 matches) shrink towards the **league average**. Season pts/match (k = 4) shrinks towards his position's average, and recent form (k = 2 GWs) towards his own shrunk season rate. Shown figures and transfer rules keep the actual form/season numbers; the shrunk ones (`pts_trim_eb`, `season_ppg_eb`) feed the projection only. Back-test GW3–14: ranking unchanged (0.133 → 0.129, within noise), average miss 2.58 → 2.44, early season 2.94 → 2.66.

**Calibration**: the model still separates players more than reality does (less since v8: pooled slope ~0.48, was ~0.25), so projections are corrected: **expected = a × chance of playing × fixtures + b × raw**, with a separate line **per position** (fitted on 100+ regular starts, else the pooled line), refitted every run from all stored predictions before the next GW (needs 300+ starts overall and a slope ≥ 0.05, else raw). Current fit (v8, through GW14): GKP 2.75 + 0.27×, DEF 2.25 + 0.45×, MID 2.35 + 0.41×, FWD 2.17 + 0.61× (keepers hardest to separate; forwards best). Per-position beat pooled in 8 of 9 weeks out of sample. Applies everywhere: Picks, Best XI and captain, transfers, ban scenarios, chips.
- Raw values are kept (`xp_raw`, `xp_base_raw`) and **stored predictions are always raw**, so the calibration keeps being learned; each back-tested plan uses only the calibration known before its GW.
- Transfer thresholds are the raw ones × **that position's slope** (`RAW_THRESHOLDS`, `cal_slope()`; the % rule uses the slope-scaled raw projection), so decisions stay consistent while the gains shown are realistic.
- Filters → **Calibrated points** toggle (on by default) shows the fitted lines; off = raw model.
- `debrief.MODEL_VERSION` (now 12): back-tested files from an older version are rebuilt on the next run; live predictions are never overwritten.

## Chip planner (Chips tab; `chip_plan()` / `best_chip_weeks()` in `app/picks.py`)

- **Two chip sets**: first half GW1–19 (must be used by the GW19 deadline), second half GW20–38 (`HALF_SPLIT`). Chips played are read from FPL (`entry/<ID>/history/` → `chips`) when a team ID is imported; others can be ticked (saved in the URL as `chips=`).
- **Expected points per player per GW** = underlying pts/GW (`xp_base`) × that GW's fixture factor (sum of 1.25 − 0.13 × (difficulty − 1) per fixture, difficulty from the team-strength model; confirmed blanks/doubles from FPL; predicted ones weighted by their chance).
- Each GW's **best XI** (1 GK, 3+ DEF, 2+ MID, 1+ FWD) and **bench** from your current 15.
- **Bench Boost** = bench points; **Triple Captain** = best captain's points; **Free Hit** = the larger of your XI's shortfall vs a normal (median) week and how much the **best one-week team your budget can buy beats yours** (XI + captain, shared optimiser `optimise_squad`; worked out for weeks with forecast/confirmed blanks or doubles and a half's last `FH_EXPIRY_GWS` 5 weeks). Played when 2+ of your players are expected to blank (forecasts count by their chance, `blank_exp`) and it's 4+ points (`FH_MIN_BLANKING`, `FH_MIN_SHORTFALL`), otherwise *Hold*, **unless it expires**: within a half's last 5 weeks an unused Free Hit goes to its best remaining week (*use it or lose it*); **Wildcard** = straight away if recommended transfers ≥ free transfers + 2, otherwise the week before your best Bench Boost week.
- **Teams behind each recommendation** (*Show the team · GWx* under each card): Free Hit = the best one-week squad for that GW; Wildcard = the best squad for `WILDCARD_GWS` (5) GWs from that week (`chip_team()` → `chip_squad()`, same optimiser); Bench Boost / Triple Captain = your squad's line-up that week. Each shows expected points vs your usual XI and captain, and for Free Hit / Wildcard the changes by position, cost and bank after.
- **My Squad on a chip week**: when the current GW is a recommended chip week, a *CHIP WEEK* card shows the team; Free Hit / Wildcard have *Load the … team (try it here)*, which loads it as a trial (no free transfers used, no hits; *Revert* restores your squad; a Free Hit offers no *Keep*, since your squad returns the GW after).
- **Forecast doubles** (cup clashes, weighted by their chance) are shown as expected counts (≈1.8) and labelled *provisional until FPL confirms it* in the reasons.
- **One chip per GW**: Wildcard first if a rebuild is due, then Free Hit, Bench Boost, Triple Captain; a clash moves to the next-best week. Each recommendation shows a runner-up. First-half chips still unused trigger an expiry warning.
- Uses your current squad: re-check after transfers.

## Troubleshooting

- **Cup games missing**: check `cup_by_competition` / `cup_errors` in `data/_run_metadata.json` (also under the Cup & European games table). The app reloads whenever a new extract has run.
- **A recent score not showing in form** (e.g. a 0 in the current GW): form uses each player's **last N gameweeks in which their team played**, including the current GW as soon as the match is in the data. It doesn't wait for FPL to mark the whole GW finished (that only happens after every match and bonus is confirmed). New scores appear after the next extract run.
- **New stats or logic missing after a push** (e.g. cards showing –): Streamlit Cloud can keep an old copy of `app/picks.py` in memory. The app reloads it on every run to prevent this; if it still happens, use *Manage app → ⋮ → Reboot app*.

## Roadmap

See [TODO.md](TODO.md).

## Pick score (v1)

Percentiles are measured against **regular starters** (50%+ of minutes) in the same position, so players who barely feature can't make a poor regular look average. Low form (see transfer rules) shows in red in player rows.


Each component is a percentile **within position** (0–1), weighted and scaled to 0–100:

| Component | Weight | Measure |
|---|---|---|
| Form | 35% | robust form: points per GW over the last N club GWs, best and worst dropped (`pts_trim`) |
| xGI | 25% | xGI per 90 over the same window |
| Fixtures | 25% | (fixtures in horizon / horizon) × (6 − avg **relative** difficulty), rewarding doubles and penalising blanks; relative = vs the club's usual, so it isn't team quality again |
| Minutes | 15% | start share: GWs with 60+ mins count 1, 1–59 count ½ |

Players not fully available (status ≠ a, or chance of playing < 75%) have their score halved. Weights live in `app/picks.py` → `WEIGHTS`.

## Run the app locally

```bash
streamlit run app/streamlit_app.py
```
