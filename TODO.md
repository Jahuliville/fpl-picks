# To-do

Maintained alongside the code. Newest decisions at the top of each section.

## Done

- [x] **Home/away labels**: fixtures show `CHE (H)` (home, caps) and `che (A)` (away, lower case) everywhere: dots, grids, full table. *(2026-12-04)*
- [x] **Premier League table**: calculated from finished fixtures (P W D L GD Pts, last-5 form). Shown next to the fixture grid; league position is shown beside each team in the grids and in fixture tooltips. *(2026-12-04)*
- [x] **My Squad tab**: pick 15 (2 GKP / 5 DEF / 5 MID / 3 FWD), budget (default £100.0m), max 3 per club. Shows squad value, bank and rule breaches. The squad is saved in the page URL, so bookmark it. *(2026-12-04)*
- [x] **Transfer suggestions**: single-transfer upgrades for each position. Each one keeps the squad within budget and the club limit, uses only available players above the Filters minutes setting, and is ranked by score gain (score includes fixtures over the chosen horizon). *(2026-12-04)*
- [x] Scout Report design (theme + custom CSS/HTML). *(2026-12-03)*
- [x] Password gate for public deployment. *(2026-12-03)*
- [x] Streamlit app v1: Picks, Player, Fixtures tabs. *(2026-12-03)*
- [x] Daily GitHub Actions extract → Parquet in `data/`. *(2026-12-03)*

## To check (after deploy)

- [ ] My Squad: squad survives a page refresh via the bookmarked URL.
- [ ] Transfer suggestions look sensible against your real squad.
- [ ] League table matches the official table (it's calculated, not fetched).

## Next ideas

- [ ] Import squad from FPL team ID (`entry/{id}/event/{gw}/picks/`) instead of picking by hand; also pulls real bank and selling prices.
- [ ] Use selling prices (FPL only refunds half of any price rise) for exact budget checks.
- [ ] Two-transfer planner, including −4 point hits.
- [ ] Fixture-only ranking option (ignore form) for long-term planning.
- [ ] Captaincy view.
- [ ] Tune score weights (`WEIGHTS` in `app/picks.py`).
- [ ] Your key metrics: *to be added*.
