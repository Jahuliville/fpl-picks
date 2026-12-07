"""My FPL team, per gameweek: picks, points, bank, transfers and chips.

The team ID comes from the FPL_TEAM_ID environment variable (a GitHub Actions secret), so it isn't written
in the repo. FPL only makes a gameweek's picks public after its deadline, so the latest picks are always
the current GW's. Writes data/my_team/{history,picks,transfers,chips}.parquet.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import pandas as pd

log = logging.getLogger("my_team")


def run(get_json, out_dir: Path) -> dict:
    """get_json(path) -> parsed JSON from the FPL API. Returns row counts (empty if no team ID is set)."""
    team_id = os.environ.get("FPL_TEAM_ID", "").strip()
    if not team_id:
        log.info("FPL_TEAM_ID not set: skipping my team")
        return {}
    folder = out_dir / "my_team"
    folder.mkdir(parents=True, exist_ok=True)

    hist = get_json(f"entry/{team_id}/history/")
    history = pd.DataFrame(hist.get("current", [])).rename(columns={"event": "gameweek"})
    chips = pd.DataFrame(hist.get("chips", [])).rename(columns={"event": "gameweek"})

    picks = []
    for gw in history.get("gameweek", pd.Series(dtype=int)).astype(int):
        data = get_json(f"entry/{team_id}/event/{gw}/picks/")
        for p in data.get("picks", []):
            picks.append({"gameweek": gw, "player_id": p["element"], "slot": p["position"],
                          "multiplier": p["multiplier"], "is_captain": p["is_captain"],
                          "is_vice_captain": p["is_vice_captain"], "active_chip": data.get("active_chip")})
    picks = pd.DataFrame(picks)

    transfers = pd.DataFrame(get_json(f"entry/{team_id}/transfers/")).rename(columns={"event": "gameweek"})

    out = {}
    for name, df in {"history": history, "picks": picks, "transfers": transfers, "chips": chips}.items():
        df.to_parquet(folder / f"{name}.parquet", index=False)
        out[f"my_{name}"] = len(df)
    return out
