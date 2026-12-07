"""
FPL extract: pulls data from the public Fantasy Premier League API and writes Parquet files.

Outputs (data/):
    players.parquet           one row per player (current snapshot)
    teams.parquet             one row per Premier League team
    gameweeks.parquet         one row per gameweek (deadlines, status)
    fixtures.parquet          one row per fixture (season), incl. difficulty ratings
    player_gw_history.parquet one row per player per fixture played this season
    _run_metadata.json        run timestamp, current gameweek, row counts
    history/players/YYYY-MM-DD.parquet  daily player snapshot (price, status, news, transfers): extract/history.py
    csv/...csv.gz             gzipped CSV copy of every parquet file above (readable without pyarrow)

Usage:
    python extract/fpl_extract.py

Also runs extract/cup_extract.py (FA Cup, Carabao Cup, European fixtures from ESPN) and writes
cup_fixtures.parquet and cup_rounds.parquet; if that part fails, the FPL tables are still written.
"""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://fantasy.premierleague.com/api"
OUT_DIR = Path(__file__).resolve().parents[1] / "data"
MAX_WORKERS = 8  # concurrent element-summary calls; keep modest to be polite to the API

POSITIONS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}

log = logging.getLogger("fpl_extract")


# --------------------------------------------------------------------------- HTTP

def make_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=5,
        backoff_factor=1.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=MAX_WORKERS))
    s.headers["User-Agent"] = "Mozilla/5.0 (personal fpl-picks project)"
    return s


def get_json(session: requests.Session, path: str) -> dict | list:
    r = session.get(f"{BASE_URL}/{path}", timeout=30)
    r.raise_for_status()
    return r.json()


# --------------------------------------------------------------------------- helpers

def drop_nested(df: pd.DataFrame) -> pd.DataFrame:
    """Drop columns holding lists/dicts (not Parquet-friendly, not needed here)."""
    nested = [
        c for c in df.columns
        if df[c].map(lambda v: isinstance(v, (list, dict))).any()
    ]
    return df.drop(columns=nested)


def coerce_numeric(df: pd.DataFrame) -> pd.DataFrame:
    """The API returns many numerics as strings (form, xG, ICT...). Convert where lossless."""
    text_cols = [
        c for c in df.columns
        if pd.api.types.is_object_dtype(df[c]) or pd.api.types.is_string_dtype(df[c])
    ]
    for c in text_cols:
        converted = pd.to_numeric(df[c], errors="coerce")
        if converted.notna().sum() == df[c].notna().sum():
            df[c] = converted
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    return coerce_numeric(drop_nested(df))


# --------------------------------------------------------------------------- transforms

def build_players(bootstrap: dict) -> pd.DataFrame:
    df = clean(pd.DataFrame(bootstrap["elements"]))
    df = df.rename(columns={"id": "player_id", "team": "team_id", "element_type": "position_id"})
    df["position"] = df["position_id"].map(POSITIONS)
    df["price"] = df["now_cost"] / 10
    return df


def build_teams(bootstrap: dict) -> pd.DataFrame:
    return clean(pd.DataFrame(bootstrap["teams"])).rename(columns={"id": "team_id"})


def build_gameweeks(bootstrap: dict) -> pd.DataFrame:
    df = clean(pd.DataFrame(bootstrap["events"])).rename(columns={"id": "gameweek"})
    df["deadline_time"] = pd.to_datetime(df["deadline_time"], utc=True)
    return df


def build_fixtures(fixtures: list) -> pd.DataFrame:
    df = clean(pd.DataFrame(fixtures)).rename(
        columns={"id": "fixture_id", "event": "gameweek", "team_h": "team_h_id", "team_a": "team_a_id"}
    )
    df["kickoff_time"] = pd.to_datetime(df["kickoff_time"], utc=True)
    return df


def fetch_player_history(session: requests.Session, player_ids: list[int]) -> pd.DataFrame:
    rows: list[dict] = []
    failed: list[int] = []

    def fetch(pid: int) -> list[dict]:
        return get_json(session, f"element-summary/{pid}/")["history"]

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch, pid): pid for pid in player_ids}
        for i, fut in enumerate(as_completed(futures), 1):
            pid = futures[fut]
            try:
                rows.extend(fut.result())
            except Exception as exc:  # keep going; report at the end
                failed.append(pid)
                log.warning("player %s failed: %s", pid, exc)
            if i % 100 == 0:
                log.info("history: %d/%d players", i, len(player_ids))

    if failed:
        log.warning("%d players failed: %s", len(failed), failed)

    df = clean(pd.DataFrame(rows)).rename(
        columns={
            "element": "player_id",
            "fixture": "fixture_id",
            "opponent_team": "opponent_team_id",
            "round": "gameweek",
            "value": "now_cost",
        }
    )
    df["price"] = df["now_cost"] / 10
    df["kickoff_time"] = pd.to_datetime(df["kickoff_time"], utc=True)
    return df.sort_values(["player_id", "kickoff_time"]).reset_index(drop=True)


# --------------------------------------------------------------------------- main

def write(df: pd.DataFrame, name: str) -> int:
    df.to_parquet(OUT_DIR / f"{name}.parquet", index=False)
    log.info("wrote %-20s %6d rows", name, len(df))
    return len(df)


def export_csv(out_dir: Path = OUT_DIR) -> int:
    """Gzipped CSV copy of every parquet file under data/ (same relative path, under data/csv/), so the data
    can be read without a parquet library. The gzip timestamp is fixed, so unchanged data gives identical
    bytes and git has nothing to commit for that file. Returns the number of files written."""
    csv_dir = out_dir / "csv"
    n = 0
    for f in sorted(out_dir.rglob("*.parquet")):
        if csv_dir in f.parents:
            continue
        dest = csv_dir / f.relative_to(out_dir).with_suffix(".csv.gz")
        dest.parent.mkdir(parents=True, exist_ok=True)
        pd.read_parquet(f).to_csv(dest, index=False, compression={"method": "gzip", "mtime": 0})
        n += 1
    return n


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    started = time.time()
    session = make_session()

    bootstrap = get_json(session, "bootstrap-static/")
    fixtures_raw = get_json(session, "fixtures/")

    players = build_players(bootstrap)
    tables = {
        "players": players,
        "teams": build_teams(bootstrap),
        "gameweeks": build_gameweeks(bootstrap),
        "fixtures": build_fixtures(fixtures_raw),
        "player_gw_history": fetch_player_history(session, players["player_id"].tolist()),
    }
    counts = {name: write(df, name) for name, df in tables.items()}

    # Cup & European fixtures (ESPN). Optional: a failure here never stops the FPL extract.
    try:
        import cup_extract
        counts.update(cup_extract.run(tables["teams"], tables["gameweeks"], OUT_DIR, session))
    except Exception as exc:
        log.warning("cup extract failed (FPL data still written): %s", exc)

    # Daily player snapshot (price, status, news, transfers). Optional, like the cup extract.
    try:
        import history
        counts["player_snapshot"] = history.snapshot_players(players, OUT_DIR, datetime.now(timezone.utc))
    except Exception as exc:
        log.warning("player snapshot failed (FPL data still written): %s", exc)

    # CSV copies of everything (data/csv/...csv.gz). Optional: never stops the extract.
    try:
        counts["csv_files"] = export_csv()
    except Exception as exc:
        log.warning("CSV export failed (parquet data still written): %s", exc)

    current = next((e["id"] for e in bootstrap["events"] if e.get("is_current")), None)
    metadata = {
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "current_gameweek": current,
        "row_counts": counts,
        "duration_s": round(time.time() - started, 1),
    }
    (OUT_DIR / "_run_metadata.json").write_text(json.dumps(metadata, indent=2))
    log.info("done in %.1fs (current GW %s)", metadata["duration_s"], current)


if __name__ == "__main__":
    main()
