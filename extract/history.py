"""Daily snapshots of what FPL doesn't keep: player price, status, injury news and transfer counts.

One small file per UTC day, data/history/players/YYYY-MM-DD.parquet (a re-run on the same day overwrites it),
so git stores ~25 KB a day rather than a growing file rewritten every run. Once a month is over, its daily
files are rolled into one data/history/players/YYYY-MM.parquet (compact_snapshots), so the folder holds about
one file per month plus the current month's days. FPL already keeps price per gameweek (player_gw_history)
and the app rebuilds team ratings from results, so neither is stored here.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pandas as pd

SNAPSHOT_COLS = [
    "player_id", "price", "status", "news", "chance_of_playing_next_round", "form", "ep_next",
    "total_points", "transfers_in_event", "transfers_out_event", "cost_change_event",
    "selected_by_percent",   # ownership, so ownership-aware decisions can be back-tested later
]


def snapshot_players(players: pd.DataFrame, out_dir: Path, run_utc: datetime) -> int:
    """Write today's player snapshot; returns the number of rows written."""
    folder = out_dir / "history" / "players"
    folder.mkdir(parents=True, exist_ok=True)
    cols = [c for c in SNAPSHOT_COLS if c in players.columns]
    snap = players[cols].copy()
    snap.insert(0, "snapshot_utc", pd.Timestamp(run_utc).tz_convert("UTC") if pd.Timestamp(run_utc).tzinfo
                else pd.Timestamp(run_utc, tz="UTC"))
    if "cost_change_event" in snap.columns:
        snap["cost_change_event"] = snap["cost_change_event"] / 10  # API is in tenths of £m
    snap.to_parquet(folder / f"{run_utc:%Y-%m-%d}.parquet", index=False)
    return len(snap)


DAILY_FILE = re.compile(r"^(\d{4}-\d{2})-\d{2}\.parquet$")


def compact_snapshots(out_dir: Path, today: datetime) -> dict:
    """Roll each finished month's daily snapshot files into one YYYY-MM.parquet and delete the dailies.
    The current month is left alone. Returns {"months_rolled": n, "daily_files_removed": n}."""
    folder = out_dir / "history" / "players"
    if not folder.exists():
        return {"months_rolled": 0, "daily_files_removed": 0}
    current = f"{today:%Y-%m}"
    by_month: dict[str, list[Path]] = {}
    for f in sorted(folder.glob("*.parquet")):
        m = DAILY_FILE.match(f.name)
        if m and m.group(1) < current:
            by_month.setdefault(m.group(1), []).append(f)
    removed = 0
    for month, files in by_month.items():
        monthly = folder / f"{month}.parquet"
        parts = ([pd.read_parquet(monthly)] if monthly.exists() else []) + [pd.read_parquet(f) for f in files]
        df = pd.concat(parts, ignore_index=True)
        day = pd.to_datetime(df["snapshot_utc"], utc=True).dt.strftime("%Y-%m-%d")   # one snapshot per day: latest wins
        df = (df.assign(_day=day).sort_values("snapshot_utc").drop_duplicates(["_day", "player_id"], keep="last")
              .drop(columns="_day").sort_values(["snapshot_utc", "player_id"]))
        df.to_parquet(monthly, index=False)
        for f in files:
            f.unlink()
            removed += 1
    return {"months_rolled": len(by_month), "daily_files_removed": removed}
