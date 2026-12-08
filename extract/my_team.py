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

# Public FPL team IDs to benchmark against (AI Squad tab): 54837 = overall #1 after GW14 of 2026/27.
RIVAL_IDS = [54837]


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


def run_rivals(get_json, out_dir: Path, ids: list[int] | None = None) -> dict:
    """Season history (points per GW, total, rank, hits) and chips of benchmark managers: public data only."""
    ids = RIVAL_IDS if ids is None else ids
    hist, chips = [], []
    for rid in ids:
        try:
            js = get_json(f"entry/{rid}/history/")
        except Exception as exc:
            log.warning("rival %s failed: %s", rid, exc)
            continue
        hist += [{**r, "rival_id": rid} for r in js.get("current", [])]
        chips += [{**c, "rival_id": rid} for c in js.get("chips", [])]
    if not hist:
        return {}
    folder = out_dir / "rivals"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(hist).rename(columns={"event": "gameweek"}).to_parquet(folder / "history.parquet", index=False)
    pd.DataFrame(chips).rename(columns={"event": "gameweek"}).to_parquet(folder / "chips.parquet", index=False)
    return {"rival_history": len(hist)}

