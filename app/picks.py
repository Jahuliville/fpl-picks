"""Pick logic for the FPL app: recent form, upcoming fixtures and a simple pick score.

Kept free of Streamlit so it can be tested or reused (e.g. in a notebook).
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TABLES = ["players", "teams", "gameweeks", "fixtures", "player_gw_history"]

# Weights for the pick score (each component is a 0-1 percentile within position).
WEIGHTS = {"form": 0.35, "xgi": 0.25, "fixtures": 0.25, "minutes": 0.15}


def load(data_dir: Path = DATA_DIR) -> dict[str, pd.DataFrame]:
    return {t: pd.read_parquet(data_dir / f"{t}.parquet") for t in TABLES}


def load_metadata(data_dir: Path = DATA_DIR) -> dict:
    p = data_dir / "_run_metadata.json"
    return json.loads(p.read_text()) if p.exists() else {}


def gw_context(gameweeks: pd.DataFrame) -> tuple[int, int]:
    """Return (last finished gameweek, next gameweek to pick for)."""
    finished = gameweeks.loc[gameweeks["finished"].astype(bool), "gameweek"]
    last_finished = int(finished.max()) if len(finished) else 0
    nxt = gameweeks.loc[gameweeks["is_next"].astype(bool), "gameweek"]
    next_gw = int(nxt.iloc[0]) if len(nxt) else last_finished + 1
    return last_finished, next_gw


def recent_form(history: pd.DataFrame, last_finished: int, n: int) -> pd.DataFrame:
    """Aggregate the last n finished gameweeks per player."""
    gws = range(last_finished - n + 1, last_finished + 1)
    h = history[history["gameweek"].isin(gws)]
    agg = h.groupby("player_id").agg(
        pts=("total_points", "sum"),
        mins=("minutes", "sum"),
        xgi=("expected_goal_involvements", "sum"),
        apps=("minutes", lambda s: int((s > 0).sum())),
    )
    agg["pts_per_gw"] = agg["pts"] / n
    agg["xgi_per_90"] = (agg["xgi"] / agg["mins"].where(agg["mins"] > 0) * 90).fillna(0)
    agg["minutes_share"] = (agg["mins"] / (90 * n)).clip(upper=1)
    return agg.reset_index()


def team_fixtures_long(fixtures: pd.DataFrame, teams: pd.DataFrame) -> pd.DataFrame:
    """One row per team per fixture, from that team's point of view."""
    short = teams.set_index("team_id")["short_name"]
    f = fixtures.dropna(subset=["gameweek"])
    home = pd.DataFrame({
        "team_id": f["team_h_id"], "gameweek": f["gameweek"].astype(int),
        "opp_id": f["team_a_id"], "venue": "H", "fdr": f["team_h_difficulty"],
        "finished": f["finished"].astype(bool),
    })
    away = pd.DataFrame({
        "team_id": f["team_a_id"], "gameweek": f["gameweek"].astype(int),
        "opp_id": f["team_h_id"], "venue": "A", "fdr": f["team_a_difficulty"],
        "finished": f["finished"].astype(bool),
    })
    long = pd.concat([home, away], ignore_index=True)
    long["opp"] = long["opp_id"].map(short)
    # Convention: home opponent in CAPS, away in lower case
    long["label"] = long.apply(lambda r: r["opp"].upper() if r["venue"] == "H" else r["opp"].lower(), axis=1)
    return long.sort_values(["team_id", "gameweek"])


def upcoming(long: pd.DataFrame, next_gw: int, horizon: int) -> pd.DataFrame:
    """Per team: fixture count, average FDR and a label over the next `horizon` gameweeks."""
    window = long[(long["gameweek"] >= next_gw) & (long["gameweek"] < next_gw + horizon) & ~long["finished"]]
    agg = window.groupby("team_id").agg(
        n_fix=("fdr", "size"),
        avg_fdr=("fdr", "mean"),
        next_fixtures=("label", lambda s: " ".join(s)),
    ).reset_index()
    # Ease: rewards more fixtures (doubles) and lower difficulty; blanks drag it down
    agg["fixture_ease"] = agg["n_fix"] / horizon * (6 - agg["avg_fdr"])
    return agg


def team_fixture_list(long: pd.DataFrame, next_gw: int, horizon: int) -> dict[int, list[tuple[str, float, int]]]:
    """team_id -> [(label, fdr, gameweek), ...] for the next `horizon` gameweeks."""
    window = long[(long["gameweek"] >= next_gw) & (long["gameweek"] < next_gw + horizon) & ~long["finished"]]
    return {
        tid: list(zip(g["label"], g["fdr"], g["gameweek"]))
        for tid, g in window.sort_values("gameweek").groupby("team_id")
    }


def fdr_grid(long: pd.DataFrame, teams: pd.DataFrame, next_gw: int, horizon: int):
    """Team × gameweek grids of labels and FDR (doubles joined with '+', FDR averaged)."""
    window = long[(long["gameweek"] >= next_gw) & (long["gameweek"] < next_gw + horizon)]
    g = window.groupby(["team_id", "gameweek"]).agg(
        label=("label", " + ".join), fdr=("fdr", "mean")
    ).reset_index()
    names = teams.set_index("team_id")["short_name"]
    g["team"] = g["team_id"].map(names)
    cols = list(range(next_gw, next_gw + horizon))
    labels = g.pivot(index="team", columns="gameweek", values="label").reindex(columns=cols).fillna("—")
    fdr = g.pivot(index="team", columns="gameweek", values="fdr").reindex(columns=cols)
    order = fdr.mean(axis=1).sort_values().index  # easiest run first
    return labels.loc[order], fdr.loc[order]


def pick_table(data: dict[str, pd.DataFrame], n: int, horizon: int) -> pd.DataFrame:
    players, teams = data["players"], data["teams"]
    last_finished, next_gw = gw_context(data["gameweeks"])

    form = recent_form(data["player_gw_history"], last_finished, n)
    fx = upcoming(team_fixtures_long(data["fixtures"], teams), next_gw, horizon)

    df = (
        players[[
            "player_id", "web_name", "team_id", "position", "price", "status",
            "chance_of_playing_next_round", "news", "total_points",
        ]]
        .merge(teams[["team_id", "short_name"]].rename(columns={"short_name": "team"}), on="team_id")
        .merge(form, on="player_id", how="left")
        .merge(fx, on="team_id", how="left")
    )
    num = ["pts", "mins", "xgi", "apps", "pts_per_gw", "xgi_per_90", "minutes_share", "n_fix", "fixture_ease"]
    df[num] = df[num].fillna(0)

    chance = df["chance_of_playing_next_round"]
    df["available"] = (df["status"] == "a") & (chance.isna() | (chance >= 75))

    # Percentile within position so GKP/DEF/MID/FWD are scored on their own scale
    by_pos = df.groupby("position")
    comps = {
        "form": by_pos["pts_per_gw"].rank(pct=True),
        "xgi": by_pos["xgi_per_90"].rank(pct=True),
        "fixtures": by_pos["fixture_ease"].rank(pct=True),
        "minutes": by_pos["minutes_share"].rank(pct=True),
    }
    df["score"] = sum(WEIGHTS[k] * v for k, v in comps.items()) * 100
    df.loc[~df["available"], "score"] *= 0.5  # doubtful/injured players sink but stay visible
    df["score"] = df["score"].round(1)

    return df.sort_values("score", ascending=False).reset_index(drop=True)
