# FPL Picks

Personal Fantasy Premier League dataset and app for identifying week-by-week player picks.

## Architecture

```
FPL public API ──► GitHub Actions (scheduled) ──► extract/fpl_extract.py ──► data/*.parquet (committed)
                                                                                   │
                                                                                   ▼
                                                                  Streamlit Community Cloud app
```

- **Source:** public FPL API (`https://fantasy.premierleague.com/api/`), no auth required.
- **Extract:** Python script, full refresh each run (overwrite). Current-season history is rebuilt from the API every time, so no snapshotting is needed.
- **Storage:** Parquet files in `data/`, committed to the (private) repo.
- **App:** Streamlit, reads `data/` directly.

## Repo layout

```
fpl-picks/
├── .github/workflows/extract.yml   # daily 05:17 UTC + manual trigger
├── extract/fpl_extract.py          # API → Parquet
├── data/                           # output tables
├── app/streamlit_app.py            # UI: Picks, Player, Fixtures tabs
├── app/picks.py                    # scoring logic (no Streamlit dependency)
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

## Roadmap

1. [x] Extract script → Parquet
2. [x] GitHub repo (private) + Actions workflow on a schedule
3. [x] Streamlit app v1: picks table, player detail, FDR grid
4. [ ] Deploy to Streamlit Community Cloud (private)
5. [ ] Tune pick score; add captaincy view, transfer planner

## Pick score (v1)

Each component is a percentile **within position** (0–1), weighted and scaled to 0–100:

| Component | Weight | Measure |
|---|---|---|
| Form | 35% | points per gameweek over the last N finished GWs |
| xGI | 25% | xGI per 90 over the same window |
| Fixtures | 25% | (fixtures in horizon / horizon) × (6 − avg FDR), rewarding doubles and penalising blanks |
| Minutes | 15% | minutes ÷ (90 × N), capped at 1 |

Players not fully available (status ≠ a, or chance of playing < 75%) have their score halved. Weights live in `app/picks.py` → `WEIGHTS`.

## Run the app locally

```bash
streamlit run app/streamlit_app.py
```
