"""Daily snapshots of what FPL doesn't keep: player price, status, injury news and transfer counts.

One small file per UTC day, data/history/players/YYYY-MM-DD.parquet (a re-run on the same day overwrites it),
so git stores ~25 KB a day rather than a growing file rewritten every run. FPL already keeps price per
gameweek (player_gw_history) and the app rebuilds team ratings from results, so neither is stored here.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

SNAPSHOT_COLS = [
    "player_id", "price", "status", "news", "chance_of_playing_next_round", "form", "ep_next",
    "total_points", "transfers_in_event", "transfers_out_event", "cost_change_event",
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
