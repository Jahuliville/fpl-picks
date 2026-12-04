"""Pick logic for the FPL app: recent form, upcoming fixtures and a simple pick score.

Kept free of Streamlit so it can be tested or reused (e.g. in a notebook).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TABLES = ["players", "teams", "gameweeks", "fixtures", "player_gw_history"]

# Weights for the pick score (each component is a 0-1 percentile within position).
REGULAR_MINUTES = 0.5  # percentiles are measured against players with at least this minutes share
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


# Per-player counting stats: API column -> short name. Season totals come from `players`
# (same column names); last-N sums from history as l_<short>. Missing columns are skipped.
RECENT_STATS = {
    "goals_scored": "goals", "assists": "assists", "bonus": "bonus",
    "defensive_contribution": "defcon", "clean_sheets": "cs", "saves": "saves", "goals_conceded": "gc",
}


def recent_form(history: pd.DataFrame, last_finished: int, n: int) -> pd.DataFrame:
    """Aggregate the last n finished gameweeks per player."""
    gws = range(last_finished - n + 1, last_finished + 1)
    h = history[history["gameweek"].isin(gws)]
    extra = {f"l_{short}": (col, "sum") for col, short in RECENT_STATS.items() if col in h.columns}
    agg = h.groupby("player_id").agg(
        pts=("total_points", "sum"),
        mins=("minutes", "sum"),
        xgi=("expected_goal_involvements", "sum"),
        apps=("minutes", lambda s: int((s > 0).sum())),
        **extra,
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
    # Home: opponent in CAPS + (H); away: lower case + (A)
    long["label"] = long.apply(
        lambda r: f"{r['opp'].upper()} (H)" if r["venue"] == "H" else f"{r['opp'].lower()} (A)", axis=1
    )
    return long.sort_values(["team_id", "gameweek"])


def upcoming(long: pd.DataFrame, next_gw: int, horizon: int) -> pd.DataFrame:
    """Per team: fixture count, average FDR and a label over the next `horizon` gameweeks."""
    window = long[(long["gameweek"] >= next_gw) & (long["gameweek"] < next_gw + horizon) & ~long["finished"]]
    agg = window.groupby("team_id").agg(
        n_fix=("fdr", "size"),
        avg_fdr=("fdr", "mean"),
        next_fixtures=("label", lambda s: ", ".join(s)),
    ).reset_index()
    # Ease: rewards more fixtures (doubles) and lower difficulty; blanks drag it down
    agg["fixture_ease"] = agg["n_fix"] / horizon * (6 - agg["avg_fdr"])
    return agg


def team_fixture_list(long: pd.DataFrame, next_gw: int, horizon: int) -> dict[int, list[tuple[str, float, int, int]]]:
    """team_id -> [(label, fdr, gameweek, opp_id), ...] for the next `horizon` gameweeks."""
    window = long[(long["gameweek"] >= next_gw) & (long["gameweek"] < next_gw + horizon) & ~long["finished"]]
    return {
        tid: list(zip(g["label"], g["fdr"], g["gameweek"], g["opp_id"]))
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


def standings(fixtures: pd.DataFrame, teams: pd.DataFrame) -> pd.DataFrame:
    """Premier League table computed from finished fixtures (the API's own table fields are unreliable)."""
    f = fixtures[fixtures["finished"].astype(bool)].dropna(subset=["team_h_score", "team_a_score"])
    home = pd.DataFrame({"team_id": f["team_h_id"], "gf": f["team_h_score"], "ga": f["team_a_score"], "kickoff": f["kickoff_time"]})
    away = pd.DataFrame({"team_id": f["team_a_id"], "gf": f["team_a_score"], "ga": f["team_h_score"], "kickoff": f["kickoff_time"]})
    r = pd.concat([home, away], ignore_index=True)
    r["res"] = "L"
    r.loc[r["gf"] > r["ga"], "res"] = "W"
    r.loc[r["gf"] == r["ga"], "res"] = "D"

    agg = r.groupby("team_id").agg(
        P=("res", "size"),
        W=("res", lambda s: int((s == "W").sum())),
        D=("res", lambda s: int((s == "D").sum())),
        L=("res", lambda s: int((s == "L").sum())),
        GF=("gf", "sum"),
        GA=("ga", "sum"),
    )
    form = r.sort_values("kickoff").groupby("team_id")["res"].apply(lambda s: "".join(s.tail(5)))

    t = teams[["team_id", "short_name", "name"]].merge(agg, on="team_id", how="left")
    num = ["P", "W", "D", "L", "GF", "GA"]
    t[num] = t[num].fillna(0).astype(int)
    t["GD"] = t["GF"] - t["GA"]
    t["Pts"] = 3 * t["W"] + t["D"]
    t["form"] = t["team_id"].map(form).fillna("")
    t = t.sort_values(["Pts", "GD", "GF", "name"], ascending=[False, False, False, True]).reset_index(drop=True)
    t.insert(0, "pos", range(1, len(t) + 1))
    return t


# --------------------------------------------------------------------------- squad

SQUAD_SLOTS = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
MAX_PER_TEAM = 3

# Transfer logic thresholds (percentiles are within position, 0-1)
SELL = {"form_pct": 0.35, "form_ppg": 3.0, "fixtures_pct": 0.30, "minutes": 0.60}
BUY = {"form_pct": 0.70, "xgi_pct": 0.70, "fixtures_pct": 0.70, "minutes": 0.85}
MIN_GAIN = 10.0        # replacement must beat the outgoing player's score by this much
MIN_BUY_REASONS = 2    # replacement needs at least this many positive reasons
MAX_SUGGESTIONS = None  # no cap: every player with a reason to sell and a qualifying replacement is shown
BENCH_FODDER_PRICE = 4.5  # players at or below this are treated as deliberate bench picks
STATUS_TEXT = {"d": "Doubtful", "i": "Injured", "s": "Suspended", "u": "Unavailable", "n": "Not in squad"}


def squad_issues(squad: pd.DataFrame) -> list[str]:
    """Squad rule breaches (rows from pick_table). Budget is handled via the bank, not here."""
    issues = []
    for pos, need in SQUAD_SLOTS.items():
        have = int((squad["position"] == pos).sum())
        if have != need:
            issues.append(f"{pos}: {have}/{need} selected")
    counts = squad["team"].value_counts()
    for team, c in counts[counts > MAX_PER_TEAM].items():
        issues.append(f"{team}: {c} players (max {MAX_PER_TEAM} per club)")
    return issues


def is_poor_form(p) -> bool:
    return p.pct_form < SELL["form_pct"] or p.pts_per_gw < SELL["form_ppg"]


def _top_pct(pct: float) -> int:
    return max(1, round((1 - pct) * 100))


def _first_fixtures(p, k: int = 3) -> str:
    raw = p.next_fixtures if isinstance(p.next_fixtures, str) else ""
    fx = [f for f in raw.split(", ") if f]
    return ", ".join(fx[:k])


def sell_reasons(p, n: int, horizon: int, bench: bool = False) -> list[str]:
    """Why a squad player is worth moving on. Empty list = keep.

    bench=True (backup keeper or a cheap bench pick): only availability counts, since low minutes
    and modest returns are expected there.
    """
    r = []
    if not p.available:
        status = STATUS_TEXT.get(p.status, "Flagged")
        news = p.news if isinstance(p.news, str) and p.news else ""
        r.append(status + (f": {news}" if news else ""))
    if bench:
        return r
    if p.minutes_share < SELL["minutes"]:
        r.append(f"only {p.minutes_share:.0%} of available minutes over the last {n} GWs")
    if is_poor_form(p):
        r.append(f"poor form: {p.pts_per_gw:.1f} pts/GW over the last {n} "
                 f"(bottom {max(1, round(p.pct_form * 100))}% of regular {p.position}s)")
    if p.n_fix == 0:
        r.append(f"no fixtures in the next {horizon} GWs")
    elif p.pct_fixtures < SELL["fixtures_pct"]:
        blank = f", {horizon - int(p.n_fix)} blank" if p.n_fix < horizon else ""
        r.append(f"tough run: avg FDR {p.avg_fdr:.1f} over the next {horizon}{blank} ({_first_fixtures(p)})")
    return r


def buy_reasons(p, n: int, horizon: int) -> list[str]:
    """Positive case for bringing a player in."""
    r = []
    if p.pct_form >= BUY["form_pct"]:
        r.append(f"in form: {p.pts_per_gw:.1f} pts/GW over the last {n} (top {_top_pct(p.pct_form)}% of regular {p.position}s)")
    if p.pct_xgi >= BUY["xgi_pct"] and p.position != "GKP":
        r.append(f"threat: {p.xgi_per_90:.2f} xGI/90 (top {_top_pct(p.pct_xgi)}%)")
    if p.pct_fixtures >= BUY["fixtures_pct"] and p.n_fix > 0:
        extra = f", includes a double" if p.n_fix > horizon else ""
        r.append(f"good run: avg FDR {p.avg_fdr:.1f} over the next {horizon}{extra} ({_first_fixtures(p)})")
    if p.minutes_share >= BUY["minutes"]:
        r.append(f"nailed: {p.minutes_share:.0%} of minutes")
    return r


def transfer_suggestions(
    table: pd.DataFrame, squad_ids: list[int], bank: float, n: int, horizon: int, min_minutes: float = 0.5
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reasoned single transfers.

    Only squad players with a reason to sell are considered. A replacement must be the same position,
    available, affordable from the bank (in price - out price <= bank), keep max 3 per club, beat the
    outgoing score by MIN_GAIN and have at least MIN_BUY_REASONS positive reasons.

    Returns (suggestions, flagged): flagged = players with sell reasons but no qualifying replacement.
    """
    squad = table[table["player_id"].isin(squad_ids)]
    club_counts = squad["team_id"].value_counts()
    pool = table[
        ~table["player_id"].isin(squad_ids)
        & table["available"]
        & (table["minutes_share"] >= max(min_minutes, SELL["minutes"]))
    ]

    gks = squad[squad["position"] == "GKP"].sort_values(["minutes_share", "score"], ascending=False)
    backup_gk = set(gks["player_id"].iloc[1:])
    bench_ids = backup_gk | set(squad.loc[(squad["position"] != "GKP") & (squad["price"] <= BENCH_FODDER_PRICE), "player_id"])

    # 1) For each player with a reason to sell, rank qualifying replacements.
    plans, flagged = [], []
    for out in squad.itertuples():
        why_sell = sell_reasons(out, n, horizon, bench=out.player_id in bench_ids)
        if not why_sell:
            continue
        c = pool[(pool["position"] == out.position) & (pool["price"] - out.price <= bank + 1e-9)]
        same_club = (c["team_id"] == out.team_id).astype(int)
        c = c[c["team_id"].map(club_counts).fillna(0) - same_club < MAX_PER_TEAM]
        c = c[c["score"] >= out.score + MIN_GAIN].sort_values(["score", "price"], ascending=[False, True])

        # Among the 10 highest scorers, prefer the most positives (e.g. form AND fixtures), then score.
        # When selling for poor form, the replacement must be in clearly better form.
        options = []
        for rank, cand in enumerate(c.head(10).itertuples()):
            if is_poor_form(out) and cand.pts_per_gw < out.pts_per_gw + 1.5:
                continue
            why_buy = buy_reasons(cand, n, horizon)
            if len(why_buy) >= MIN_BUY_REASONS:
                options.append((len(why_buy), -rank, cand, why_buy))
        options.sort(key=lambda o: (o[0], o[1]), reverse=True)
        if not options:
            flagged.append({"out_id": out.player_id, "out_name": out.web_name, "out_team": out.team,
                            "position": out.position, "sell_reason": "; ".join(why_sell)})
            continue
        urgency = (25 if not out.available else 0) + (options[0][2].score - out.score)
        plans.append((urgency, out, why_sell, options))

    # 2) Most urgent first; each replacement is used once (next best option otherwise).
    rows, used = [], set()
    for urgency, out, why_sell, options in sorted(plans, key=lambda x: x[0], reverse=True):
        pick = next(((cand, why_buy) for _, _, cand, why_buy in options if cand.player_id not in used), None)
        if pick is None or (MAX_SUGGESTIONS and len(rows) >= MAX_SUGGESTIONS):
            flagged.append({"out_id": out.player_id, "out_name": out.web_name, "out_team": out.team,
                            "position": out.position, "sell_reason": "; ".join(why_sell)})
            continue
        i, why_buy = pick
        used.add(i.player_id)
        gain = i.score - out.score
        rows.append({
            "position": out.position,
            "out_id": out.player_id, "out_name": out.web_name, "out_team": out.team,
            "out_team_id": out.team_id, "out_price": out.price, "out_score": out.score,
            "in_id": i.player_id, "in_name": i.web_name, "in_team": i.team,
            "in_team_id": i.team_id, "in_price": i.price, "in_score": i.score,
            "gain": round(gain, 1),
            "cost_change": round(i.price - out.price, 1),
            "bank_after": round(bank - (i.price - out.price), 1),
            "sell_reason": "; ".join(why_sell),
            "buy_reason": "; ".join(why_buy),
            "priority": urgency,
        })

    cols = ["position", "out_id", "out_name", "out_team", "out_team_id", "out_price", "out_score",
            "in_id", "in_name", "in_team", "in_team_id", "in_price", "in_score", "gain", "cost_change",
            "bank_after", "sell_reason", "buy_reason", "priority"]
    sugg = pd.DataFrame(rows, columns=cols).reset_index(drop=True)
    return sugg, pd.DataFrame(flagged, columns=["out_id", "out_name", "out_team", "position", "sell_reason"])


# --------------------------------------------------------------------------- availability & recent points

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
RETURN_DATE = re.compile(r"(?:expected back|until|return(?:ing)? on)\s+(\d{1,2})\s+([A-Za-z]{3})", re.IGNORECASE)


def _return_date(news: str, base: pd.Timestamp) -> pd.Timestamp | None:
    """Parse 'Expected back 20 Dec' / 'Suspended until 3 Jan' into a date on/after `base`."""
    m = RETURN_DATE.search(news or "")
    if not m or m.group(2).lower() not in MONTHS:
        return None
    day, month = int(m.group(1)), MONTHS[m.group(2).lower()]
    try:
        d = pd.Timestamp(year=base.year, month=month, day=day, tz="UTC")
    except ValueError:
        return None
    if d < base - pd.Timedelta(days=14):  # e.g. news in Dec saying "back 5 Jan"
        d = d.replace(year=base.year + 1)
    return d


def availability(p, gameweeks: pd.DataFrame, next_gw: int, now: pd.Timestamp | None = None) -> dict:
    """FPL-style flag for a player row: {'flag': 'red'|'yellow'|None, 'tooltip': str}.

    Red: injured, suspended, unavailable or 0% chance. Yellow: doubtful (25/50/75% chance).
    The tooltip has the news, chance of playing, games likely missed and the expected return GW when
    the news gives a date.
    """
    now = now or pd.Timestamp.now(tz="UTC")
    status = getattr(p, "status", "a")
    chance = getattr(p, "chance_of_playing_next_round", None)
    chance = None if chance is None or pd.isna(chance) else int(chance)
    news = getattr(p, "news", "") or ""
    news = news if isinstance(news, str) else ""

    if status in ("i", "s", "u", "n") or chance == 0:
        flag = "red"
    elif status == "d" or (chance is not None and chance < 100):
        flag = "yellow"
    else:
        return {"flag": None, "tooltip": ""}

    parts = [STATUS_TEXT.get(status, "Flagged")]
    if news:
        parts.append(news)
    if chance is not None:
        parts.append(f"{chance}% chance of playing next round")

    added = getattr(p, "news_added", None)
    base = pd.Timestamp(added) if added is not None and not pd.isna(added) else now
    base = base.tz_localize("UTC") if base.tzinfo is None else base
    back = _return_date(news, base)
    if back is not None:
        dl = gameweeks.dropna(subset=["deadline_time"])
        later = dl[pd.to_datetime(dl["deadline_time"], utc=True) >= back]
        if len(later):
            back_gw = int(later["gameweek"].min())
            missed = max(0, back_gw - next_gw)
            parts.append(
                f"expected back GW{back_gw} ({back:%d %b})"
                + (f", likely misses {missed} GW{'s' if missed != 1 else ''}" if missed else ", should be fit for next GW")
            )
        else:
            parts.append(f"expected back {back:%d %b} (after the final GW)")
    elif flag == "red":
        parts.append("return date unknown")
    return {"flag": flag, "tooltip": " · ".join(parts)}


def recent_points(history: pd.DataFrame, last_finished: int, n: int) -> dict[int, list[tuple[int, int | None]]]:
    """player_id -> [(gameweek, points or None if no fixture/not yet at club), ...] for the last n finished GWs."""
    gws = list(range(max(1, last_finished - n + 1), last_finished + 1))
    h = history[history["gameweek"].isin(gws)].groupby(["player_id", "gameweek"])["total_points"].sum()
    out: dict[int, list] = {}
    for (pid, gw), pts in h.items():
        out.setdefault(pid, {})[gw] = int(pts)
    return {pid: [(gw, d.get(gw)) for gw in gws] for pid, d in out.items()}


def pct_vs_regulars(df: pd.DataFrame, col: str) -> pd.Series:
    """Share of regular starters in the same position with a value <= this one (0-1)."""
    out = pd.Series(0.0, index=df.index)
    regular = df["minutes_share"] >= REGULAR_MINUTES
    for _, g in df.groupby("position"):
        ref = np.sort(g.loc[regular.loc[g.index], col].to_numpy(dtype=float))
        if len(ref) == 0:
            out.loc[g.index] = g[col].rank(pct=True)
        else:
            out.loc[g.index] = np.searchsorted(ref, g[col].to_numpy(dtype=float), side="right") / len(ref)
    return out.clip(0, 1)


def pick_table(data: dict[str, pd.DataFrame], n: int, horizon: int) -> pd.DataFrame:
    players, teams = data["players"], data["teams"]
    last_finished, next_gw = gw_context(data["gameweeks"])

    form = recent_form(data["player_gw_history"], last_finished, n)
    fx = upcoming(team_fixtures_long(data["fixtures"], teams), next_gw, horizon)

    df = (
        players[[
            c for c in [
                "player_id", "web_name", "team_id", "position", "price", "status",
                "chance_of_playing_next_round", "news", "news_added", "form", "total_points",
                *RECENT_STATS.keys(),
            ] if c in players.columns
        ]]
        .merge(teams[["team_id", "short_name"]].rename(columns={"short_name": "team"}), on="team_id")
        .merge(form, on="player_id", how="left")
        .merge(fx, on="team_id", how="left")
    )
    num = ["pts", "mins", "xgi", "apps", "pts_per_gw", "xgi_per_90", "minutes_share", "n_fix", "fixture_ease"]
    num += [c for c in df.columns if c.startswith("l_")]
    df[num] = df[num].fillna(0)

    chance = df["chance_of_playing_next_round"]
    df["available"] = (df["status"] == "a") & (chance.isna() | (chance >= 75))

    # Percentile within position so GKP/DEF/MID/FWD are scored on their own scale
    # Percentile within position, measured against REGULAR starters only. Ranking against every
    # player lets non-playing squad fillers (0 pts) make a poor regular look average.
    comps = {
        "form": pct_vs_regulars(df, "pts_per_gw"),
        "xgi": pct_vs_regulars(df, "xgi_per_90"),
        "fixtures": pct_vs_regulars(df, "fixture_ease"),
        "minutes": pct_vs_regulars(df, "minutes_share"),
    }
    for k, v in comps.items():
        df[f"pct_{k}"] = v  # kept for transfer reasoning
    df["score"] = sum(WEIGHTS[k] * v for k, v in comps.items()) * 100
    df.loc[~df["available"], "score"] *= 0.5  # doubtful/injured players sink but stay visible
    df["score"] = df["score"].round(1)

    return df.sort_values("score", ascending=False).reset_index(drop=True)
