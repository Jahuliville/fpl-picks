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
    my_team/*.parquet         my FPL team per GW (picks, points, bank, transfers, chips): extract/my_team.py, needs FPL_TEAM_ID
    predictions/              predicted points per player and fixture, and my plan, per GW (live + back-test): app/debrief.py
    player_history_past       past PL seasons per player (FPL history_past): GW1 prior for the AI Squad
    rivals/history            public season history of benchmark managers (my_team.RIVAL_IDS)
    ai_squad/gw_XX.json       AI Squad: the app's own advice followed from GW1 with £100m (app/ai_squad.py)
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


def fetch_player_history(session: requests.Session, player_ids: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(this season match by match, past Premier League seasons per player) from element-summary."""
    rows: list[dict] = []
    past: list[dict] = []
    failed: list[int] = []

    def fetch(pid: int) -> dict:
        return get_json(session, f"element-summary/{pid}/")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch, pid): pid for pid in player_ids}
        for i, fut in enumerate(as_completed(futures), 1):
            pid = futures[fut]
            try:
                js = fut.result()
                rows.extend(js["history"])
                past.extend({**r, "player_id": pid} for r in js.get("history_past", []))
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
    return df.sort_values(["player_id", "kickoff_time"]).reset_index(drop=True), clean_past(past)


def clean_past(past: list[dict]) -> pd.DataFrame:
    """Past Premier League seasons per current player (FPL's history_past): known before GW1, so a fair prior."""
    p = pd.DataFrame(past)
    if p.empty:
        return pd.DataFrame(columns=["player_id", "season_name", "total_points", "minutes", "starts"])
    for c in p.columns:
        if c not in ("season_name", "player_id"):
            p[c] = pd.to_numeric(p[c], errors="coerce")
    return p.sort_values(["player_id", "season_name"]).reset_index(drop=True)


# --------------------------------------------------------------------------- main

def write(df: pd.DataFrame, name: str) -> int:
    df.to_parquet(OUT_DIR / f"{name}.parquet", index=False)
    log.info("wrote %-20s %6d rows", name, len(df))
    return len(df)


# Tables whose CSV copy is refreshed at most once per UTC day: players changes on every run (transfer
# counts), and its ~100 KB CSV would otherwise add to git history four times a day. The parquet (what the
# app reads) is always current.
CSV_DAILY_ONLY = {"players.parquet"}


def export_csv(out_dir: Path = OUT_DIR, today: str | None = None) -> dict:
    """Gzipped CSV copy of every parquet file under data/ (same relative path, under data/csv/), so the data
    can be read without a parquet library.

    Housekeeping: the gzip timestamp is fixed, so unchanged data gives identical bytes and git commits
    nothing for that file; CSV_DAILY_ONLY tables are refreshed once a day (tracked in data/csv/_exported.json);
    a CSV whose parquet no longer exists (e.g. daily snapshots rolled into a month) is deleted.
    Returns {"csv_written": n, "csv_skipped": n, "csv_removed": n}."""
    csv_dir = out_dir / "csv"
    csv_dir.mkdir(parents=True, exist_ok=True)
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    log_path = csv_dir / "_exported.json"
    exported = json.loads(log_path.read_text()) if log_path.exists() else {}
    wanted, written, skipped = set(), 0, 0
    for f in sorted(out_dir.rglob("*.parquet")):
        if csv_dir in f.parents:
            continue
        rel = f.relative_to(out_dir).as_posix()
        dest = csv_dir / f.relative_to(out_dir).with_suffix(".csv.gz")
        wanted.add(dest)
        if rel in CSV_DAILY_ONLY and dest.exists() and exported.get(rel) == today:
            skipped += 1
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        pd.read_parquet(f).to_csv(dest, index=False, compression={"method": "gzip", "mtime": 0})
        exported[rel] = today
        written += 1
    removed = 0
    for old in csv_dir.rglob("*.csv.gz"):
        if old not in wanted:
            old.unlink()
            removed += 1
    log_path.write_text(json.dumps(dict(sorted(exported.items())), indent=2))
    return {"csv_written": written, "csv_skipped": skipped, "csv_removed": removed}


def write_predictions(tables: dict) -> dict:
    """Live predictions for the next GW (rewritten each run until its deadline) and a back-test for every
    past GW that has none (debrief.py in app/)."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
    import debrief
    import picks
    data = dict(tables)
    for t in picks.OPTIONAL_TABLES:
        f = OUT_DIR / f"{t}.parquet"
        data[t] = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    my = debrief.load_my_team(OUT_DIR)
    folder = OUT_DIR / "predictions"
    _, next_gw = picks.gw_context(data["gameweeks"])
    out = {}
    try:   # back-test first, so a first run's live calibration can learn from it
        out["predictions_backtest_gws"] = debrief.backtest(data, folder, my)
        log.info("back-test wrote GWs %s", out["predictions_backtest_gws"])
    except Exception:
        log.exception("back-test failed")
    # each stage on its own, so one failure doesn't block the others; full trace in the log
    try:
        ids, bank = debrief.squad_before(my, next_gw)
        log.info("my squad for GW%s: %s players, bank %s", next_gw, len(ids or []), bank)
        cal = debrief.fit_calibration(debrief.load_predictions(folder)["players"], data["player_gw_history"], next_gw)
        log.info("calibration for GW%s: %s", next_gw, cal)
        debrief.write_predictions(debrief.predict(data, next_gw, ids, bank, source="live", calibration=cal), folder)
        out["predictions_live_gw"] = next_gw
    except Exception:
        log.exception("live predictions failed")
    try:
        out["tuned_through_gw"] = debrief.maybe_tune(data, OUT_DIR / "debrief")
    except Exception:
        log.exception("tuning failed")
    try:   # AI Squad: the app following its own advice from GW1 with £100m (after predictions: uses their calibration)
        import ai_squad
        out["ai_squad_gws"] = ai_squad.run(data, OUT_DIR / "ai_squad", folder)
        log.info("AI squad wrote GWs %s", out["ai_squad_gws"])
    except Exception:
        log.exception("AI squad failed")
    return out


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
    }
    tables["player_gw_history"], tables["player_history_past"] = fetch_player_history(session, players["player_id"].tolist())
    counts = {name: write(df, name) for name, df in tables.items()}

    # Cup & European fixtures (ESPN). Optional: a failure here never stops the FPL extract.
    try:
        import cup_extract
        counts.update(cup_extract.run(tables["teams"], tables["gameweeks"], OUT_DIR, session))
    except Exception as exc:
        log.warning("cup extract failed (FPL data still written): %s", exc)

    # My team (FPL_TEAM_ID secret), then predictions for the next GW (frozen once its deadline passes) and a
    # back-test for any past GW without predictions. Optional: never stops the extract.
    try:
        import my_team
        counts.update(my_team.run(lambda path: get_json(session, path), OUT_DIR))
        counts.update(my_team.run_rivals(lambda path: get_json(session, path), OUT_DIR))
    except Exception:
        log.exception("my team fetch failed (FPL data still written)")
    try:
        counts.update(write_predictions(tables))
    except Exception:
        log.exception("predictions failed (FPL data still written)")

    # Daily player snapshot (price, status, news, transfers), then roll finished months into one file.
    # Optional, like the cup extract.
    try:
        import history
        now = datetime.now(timezone.utc)
        counts["player_snapshot"] = history.snapshot_players(players, OUT_DIR, now)
        counts.update(history.compact_snapshots(OUT_DIR, now))
    except Exception as exc:
        log.warning("player snapshot failed (FPL data still written): %s", exc)

    # CSV copies of everything (data/csv/...csv.gz). Optional: never stops the extract.
    try:
        counts.update(export_csv())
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
