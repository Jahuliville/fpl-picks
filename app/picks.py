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


OPTIONAL_TABLES = ["cup_fixtures", "cup_rounds"]  # from extract/cup_extract.py; may be missing


def load(data_dir: Path = DATA_DIR) -> dict[str, pd.DataFrame]:
    data = {t: pd.read_parquet(data_dir / f"{t}.parquet") for t in TABLES}
    for t in OPTIONAL_TABLES:
        f = data_dir / f"{t}.parquet"
        data[t] = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    return data


def load_snapshots(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """All daily player snapshots (data/history/players/*.parquet), oldest first; empty if none yet."""
    files = sorted((data_dir / "history" / "players").glob("*.parquet"))
    if not files:
        return pd.DataFrame()
    snaps = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    snaps["snapshot_utc"] = pd.to_datetime(snaps["snapshot_utc"], utc=True)
    return snaps.sort_values(["player_id", "snapshot_utc"]).reset_index(drop=True)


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


RETURN_PTS = 5  # a GW with this many points counts as a "return" (consistency measure)


def _trimmed_mean(v) -> float:
    v = sorted(float(x) for x in v)
    return float(np.mean(v[1:-1])) if len(v) >= 4 else (float(np.mean(v)) if v else 0.0)


def last_played_gw(history: pd.DataFrame) -> int:
    """Latest gameweek with any played fixture in the history (can be the current, unfinished GW)."""
    return int(history["gameweek"].max()) if len(history) else 0


def recent_window(history: pd.DataFrame, last_gw: int, n: int) -> pd.DataFrame:
    """History rows for each player's last n gameweeks in which their team actually played.

    FPL only marks a gameweek "finished" once every match and the bonus are confirmed, so a fixed
    window of finished GWs can miss games already played (e.g. a 0 in the current GW). History rows
    exist only for played fixtures, so this window includes them as soon as they're in the data,
    and skips blanks or GWs a team hasn't played yet.
    """
    h = history[history["gameweek"] <= last_gw]
    gws = h[["player_id", "gameweek"]].drop_duplicates()
    gws = gws.assign(rank=gws.groupby("player_id")["gameweek"].rank(method="first", ascending=False))
    return h.merge(gws[gws["rank"] <= n][["player_id", "gameweek"]], on=["player_id", "gameweek"])


def recent_form(history: pd.DataFrame, last_gw: int, n: int) -> pd.DataFrame:
    """Aggregate each player's last n played gameweeks (see recent_window)."""
    h = recent_window(history, last_gw, n)
    extra = {f"l_{short}": (col, "sum") for col, short in RECENT_STATS.items() if col in h.columns}
    agg = h.groupby("player_id").agg(
        pts=("total_points", "sum"),
        mins=("minutes", "sum"),
        xgi=("expected_goal_involvements", "sum"),
        apps=("minutes", lambda s: int((s > 0).sum())),
        gws=("gameweek", "nunique"),
        **extra,
    )
    agg["pts_per_gw"] = agg["pts"] / agg["gws"]
    # Robust form: drop the single best and worst GW so one haul (or one blank) can't dominate
    gw_pts = h.groupby(["player_id", "gameweek"])["total_points"].sum()
    agg["pts_trim"] = gw_pts.groupby(level=0).apply(_trimmed_mean)
    # the same, over the GWs he actually played (for projections, which apply the chance of playing separately)
    gw_m = h.groupby(["player_id", "gameweek"])["minutes"].sum()
    app_pts = gw_pts[gw_m > 0]
    agg["pts_trim_app"] = app_pts.groupby(level=0).apply(_trimmed_mean).reindex(agg.index)
    agg["gws_app"] = app_pts.groupby(level=0).size().reindex(agg.index).fillna(0)
    agg["returns"] = gw_pts.groupby(level=0).apply(lambda v: int((v >= RETURN_PTS).sum()))
    agg["xgi_per_90"] = (agg["xgi"] / agg["mins"].where(agg["mins"] > 0) * 90).fillna(0)
    # Likelihood of playing = how often he starts: a GW with 60+ mins counts fully (full appearance
    # points, so a 70-minute regular is 100%), 1-59 mins counts half. Raw minutes are kept in `mins`.
    gw_min = h.groupby(["player_id", "gameweek"])["minutes"].sum()
    played = gw_min.groupby(level=0).apply(lambda m: float((m >= 60).sum() + 0.5 * ((m > 0) & (m < 60)).sum()))
    agg["minutes_share"] = (played / agg["gws"]).clip(upper=1)
    # Per match (doubles counted separately): the 60-minute line decides clean-sheet points (GKP/DEF/MID)
    # and the 2nd appearance point. p60 = share of his club's matches in the window he played 60+.
    mins = pd.to_numeric(h["minutes"], errors="coerce").fillna(0)
    started = (pd.to_numeric(h["starts"], errors="coerce").fillna(0) > 0) if "starts" in h.columns else mins >= 60
    m = pd.DataFrame({"player_id": h["player_id"], "mins": mins, "started": started})
    g = m.groupby("player_id")
    agg["matches"] = g.size()
    agg["starts_n"] = g["started"].sum()
    agg["p60"] = g["mins"].apply(lambda x: float((x >= 60).mean()))
    agg["early_off"] = m[m["started"] & (m["mins"] < 60)].groupby("player_id").size().reindex(agg.index).fillna(0)
    agg["start_mins"] = m[m["started"]].groupby("player_id")["mins"].mean().reindex(agg.index)
    return agg.reset_index()


def early_sub_games(history: pd.DataFrame, player_id: int, last_gw: int, n: int) -> list[tuple[int, int]]:
    """(GW, minutes) for each start in his last n played GWs where he went off before 60."""
    h = recent_window(history[history["player_id"] == player_id], last_gw, n)
    if h.empty:
        return []
    mins = pd.to_numeric(h["minutes"], errors="coerce").fillna(0)
    started = (pd.to_numeric(h["starts"], errors="coerce").fillna(0) > 0) if "starts" in h.columns else mins >= 60
    e = h[started & (mins < 60)]
    return [(int(r.gameweek), int(r.minutes)) for r in e.sort_values("gameweek").itertuples()]


# --------------------------------------------------------------------------- team strength model

# Team ratings from this season's results (FPL fixtures): attack and defence, home and away, recent
# matches weighted more, small samples shrunk towards the team's overall rating (and that towards 1).
RECENT_MATCHES = 6      # a team's last N league matches ...
RECENT_WEIGHT = 2.0     # ... count this many times as much as older ones
SHRINK_VENUE = 3.0      # matches' worth of pull from venue rating towards the team's overall rating
MDR_STEP = 0.9         # expected goal difference per difficulty step (1 easy .. 5 hard, 3 = even)
SHRINK_OVERALL = 2.0    # matches' worth of pull from the overall rating towards league average (1.0)
# How much of each position's points depend on team attack vs clean sheets vs neither (appearance etc.)
POS_MIX = {"GKP": {"att": 0.0, "cs": 0.7, "flat": 0.3}, "DEF": {"att": 0.3, "cs": 0.5, "flat": 0.2},
           "MID": {"att": 0.6, "cs": 0.1, "flat": 0.3}, "FWD": {"att": 0.75, "cs": 0.0, "flat": 0.25}}


def played_fixtures(fixtures: pd.DataFrame) -> pd.DataFrame:
    """Fixtures with a result: finished, or provisionally finished (full time, bonus not yet confirmed)."""
    done = fixtures["finished"].fillna(False).astype(bool)
    if "finished_provisional" in fixtures.columns:
        done |= fixtures["finished_provisional"].fillna(False).astype(bool)
    return fixtures[done].dropna(subset=["team_h_score", "team_a_score"]).copy()


def result_log(fixtures: pd.DataFrame, teams: pd.DataFrame, n: int) -> dict[int, list[tuple[str, str]]]:
    """Per team, last n results oldest first as (W/D/L, tooltip), e.g. ('W', 'GW14 · W 2–1 vs ARS (H) · 6 Dec')."""
    r = _match_records(fixtures)
    short = teams.set_index("team_id")["short_name"]
    out = {}
    for tid, g in r.groupby("team_id"):
        items = []
        for x in g.sort_values("kickoff").tail(n).itertuples():
            res = "W" if x.pts == 3 else "D" if x.pts == 1 else "L"
            opp = str(short.get(x.opp_id, "?"))
            gw = f"GW{int(x.gameweek)} · " if pd.notna(x.gameweek) else ""
            items.append((res, f"{gw}{res} {int(x.gf)}–{int(x.ga)} vs {opp.upper() if x.venue == 'H' else opp.lower()} "
                               f"({x.venue}) · {x.kickoff:%a %d %b}"))
        out[tid] = items
    return out


XG_WEIGHT = 0.7   # ratings use this share of expected goals and the rest actual goals (xG predicts better)
# Fixture factor (sense check 2026-12-08): vs the fixtures the team has already played ("team"), not the league-average
# fixture ("league"), which counted a club's own strength a second time (it is already in its players' rates).
FIXTURE_REF = "team"
REF_K = 4.0   # matches' worth of pull from the played-fixtures reference towards the club's season average
FIXTURE_DAMP = 0.25   # how much of the fixture swing (vs an average fixture) reaches points projections


def with_team_xg(fixtures: pd.DataFrame, history: pd.DataFrame | None) -> pd.DataFrame:
    """Add team_h_xg / team_a_xg per played fixture: the sum of each side's players' expected goals
    (player_gw_history). Fixtures without player data keep NaN and fall back to actual goals."""
    f = fixtures.copy()
    need = {"fixture_id", "was_home", "expected_goals"}
    if history is None or history.empty or not need <= set(history.columns) or "fixture_id" not in f.columns:
        return f
    side = history["was_home"].astype(bool).map({True: "team_h_xg", False: "team_a_xg"})
    xg = history.assign(side=side).groupby(["fixture_id", "side"])["expected_goals"].sum().unstack()
    return f.drop(columns=[c for c in ("team_h_xg", "team_a_xg") if c in f.columns]).merge(
        xg.reindex(columns=["team_h_xg", "team_a_xg"]), left_on="fixture_id", right_index=True, how="left")


def _match_records(fixtures: pd.DataFrame) -> pd.DataFrame:
    """One row per team per played match. gf/ga = actual goals (results, form); gf_m/ga_m = what the
    ratings use: XG_WEIGHT x team xG + the rest actual goals (just goals where xG is missing)."""
    f = played_fixtures(fixtures)
    f["kickoff_time"] = pd.to_datetime(f["kickoff_time"], utc=True)
    hx = f["team_h_xg"] if "team_h_xg" in f.columns else pd.Series(np.nan, index=f.index)
    ax = f["team_a_xg"] if "team_a_xg" in f.columns else pd.Series(np.nan, index=f.index)
    blend = lambda goals, xg: (XG_WEIGHT * xg + (1 - XG_WEIGHT) * goals).fillna(goals)
    hm, am = blend(f["team_h_score"], hx), blend(f["team_a_score"], ax)
    home = pd.DataFrame({"team_id": f["team_h_id"], "opp_id": f["team_a_id"], "venue": "H", "gf": f["team_h_score"],
                         "ga": f["team_a_score"], "gf_m": hm, "ga_m": am, "kickoff": f["kickoff_time"], "gameweek": f["gameweek"],
                         "fixture_id": f["fixture_id"] if "fixture_id" in f.columns else np.nan})
    away = pd.DataFrame({"team_id": f["team_a_id"], "opp_id": f["team_h_id"], "venue": "A", "gf": f["team_a_score"],
                         "ga": f["team_h_score"], "gf_m": am, "ga_m": hm, "kickoff": f["kickoff_time"], "gameweek": f["gameweek"],
                         "fixture_id": f["fixture_id"] if "fixture_id" in f.columns else np.nan})
    r = pd.concat([home, away], ignore_index=True).sort_values("kickoff")
    r["recent_rank"] = r.groupby("team_id")["kickoff"].rank(ascending=False, method="first")
    r["w"] = np.where(r["recent_rank"] <= RECENT_MATCHES, RECENT_WEIGHT, 1.0)
    r["pts"] = np.select([r["gf"] > r["ga"], r["gf"] == r["ga"]], [3, 1], 0)
    return r


def next_derby(long: pd.DataFrame, next_gw: int) -> dict[int, str]:
    """team_id -> e.g. 'Merseyside derby: eve (A), GW15' when the team's next-GW fixture is a derby."""
    if "derby" not in long.columns:
        return {}
    w = long[(long["gameweek"] == next_gw) & ~long["finished"] & (long["derby"] != "")]
    return {r.team_id: f"{r.derby}: {r.label}, GW{next_gw}" for r in w.itertuples()}


def team_strength(fixtures: pd.DataFrame, teams: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Per team: attack/defence ratings (overall, home, away; 1.0 = league average) and recent form.

    attack  = weighted goals scored / league average for that venue
    defence = weighted goals conceded / league average for that venue (lower = better)
    "Goals" = XG_WEIGHT x team expected goals + the rest actual goals, when the fixtures carry team xG
    (with_team_xg); actual goals otherwise. Form (W/D/L, PPG) always uses real results.
    Returns (ratings, league averages {"home": goals per home side, "away": per away side}).
    """
    r = _match_records(fixtures)
    if r.empty:
        rat = teams[["team_id"]].assign(att=1.0, defn=1.0, att_H=1.0, att_A=1.0, def_H=1.0, def_A=1.0,
                                        form_ppg=np.nan, form="", played=0)
        return rat, {"home": 1.5, "away": 1.2}
    mu = {"H": r.loc[r["venue"] == "H", "gf_m"].mean(), "A": r.loc[r["venue"] == "A", "gf_m"].mean()}
    r["gf_n"] = r["gf_m"] / r["venue"].map(mu)                              # scored vs average for that venue
    r["ga_n"] = r["ga_m"] / r["venue"].map({"H": mu["A"], "A": mu["H"]})    # conceded vs average for that venue

    def wmean(g, col):
        return (g[col] * g["w"]).sum(), g["w"].sum()

    rows = []
    for tid in teams["team_id"]:
        g = r[r["team_id"] == tid]
        out = {"team_id": tid, "played": len(g)}
        for col, name in (("gf_n", "att"), ("ga_n", "def")):
            tot, w = wmean(g, col)
            overall = (tot + SHRINK_OVERALL * 1.0) / (w + SHRINK_OVERALL)
            out["att" if name == "att" else "defn"] = overall
            for v in ("H", "A"):
                gv = g[g["venue"] == v]
                tv, wv = wmean(gv, col)
                out[f"{name}_{v}"] = (tv + SHRINK_VENUE * overall) / (wv + SHRINK_VENUE)
        last = g.sort_values("kickoff").tail(RECENT_MATCHES)
        out["form_ppg"] = last["pts"].mean() if len(last) else np.nan
        out["form"] = "".join("W" if p == 3 else "D" if p == 1 else "L" for p in last["pts"])
        rows.append(out)
    return pd.DataFrame(rows), {"home": mu["H"], "away": mu["A"]}


# Local derbies: form and quality count for less, so expected goals are pulled towards an even game
# (which also shrinks home advantage). Matched on normalised full club names, so promoted clubs work too;
# a pair only applies when both clubs are in the league. (club, club, intensity 0-1, name)
DERBY_PULL = 0.30   # at intensity 1.0, close 30% of the expected-goal gap between the sides
DERBY_CARDS = 1.3   # rough uplift in bookings in derbies (shown in the tag, not in points)
DERBIES = [
    ("arsenal", "tottenham hotspur", 1.0, "North London derby"),
    ("liverpool", "everton", 1.0, "Merseyside derby"),
    ("manchester city", "manchester united", 1.0, "Manchester derby"),
    ("newcastle united", "sunderland", 1.0, "Tyne–Wear derby"),
    ("aston villa", "birmingham city", 1.0, "Second City derby"),
    ("wolverhampton wanderers", "west bromwich albion", 1.0, "Black Country derby"),
    ("ipswich town", "norwich city", 1.0, "East Anglian derby"),
    ("sheffield united", "sheffield wednesday", 1.0, "Steel City derby"),
    ("liverpool", "manchester united", 0.8, "North-West derby"),
    ("leeds united", "manchester united", 0.8, "Roses rivalry"),
    ("brighton and hove albion", "crystal palace", 0.8, "M23 derby"),
    ("nottingham forest", "derby county", 0.8, "East Midlands derby"),
    ("nottingham forest", "leicester city", 0.6, "East Midlands derby"),
    ("chelsea", "tottenham hotspur", 0.6, "London derby"),
    ("arsenal", "chelsea", 0.6, "London derby"),
    ("west ham united", "tottenham hotspur", 0.6, "London derby"),
    ("west ham united", "chelsea", 0.6, "London derby"),
    ("crystal palace", "millwall", 0.6, "South London derby"),
    ("southampton", "afc bournemouth", 0.6, "South Coast derby"),
    ("aston villa", "wolverhampton wanderers", 0.5, "West Midlands derby"),
    ("chelsea", "fulham", 0.5, "West London derby"),
    ("brentford", "fulham", 0.5, "West London derby"),
    ("newcastle united", "middlesbrough", 0.5, "Tees–Tyne derby"),
    ("sunderland", "middlesbrough", 0.5, "Tees–Wear derby"),
    ("burnley", "blackburn rovers", 1.0, "East Lancashire derby"),
    ("coventry city", "aston villa", 0.5, "Coventry–Villa derby"),
    ("hull city", "leeds united", 0.5, "Yorkshire derby"),
]
_NAME_ALIASES = {
    "man city": "manchester city", "man utd": "manchester united", "spurs": "tottenham hotspur", "tottenham": "tottenham hotspur",
    "nott'm forest": "nottingham forest", "nottm forest": "nottingham forest", "wolves": "wolverhampton wanderers",
    "newcastle": "newcastle united", "brighton": "brighton and hove albion", "west ham": "west ham united",
    "bournemouth": "afc bournemouth", "leeds": "leeds united", "ipswich": "ipswich town", "leicester": "leicester city",
    "norwich": "norwich city", "sheffield utd": "sheffield united", "sheffield wed": "sheffield wednesday",
    "west brom": "west bromwich albion", "derby": "derby county", "birmingham": "birmingham city",
    "boro": "middlesbrough", "blackburn": "blackburn rovers", "coventry": "coventry city", "hull": "hull city",
}


def _club_key(name: str) -> str:
    n = re.sub(r"[^a-z' ]+", " ", str(name).lower().replace("&", "and"))
    n = re.sub(r"\b(fc|afc)\b", "", n)
    n = re.sub(r"\s+", " ", n).strip()
    n = _NAME_ALIASES.get(n, n)
    return "afc bournemouth" if n == "bournemouth" else n


def derby_pairs(teams: pd.DataFrame) -> dict[frozenset, tuple[float, str]]:
    """{frozenset({team_id, team_id}): (intensity, name)} for derbies between clubs in this season's league."""
    col = "name" if "name" in teams.columns else "short_name"
    ids = {_club_key(r[col]): r["team_id"] for _, r in teams.iterrows()}
    out = {}
    for a, b, w, name in DERBIES:
        if a in ids and b in ids:
            out[frozenset((ids[a], ids[b]))] = (w, name)
    return out


def strength_history(fixtures: pd.DataFrame, teams: pd.DataFrame) -> pd.DataFrame:
    """Team ratings as they stood after each finished gameweek, rebuilt from results (nothing stored).
    Columns: gameweek, team_id, att, defn, overall (= att / defn; 1.0 = average), form_ppg."""
    played = played_fixtures(fixtures)
    if played.empty:
        return pd.DataFrame(columns=["gameweek", "team_id", "att", "defn", "overall", "form_ppg"])
    out = []
    for gw in sorted(played["gameweek"].dropna().unique().astype(int)):
        f = fixtures[fixtures["gameweek"] <= gw]
        rat, _ = team_strength(f, teams)
        out.append(rat[["team_id", "att", "defn", "form_ppg"]].assign(gameweek=gw))
    h = pd.concat(out, ignore_index=True)
    h["overall"] = h["att"] / h["defn"]
    return h


def strength_trend(hist: pd.DataFrame, gws_back: int = 3) -> pd.DataFrame:
    """Per team: overall rating now vs `gws_back` gameweeks earlier (change, and the GW compared with)."""
    if hist.empty:
        return pd.DataFrame(columns=["team_id", "overall_now", "overall_then", "change", "since_gw"])
    last = hist["gameweek"].max()
    then_gw = max(hist["gameweek"].min(), last - gws_back)
    now = hist[hist["gameweek"] == last].set_index("team_id")["overall"]
    then = hist[hist["gameweek"] == then_gw].set_index("team_id")["overall"]
    t = pd.DataFrame({"overall_now": now, "overall_then": then}).reset_index()
    t["change"] = t["overall_now"] - t["overall_then"]
    t["since_gw"] = then_gw
    return t


def price_history(player_id: int, snaps: pd.DataFrame, gw_hist: pd.DataFrame) -> pd.DataFrame:
    """Price over time for one player: per-GW prices from FPL (player_gw_history, at kickoff), plus a point
    per day from the daily snapshots where they exist. Columns: when (UTC), price, source."""
    parts = []
    g = gw_hist[gw_hist["player_id"] == player_id] if len(gw_hist) else gw_hist
    if len(g) and {"price", "kickoff_time"} <= set(g.columns):
        parts.append(pd.DataFrame({"when": pd.to_datetime(g["kickoff_time"], utc=True), "price": g["price"], "source": "GW"}))
    s_ = snaps[snaps["player_id"] == player_id] if len(snaps) else snaps
    if len(s_):
        parts.append(pd.DataFrame({"when": s_["snapshot_utc"], "price": s_["price"], "source": "daily"}))
    if not parts:
        return pd.DataFrame(columns=["when", "price", "source"])
    return pd.concat(parts, ignore_index=True).sort_values("when").drop_duplicates("when", keep="last").reset_index(drop=True)


def news_timeline(player_id: int, snaps: pd.DataFrame) -> pd.DataFrame:
    """Days a player's status or news changed (from daily snapshots): when, status, chance, news."""
    s_ = snaps[snaps["player_id"] == player_id] if len(snaps) else snaps
    if s_.empty or "news" not in s_.columns:
        return pd.DataFrame(columns=["when", "status", "chance", "news"])
    s_ = s_.assign(news=s_["news"].fillna(""), status=s_.get("status", pd.Series("", index=s_.index)).fillna(""))
    key = s_["status"] + "|" + s_["news"]
    changed = s_[key != key.shift()]
    chance = changed["chance_of_playing_next_round"] if "chance_of_playing_next_round" in changed else np.nan
    return pd.DataFrame({"when": changed["snapshot_utc"], "status": changed["status"], "chance": chance,
                         "news": changed["news"]}).reset_index(drop=True)


def _poisson_pmf(lmbda: float, kmax: int = 10) -> np.ndarray:
    k = np.arange(kmax + 1)
    from math import factorial
    return np.exp(-lmbda) * lmbda ** k / np.array([factorial(int(i)) for i in k])


# --------------------------------------------------------------------------- weakened / strengthened opponents
# A club missing key attackers creates fewer chances; one getting a key attacker back creates more. Team ratings
# already reflect absences during the matches they're built from, so each player's importance is his share of the
# club's attacking output in those same matches, with the same recency weights: an absence the ratings have already
# seen costs (almost) nothing more. Only the OPPONENTS' numbers change (their goals against, clean-sheet chance, win
# chance, difficulty): the club's own remaining attackers keep their projections, because the replacement covers
# part of the loss and their own rates are unchanged. Defence isn't adjusted (no measurable effect in the data).
ABSENCE_ON = True
ABSENCE_CARRY = 0.45      # share of the missing (or returning) attacking output that changes the club's expected goals
ABSENCE_MIN = 0.15        # only when the net change is at least this share of the club's attack (smaller ones were noise)
# Evidence (point-in-time GW7-14, regulars who didn't play as the absence): clubs missing 15%+ of their attack made
# 14% less xG than the model expected; with ABSENCE_MIN 0.15 and carry 0.45 team-xG error fell (MSE 0.682 -> 0.670);
# applying it to every small absence didn't help (0.681). Returns: none qualified (a short absence is still mostly
# inside the ratings' matches), kept so a long-term returner is counted, and only ever as a gain.
ABSENCE_FADE_GWS = 3      # an out player with no return date fades out over this many GWs after the next one
ABSENCE_CLIP = (-0.6, 0.4)  # bounds on the net change in a club's attacking output
RETURN_MISSED = 2         # a "return": missed the club's last this-many matches ...
RETURN_MIN_PART = 0.6     # ... after playing at least this share of its matches before that


def team_absences(data: dict, next_gw: int, absent_override: dict | None = None,
                  not_returning: set | None = None) -> pd.DataFrame:
    """Per club and upcoming GW: attacking-output multiplier for its opponents' sake (`att_mult`) and a note.
    absent_override {player_id: chance he misses next_gw} replaces FPL flags, and not_returning lists players the
    return rule must skip (evaluation only). Point-in-time data (debrief.as_of) has no injury flags, so without an
    override nothing is adjusted there (a player still injured would otherwise look like a return)."""
    cols = ["team_id", "gameweek", "att_mult", "absence_note"]
    if data.get("as_of_gw") is not None and absent_override is None:
        return pd.DataFrame(columns=cols)
    h, players, fixtures = data.get("player_gw_history"), data.get("players"), data.get("fixtures")
    if (not ABSENCE_ON or h is None or h.empty or players is None or fixtures is None
            or not {"expected_goals", "expected_assists", "minutes"} <= set(h.columns)
            or not {"team_h_score", "team_a_score", "kickoff_time"} <= set(fixtures.columns)):
        return pd.DataFrame(columns=cols)
    pl = players.set_index("player_id")
    h = h.copy()
    h["team_id"] = h["player_id"].map(pl["team_id"])
    h = h.dropna(subset=["team_id"])
    h["team_id"] = h["team_id"].astype(int)
    out_ = pd.to_numeric(h["expected_goals"], errors="coerce").fillna(0) + pd.to_numeric(h["expected_assists"], errors="coerce").fillna(0)
    # first-choice penalty taker: his penalties pass to the next taker, so they aren't part of what's lost
    pen1 = pl["penalties_order"].eq(1) if "penalties_order" in pl.columns else pd.Series(False, index=pl.index)
    pen = h["player_id"].map(pen1).fillna(False).astype(bool)
    mins = pd.to_numeric(h["minutes"], errors="coerce").fillna(0)
    out_ = (out_ - pen * PEN_RATE * PEN_XG * (mins.clip(0, 90) / 90)).clip(lower=0)
    h["out"], h["played"] = out_, (mins > 0).astype(float)
    # each club's finished matches with the ratings' recency weights
    rec = _match_records(fixtures)
    if rec.empty:
        return pd.DataFrame(columns=cols)
    rec = rec.dropna(subset=["fixture_id"]) if "fixture_id" in rec.columns else rec
    w = rec.set_index(["team_id", "fixture_id"])["w"] if "fixture_id" in rec.columns else None
    if w is None:
        return pd.DataFrame(columns=cols)
    h = h[h.set_index(["team_id", "fixture_id"]).index.isin(w.index)]
    h["w"] = w.reindex(pd.MultiIndex.from_arrays([h["team_id"], h["fixture_id"]])).to_numpy()
    team_w = rec.groupby("team_id")["w"].sum()
    team_out = (h["out"] * h["w"]).groupby(h["team_id"]).sum() / team_w            # club output per match
    g = h.groupby("player_id")
    tid = g["team_id"].first()
    contrib = (h["out"] * h["w"]).groupby(h["player_id"]).sum() / tid.map(team_w)    # his output per club match
    w_played = (h["played"] * h["w"]).groupby(h["player_id"]).sum()
    rate = (h["out"] * h["w"]).groupby(h["player_id"]).sum() / w_played.where(w_played > 0)   # per match he plays
    # last RETURN_MISSED club matches: did he play any? and his participation before them
    rec_rank = rec.set_index(["team_id", "fixture_id"])["recent_rank"]
    h["rank"] = rec_rank.reindex(pd.MultiIndex.from_arrays([h["team_id"], h["fixture_id"]])).to_numpy()
    recent_played = h[h["rank"] <= RETURN_MISSED].groupby("player_id")["played"].sum()
    before = h[h["rank"] > RETURN_MISSED]
    n_before = rec[rec["recent_rank"] > RETURN_MISSED].groupby("team_id").size()
    part_before = before.groupby("player_id")["played"].sum() / tid.map(n_before)
    status = pl["status"].astype(str) if "status" in pl.columns else pd.Series("a", index=pl.index)
    chance = pd.to_numeric(pl.get("chance_of_playing_next_round"), errors="coerce") if "chance_of_playing_next_round" in pl.columns \
        else pd.Series(np.nan, index=pl.index)
    news = pl["news"] if "news" in pl.columns else pd.Series("", index=pl.index)
    kick = fixtures.dropna(subset=["gameweek"]).groupby("gameweek")["kickoff_time"].min()
    kick = pd.to_datetime(kick, utc=True, errors="coerce")
    gws = [int(x) for x in sorted(fixtures["gameweek"].dropna().unique()) if int(x) >= next_gw]
    rows = {}
    for pid in contrib.index:
        t_, c = int(tid[pid]), float(contrib[pid])
        if c <= 0 or pid not in pl.index:
            continue
        if absent_override is not None:
            miss_next = float(absent_override.get(pid, 0.0)); out_for = None
        else:
            st_, ch = status.get(pid, "a"), chance.get(pid)
            miss_next = 0.0 if st_ == "a" and (pd.isna(ch) or ch >= 100) else 1 - (0.0 if pd.isna(ch) else ch / 100)
            out_for = _return_date(str(news.get(pid, "") or ""), pd.Timestamp.now(tz="UTC")) if miss_next >= 1 else None
        returning = (miss_next == 0 and pid not in (not_returning or ()) and recent_played.get(pid, 0) == 0
                     and part_before.get(pid, 0) >= RETURN_MIN_PART and pd.notna(rate.get(pid)))
        for gw in gws:
            if miss_next > 0:
                if gw == next_gw:
                    a = miss_next
                elif miss_next < 1:
                    a = 0.0                      # a doubtful flag is about the next GW only
                elif out_for is not None:
                    a = 1.0 if pd.notna(kick.get(gw)) and kick[gw] < out_for else 0.0
                else:
                    a = max(0.0, 1 - (gw - next_gw) / ABSENCE_FADE_GWS)
                delta = -c * a
            elif returning:
                delta = max(0.0, float(rate[pid]) * part_before[pid] * RETURN_FACTOR - c)
            else:
                continue
            if abs(delta) < 1e-6:
                continue
            rows.setdefault((t_, gw), []).append((pl.at[pid, "web_name"] if "web_name" in pl.columns else str(pid), delta))
    res = []
    for (t_, gw), items in rows.items():
        base = float(team_out.get(t_, np.nan))
        if not base or np.isnan(base):
            continue
        m = float(np.clip(sum(d for _, d in items) / base, *ABSENCE_CLIP))
        if abs(m) < ABSENCE_MIN:
            continue
        lost = [n for n, d in sorted(items, key=lambda x: x[1]) if d < 0][:4]
        back = [n for n, d in sorted(items, key=lambda x: -x[1]) if d > 0][:3]
        note = ("missing " + ", ".join(lost) if lost else "") + ("; " if lost and back else "") + ("back: " + ", ".join(back) if back else "")
        res.append({"team_id": t_, "gameweek": gw, "att_mult": round(1 + ABSENCE_CARRY * m, 3),
                    "absence_note": f"{note} (attack {ABSENCE_CARRY * m:+.0%})"})
    return pd.DataFrame(res, columns=cols)


def fixture_model(long: pd.DataFrame, ratings: pd.DataFrame, mu: dict, derbies: dict | None = None,
                  absence: pd.DataFrame | None = None) -> pd.DataFrame:
    """Add expected goals for/against, clean-sheet and win chance, and a model difficulty (1-5) per
    team-fixture. `fdr` becomes the model difficulty; FPL's own rating is kept as `fpl_fdr`.
    absence (team_absences): an upcoming opponent missing (or getting back) key attackers changes this side's goals
    against, clean-sheet and win chance and difficulty; references stay on the unadjusted values, and this side's
    own expected goals (its attackers' projections) are left alone."""
    rt = ratings.set_index("team_id")
    out = long.copy()
    xf, xa = [], []
    for r in out.itertuples():
        me, opp = r.team_id, r.opp_id
        if me not in rt.index or opp not in rt.index:
            xf.append(np.nan); xa.append(np.nan); continue
        if r.venue == "H":
            xf.append(mu["home"] * rt.at[me, "att_H"] * rt.at[opp, "def_A"])
            xa.append(mu["away"] * rt.at[opp, "att_A"] * rt.at[me, "def_H"])
        else:
            xf.append(mu["away"] * rt.at[me, "att_A"] * rt.at[opp, "def_H"])
            xa.append(mu["home"] * rt.at[opp, "att_H"] * rt.at[me, "def_A"])
    xf, xa = np.array(xf, dtype=float), np.array(xa, dtype=float)
    xf_raw, xa_raw = xf.copy(), xa.copy()
    # derbies: pull both sides' expected goals towards the average of the two (total unchanged)
    derbies = derbies or {}
    d = [derbies.get(frozenset((a, b))) for a, b in zip(out["team_id"], out["opp_id"])]
    out["derby"] = [x[1] if x else "" for x in d]
    pull = np.array([DERBY_PULL * x[0] if x else 0.0 for x in d])
    mid = (xf + xa) / 2
    xf, xa = xf + (mid - xf) * pull, xa + (mid - xa) * pull
    out["xg_for"], out["xg_against"] = np.round(xf, 2), np.round(xa, 2)
    out["cs_prob"] = np.exp(-out["xg_against"]).round(3)
    wins = []
    for a, b in zip(out["xg_for"], out["xg_against"]):
        if pd.isna(a) or pd.isna(b):
            wins.append(np.nan); continue
        pa, pb = _poisson_pmf(a), _poisson_pmf(b)
        wins.append(float(np.tril(np.outer(pa, pb), -1).sum()))
    out["win_prob"] = np.round(wins, 3)
    # model difficulty: expected goal difference -> 1 (easy) .. 5 (hard), MDR_STEP goals per step
    gd = out["xg_for"] - out["xg_against"]
    out["fpl_fdr"] = out["fdr"]
    out["fdr"] = (3 - (gd / MDR_STEP)).clip(1, 5).round(1).fillna(out["fpl_fdr"])
    # difficulty vs the team's usual (opponent and venue only): what "a tough run" means for sell reasons,
    # transfer comparisons and the Picks fixtures score; `fdr` above also carries the team's own strength
    done = out["finished"].astype(bool) if "finished" in out.columns else pd.Series(False, index=out.index)
    n_d = done.groupby(out["team_id"]).transform("sum").astype(float)
    gd_ref = ((gd.where(done).groupby(out["team_id"]).transform("mean").fillna(0) * n_d
               + gd.groupby(out["team_id"]).transform("mean") * REF_K) / (n_d + REF_K))
    out["rel_fdr"] = (3 - ((gd - gd_ref) / MDR_STEP)).clip(1, 5).round(1).fillna(out["fpl_fdr"])
    # factors vs the average fixture (1.0 = average attacking / clean-sheet prospects)
    # FIXTURE_DAMP shrinks the swing towards an average fixture (1.0 = full model, 0.5 = half the swing)
    if FIXTURE_REF == "team":
        # vs the fixtures this team has already played: a player's rates were earned against those, so only the
        # change of opponent and venue should move his projection (his own team's strength is already in them)
        # early season the played fixtures are few (1 game = a noisy reference), so the reference is shrunk towards
        # the club's whole-season fixture average by REF_K matches' worth
        done = out["finished"].astype(bool) if "finished" in out.columns else pd.Series(False, index=out.index)
        g = out["team_id"]
        n_done = done.groupby(g).transform("sum").astype(float)

        def ref(col):
            played = out[col].where(done).groupby(g).transform("mean").fillna(0)
            season = out[col].groupby(g).transform("mean")
            return (played * n_done + season * REF_K) / (n_done + REF_K)
        ref_f, ref_c = ref("xg_for"), ref("cs_prob")
    else:
        ref_f, ref_c = out["xg_for"].mean(), out["cs_prob"].mean()
    out["att_f"] = (1 + FIXTURE_DAMP * (out["xg_for"] / ref_f - 1)).round(3)
    out["cs_f"] = (1 + FIXTURE_DAMP * (out["cs_prob"] / ref_c - 1)).round(3)
    out["opp_att_mult"], out["opp_absence"] = 1.0, ""
    if absence is not None and len(absence):
        key = absence.set_index(["team_id", "gameweek"])
        idx = pd.MultiIndex.from_arrays([out["opp_id"], out["gameweek"]])
        mult = key["att_mult"].reindex(idx).to_numpy(dtype=float)
        note = key["absence_note"].reindex(idx).to_numpy(dtype=object)
        live = ~done.to_numpy() & ~np.isnan(mult)
        if live.any():
            # the opponent's attack before the derby pull, then the derby pull as above; this side's xg_for unchanged
            xa_adj = xa_raw * np.where(live, mult, 1.0)
            mid_adj = (xf_raw + xa_adj) / 2
            xa2 = np.round(xa_adj + (mid_adj - xa_adj) * pull, 2)
            out.loc[live, "xg_against"] = xa2[live]
            out.loc[live, "opp_att_mult"] = mult[live]
            out.loc[live, "opp_absence"] = note[live]
            out.loc[live, "cs_prob"] = np.exp(-out.loc[live, "xg_against"]).round(3)
            out.loc[live, "win_prob"] = [
                round(float(np.tril(np.outer(_poisson_pmf(a), _poisson_pmf(b)), -1).sum()), 3)
                for a, b in zip(out.loc[live, "xg_for"], out.loc[live, "xg_against"])]
            gd2 = out["xg_for"] - out["xg_against"]
            out.loc[live, "fdr"] = (3 - (gd2[live] / MDR_STEP)).clip(1, 5).round(1)
            out.loc[live, "rel_fdr"] = (3 - ((gd2[live] - gd_ref[live]) / MDR_STEP)).clip(1, 5).round(1)
            rc = ref_c[live] if hasattr(ref_c, "__getitem__") and not np.isscalar(ref_c) else ref_c
            out.loc[live, "cs_f"] = (1 + FIXTURE_DAMP * (out.loc[live, "cs_prob"] / rc - 1)).round(3)
    return out


def fixtures_long(data: dict, next_gw: int | None = None) -> pd.DataFrame:
    """The fixture table every view uses: team xG, ratings, derbies and weakened/strengthened opponents."""
    if next_gw is None:
        _, next_gw = gw_context(data["gameweeks"])
    hist = data.get("player_gw_history")
    return team_fixtures_long(with_team_xg(data["fixtures"], hist), data["teams"], team_absences(data, next_gw))


def team_fixtures_long(fixtures: pd.DataFrame, teams: pd.DataFrame, absence: pd.DataFrame | None = None) -> pd.DataFrame:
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
    # Our own difficulty from the team-strength model (form, home/away); FPL's kept as fpl_fdr
    if {"team_h_score", "team_a_score", "kickoff_time"} <= set(fixtures.columns):
        ratings, mu = team_strength(fixtures, teams)
        long = fixture_model(long, ratings, mu, derby_pairs(teams), absence)
    else:
        dp = derby_pairs(teams)
        long["derby"] = [dp.get(frozenset((a, b)), (0, ""))[1] for a, b in zip(long["team_id"], long["opp_id"])]
    return long.sort_values(["team_id", "gameweek"])


def upcoming(long: pd.DataFrame, next_gw: int, horizon: int) -> pd.DataFrame:
    """Per team: fixture count, average FDR and a label over the next `horizon` gameweeks."""
    window = long[(long["gameweek"] >= next_gw) & (long["gameweek"] < next_gw + horizon) & ~long["finished"]]
    extra = {}
    if "att_f" in window.columns:
        extra = {"att_sum": ("att_f", "sum"), "cs_sum": ("cs_f", "sum")}
    extra["avg_rel_fdr"] = ("rel_fdr" if "rel_fdr" in window.columns else "fdr", "mean")
    agg = window.groupby("team_id").agg(
        n_fix=("fdr", "size"),
        avg_fdr=("fdr", "mean"),
        next_fixtures=("label", lambda s: ", ".join(s)),
        **extra,
    ).reset_index()
    # Ease: rewards more fixtures (doubles) and lower difficulty; blanks drag it down
    # (relative difficulty: a club's own strength is already in its players' form and numbers)
    agg["fixture_ease"] = agg["n_fix"] / horizon * (6 - agg["avg_rel_fdr"])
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
    f = played_fixtures(fixtures)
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
MIN_GWS_JUDGE = 3      # form, minutes and a tough run are only reasons to sell once there are this many GWs of
                       # evidence (one benching, one blank or team ratings from 1-2 matches are noise); injuries and
                       # blank gameweeks count from day one
# Like-for-like comparison (replaces the old "score +10 and 2 league-wide positives" rule)
MIN_XP_GAIN = 1.0      # projected pts/GW the replacement must add ...
MIN_XP_GAIN_PCT = 0.25 # ... or this share of the outgoing player's projection, whichever is larger
MIN_BASE_GAIN = 0.5    # underlying pts/GW gain ignoring fixtures: fixtures alone never justify a transfer

# Realistic transfer value (LEARNING.md 2026-12-08, review #4). Back-test GW5-13, 133 squad player -> best
# affordable replacement pairs, calibrated projections:
# - replacing a player who's out or benched: predicted +4.43 vs actual +4.69 pts/GW -> taken at face value
# - upgrading a player who's playing: predicted +0.51 vs actual +0.11 (actual ≈ 0.34 x predicted): the
#   "best of many" effect, picking the top of ~60 noisy projections, so upgrades are shrunk by UPGRADE_SHRINK.
#   Our actual 23 suggestions (all starting from a player with a reason to sell) kept more: actual 0.78 vs
#   projected 1.32 (0.59x). UPGRADE_SHRINK = 0.5 sits between the two; the debrief tracks realistic vs actual.
# - a week's best upgrade delivered ~+1.6 pts over its horizon (median +1.0): a free transfer is worth ~FT_VALUE,
#   so only make one when the realistic total beats that (or you're at the free-transfer cap: use it or lose it)
# Sense check (2026-12-08, MODEL_VERSION 8): the over-statement came largely from the fixture double count (see
# FIXTURE_REF). With it fixed, the same 127 pairs: predicted +0.50, actual +0.74 pts/GW; our 29 calibrated
# suggestions: projected +1.08, actual +1.93. Upgrades are no longer overstated on average, so they're taken at face
# value (1.0). Kept as a setting: the debrief tracks realistic vs actual, refit at ~40+ live suggestions.
UPGRADE_SHRINK = 1.0
# AI Squad replays (2026-12-08): 12 hits, all GW2-4, projected +10.5 over 5 GWs, actual -5.9 (before the -4); free
# transfers +6.0 projected, +3.5 actual. No hits until there are a few GWs of evidence.
HIT_FROM_GW = 6
FT_VALUE = 1.5
HIT_PTS = 4


def realistic_gain(gain_per_gw: float, out, horizon: int, ban_part: float = 0.0) -> tuple[float, float, bool]:
    """(realistic gain per GW, realistic total over the horizon, replacing an out/benched player).
    gain_per_gw includes ban_part (ban cost avoided minus ban cost taken on); only the projection part is
    shrunk for upgrades, since "best of many" inflates projections, not yellow-card risk."""
    ret = getattr(out, "returning", False)
    ret = bool(ret) if ret is not None and not (isinstance(ret, float) and pd.isna(ret)) else False
    replacing = (not bool(getattr(out, "available", True))) or float(getattr(out, "minutes_share", 1) or 0) < 0.5 or ret
    per = gain_per_gw if replacing else (gain_per_gw - ban_part) * UPGRADE_SHRINK + ban_part
    return round(per, 2), round(per * horizon, 1), replacing


def ft_plan(sugg: pd.DataFrame, free: int, next_gw: int | None = None) -> dict:
    """Allocate free transfers to the recommendations worth making, best realistic total first. No hits before
    HIT_FROM_GW (projections rest on too few games). Returns {(out_id, in_id): ("free" | "hit" | "roll", note)}."""
    early = next_gw is not None and next_gw < HIT_FROM_GW
    plan, left = {}, int(free)
    if sugg is None or sugg.empty or "real_total" not in sugg.columns:
        return plan
    for r in sugg.sort_values("real_total", ascending=False).itertuples():
        key = (r.out_id, r.in_id)
        at_cap = left >= MAX_FREE_TRANSFERS
        if left > 0 and (r.real_total >= FT_VALUE or (at_cap and r.real_total > 0)):
            plan[key] = ("free", "worth a free transfer" + (" (you're at the cap, so use it or lose it)" if at_cap and r.real_total < FT_VALUE else ""))
            left -= 1
        elif r.real_total >= HIT_PTS + FT_VALUE and not early:
            plan[key] = ("hit", f"worth a −{HIT_PTS} hit: realistic gain {r.real_total:+.1f} beats {HIT_PTS} + a free transfer's ~{FT_VALUE:g}")
        elif early and r.real_total >= HIT_PTS + FT_VALUE:
            plan[key] = ("roll", f"would be worth a −{HIT_PTS} hit on paper ({r.real_total:+.1f}), but not before GW{HIT_FROM_GW}: "
                                 f"early-season hits have lost points in the back-test")
        elif left > 0:
            plan[key] = ("roll", f"roll the transfer: realistic gain {r.real_total:+.1f} is less than a banked free transfer is worth (~{FT_VALUE:g})")
        else:
            plan[key] = ("roll", f"no free transfer left and {r.real_total:+.1f} doesn't cover a −{HIT_PTS} hit")
    return plan


# Calibration (LEARNING.md P1). The raw model separates players far more than reality does (back-test:
# actual ≈ a + b x predicted with b ~0.2), so projections are corrected with a calibration learned from past
# gameweeks: expected = a x chance of playing x fixtures + b x raw. Raw columns (xp_raw, xp_base_raw) are kept,
# and stored predictions are always raw so the calibration keeps being re-learned.
# Gain thresholds scale with the slope, so the same transfers qualify as before and only the numbers shown
# become realistic: the back-test (GW5-14) found the raw rules' suggestions earned +0.93 pts/GW each, while
# stricter rules dropped several that paid off. Too few suggestions (25) to tighten yet: see LEARNING.md.
CALIBRATION: dict | None = None      # {"intercept": a, "slope": b} or None for raw projections
MIN_CAL_SLOPE = 0.05                  # below this the fit carries no usable signal: stay raw
RAW_THRESHOLDS = {"MIN_XP_GAIN": 1.0, "MIN_XP_GAIN_PCT": 0.25, "MIN_BASE_GAIN": 0.5, "CLOSE_CALL": 0.5}
SCALED = {"MIN_XP_GAIN", "MIN_BASE_GAIN", "CLOSE_CALL"}   # absolute pts: scale by the slope (PCT is a ratio)


def set_calibration(cal: dict | None) -> None:
    """Switch projections (and the gain thresholds that go with them) to calibrated or raw."""
    global CALIBRATION
    # a slope near 0 means no usable signal (thresholds would collapse): fall back to raw
    ok = cal is not None and pd.notna(cal.get("slope")) and MIN_CAL_SLOPE <= cal["slope"] <= 1.5
    CALIBRATION = None
    if ok:
        # per-position lines where there's enough evidence (and a usable slope), else the pooled line
        by_pos = {p_: {"intercept": float(c["intercept"]), "slope": float(c["slope"])}
                  for p_, c in (cal.get("by_pos") or {}).items()
                  if pd.notna(c.get("slope")) and MIN_CAL_SLOPE <= c["slope"] <= 1.5}
        CALIBRATION = {"intercept": float(cal["intercept"]), "slope": float(cal["slope"]), "by_pos": by_pos}
    for k, v in RAW_THRESHOLDS.items():
        globals()[k] = round(v * CALIBRATION["slope"], 3) if CALIBRATION and k in SCALED else v


def cal_line(position) -> tuple[float, float]:
    """(intercept, slope) of the calibration for a position (its own line if fitted, else pooled)."""
    c = (CALIBRATION.get("by_pos") or {}).get(str(position)) or CALIBRATION
    return c["intercept"], c["slope"]


def cal_cols(pos: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Per-row intercept and slope for a Series of positions."""
    lines = {p_: cal_line(p_) for p_ in pd.unique(pos.astype(object))}
    a = pos.astype(object).map(lambda p_: lines[p_][0]).astype(float)
    b = pos.astype(object).map(lambda p_: lines[p_][1]).astype(float)
    return a, b


def cal_slope(position) -> float:
    """Calibration slope for a position (1.0 when uncalibrated): scales that position's gain thresholds."""
    return cal_line(position)[1] if CALIBRATION else 1.0


# Minutes model (LEARNING.md 2026-12-08, back-test GW1-14, 3,770 player-matches). What the data showed:
# - start chance: last 5 matches blended with the season rate (k = 3) beats either alone, but is overconfident
#   at both ends, so it's corrected: actual ≈ 0.24 + 0.64 x blend (Brier 0.188 -> 0.176)
# - 60+ mins once he starts: his own record predicts worse than the position average, so it's shrunk hard
#   (k = 20 starts) to DEF 94% / FWD 93% / MID 91% / GKP 100%
# - regulars who missed their last 2 matches started only 20% of the next (58% predicted): x RETURN_FACTOR
#   (0.5, cautious, since live injury flags already catch players still injured)
# - congestion (cup/European game within 4 days): no rotation effect found, so no adjustment
# Adopted: "hybrid" (recent start share x injury-return cut; clean sheets on the shrunk 60+ rate). The full model
# (start-chance blend + correction) had better-calibrated start chances but ranked players worse (0.296 vs 0.313):
# lifting every fringe player to a 24%+ start chance pushes good-but-benched players up. Back-test, unconditional
# points, 4,038 player-GWs: ranking 0.313 -> 0.316, rank corr 0.405 -> 0.414, spotting 60+ (AUC) 0.765 -> 0.769.
MINUTES_MODEL = "hybrid"   # False = recent start share only; True = full minutes model
START_K = 3.0
START_CAL = (0.24, 0.64)            # intercept, slope
P60_K = 20.0
SUB_K = 5.0
RETURN_FACTOR = 0.5


def minutes_model(history: pd.DataFrame, players: pd.DataFrame, fixtures: pd.DataFrame) -> pd.DataFrame:
    """Per player (from his club's league matches since he joined): p_start, p60_start (60+ given a start),
    p_sub (comes on when not starting), returning (missed his last 2), play_exp (expected appearance, 60+ = 1,
    under 60 = 1/2, as FPL appearance points work) and p60_exp (chance of 60+, needed for clean sheets)."""
    h = history.copy()
    mins = pd.to_numeric(h["minutes"], errors="coerce").fillna(0)
    started = (pd.to_numeric(h["starts"], errors="coerce").fillna(0) > 0) if "starts" in h.columns else mins >= 60
    h = h.assign(mins=mins, st=started.astype(float), m60=(mins >= 60).astype(float), app=(mins > 0).astype(float))
    h = h.sort_values(["player_id", "kickoff_time" if "kickoff_time" in h.columns else "gameweek"])
    g = h.groupby("player_id")
    tot = g.agg(n=("st", "size"), starts=("st", "sum"), m60=("m60", "sum"), apps=("app", "sum"))
    tail = g.tail(5).groupby("player_id").agg(r_n=("st", "size"), r_starts=("st", "sum"))
    last2 = g.tail(2).groupby("player_id").agg(l2_n=("app", "size"), l2_apps=("app", "sum"))
    m = players[["player_id", "position"]].set_index("player_id").join(tot).join(tail).join(last2).fillna(0)
    season = (m["starts"] / m["n"].where(m["n"] > 0)).fillna(0)
    blend = ((m["r_starts"] + season * START_K) / (m["r_n"] + START_K).where(m["r_n"] + START_K > 0)).fillna(0)
    p_start = (START_CAL[0] + START_CAL[1] * blend).where(m["n"] > 0, 0).clip(0, 1)
    returning = (m["l2_n"] >= 2) & (m["l2_apps"] == 0) & (season >= 0.5)
    p_start = p_start.where(~returning, p_start * RETURN_FACTOR)
    # 60+ given a start, heavily shrunk to the position average
    pos = m["position"].astype(object)
    pos_rate = (m.groupby(pos)["m60"].sum() / m.groupby(pos)["starts"].sum().replace(0, np.nan)).clip(upper=1).fillna(0.93)
    prior60 = pos.map(pos_rate).astype(float)
    p60s = ((m["m60"] + prior60 * P60_K) / (m["starts"] + P60_K)).clip(0, 1)
    # comes off the bench when not starting
    subs, nonstart = (m["apps"] - m["starts"]).clip(lower=0), (m["n"] - m["starts"]).clip(lower=0)
    sub_prior = pos.map((subs.groupby(pos).sum() / nonstart.groupby(pos).sum().replace(0, np.nan)).fillna(0.2)).astype(float)
    p_sub = ((subs + sub_prior * SUB_K) / (nonstart + SUB_K)).clip(0, 1)
    out = pd.DataFrame({"p_start": p_start, "p60_start": p60s, "p_sub": p_sub, "returning": returning})
    out["play_exp"] = out["p_start"] * (out["p60_start"] + 0.5 * (1 - out["p60_start"])) + (1 - out["p_start"]) * out["p_sub"] * 0.5
    out["p60_exp"] = out["p_start"] * out["p60_start"]
    return out.round(3).reset_index()


def minutes_cols(df: pd.DataFrame) -> tuple[pd.Series, pd.Series | None]:
    """(expected appearance, chance of 60+) for projections, by MINUTES_MODEL:
    False: recent start share and recent 60+ rate; True: full minutes model;
    "hybrid": recent start share x injury-return cut, chance of 60+ = that x shrunk 60+-given-start rate."""
    if MINUTES_MODEL == "hybrid" and "p60_start" in df.columns:
        ret = df["returning"].fillna(False).astype(bool) if "returning" in df.columns else False
        if "available" in df.columns:   # a flagged player's chance of playing already covers his fitness
            ret = ret & df["available"].fillna(True).astype(bool)
        play = df["minutes_share"].clip(0, 1) * np.where(ret, RETURN_FACTOR, 1.0)
        return pd.Series(play, index=df.index), (play * df["p60_start"].fillna(0.93)).clip(0, 1)
    if MINUTES_MODEL and "play_exp" in df.columns:
        return df["play_exp"].fillna(0).clip(0, 1), df.get("p60_exp")
    return df["minutes_share"].clip(0, 1), df.get("p60")


def play_factor(df: pd.DataFrame) -> pd.Series:
    """Chance he plays (expected appearance) x chance of playing from FPL's injury flag. Uses the minutes model
    (play_exp) when available, else the recent start share."""
    play, _ = minutes_cols(df)
    chance = df["chance_of_playing_next_round"].where(~df["available"])
    return play * (chance.fillna(100) / 100).where(~df["available"], 1)
MIN_WINS = 3           # replacement must be clearly better on at least this many of the compared stats
MAX_WORSE = 0.5        # and not worse than this (pts) on robust recent form, season pts/match or the underlying model
ALTERNATIVES = 3       # other qualifying replacements listed on each recommendation
# What counts as "clearly better" on each compared stat (smaller differences are noise)
MARGINS = {"form_l": 0.8, "returns": 1, "season": 0.7, "model": 0.5, "fixtures": 0.5, "xgi": 0.10}
FDR_MULT = (1.25, 0.13)  # projection multiplier = 1.25 - 0.13 * (avg FDR - 1): FDR2 1.12, FDR3 0.99, FDR5 0.73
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


def _rel(p) -> float:
    """Average fixture difficulty vs the team's usual (3 = typical for them); FPL-style FDR if missing."""
    v = getattr(p, "avg_rel_fdr", np.nan)
    return v if pd.notna(v) else (p.avg_fdr if pd.notna(p.avg_fdr) else 3.0)


def fixture_context(p) -> str:
    """Plain-English note when a run looks tough (or easy) on the fixture colours but is about normal for the club.
    The colours include the club's own strength; projections and transfer rules use the run vs what the club has
    already faced, because the player's numbers were earned against those opponents. Text only."""
    a, r = getattr(p, "avg_fdr", np.nan), getattr(p, "avg_rel_fdr", np.nan)
    if pd.isna(a) or pd.isna(r) or abs(a - r) < 0.5:
        return ""
    look = "tough" if a > r else "easy"
    return (f"{p.team}'s fixtures look {look} (difficulty {a:.1f}) but are {r:.1f} vs what {p.team} have already faced "
            f"(3.0 = usual), and {p.web_name}'s numbers were earned against those opponents")


# --------------------------------------------------------------------------- price-change watch
# FPL changes prices overnight from net transfers (its exact rule isn't public). From this season's match history:
# a GW window's net transfers in (or out), absolute and as a share of his owners, predict a change by the next
# deadline well for rises (out-of-sample AUC 0.96; of players at 30%+, 66% rose) and moderately for falls (AUC 0.78;
# 48% of those at 30%+ fell). No net transfers in = no rise chance (and out for falls). Refitted every run from the
# history (numpy logistic regression). Information only: team value, not points.
PRICE_FLAG = 0.30     # show a rise / fall flag from this chance


def _logit_fit(X: np.ndarray, y: np.ndarray, ridge: float = 1e-3, iters: int = 50) -> np.ndarray:
    """Logistic regression by Newton steps (small ridge for stability). X includes the intercept column."""
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        grad = X.T @ (p - y) + ridge * w
        H = (X * (p * (1 - p))[:, None]).T @ X + ridge * np.eye(X.shape[1])
        step = np.linalg.solve(H, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def _price_features(net, owners, direction: int) -> np.ndarray:
    """[1, log(1 + net in), log(1 + net in as % of owners)] for direction +1 (rise); net out for -1 (fall)."""
    moved = np.clip(np.asarray(net, float) * direction, 0, None)
    share = moved / np.clip(np.asarray(owners, float), 1000, None) * 100
    return np.column_stack([np.ones(len(moved)), np.log1p(moved), np.log1p(share)])


def price_model(history: pd.DataFrame) -> dict | None:
    """Fit P(rise) and P(fall) by the next deadline from a GW window's net transfers and the owners before it."""
    need = {"player_id", "gameweek", "price", "transfers_balance", "selected"}
    if history is None or not need <= set(history.columns):
        return None
    h = history.sort_values(["player_id", "kickoff_time"] if "kickoff_time" in history.columns else ["player_id", "gameweek"])
    g = h.groupby(["player_id", "gameweek"]).agg(price=("price", "first"), net=("transfers_balance", "sum"),
                                                 owners=("selected", "last")).reset_index()
    g["next_price"] = g.groupby("player_id")["price"].shift(-1)
    g["prev_owners"] = g.groupby("player_id")["owners"].shift(1)
    g = g.dropna(subset=["next_price", "prev_owners"])
    g = g[g["gameweek"] >= 2]
    chg = (g["next_price"] - g["price"]).round(1)
    if len(g) < 500 or (chg > 0).sum() < 20 or (chg < 0).sum() < 20:
        return None
    up, down = g["net"] > 0, g["net"] < 0   # each side is fitted on the players moving that way
    return {"rise": _logit_fit(_price_features(g.loc[up, "net"], g.loc[up, "prev_owners"], 1), (chg[up] > 0).to_numpy(float)),
            "fall": _logit_fit(_price_features(g.loc[down, "net"], g.loc[down, "prev_owners"], -1), (chg[down] < 0).to_numpy(float)),
            "n": int(len(g))}


def price_outlook(players: pd.DataFrame, history: pd.DataFrame, model: dict | None) -> pd.DataFrame:
    """Per player: net transfers this window so far, and the chance of a rise / fall by the next deadline."""
    cols = ["player_id", "net_transfers", "p_rise", "p_fall"]
    if model is None or not {"transfers_in_event", "transfers_out_event"} <= set(players.columns):
        return pd.DataFrame(columns=cols)
    net = (pd.to_numeric(players["transfers_in_event"], errors="coerce").fillna(0)
           - pd.to_numeric(players["transfers_out_event"], errors="coerce").fillna(0))
    owners = players["player_id"].map(history.sort_values("gameweek").groupby("player_id")["selected"].last()).fillna(0)
    sig = lambda w, d: 1 / (1 + np.exp(-np.clip(_price_features(net, owners, d) @ w, -30, 30)))
    return pd.DataFrame({"player_id": players["player_id"].to_numpy(), "net_transfers": net.astype(int).to_numpy(),
                         "p_rise": np.where(net > 0, sig(model["rise"], 1), 0.0).round(3),
                         "p_fall": np.where(net < 0, sig(model["fall"], -1), 0.0).round(3)})


def price_note(p) -> str:
    """'price likely to rise (54%): ...' / 'price may fall (35%): ...' / ''."""
    r, f = getattr(p, "p_rise", np.nan), getattr(p, "p_fall", np.nan)
    if pd.notna(r) and r >= PRICE_FLAG and r >= (f if pd.notna(f) else 0):
        return f"price likely to rise by the deadline ({r:.0%}): buying sooner keeps the £0.1m"
    if pd.notna(f) and f >= PRICE_FLAG:
        return f"price may fall by the deadline ({f:.0%})"
    return ""


# Ownership (FPL selected_by_percent, all managers; top-10k ownership of popular players is usually higher).
# Information only, not part of any decision: a pick most managers own protects rank, one few own can gain it.
OWN_DIFF = 10.0       # below this % owned: a differential
OWN_TEMPLATE = 30.0   # from this % owned: a template pick


def own_pct(p) -> float | None:
    """% of FPL managers who own him, or None if unknown."""
    v = pd.to_numeric(getattr(p, "selected_by_percent", np.nan), errors="coerce")
    return None if pd.isna(v) else float(v)


def own_note(p) -> str:
    """'differential: owned by 4.2%' / 'template: owned by 45%' / ''."""
    o = own_pct(p)
    if o is None:
        return ""
    if o < OWN_DIFF:
        return f"differential: owned by {o:.1f}% of managers, so his points gain you rank on most of them"
    if o >= OWN_TEMPLATE:
        return f"template pick: owned by {o:.0f}% of managers, so he protects your rank more than he gains it"
    return ""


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
    judged = float(getattr(p, "gws", n) or 0) >= MIN_GWS_JUDGE
    if judged and p.minutes_share < SELL["minutes"]:
        r.append(f"starting only {p.minutes_share:.0%} of the last {n} GWs (60+ mins)")
    if judged and is_poor_form(p):
        rank = (f"bottom {max(1, round(p.pct_form * 100))}% of regular {p.position}s" if p.pct_form < SELL["form_pct"]
                else f"under {SELL['form_ppg']:.1f} pts/GW")
        r.append(f"poor form: {p.pts_per_gw:.1f} pts/GW over the last {n} ({rank})")
    if p.n_fix == 0:
        r.append(f"no fixtures in the next {horizon} GWs")
    elif judged and p.pct_fixtures < SELL["fixtures_pct"]:
        blank = f", {horizon - int(p.n_fix)} blank" if p.n_fix < horizon else ""
        r.append(f"tough run for {p.team}: fixtures {_rel(p):.1f} vs their usual 3.0 over the next {horizon}{blank} ({_first_fixtures(p)})")
    return r


def compare(i, o, n: int, horizon: int) -> tuple[int, list[str], list[str]]:
    """Compare replacement i against outgoing o on robust, like-for-like stats.

    Returns (wins, reasons where i is clearly better, reasons where i is clearly worse).
    """
    m = MARGINS
    checks = [
        (i.pts_trim, o.pts_trim, f"last-{n} form excl. best & worst GW {i.pts_trim:.1f} vs {o.pts_trim:.1f} pts", m["form_l"]),
        (i.returns, o.returns, f"{int(i.returns)} vs {int(o.returns)} of last {n} GWs with {RETURN_PTS}+ pts", m["returns"]),
        (i.season_ppg, o.season_ppg, f"season {i.season_ppg:.1f} vs {o.season_ppg:.1f} pts/match", m["season"]),
        (i.model_ppm, o.model_ppm, f"underlying {i.model_ppm:.1f} vs {o.model_ppm:.1f} expected pts/match "
                                   f"(xG, xA, clean sheets, bonus, def con)", m["model"]),
        (-_rel(i), -_rel(o),
         f"fixtures vs their usual {_rel(i):.1f} vs {_rel(o):.1f} ({_first_fixtures(i)})", m["fixtures"]),
    ]
    if i.position != "GKP":
        checks.append((i.xgi_per_90, o.xgi_per_90, f"xGI/90 {i.xgi_per_90:.2f} vs {o.xgi_per_90:.2f}", m["xgi"]))
    better, worse = [], []
    for mine, theirs, text, margin in checks:
        if mine >= theirs + margin:
            better.append(text)
        elif mine <= theirs - margin:
            worse.append(text)
    if i.minutes_share >= 0.85 and o.minutes_share < 0.85:
        better.append(f"nailed: starts {i.minutes_share:.0%} vs {o.minutes_share:.0%} of GWs")
    return len(better), better, worse


CANDIDATES_SHOWN = 5  # rows in the "top candidates" table on each recommendation


def ban_note(p, loss: float, cover) -> str:
    """'ban risk: 1 yellow from a 1-match ban, ~72% chance within the next 5 games ...; −0.6 pts/GW expected
    (worst: banned GW16, −7.8 pts, Bogle in)'. cover = scenario dict, or (name, pts) from the simple method."""
    if not getattr(p, "ban_missed", 0):
        return ""
    yel = "yellow" if p.ban_needed == 1 else "yellows"
    head = (f"ban risk: {int(p.ban_needed)} {yel} from a {int(p.ban_len)}-match ban, ~{p.ban_prob:.0%} chance within the next "
            f"{int(p.n_fix)} games (count resets after {p.team}'s {int(p.ban_cutoff)}th match); −{loss:.1f} pts/GW expected")
    if isinstance(cover, dict) and cover.get("bans"):
        w = min(cover["bans"], key=lambda b: b["total"])
        gwtxt = "+".join(f"GW{g}" for g in w["gws"])
        return head + f" (worst: banned {gwtxt}, −{cover['nob_total'] - w['total']:.1f} pts, {', '.join(w['in_for'])} in)"
    if cover:
        return head + f" ({cover[0]} {cover[1]:.1f} covers)"
    return head + " (no cover on your bench)"


def _evaluate(out, c, n: int, horizon: int, out_missing: bool, cover: tuple[str, float] | None = None, cost_fn=None):
    """Check every candidate against the rules. Returns (qualifying options, top candidates with status).

    Projections are risk-adjusted for yellow-card bans: each side loses its expected ban cost over the
    horizon (matches missed x (pts per match - the cover player's)), so a ban-prone signing must still clear
    the thresholds and selling a player about to be banned gets credit."""
    cover_xp = cover[1] if cover else 0.0
    # ban cost per GW: week-by-week scenarios when available (cost_fn), else the simple cover method
    cost = cost_fn or (lambda pl, is_out: (ban_loss_per_gw(pl, cover_xp, horizon), cover))
    out_loss, out_info = cost(out, True)
    out_xp = out.xp - out_loss
    # the % rule is relative to his projection; calibrated projections carry a flat a x play part, so take the
    # % of the slope-scaled raw projection to keep the rule as strict as it was
    # thresholds on the scale in use: raw thresholds x this position's calibration slope (1 when raw)
    sl = cal_slope(out.position)
    pct_base = sl * getattr(out, "xp_raw", out.xp) if CALIBRATION else out_xp
    need = max(RAW_THRESHOLDS["MIN_XP_GAIN"] * sl, MIN_XP_GAIN_PCT * pct_base)
    min_base_gain = RAW_THRESHOLDS["MIN_BASE_GAIN"] * sl
    options, shown = [], []
    # ban costs only lower a projection, so only price candidates who could still clear the gain test
    # (and only the top 60 are checked at all)
    top = c.sort_values(["xp", "price"], ascending=[False, True]).head(60)
    costs = {r.player_id: (cost(r, False) if getattr(r, "ban_prob", 0) > 0.005 and r.xp >= out_xp + need else (0.0, None))
             for r in top.itertuples()}
    c = top
    ranked = c.assign(ban_cost=[costs[r.player_id][0] for r in c.itertuples()])
    ranked = ranked.assign(xp_adj=ranked["xp"] - ranked["ban_cost"])
    for rank, cand in enumerate(ranked.sort_values(["xp_adj", "price"], ascending=[False, True]).head(60).itertuples()):
        wins, better, worse = compare(cand, out, n, horizon)
        fail = None
        cand_xp = cand.xp_adj
        if cand_xp < out_xp + need:
            fail = (f"projected gain +{cand_xp - out_xp:.1f} is under +{need:.1f}"
                    + (" after ban risk" if cand.ban_cost or out_loss else ""))
        elif not out_missing:
            if cand.xp_base < out.xp_base + min_base_gain:
                fail = "gain comes mostly from fixtures"
            elif wins < MIN_WINS:
                fail = f"clearly better on only {wins} of the compared stats (need {MIN_WINS})"
            elif cand.pts_trim < out.pts_trim - MAX_WORSE:
                fail = "worse recent form"
            elif cand.season_ppg < out.season_ppg - MAX_WORSE:
                fail = "worse season pts/match"
            elif cand.model_ppm < out.model_ppm - MAX_WORSE:
                fail = "worse underlying numbers"
        if fail is None:
            adj = " after ban risk" if max(cand.ban_prob if cand.ban_cost else 0, out.ban_prob if out_loss else 0) >= BAN_NOTE_MIN else ""
            why_buy = [f"projected {cand_xp:.1f} vs {out_xp:.1f} pts/GW over the next {horizon}{adj} (+{cand_xp - out_xp:.1f})"] + better
            if out_loss and out.ban_prob >= BAN_NOTE_MIN:
                why_buy.append(f"also avoids {out.web_name}'s " + ban_note(out, out_loss, out_info))
            if worse:
                why_buy.append("but worse on " + " / ".join(worse))
            if fixture_context(cand):
                why_buy.append(fixture_context(cand))
            if own_note(cand):
                why_buy.append(own_note(cand))
            if price_note(cand):
                why_buy.append(price_note(cand))
            if cand.ban_cost and cand.ban_prob >= BAN_NOTE_MIN:
                why_buy.append("but " + ban_note(cand, cand.ban_cost, costs[cand.player_id][1]))
            options.append((cand_xp - out_xp, -cand.price, cand, why_buy))
        if rank < CANDIDATES_SHOWN:
            shown.append({"id": cand.player_id, "name": cand.web_name, "team": cand.team, "price": cand.price,
                          "xp": cand_xp, "xp_raw": cand.xp, "ban_prob": cand.ban_prob if cand.ban_cost and cand.ban_prob >= BAN_NOTE_MIN else 0.0,
                          "model": cand.model_ppm, "form": cand.pts_trim, "season": cand.season_ppg,
                          "fdr": cand.avg_fdr, "xgi": cand.xgi_per_90, "fail": fail})
    options.sort(key=lambda o: (o[0], o[1]), reverse=True)
    return options, shown


# --------------------------------------------------------------------------- ban scenarios

def ban_schedule(p_match: float, needed: int, ban_len: int, match_gws: list[int], games_left: int) -> tuple[list, float]:
    """When a yellow-card ban could land, match by match. match_gws = the GW of each of the club's league
    matches in the window, in order. The needed-th booking in match j (j <= games_left, the cut-off) bans
    him for the next ban_len matches. Returns ([(prob, banned GWs), ...], prob of no ban served in the window)."""
    from math import comb
    out = []
    for j in range(needed, min(games_left, len(match_gws)) + 1):
        pj = comb(j - 1, needed - 1) * p_match ** needed * (1 - p_match) ** (j - needed)
        served = tuple(sorted(set(match_gws[j:j + ban_len])))
        if served and pj > 0:
            out.append((pj, served))
    return out, max(0.0, 1.0 - sum(p for p, _ in out))


def _xi_total(pts: pd.DataFrame, gw: int, ids: set, banned=()) -> tuple[float, pd.DataFrame]:
    """Best XI expected points (captain doubled) for one GW from a points table, excluding banned players."""
    p = pts[(pts["gameweek"] == gw) & pts["player_id"].isin(ids) & ~pts["player_id"].isin(banned)]
    if p.empty:
        return 0.0, p
    xi, _ = best_xi(p)
    return float(xi["pts"].sum() + xi["pts"].max()), xi


def ban_scenarios(pts: pd.DataFrame, long: pd.DataFrame, player, squad_ids: set, gws: list[int],
                  games_played: dict, keep_ids: set | None = None) -> dict | None:
    """Forecast for a squad containing `player` over `gws`, with and without his possible ban.

    pts = squad_gw_points for every player involved, for all gws. Each scenario re-picks the best XI and
    captain every week, so cover is whoever is actually best that week, not a fixed bench player.
    keep_ids = the squad without the transfer (adds the "keep" line). Returns None when no ban is reachable.
    Keys: gws, nob (weekly XI pts, no ban), bans [{prob, gws, weekly, total, in_for}], p_none, keep, expected,
    worst, keep_total, nob_total."""
    if not getattr(player, "ban_needed", None) or pd.isna(player.ban_needed) or player.ban_prob <= 0:
        return None
    rate = (float(player.yellow_cards) + YELLOW_PRIOR_RATE * YELLOW_PRIOR_GAMES) / (float(player.minutes) / 90 + YELLOW_PRIOR_GAMES)
    p_match = min(0.9, rate * float(player.minutes_share))
    team_rows = long[(long["team_id"] == player.team_id) & long["gameweek"].isin(gws) & ~long["finished"]].sort_values("kickoff_time" if "kickoff_time" in long.columns else "gameweek")
    match_gws = [int(g) for g in team_rows["gameweek"]]
    games_left = int(player.ban_cutoff) - games_played.get(player.team_id, 0)
    sched, p_none = ban_schedule(p_match, int(player.ban_needed), int(player.ban_len), match_gws, games_left)
    by_gw = {g: pts[pts["gameweek"] == g] for g in gws}
    _xi = lambda g, ids, banned=(): _xi_total(by_gw[g], g, ids, banned)
    nob, nob_xi = zip(*[_xi(g, squad_ids) for g in gws])
    bans = []
    for prob, served in sched:
        weekly, in_for = list(nob), []
        for g in served:
            i = gws.index(g)
            weekly[i], xi_b = _xi(g, squad_ids, banned=[player.player_id])
            new = set(xi_b["web_name"]) - set(nob_xi[i]["web_name"])
            in_for += sorted(new) or ["(XI reshuffle)"]
        bans.append({"prob": prob, "gws": served, "weekly": weekly, "total": sum(weekly), "in_for": in_for})
    nob_total = float(sum(nob))
    expected = p_none * nob_total + sum(b["prob"] * b["total"] for b in bans)
    out = {"gws": gws, "nob": list(nob), "bans": bans, "p_none": p_none, "nob_total": nob_total,
           "expected": expected, "worst": min([b["total"] for b in bans] + [nob_total]), "player": player.web_name}
    if keep_ids is not None:
        keep = [_xi(g, keep_ids)[0] for g in gws]
        out.update(keep=keep, keep_total=float(sum(keep)))
    return out


def transfer_suggestions(
    table: pd.DataFrame, squad_ids: list[int], bank: float, n: int, horizon: int, min_minutes: float = 0.5,
    long: pd.DataFrame | None = None, next_gw: int | None = None, outlook: dict | None = None,
    fixtures: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reasoned single transfers, compared like for like, with a recommendation per position.

    1. Needed: squad players with a reason to sell (injury, starts, form, fixtures).
    2. Optional: for any position with no needed transfer, the weakest projected (non-bench) player.
    A replacement must be the same position, available, affordable from the bank, keep max 3 per club and:
      * add at least max(MIN_XP_GAIN, MIN_XP_GAIN_PCT x their projection) projected pts/GW, with both
        projections reduced by expected yellow-card ban cost after cover from your bench (ban_outlook),
      * add at least MIN_BASE_GAIN underlying pts/GW (fixtures alone never count),
      * be clearly better on at least MIN_WINS compared stats and not worse on robust form, season
        pts/match or the underlying model (an injured/unavailable outgoing player only needs the gain).
    The best is the largest projected gain; each replacement is used once (most urgent first).

    Returns (suggestions, flagged). suggestions.kind is "needed" or "optional"; suggestions.candidates
    lists the top candidates checked, with why any didn't qualify. flagged = needed sells with no
    qualifying replacement.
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

    def pool_for(out):
        c = pool[(pool["position"] == out.position) & (pool["price"] - out.price <= bank + 1e-9)]
        same_club = (c["team_id"] == out.team_id).astype(int)
        return c[c["team_id"].map(club_counts).fillna(0) - same_club < MAX_PER_TEAM]

    min_share = max(min_minutes, SELL["minutes"])

    def excluded(out, eligible_ids):
        """Top projected players at this position who were filtered out before comparison, with why."""
        broad = table[(table["position"] == out.position) & ~table["player_id"].isin(squad_ids)]
        rows_ = []
        for cand in broad.sort_values("xp", ascending=False).head(CANDIDATES_SHOWN).itertuples():
            if cand.player_id in eligible_ids or cand.xp <= out.xp:
                continue
            extra_cost = cand.price - out.price
            in_club = club_counts.get(cand.team_id, 0) - (1 if cand.team_id == out.team_id else 0)
            if not cand.available:
                ch = cand.chance_of_playing_next_round
                why = f"flagged ({STATUS_TEXT.get(cand.status, 'flagged').lower()}" + (f", {ch:.0f}%" if pd.notna(ch) else "") + ")"
            elif cand.minutes_share < min_share:
                why = f"starts only {cand.minutes_share:.0%} of the last {n} GWs"
            elif extra_cost > bank + 1e-9:
                why = f"needs £{extra_cost:.1f}m, you have £{bank:.1f}m in the bank"
            elif in_club >= MAX_PER_TEAM:
                why = f"you already have {MAX_PER_TEAM} {cand.team} players"
            else:
                continue
            rows_.append({"id": cand.player_id, "name": cand.web_name, "team": cand.team, "price": cand.price,
                          "xp": cand.xp, "model": cand.model_ppm, "form": cand.pts_trim, "season": cand.season_ppg,
                          "fdr": cand.avg_fdr, "xgi": cand.xgi_per_90, "fail": "not eligible: " + why})
        return rows_

    def with_excluded(out, eligible, shown):
        rows_ = shown + excluded(out, set(eligible["player_id"]))
        return sorted(rows_, key=lambda r: -r["xp"])[:CANDIDATES_SHOWN + 3]

    # Cover if a player is banned: who'd come in from your bench (same position first, else best outfield)
    xi_ids = set()
    if len(squad) == sum(SQUAD_SLOTS.values()):
        xi_, _ = best_xi(squad.assign(pts=squad["xp"]))
        xi_ids = set(xi_["player_id"])

    def cover_for(out):
        bench = squad[~squad["player_id"].isin(xi_ids | {out.player_id})] if xi_ids else squad.iloc[0:0]
        if out.position == "GKP":
            bench = bench[bench["position"] == "GKP"]
        else:
            bench = bench[bench["position"] != "GKP"]
            same = bench[bench["position"] == out.position]
            bench = same if len(same) else bench
        if bench.empty:
            return None
        b = bench.sort_values("xp", ascending=False).iloc[0]
        return (b["web_name"], float(b["xp"]))

    # Week-by-week ban scenarios (needs fixtures context and a full squad); else the simple cover method
    scen_ok = long is not None and next_gw is not None and len(squad) == sum(SQUAD_SLOTS.values())
    gws_h = list(range(next_gw, next_gw + horizon)) if scen_ok else []
    if scen_ok:
        pts_all = squad_gw_points(table, team_gw_factor(long, outlook or {}, gws_h))
        gp = team_games_played(fixtures) if fixtures is not None else {}
        sq_ids = set(squad["player_id"])
    scen_cache = {}

    def scenarios_for(player, out):
        """(loss per GW, scenario dict) for `player` in the squad (replacing `out` unless he is `out`)."""
        key = (player.player_id, out.player_id)
        if key not in scen_cache:
            is_out = player.player_id == out.player_id
            ids = sq_ids if is_out else (sq_ids - {out.player_id}) | {player.player_id}
            sub = pts_all[pts_all["player_id"].isin(ids | sq_ids)]
            sc = ban_scenarios(sub, long, player, ids, gws_h, gp, keep_ids=None if is_out else sq_ids)
            loss = 0.0 if sc is None else max(sc["nob_total"] - sc["expected"], 0.0) / horizon
            scen_cache[key] = (round(loss, 3), sc)
        return scen_cache[key]

    def cost_fn_for(out):
        if not scen_ok:
            return None
        return lambda pl, is_out: scenarios_for(out if is_out else pl, out)

    def missing(out):
        return not out.available and (pd.isna(out.chance_of_playing_next_round) or out.chance_of_playing_next_round <= 25)

    rows, flagged, used, used_for = [], [], set(), {}

    def out_loss_for(out):
        """Expected yellow-card ban cost per GW of keeping `out` (as _evaluate prices it)."""
        return scenarios_for(out, out)[0] if scen_ok else ban_loss_per_gw(out, (cover_for(out) or ("", 0.0))[1], horizon)

    def assign(plans, kind):
        for urgency, out, why_sell, options, shown in sorted(plans, key=lambda x: x[0], reverse=True):
            pick = next(((cand, why_buy) for _, _, cand, why_buy in options if cand.player_id not in used), None)
            if pick is None:
                if kind == "needed":
                    flagged.append({"out_id": out.player_id, "out_name": out.web_name, "out_team": out.team,
                                    "position": out.position, "sell_reason": "; ".join(why_sell)})
                continue
            i, why_buy = pick
            # close call ("OR"): the next qualifying option within the model's margin of error (CLOSE_CALL, slope-scaled)
            # is offered alongside as an equal choice. It isn't reserved, so it can still be the pick for another player.
            gain_i = next(g for g, _, c, _ in options if c.player_id == i.player_id)
            alt = next(((g, c, w) for g, _, c, w in options if c.player_id not in used and c.player_id != i.player_id), None)
            alt = alt if alt and gain_i - alt[0] <= CLOSE_CALL else None
            used.add(i.player_id)
            used_for[i.player_id] = out.web_name
            alts = [f"{c.web_name} ({c.team}, £{c.price:.1f}m, +{g:.1f})"
                    + (f", already suggested for {used_for[c.player_id]}" if c.player_id in used_for else "")
                    for g, _, c, _ in options if c.player_id != i.player_id and not (alt and c.player_id == alt[1].player_id)][:ALTERNATIVES]
            for row in shown:
                row["status"] = ("recommended" if row["id"] == i.player_id
                                 else "recommended (or)" if alt and row["id"] == alt[1].player_id
                                 else f"suggested for {used_for[row['id']]}" if row["id"] in used_for and row["fail"] is None
                                 else "qualifies" if row["fail"] is None else row["fail"])
            rows.append({
                "kind": kind, "position": out.position,
                "out_id": out.player_id, "out_name": out.web_name, "out_team": out.team,
                "out_team_id": out.team_id, "out_price": out.price, "out_score": out.score,
                "in_id": i.player_id, "in_name": i.web_name, "in_team": i.team,
                "in_team_id": i.team_id, "in_price": i.price, "in_score": i.score,
                "gain": round(i.xp_adj - (out.xp - out_loss_for(out)), 2), "score_gain": round(i.score - out.score, 1),
                "out_xp": out.xp, "in_xp": i.xp,
                "cost_change": round(i.price - out.price, 1),
                "bank_after": round(bank - (i.price - out.price), 1),
                "sell_reason": "; ".join(why_sell), "buy_reason": "; ".join(why_buy),
                "alternatives": ", ".join(alts), "candidates": [dict(r) for r in shown], "priority": urgency,
                "scenarios": (scenarios_for(i, out)[1] if scen_ok and getattr(i, "ban_prob", 0) >= BAN_NOTE_MIN else None),
                **dict(zip(("real_gain", "real_total", "replacing"), realistic_gain(
                    round(i.xp_adj - (out.xp - out_loss_for(out)), 2), out, horizon,
                    ban_part=out_loss_for(out) - float(i.ban_cost)))),
            })
            ol = out_loss_for(out)
            rows[-1].update({
                "alt_id": alt[1].player_id if alt else None, "alt_name": alt[1].web_name if alt else None,
                "alt_team": alt[1].team if alt else None, "alt_price": alt[1].price if alt else None,
                "alt_xp": alt[1].xp if alt else None, "alt_gain": round(alt[0], 2) if alt else None,
                "alt_cost_change": round(alt[1].price - out.price, 1) if alt else None,
                "alt_bank_after": round(bank - (alt[1].price - out.price), 1) if alt else None,
                "alt_buy_reason": "; ".join(alt[2]) if alt else None,
                **dict(zip(("alt_real_gain", "alt_real_total"), realistic_gain(round(alt[0], 2), out, horizon,
                                                                                ban_part=ol - float(alt[1].ban_cost))[:2]
                           if alt else (None, None))),
            })
            if MAX_SUGGESTIONS and len(rows) >= MAX_SUGGESTIONS:
                return

    # 1) needed transfers
    plans = []
    for out in squad.itertuples():
        why_sell = sell_reasons(out, n, horizon, bench=out.player_id in bench_ids)
        if not why_sell:
            continue
        elig = pool_for(out)
        options, shown = _evaluate(out, elig, n, horizon, missing(out), cover_for(out), cost_fn_for(out))
        shown = with_excluded(out, elig, shown)
        if not options:
            flagged.append({"out_id": out.player_id, "out_name": out.web_name, "out_team": out.team,
                            "position": out.position, "sell_reason": "; ".join(why_sell),
                            "candidates": [dict(r, status=r["fail"]) for r in shown]})
            continue
        plans.append(((10 if not out.available else 0) + options[0][0], out, why_sell, options, shown))
    assign(plans, "needed")

    # 2) optional upgrade for positions with nothing needed: the weakest projected starter
    done = {r["position"] for r in rows}
    plans = []
    for pos in SQUAD_SLOTS:
        if pos in done:
            continue
        cands = squad[(squad["position"] == pos) & ~squad["player_id"].isin(bench_ids)].sort_values("xp")
        for out in cands.head(2).itertuples():  # weakest two, in case the weakest has no upgrade
            elig = pool_for(out)
            options, shown = _evaluate(out, elig, n, horizon, False, cover_for(out), cost_fn_for(out))
            shown = with_excluded(out, elig, shown)
            if options:
                why_sell = [f"lowest projected points of your {pos}s ({out.xp:.1f} pts/GW over the next {horizon})"]
                plans.append((options[0][0], out, why_sell, options, shown))
                break
    assign(plans, "optional")

    cols = ["kind", "position", "out_id", "out_name", "out_team", "out_team_id", "out_price", "out_score",
            "in_id", "in_name", "in_team", "in_team_id", "in_price", "in_score", "gain", "score_gain", "out_xp", "in_xp",
            "cost_change", "bank_after", "sell_reason", "buy_reason", "alternatives", "candidates", "priority", "scenarios",
            "real_gain", "real_total", "replacing", "alt_id", "alt_name", "alt_team", "alt_price", "alt_xp", "alt_gain",
            "alt_cost_change", "alt_bank_after", "alt_buy_reason", "alt_real_gain", "alt_real_total"]
    sugg = pd.DataFrame(rows, columns=cols).reset_index(drop=True)
    return sugg, pd.DataFrame(flagged, columns=["out_id", "out_name", "out_team", "position", "sell_reason", "candidates"])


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


def recent_points(history: pd.DataFrame, last_gw: int, n: int) -> dict[int, list[tuple[int, int | None]]]:
    """player_id -> [(gameweek, points), ...] for each player's last n played gameweeks, oldest first."""
    h = recent_window(history, last_gw, n).groupby(["player_id", "gameweek"])["total_points"].sum()
    out: dict[int, list] = {}
    for (pid, gw), pts in h.sort_index().items():
        out.setdefault(pid, []).append((gw, int(pts)))
    return out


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

    form = recent_form(data["player_gw_history"], last_played_gw(data["player_gw_history"]), n)
    form = form.merge(minutes_model(data["player_gw_history"], data["players"], data["fixtures"]), on="player_id", how="outer")
    hist = data["player_gw_history"]
    season = hist.groupby("player_id").agg(
        season_apps=("minutes", lambda m: int((m > 0).sum())),
        season_mins=("minutes", "sum"),
        season_pts=("total_points", "sum"),
    ).reset_index()
    fx = upcoming(fixtures_long(data, next_gw), next_gw, horizon)

    df = (
        players[[
            c for c in [
                "player_id", "web_name", "team_id", "position", "price", "status",
                "chance_of_playing_next_round", "news", "news_added", "form", "total_points",
                "minutes", "expected_goals", "expected_assists", "yellow_cards", "red_cards",
                "penalties_order", "corners_and_indirect_freekicks_order", "direct_freekicks_order",
                "selected_by_percent",
                *RECENT_STATS.keys(),
            ] if c in players.columns
        ]]
        .merge(teams[["team_id", "short_name"]].rename(columns={"short_name": "team"}), on="team_id")
        .merge(form, on="player_id", how="left")
        .merge(season, on="player_id", how="left")
        .merge(fx, on="team_id", how="left")
    )
    past = last_season(data)
    if len(past):
        df = df.merge(past, on="player_id", how="left")
        for c in past.columns[1:]:
            df[c] = df[c].fillna(0)
        # start share early in the season: last season's start rate counts PAST_MIN_K GWs' worth, fading to none by
        # PAST_FADE_GWS, so one benching in GW1 doesn't read as "not a starter" (the observed share is kept)
        fade = max(0.0, 1 - (next_gw - 1) / PAST_FADE_GWS)
        k = PAST_MIN_K * fade * (df["past_90s"] > 0)
        rate = (df["past_starts"] / 38).clip(0, 1)
        g = pd.to_numeric(df.get("gws"), errors="coerce").fillna(0) if "gws" in df.columns else 0.0
        ms = pd.to_numeric(df["minutes_share"], errors="coerce")
        df["minutes_share_obs"] = ms
        df["minutes_share"] = ((ms.fillna(0) * g + rate * k) / (g + k)).where(g + k > 0, ms).clip(0, 1)
    num = ["pts", "mins", "xgi", "apps", "pts_per_gw", "xgi_per_90", "minutes_share", "n_fix", "fixture_ease",
           "matches", "starts_n", "early_off", "p60"]
    num += [c for c in df.columns if c.startswith("l_")] + ["season_apps", "season_mins", "season_pts", "pts_trim", "returns"]
    df[num] = df[num].fillna(0)
    df["season_ppg"] = (df["season_pts"] / df["season_apps"].where(df["season_apps"] > 0)).fillna(0)
    # Shrunk versions feed the projection only (shown figures and transfer rules keep the actual ones):
    # season pts/match towards his position's average; recent form towards his own shrunk season rate.
    ppg_prior = pos_prior(df, df["season_pts"], df["season_apps"])
    if "past_90s" in df.columns:   # his own last-season pts per appearance (~0.92 x per 90) instead of the position's
        ppg_prior = with_past(ppg_prior, df, df["past_pts"] / df["past_90s"].where(df["past_90s"] > 0) * 0.92)
    df["season_ppg_eb"] = eb(df["season_pts"], df["season_apps"], ppg_prior, EB_K["ppg"]).where(
        (df["season_apps"] > 0) | (df.get("past_90s", 0) > 0), 0)
    gws_f = pd.to_numeric(df["gws"], errors="coerce").fillna(0) if "gws" in df.columns else pd.Series(0.0, index=df.index)
    if FORM_PER_APP and "pts_trim_app" in df.columns:
        # projections apply the chance of playing separately, so recent form here is per GW he played
        n_app = pd.to_numeric(df["gws_app"], errors="coerce").fillna(0)
        pta = pd.to_numeric(df["pts_trim_app"], errors="coerce").fillna(0)
        df["pts_trim_eb"] = eb(pta * n_app, n_app, df["season_ppg_eb"], EB_K["form"]).where(n_app > 0, df["season_ppg_eb"])
    else:
        df["pts_trim_eb"] = eb(df["pts_trim"] * gws_f, gws_f, df["season_ppg_eb"], EB_K["form"]).where(gws_f > 0, df["pts_trim"])

    chance = df["chance_of_playing_next_round"]
    df["available"] = (df["status"] == "a") & (chance.isna() | (chance >= 75))

    # Percentile within position so GKP/DEF/MID/FWD are scored on their own scale
    # Percentile within position, measured against REGULAR starters only. Ranking against every
    # player lets non-playing squad fillers (0 pts) make a poor regular look average.
    comps = {
        "form": pct_vs_regulars(df, "pts_trim"),
        "xgi": pct_vs_regulars(df, "xgi_per_90"),
        "fixtures": pct_vs_regulars(df, "fixture_ease"),
        "minutes": pct_vs_regulars(df, "minutes_share"),
    }
    for k, v in comps.items():
        df[f"pct_{k}"] = v  # kept for transfer reasoning
    df["score"] = sum(WEIGHTS[k] * v for k, v in comps.items()) * 100
    df.loc[~df["available"], "score"] *= 0.5  # doubtful/injured players sink but stay visible
    df["score"] = df["score"].round(1)
    if TEAM_PRIOR:
        ratings, _ = team_strength(with_team_xg(data["fixtures"], data["player_gw_history"]), teams)
        df["team_att"] = df["team_id"].map(ratings.set_index("team_id")["att"]).fillna(1.0)
    df["model_ppm"] = underlying_model(df, data["player_gw_history"], data["fixtures"])
    df["xp"] = projected_points(df, horizon)
    df["xp_base"] = underlying_points(df)
    df["play"] = play_factor(df).round(3)
    # Stand-in penalty taker: established takers' xG already includes their penalties, so no bonus for them;
    # but when a club's first choice is unavailable, the next available taker inherits the penalties.
    df["pen_standin"] = penalty_standin(df)
    bonus = df["pen_standin"] * df["play"]
    df["xp_base"] = (df["xp_base"] + bonus).round(2)
    df["xp"] = (df["xp"] + bonus * df["n_fix"].fillna(0) / max(horizon, 1)).round(2)
    df["xp_raw"], df["xp_base_raw"] = df["xp"], df["xp_base"]
    if CALIBRATION:
        a, b = cal_cols(df["position"])
        df["xp"] = (a * df["play"] * df["n_fix"] / max(horizon, 1) + b * df["xp_raw"]).round(2)
        df["xp_base"] = (a * df["play"] + b * df["xp_base_raw"]).round(2)
    played = team_games_played(data["fixtures"])
    bo = [ban_outlook(getattr(r, "yellow_cards", np.nan), getattr(r, "minutes", np.nan), r.minutes_share,
                      played.get(r.team_id, 0), r.n_fix) for r in df.itertuples()]
    df["ban_prob"] = [b["prob"] for b in bo]
    df["ban_missed"] = [b["missed"] for b in bo]
    df["ban_needed"] = [b["needed"] for b in bo]
    df["ban_cutoff"] = [b["cutoff"] for b in bo]
    df["ban_len"] = [b["ban"] for b in bo]
    # price-change watch (information only)
    po = price_outlook(players, data["player_gw_history"], price_model(data["player_gw_history"]))
    if len(po):
        df = df.merge(po, on="player_id", how="left")

    return df.sort_values("score", ascending=False).reset_index(drop=True)


def projected_points(df: pd.DataFrame, horizon: int) -> pd.Series:
    """Projected points per GW over the fixture horizon.

    base  = see underlying_points (underlying model, robust recent form, season pts/match)
    x fixtures  : team-strength model per fixture (POS_MIX of team expected goals vs average, clean-sheet
                  chance vs average, and a flat part), summed over the horizon / horizon (blanks, doubles);
                  falls back to FPL's FDR (1.25 - 0.13 * (FDR - 1)) if there are no results yet
    x playing   : start share (60+ mins = 1, 1-59 = 0.5); flagged players x chance of playing (0 if red)
    """
    if "att_sum" in df.columns and df["att_sum"].notna().any():
        # team-strength model: attack share x team expected goals, CS share x clean-sheet chance
        mix = df["position"].map(POS_MIX)
        att = df["att_sum"].fillna(df["n_fix"])
        cs = df["cs_sum"].fillna(df["n_fix"])
        fixtures = (mix.map(lambda m: m["att"]) * att + mix.map(lambda m: m["cs"]) * cs
                    + mix.map(lambda m: m["flat"]) * df["n_fix"]) / max(horizon, 1)
        fixtures = fixtures.clip(lower=0, upper=2.5)
    else:
        fdr = df["avg_fdr"].fillna(3.0)
        fixtures = (FDR_MULT[0] - FDR_MULT[1] * (fdr - 1)) * (df["n_fix"] / max(horizon, 1))
    return (underlying_points(df) * fixtures).round(2)


GOAL_PTS = {"GKP": 6, "DEF": 6, "MID": 5, "FWD": 4}

# Penalties. FPL's expected_goals already include penalties a player has taken, so an established taker's
# projection prices them in; the per-match history can't separate them (xG is per match, not per shot).
# What history can't see is a change of taker: PEN_RATE x PEN_XG x goal points per match goes to the stand-in
# when the first choice is unavailable. PEN_RATE ~ Premier League average (~105 penalties a season).
PEN_RATE = 0.14   # penalties awarded per team per match
PEN_XG = 0.79     # expected goals per penalty


def penalty_standin(df: pd.DataFrame) -> pd.Series:
    """Expected penalty points per match for a club's stand-in taker (0 for everyone else): the most-preferred
    regular (starts 50%+, available) behind the first choice, weighted by the chance the first choice isn't
    playing (1 - his chance of playing: 1 if injured, ~0 if nailed)."""
    out = pd.Series(0.0, index=df.index)
    if "penalties_order" not in df.columns:
        return out
    order = pd.to_numeric(df["penalties_order"], errors="coerce")
    ok = df["available"] & (df["minutes_share"] >= 0.5)
    play = play_factor(df)
    for tid, g in df[order.notna()].assign(o=order).groupby("team_id"):
        g = g.sort_values("o")
        if g.iloc[0]["o"] != 1:
            continue
        absent = 1.0 - float(play.loc[g.index[0]])
        stand = g.iloc[1:][ok.loc[g.index[1:]]]
        if absent > 0.05 and len(stand):
            i = stand.index[0]
            out.loc[i] = round(absent * PEN_RATE * PEN_XG * GOAL_PTS.get(df.at[i, "position"], 4), 3)
    return out


CS_PTS = {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0}

# Empirical-Bayes shrinkage (LEARNING.md 2026-12-08). Each rate is pulled towards its prior average:
#   shrunk = (his total + prior rate x k) / (his games + k)
# k = how many games of evidence the prior counts for, x EB_STRENGTH (0 = off). Priors: position averages for
# player rates, the league average for team rates, his own (shrunk) season rate for recent form.
EB_STRENGTH = 1.0
TEAM_PRIOR = 1.0   # xG/xA shrink towards the position average x his team's attack rating (0 = league-wide average)
# Last season as the prior (FPL's history_past, known before GW1): each player's own rates replace the position
# average as the starting point the shrinkage pulls towards, weighted by how much he played last season.
LAST_SEASON_PRIOR = True
PAST_K = 10.0          # last season's rates count fully once he played ~PAST_K x 90 mins x 3 (weight = 90s / (90s + PAST_K))
PAST_MIN_K = 3.0       # GWs' worth of last season's start rate mixed into the start share, fading out ...
PAST_FADE_GWS = 8      # ... linearly over the first PAST_FADE_GWS GWs (by then this season's minutes decide)
FORM_PER_APP = True   # recent form for projections per GW played (the chance of playing is applied separately)
EB_K = {"per90": 6.0, "per_match": 6.0, "team": 4.0, "ppg": 4.0, "form": 2.0}


def eb(total, n, prior, k):
    """Shrink total/n towards prior with k pseudo-observations (k = EB_K[...] x EB_STRENGTH)."""
    k = k * EB_STRENGTH
    total = pd.to_numeric(total, errors="coerce").fillna(0)
    n = pd.to_numeric(n, errors="coerce").fillna(0)
    denom = n + k
    return ((total + prior * k) / denom.where(denom > 0)).fillna(prior if not isinstance(prior, pd.Series) else prior)


def last_season(data: dict) -> pd.DataFrame:
    """Per player, his most recent past Premier League season (FPL history_past): past_mins, past_90s, past_pts,
    past_xg, past_xa, past_starts. Empty if the extract hasn't stored it or LAST_SEASON_PRIOR is off."""
    past = data.get("player_history_past")
    cols = ["player_id", "past_mins", "past_90s", "past_pts", "past_xg", "past_xa", "past_starts"]
    if not LAST_SEASON_PRIOR or past is None or not len(past) or "season_name" not in past.columns:
        return pd.DataFrame(columns=cols)
    p = past[past["season_name"] == past["season_name"].max()].copy()
    num = lambda c: pd.to_numeric(p[c], errors="coerce").fillna(0) if c in p.columns else 0.0
    out = pd.DataFrame({"player_id": p["player_id"], "past_mins": num("minutes"), "past_pts": num("total_points"),
                        "past_xg": num("expected_goals"), "past_xa": num("expected_assists"), "past_starts": num("starts")})
    out["past_90s"] = out["past_mins"] / 90
    return out.drop_duplicates("player_id")[cols]


def with_past(prior: pd.Series, df: pd.DataFrame, past_rate: pd.Series) -> pd.Series:
    """Blend a position prior towards his own last-season rate, by how much he played last season."""
    if "past_90s" not in df.columns:
        return prior
    n = pd.to_numeric(df["past_90s"], errors="coerce").fillna(0)
    w = n / (n + PAST_K)
    return prior * (1 - w) + pd.to_numeric(past_rate, errors="coerce").fillna(0) * w


def pos_prior(df: pd.DataFrame, total: pd.Series, n: pd.Series) -> pd.Series:
    """Position-pooled rate (sum of totals / sum of exposure) mapped onto each player."""
    t = pd.DataFrame({"pos": df["position"].astype(object), "t": pd.to_numeric(total, errors="coerce").fillna(0),
                      "n": pd.to_numeric(n, errors="coerce").fillna(0)})
    g = t.groupby("pos")[["t", "n"]].sum()
    rate = (g["t"] / g["n"].where(g["n"] > 0)).fillna(0)
    return t["pos"].map(rate).astype(float)


DC_THRESHOLD = {"DEF": 10, "MID": 12, "FWD": 12}  # defensive contributions needed for 2 pts in a match
BLEND = {"model": 0.50, "recent": 0.35, "season": 0.15}


def underlying_model(df: pd.DataFrame, hist: pd.DataFrame, fixtures: pd.DataFrame) -> pd.Series:
    """Expected points per match (if he plays) from season underlying rates; hauls barely move it.

    2 (appearance) + xG/90 x goal pts + xA/90 x 3 + team clean-sheet rate x CS pts + bonus per match
    + share of games reaching the def-con threshold x 2 + saves/3 (GKP) - team goals conceded/2 (GKP/DEF).
    """
    pos = df["position"]
    mins = pd.to_numeric(df["minutes"], errors="coerce") if "minutes" in df.columns else df["season_mins"]
    mins = mins.fillna(df["season_mins"]).fillna(0)
    nineties = mins / 90
    apps_n = pd.to_numeric(df["season_apps"], errors="coerce").fillna(0)
    zero = pd.Series(0.0, index=df.index)

    def per90(col):     # per-90 rate, shrunk to his position's average by minutes played
        if col not in df.columns:
            return zero
        prior = pos_prior(df, df[col], nineties)
        if TEAM_PRIOR and col in ("expected_goals", "expected_assists") and "team_att" in df.columns:
            # attacking rates shrink towards the position average *at a club with his team's attack*
            prior = prior * df["team_att"].clip(0.5, 2.0) ** TEAM_PRIOR
        past_col = {"expected_goals": "past_xg", "expected_assists": "past_xa"}.get(col)
        if past_col and past_col in df.columns:   # ... or towards his own last-season rate
            prior = with_past(prior, df, df[past_col] / df["past_90s"].where(df["past_90s"] > 0))
        return eb(df[col], nineties, prior, EB_K["per90"])

    def per_match(col):  # per-appearance rate, shrunk to his position's average by appearances
        if col not in df.columns:
            return zero
        return eb(df[col], apps_n, pos_prior(df, df[col], apps_n), EB_K["per_match"])

    # team clean-sheet rate and goals conceded per game, from finished fixtures
    f = fixtures[fixtures["finished"].astype(bool)].dropna(subset=["team_h_score", "team_a_score"])
    conc = pd.concat([
        pd.DataFrame({"team_id": f["team_h_id"], "ga": f["team_a_score"]}),
        pd.DataFrame({"team_id": f["team_a_id"], "ga": f["team_h_score"]}),
    ])
    team = conc.groupby("team_id")["ga"].agg(cs=lambda g: float((g == 0).sum()), ga="sum", n="size")
    lg_cs = team["cs"].sum() / max(team["n"].sum(), 1) if len(team) else 0.25
    lg_ga = team["ga"].sum() / max(team["n"].sum(), 1) if len(team) else 1.4
    team["cs_rate"] = eb(team["cs"], team["n"], lg_cs, EB_K["team"])   # shrunk to the league average
    team["gc_pg"] = eb(team["ga"], team["n"], lg_ga, EB_K["team"])
    cs_rate = df["team_id"].map(team["cs_rate"]).fillna(lg_cs)
    gc_pg = df["team_id"].map(team["gc_pg"]).fillna(lg_ga)

    # share of appearances reaching the defensive-contribution threshold
    if "defensive_contribution" in hist.columns:
        h = hist[pd.to_numeric(hist["minutes"], errors="coerce") > 0].merge(df[["player_id", "position"]], on="player_id")
        # explicit numbers on both sides: with pyarrow-backed text (pandas 3) a mapped column can stay text
        thr = pd.to_numeric(h["position"].astype(object).map(DC_THRESHOLD), errors="coerce")
        dc = pd.to_numeric(h["defensive_contribution"], errors="coerce")
        h = h.assign(hit=(dc >= thr) & thr.notna())
        hits = df["player_id"].map(h.groupby("player_id")["hit"].sum()).fillna(0)
        n_dc = df["player_id"].map(h.groupby("player_id").size()).fillna(0)
        dc_rate = eb(hits, n_dc, pos_prior(df, hits, n_dc), EB_K["per_match"])
    else:
        dc_rate = pd.Series(0.0, index=df.index)

    df["model_cs"] = (cs_rate * pos.astype(object).map(CS_PTS)).where(df["season_apps"] > 0, 0).fillna(0)
    model = (
        2
        + per90("expected_goals") * pos.map(GOAL_PTS)
        + per90("expected_assists") * 3
        + cs_rate * pos.map(CS_PTS)
        + per_match("bonus")
        + dc_rate * 2
        + (per_match("saves") / 3).where(pos == "GKP", 0)
        - (gc_pg / 2).where(pos.isin(["GKP", "DEF"]), 0)
    )
    return model.where(df["season_apps"] > 0, 0).round(2)


def underlying_points(df: pd.DataFrame) -> pd.Series:
    """Expected pts/GW ignoring fixtures: 50% underlying model + 35% robust recent form + 15% season
    pts/match, x expected appearance (minutes model) x injury-flag chance. FPL form is not used (one haul
    inflates it)."""
    recent = df["pts_trim_eb"] if "pts_trim_eb" in df.columns else df["pts_trim"]
    season = df["season_ppg_eb"] if "season_ppg_eb" in df.columns else df["season_ppg"]
    base = BLEND["model"] * df["model_ppm"] + BLEND["recent"] * recent + BLEND["season"] * season
    play, p60 = minutes_cols(df)
    chance = df["chance_of_playing_next_round"].where(~df["available"])
    fit = (chance.fillna(100) / 100).where(~df["available"], 1)
    out = base * play * fit
    # Clean-sheet points only come with 60+ minutes: the model's clean-sheet part scales with the chance of
    # 60+, not with the expected appearance (a sub-60 game counts half).
    if "model_cs" in df.columns and p60 is not None:
        p60 = p60.fillna(df["minutes_share"]).clip(0, 1)
        out = out + BLEND["model"] * df["model_cs"] * (p60 - play) * fit
    return out.clip(lower=0).round(2)


# --------------------------------------------------------------------------- FPL team import

FPL_API = "https://fantasy.premierleague.com/api"
MAX_FREE_TRANSFERS = 5
FT_KEEPING_CHIPS = {"wildcard", "freehit"}  # transfers in these GWs don't use free transfers


def fetch_json(path: str, timeout: int = 15):
    import requests  # local import keeps the module light for tests
    r = requests.get(f"{FPL_API}/{path}", timeout=timeout,
                     headers={"User-Agent": "Mozilla/5.0 (personal fpl-picks project)"})
    r.raise_for_status()
    return r.json()


def fetch_fpl_team(team_id: int, gw: int, fetch=None) -> dict:
    """A manager's public squad for gameweek `gw`, plus bank, team value and season history.

    Public endpoints only, so no login. Picks reflect the team for `gw` (transfers made for a later
    deadline aren't public until it passes). If a Free Hit was played in `gw`, the previous GW's
    squad is used, since the Free Hit team reverts.
    """
    fetch = fetch or globals()["fetch_json"]
    entry = fetch(f"entry/{team_id}/")
    picks_ = fetch(f"entry/{team_id}/event/{gw}/picks/")
    used_gw = gw
    if picks_.get("active_chip") == "freehit" and gw > 1:
        used_gw = gw - 1
        picks_ = fetch(f"entry/{team_id}/event/{used_gw}/picks/")
    eh = picks_.get("entry_history") or {}
    history = fetch(f"entry/{team_id}/history/")
    return {
        "team_id": int(team_id),
        "team_name": entry.get("name", ""),
        "manager": f"{entry.get('player_first_name', '')} {entry.get('player_last_name', '')}".strip(),
        "gw": used_gw,
        "player_ids": [int(p["element"]) for p in picks_.get("picks", [])],
        "bank": round((eh.get("bank") or 0) / 10, 1),
        "value": round((eh.get("value") or 0) / 10, 1),
        "history": history.get("current", []),
        "chips": history.get("chips", []),
    }


def roll_free_transfers(ft: int, ft_gw: int, to_gw: int, history: list | None = None,
                        chips: list | None = None) -> int:
    """Free transfers for `to_gw`, given `ft` free transfers for `ft_gw`.

    Each gameweek: free transfers used = transfers made that GW (none in a Wildcard/Free Hit week),
    then +1 for the next GW, capped at MAX_FREE_TRANSFERS. Without history no transfers are assumed.
    """
    made = {h["event"]: int(h.get("event_transfers", 0)) for h in (history or [])}
    chip_gws = {c["event"] for c in (chips or []) if c.get("name") in FT_KEEPING_CHIPS}
    for g in range(ft_gw, to_gw):
        used = 0 if g in chip_gws else made.get(g, 0)
        ft = min(MAX_FREE_TRANSFERS, max(ft - used, 0) + 1)
    return int(max(0, min(ft, MAX_FREE_TRANSFERS)))


def hit_cost(planned: int, free: int) -> int:
    """Points deducted for transfers beyond the free ones (4 each)."""
    return 4 * max(0, planned - free)


# --------------------------------------------------------------------------- cup & European congestion

COMP_CODES = {"FA Cup": "FAC", "Carabao Cup": "CC", "Champions League": "UCL",
              "Europa League": "UEL", "Conference League": "UECL"}
ROUND_CODES = {
    "first round": "R1", "second round": "R2", "third round": "R3", "fourth round": "R4", "fifth round": "R5",
    "sixth round": "QF", "quarterfinals": "QF", "semifinals": "SF", "final": "F", "league phase": "LP",
    "group stage": "GS", "round of 32": "R32", "round of 16": "R16", "knockout round playoffs": "PO",
    "knockout phase playoffs": "PO", "playoffs": "PO", "playoff round": "PO",
}


def round_code(label: str) -> str:
    key = (label or "").lower()
    for k, v in ROUND_CODES.items():
        if key.startswith(k):
            return v + (" L2" if "2nd leg" in key else " L1" if "1st leg" in key else "")
    return "".join(w[0] for w in key.split()[:3]).upper()


def team_cup_games(cup: pd.DataFrame, teams: pd.DataFrame, upcoming_only: bool = True,
                   now: pd.Timestamp | None = None) -> pd.DataFrame:
    """One row per PL club per cup/European match (from cup_fixtures).

    Columns: team_id, competition, code (FAC/CC/UCL/UEL/UECL), round, rcode, kickoff (UTC),
    venue (H/A), opponent, gameweek (the FPL GW whose deadline window contains the kickoff),
    short ("CC QF"), detail ("Carabao Cup Quarterfinals v Liverpool (A), Wed 16 Dec 20:00").
    """
    cols = ["team_id", "competition", "code", "round", "rcode", "kickoff", "venue", "opponent",
            "gameweek", "short", "detail", "completed"]
    if cup is None or cup.empty:
        return pd.DataFrame(columns=cols)
    now = now or pd.Timestamp.now(tz="UTC")
    short_by_id = teams.set_index("team_id")["short_name"].to_dict()
    rows = []
    for m in cup.itertuples():
        ko = pd.Timestamp(m.kickoff_utc)
        ko = ko.tz_localize("UTC") if ko.tzinfo is None else ko
        done = bool(getattr(m, "completed", False))
        if upcoming_only and (done or ko < now - pd.Timedelta(hours=3)):
            continue
        for side, opp_side, venue in (("home", "away", "H"), ("away", "home", "A")):
            tid = getattr(m, f"{side}_team_id")
            if pd.isna(tid):
                continue
            opp_id = getattr(m, f"{opp_side}_team_id")
            opp = short_by_id.get(int(opp_id)) if pd.notna(opp_id) else getattr(m, f"{opp_side}_name")
            code = COMP_CODES.get(m.competition, m.competition[:3].upper())
            rc = round_code(m.round)
            local = ko.tz_convert("Europe/London")
            gw = getattr(m, "fpl_gw_window", None)
            rows.append({
                "team_id": int(tid), "competition": m.competition, "code": code, "round": m.round, "rcode": rc,
                "kickoff": ko, "venue": venue, "opponent": opp,
                "gameweek": int(gw) if gw is not None and pd.notna(gw) else None,
                "short": f"{code} {rc}".strip(),
                "detail": f"{m.competition} {m.round} v {opp} ({venue}), {local:%a %d %b %H:%M}",
                "completed": done,
            })
    return pd.DataFrame(rows, columns=cols).sort_values("kickoff").reset_index(drop=True)


# --------------------------------------------------------------------------- blanks & doubles

# Cup dates that can clash with PL weekends. A PL fixture that weekend involving a club still in
# that round is at risk of postponement (a blank), usually replayed in a later free midweek (a double).
# Dates: FA (thefa.com round dates 2026-27) and EFL (Carabao Cup final). "replay_gws" = where the
# published 2026-27 forecasts (Fantasy Football Hub / Scout) expect the postponed games to go.
CLASH_EVENTS = [
    {"key": "cc_final", "competition": "Carabao Cup", "stage": "Final", "date": "2027-03-21",
     "label": "Carabao Cup final", "replay_gws": [32]},
    {"key": "fa_qf", "competition": "FA Cup", "stage": "Quarterfinals", "date": "2027-04-03",
     "label": "FA Cup quarter-finals", "replay_gws": []},
    {"key": "fa_sf", "competition": "FA Cup", "stage": "Semifinals", "date": "2027-04-24",
     "label": "FA Cup semi-finals", "replay_gws": [35, 36]},
]
# Knockout stages in order with the number of teams in each.
STAGES = {
    "Carabao Cup": [("Third Round", 32), ("Fourth Round", 16), ("Quarterfinals", 8), ("Semifinals", 4), ("Final", 2)],
    "FA Cup": [("Third Round", 64), ("Fourth Round", 32), ("Fifth Round", 16), ("Quarterfinals", 8),
               ("Semifinals", 4), ("Final", 2)],
}
STAGE_ALIASES = {"sixth round": "Quarterfinals", "round of 16": "Fifth Round"}


def _stage_index(competition: str, round_label: str) -> int | None:
    label = (round_label or "").lower()
    label = next((v.lower() for k, v in STAGE_ALIASES.items() if label.startswith(k)), label)
    for i, (name, _) in enumerate(STAGES.get(competition, [])):
        if label.startswith(name.lower()):
            return i
    return None


def cup_status(cup: pd.DataFrame, teams: pd.DataFrame) -> pd.DataFrame:
    """For each PL club and domestic cup: alive?, current stage, and the stage's size.

    From each club's own cup matches (cup_fixtures): the last match decides it. Lost a completed
    tie (not a first leg) -> out; won -> into the next stage; not played yet -> at that stage.
    No FA Cup matches for any PL club yet -> every club is alive at the Third Round (64 teams).
    """
    rows = []
    for comp, stages in STAGES.items():
        c = cup[cup["competition"] == comp] if cup is not None and len(cup) else pd.DataFrame()
        any_pl = len(c) > 0
        for t in teams.itertuples():
            if not any_pl:
                if comp == "FA Cup":
                    rows.append({"team_id": t.team_id, "competition": comp, "alive": True, "stage_idx": 0,
                                 "stage": stages[0][0], "stage_size": stages[0][1], "note": "enters in the Third Round"})
                continue
            # team ids are blank (NA) for non-PL clubs, so compare NA-safely
            home_ids = pd.to_numeric(c["home_team_id"], errors="coerce")
            away_ids = pd.to_numeric(c["away_team_id"], errors="coerce")
            m = c[((home_ids == t.team_id) | (away_ids == t.team_id)).fillna(False).astype(bool)].sort_values("kickoff_utc")
            if m.empty:
                rows.append({"team_id": t.team_id, "competition": comp, "alive": False, "stage_idx": None,
                             "stage": None, "stage_size": None, "note": "out (or not entered)"})
                continue
            last = m.iloc[-1]
            idx = _stage_index(comp, last["round"])
            first_leg = "1st" in str(last["round"]) or "L1" in str(last["round"])
            h_id = last["home_team_id"]
            is_home = bool(pd.notna(h_id) and int(h_id) == int(t.team_id))
            my_name = last["home_name"] if is_home else last["away_name"]
            if bool(last["completed"]) and not first_leg and last["winner_name"]:
                won = last["winner_name"] == my_name
                if not won:
                    rows.append({"team_id": t.team_id, "competition": comp, "alive": False, "stage_idx": idx,
                                 "stage": last["round"], "stage_size": None, "note": f"out in the {last['round']}"})
                    continue
                idx = None if idx is None else idx + 1
            if idx is None or idx >= len(stages):
                rows.append({"team_id": t.team_id, "competition": comp, "alive": idx is not None, "stage_idx": idx,
                             "stage": "Winners" if idx is not None else last["round"], "stage_size": None, "note": ""})
                continue
            rows.append({"team_id": t.team_id, "competition": comp, "alive": True, "stage_idx": idx,
                         "stage": stages[idx][0], "stage_size": stages[idx][1], "note": ""})
    return pd.DataFrame(rows, columns=["team_id", "competition", "alive", "stage_idx", "stage", "stage_size", "note"])


def reach_probability(status_row, target_stage: str, competition: str) -> float:
    """Chance a club reaches `target_stage`: places there / teams at its current stage (equal odds)."""
    if status_row is None or not status_row["alive"] or status_row["stage_idx"] is None:
        return 0.0
    stages = STAGES[competition]
    target = next(i for i, (n, _) in enumerate(stages) if n == target_stage)
    if status_row["stage_idx"] >= target:
        return 1.0
    return min(1.0, stages[target][1] / status_row["stage_size"])


def blank_double_outlook(fixtures: pd.DataFrame, gameweeks: pd.DataFrame, teams: pd.DataFrame,
                         cup: pd.DataFrame | None, from_gw: int) -> dict:
    """Confirmed and predicted blanks/doubles from `from_gw` to the end of the season.

    Returns {"confirmed": DataFrame(team_id, gameweek, n_fix, kind), "unscheduled": DataFrame,
             "predicted": DataFrame(team_id, gameweek, kind, prob, reason, event),
             "cup_status": DataFrame, "events": list of clash events with their GW and at-risk fixtures}.
    """
    gws = sorted(int(g) for g in gameweeks["gameweek"] if g >= from_gw)
    f = fixtures.copy()
    f["kickoff_time"] = pd.to_datetime(f["kickoff_time"], utc=True)
    sched = f.dropna(subset=["gameweek"])
    sched = sched.assign(gameweek=sched["gameweek"].astype(int))
    per = pd.concat([
        sched[["team_h_id", "gameweek"]].rename(columns={"team_h_id": "team_id"}),
        sched[["team_a_id", "gameweek"]].rename(columns={"team_a_id": "team_id"}),
    ]).groupby(["team_id", "gameweek"]).size().rename("n_fix").reset_index()
    grid = pd.MultiIndex.from_product([teams["team_id"], gws], names=["team_id", "gameweek"]).to_frame(index=False)
    grid = grid.merge(per, how="left", on=["team_id", "gameweek"]).fillna({"n_fix": 0})
    grid["n_fix"] = grid["n_fix"].astype(int)
    confirmed = grid[grid["n_fix"] != 1].assign(kind=lambda d: d["n_fix"].map(lambda k: "blank" if k == 0 else "double"))

    unsched = f[f["gameweek"].isna()]
    status = cup_status(cup, teams)
    st_by = {(r.team_id, r.competition): r._asdict() for r in status.itertuples()}

    predicted, events = [], []
    for ev in CLASH_EVENTS:
        day = pd.Timestamp(ev["date"], tz="UTC")
        window = sched[(sched["kickoff_time"] >= day - pd.Timedelta(days=1)) & (sched["kickoff_time"] < day + pd.Timedelta(days=2))]
        info = dict(ev, gameweek=int(window["gameweek"].mode().iloc[0]) if len(window) else None, fixtures=[])
        for fx in window.itertuples():
            ph = reach_probability(st_by.get((fx.team_h_id, ev["competition"])), ev["stage"], ev["competition"])
            pa = reach_probability(st_by.get((fx.team_a_id, ev["competition"])), ev["stage"], ev["competition"])
            p = 1 - (1 - ph) * (1 - pa)
            if p <= 0:
                continue
            info["fixtures"].append({"home": fx.team_h_id, "away": fx.team_a_id, "gameweek": int(fx.gameweek), "prob": p})
            for tid in (fx.team_h_id, fx.team_a_id):
                predicted.append({"team_id": tid, "gameweek": int(fx.gameweek), "kind": "blank", "prob": p,
                                  "reason": ev["label"], "event": ev["key"]})
                for rg in ev["replay_gws"][:1]:  # first forecast slot
                    if rg >= from_gw:
                        predicted.append({"team_id": tid, "gameweek": rg, "kind": "double", "prob": p,
                                          "reason": f"{ev['label']} postponement replayed (forecast)", "event": ev["key"]})
        events.append(info)
    pred = pd.DataFrame(predicted, columns=["team_id", "gameweek", "kind", "prob", "reason", "event"])
    if len(pred):  # same team/GW/kind from several fixtures: keep the highest chance
        pred = pred.sort_values("prob", ascending=False).drop_duplicates(["team_id", "gameweek", "kind", "event"])
    return {"confirmed": confirmed.reset_index(drop=True), "unscheduled": unsched, "predicted": pred,
            "cup_status": status, "events": events}


# --------------------------------------------------------------------------- chip planner

def optimise_squad(pool: pd.DataFrame, budget: float, value: str = "xp", bench_weight: float = 0.1,
                   cost: str = "cost") -> list[int]:
    """Best 15 (2 GK, 5 DEF, 5 MID, 3 FWD, max 3 per club, total cost <= budget) maximising the best XI's points,
    captain counted twice, plus bench_weight x the bench. Exact (integer programme). Returns player ids."""
    from scipy.optimize import Bounds, LinearConstraint, milp
    p = pool.reset_index(drop=True)
    n = len(p)
    v = p[value].astype(float).clip(lower=0).to_numpy()
    # variables: x (in squad), s (starts), c (captain)
    obj = -np.concatenate([bench_weight * v, (1 - bench_weight) * v, v])
    rows, lo, hi = [], [], []

    def add(coef_x=None, coef_s=None, coef_c=None, lb=-np.inf, ub=np.inf):
        z = np.zeros(n)
        rows.append(np.concatenate([z if coef_x is None else coef_x, z if coef_s is None else coef_s,
                                    z if coef_c is None else coef_c]))
        lo.append(lb); hi.append(ub)

    pos = p["position"].astype(object).to_numpy()
    for ps, k in SQUAD_SLOTS.items():
        m = (pos == ps).astype(float)
        add(coef_x=m, lb=k, ub=k)
        add(coef_s=m, lb=FORMATION_MIN[ps], ub=FORMATION_MAX[ps])
    add(coef_s=np.ones(n), lb=XI_SIZE, ub=XI_SIZE)
    add(coef_c=np.ones(n), lb=1, ub=1)
    add(coef_x=p[cost].astype(float).to_numpy(), ub=budget + 1e-6)
    for tid in p["team_id"].unique():
        add(coef_x=(p["team_id"] == tid).astype(float).to_numpy(), ub=MAX_PER_TEAM)
    eye = np.eye(n)   # links: s <= x (starts only if in the squad), c <= s (captain must start)
    A_link = np.vstack([np.hstack([-eye, eye, np.zeros((n, n))]), np.hstack([np.zeros((n, n)), -eye, eye])])
    cons = [LinearConstraint(np.array(rows), lo, hi), LinearConstraint(A_link, -np.inf, 0)]
    res = milp(obj, constraints=cons, integrality=np.ones(3 * n), bounds=Bounds(0, 1),
               options={"time_limit": 60})
    if res.x is None:
        raise RuntimeError(f"squad optimiser found no solution ({res.message})")
    x = res.x[:n] > 0.5
    return [int(i) for i in p.loc[x, "player_id"]]


def chip_squad(pool: pd.DataFrame, squad_ids: list[int], factors: pd.DataFrame, gws: list[int], budget: float,
               bench_weight: float = 0.0) -> tuple[list[int], pd.DataFrame]:
    """Best 15 the budget can buy for the GWs in `gws` (average expected points per GW over them): a Free Hit team
    (one GW, bench ignored) or a Wildcard team (the GWs from that week, bench counts a little). Players flagged
    unavailable are left out unless already in your squad. Returns (player ids, candidate table with `pts`)."""
    pts = squad_gw_points(pool, factors[factors["gameweek"].isin(gws)])
    if pts.empty:
        return [], pd.DataFrame()
    per = pts.groupby("player_id")["pts"].sum().div(len(gws)).rename("pts").reset_index()
    keep = ["player_id", "web_name", "team_id", "position", "price"] + (["available"] if "available" in pool.columns else [])
    cand = per.merge(pool[keep], on="player_id", how="left").dropna(subset=["price"])
    if "available" in cand.columns:
        cand = cand[cand["available"].fillna(False).astype(bool) | cand["player_id"].isin(squad_ids)]
    cand = cand.assign(cost=cand["price"])
    ids = optimise_squad(cand, budget, value="pts", bench_weight=bench_weight)
    return ids, cand


def free_hit_gain(pool: pd.DataFrame, squad_ids: list[int], factors: pd.DataFrame, gw: int, budget: float) -> float:
    """Free Hit value for one GW: the best squad the budget can buy for that GW alone (XI + captain) minus your own
    XI + captain that GW. Uses the shared optimiser; 0 if it can't run."""
    try:
        ids, cand = chip_squad(pool, squad_ids, factors, [gw], budget)
    except Exception:
        return 0.0
    if not ids:
        return 0.0

    def xi_cap(g):
        xi, _ = best_xi(g)
        return float(xi["pts"].sum() + xi["pts"].max()) if len(xi) else 0.0
    return round(max(0.0, xi_cap(cand[cand["player_id"].isin(ids)]) - xi_cap(cand[cand["player_id"].isin(squad_ids)])), 1)


def chip_team(pool: pd.DataFrame, squad_ids: list[int], long: pd.DataFrame, outlook: dict, chip: str, gw: int,
              budget: float) -> list[int]:
    """The team behind a Free Hit or Wildcard recommendation: Free Hit = best for that GW alone; Wildcard = best over
    WILDCARD_GWS GWs from that week (bench at 10%). Empty for other chips (they use your squad)."""
    if chip == "freehit":
        gws, bw = [gw], 0.0
    elif chip == "wildcard":
        gws, bw = list(range(gw, min(38, gw + WILDCARD_GWS - 1) + 1)), 0.1
    else:
        return []
    ids, _ = chip_squad(pool, squad_ids, team_gw_factor(long, outlook, gws), gws, budget, bw)
    return ids


WILDCARD_GWS = 5   # a Wildcard team is built for this many GWs from its week (same horizon as transfers)


HALF_SPLIT = 19  # first chip set must be used by this GW; second set from HALF_SPLIT + 1
CHIPS = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost", "3xc": "Triple Captain"}
FORMATION_MIN = {"GKP": 1, "DEF": 3, "MID": 2, "FWD": 1}
XI_SIZE = 11


def chip_half(gw: int) -> int:
    return 1 if gw <= HALF_SPLIT else 2


def chips_available(chips_played: list[dict] | None, manual_used: set[str] | None = None) -> dict:
    """{(chip, half): "available" | "used GWn"} from FPL history chips and/or manual ticks ("bboost1")."""
    out = {(c, h): "available" for c in CHIPS for h in (1, 2)}
    for ch in chips_played or []:
        name, ev = ch.get("name"), ch.get("event")
        if name in CHIPS and ev:
            out[(name, chip_half(int(ev)))] = f"used GW{ev}"
    for key in manual_used or set():
        c, h = key[:-1], int(key[-1])
        if (c, h) in out and out[(c, h)] == "available":
            out[(c, h)] = "used"
    return out


def _pos_mult(rows: pd.DataFrame, pos: str) -> pd.Series:
    """Per-fixture multiplier for a position: team-strength mix if available, else the FDR formula."""
    if "att_f" in rows.columns and rows["att_f"].notna().any():
        m = POS_MIX[pos]
        return (m["att"] * rows["att_f"].fillna(1.0) + m["cs"] * rows["cs_f"].fillna(1.0) + m["flat"])
    return FDR_MULT[0] - FDR_MULT[1] * (rows["fdr"].fillna(3) - 1)


def team_gw_factor(long: pd.DataFrame, outlook: dict, gws: list[int]) -> pd.DataFrame:
    """Expected fixture factor per team per GW. `factor` = expected number of fixtures (blank 0, double 2;
    predicted blanks/doubles weighted by their chance); `f_GKP` .. `f_FWD` = that GW's points multiplier
    for each position from the team-strength model (sum over its fixtures, 1.0 = one average fixture)."""
    up = long[long["gameweek"].isin(gws) & ~long["finished"]].copy()
    for pos in POS_MIX:
        up[f"f_{pos}"] = _pos_mult(up, pos)
    cols = ["factor"] + [f"f_{p}" for p in POS_MIX]
    up["factor"] = 1.0
    f = up.groupby(["team_id", "gameweek"])[cols].sum()
    grid = pd.MultiIndex.from_product([sorted(long["team_id"].unique()), gws], names=["team_id", "gameweek"])
    f = f.reindex(grid, fill_value=0.0)
    pred = outlook.get("predicted") if outlook else None
    if pred is not None and len(pred):
        for r in pred.itertuples():
            key = (r.team_id, r.gameweek)
            if key not in f.index:
                continue
            sign = -1 if r.kind == "blank" else 1
            for c in cols:  # an average fixture is worth 1.0
                f.loc[key, c] = max(0.0, f.loc[key, c] + sign * r.prob)
    return f.reset_index()


def squad_gw_points(squad: pd.DataFrame, factors: pd.DataFrame) -> pd.DataFrame:
    """Expected points per squad player per GW = underlying pts/GW (xp_base) x that GW's multiplier
    for the player's position."""
    gws = factors["gameweek"].unique()
    grid = pd.MultiIndex.from_product([squad["team_id"].unique(), gws], names=["team_id", "gameweek"])
    factors = factors.set_index(["team_id", "gameweek"]).reindex(grid, fill_value=0.0).reset_index()  # teams with no fixtures = blank
    m = squad[["player_id", "web_name", "position", "team_id", "xp_base"]].merge(factors, on="team_id")
    mult = m.apply(lambda r: r[f"f_{r['position']}"], axis=1) if len(m) else pd.Series(dtype=float)
    if CALIBRATION and {"xp_base_raw", "play"} <= set(squad.columns):
        # calibrated: a x chance of playing x expected fixtures that GW + b x raw points
        extra = squad.set_index("player_id")[["xp_base_raw", "play"]]
        raw = m["player_id"].map(extra["xp_base_raw"]) * mult
        a, b = cal_cols(m["position"])
        m["pts"] = (a * m["player_id"].map(extra["play"]) * m["factor"] + b * raw).round(2)
    else:
        m["pts"] = (m["xp_base"] * mult).round(2)
    return m


FORMATION_MAX = {"GKP": 1, "DEF": 5, "MID": 5, "FWD": 3}


def best_xi(pts: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Best valid XI by expected points (1 GK, 3-5 DEF, 2-5 MID, 1-3 FWD) and the bench, best first
    (backup keeper last). Greedy is optimal here: fill each position's minimum with its best players,
    then the best remaining players that keep every position under its maximum."""
    p = pts.sort_values("pts", ascending=False)
    xi = []
    for pos, k in FORMATION_MIN.items():
        xi += list(p[p["position"] == pos].head(k).index)
    count = p.loc[xi, "position"].value_counts().to_dict()
    for idx, r in p.drop(index=xi).iterrows():
        if len(xi) >= XI_SIZE:
            break
        if count.get(r["position"], 0) < FORMATION_MAX[r["position"]]:
            xi.append(idx)
            count[r["position"]] = count.get(r["position"], 0) + 1
    bench = p.drop(index=xi)
    bench = pd.concat([bench[bench["position"] != "GKP"], bench[bench["position"] == "GKP"]])
    return p.loc[xi], bench


CAPTAIN_OPTIONS = 3   # captaincy candidates shown with reasons
CLOSE_CALL = 0.5      # bench vs XI gap (expected pts) worth flagging as a close call


def _fixture_note(long: pd.DataFrame, team_id: int, gw: int) -> tuple[str, list[dict]]:
    """'che (A)' style labels for a team's fixtures in a GW, plus each fixture's model numbers."""
    rows = long[(long["team_id"] == team_id) & (long["gameweek"] == gw) & ~long["finished"]]
    info = [{"label": r.label, "derby": getattr(r, "derby", ""), "xg_for": getattr(r, "xg_for", np.nan), "cs_prob": getattr(r, "cs_prob", np.nan),
             "win_prob": getattr(r, "win_prob", np.nan), "fdr": r.fdr} for r in rows.itertuples()]
    return (" + ".join(i["label"] for i in info) or "no fixture"), info


def _why(p, info: list[dict]) -> str:
    """Short reason for a player's expected points in one GW."""
    bits = []
    if not info:
        bits.append("blank: no fixture")
    elif len(info) > 1:
        bits.append(f"double: {' + '.join(i['label'] for i in info)}")
    for i in info[:2]:
        if i.get("derby"):
            bits.append(i["derby"])
        if pd.notna(i["xg_for"]):
            if p.position in ("GKP", "DEF"):
                bits.append(f"{i['label']}: clean sheet {i['cs_prob']:.0%}")
            else:
                bits.append(f"{i['label']}: team xG {i['xg_for']:.1f}, win {i['win_prob']:.0%}")
        else:
            bits.append(f"{i['label']}: difficulty {i['fdr']:.0f}")
    if pd.notna(getattr(p, "pts_trim", np.nan)):
        bits.append(f"form {p.pts_trim:.1f}")
    if getattr(p, "minutes_share", 1) < 0.8:
        bits.append(f"starts {p.minutes_share:.0%}")
    p60 = getattr(p, "p60", None)
    if p.position in ("GKP", "DEF", "MID") and p60 is not None and pd.notna(p60) and p60 < 0.8 and getattr(p, "minutes_share", 0) >= 0.5:
        bits.append(f"60+ mins in only {p60:.0%} of games (clean sheet needs 60')")
    ch = getattr(p, "chance_of_playing_next_round", np.nan)
    if pd.notna(ch) and ch < 100:
        bits.append(f"{ch:.0f}% chance of playing")
    return " · ".join(bits)


def gw_lineup(squad: pd.DataFrame, long: pd.DataFrame, outlook: dict | None, gw: int) -> dict:
    """Best XI, captain, vice-captain and bench order for one GW, with reasons.

    Expected points per player = underlying pts/GW (xp_base: model + robust form + season, x start share and
    chance of playing) x the GW's fixture multiplier for the player's position (team-strength model;
    0 for a blank, ~2 for a double). Captain = highest in the XI; vice = next.
    """
    factors = team_gw_factor(long, outlook or {}, [gw])
    pts = squad_gw_points(squad, factors)
    if pts.empty:
        return {}
    extra = [c for c in ("pts_trim", "minutes_share", "chance_of_playing_next_round", "p60", "early_off") if c in squad.columns]
    pts = pts.merge(squad[["player_id"] + extra], on="player_id", how="left")
    notes = {tid: _fixture_note(long, tid, gw) for tid in pts["team_id"].unique()}
    pts["fixture"] = pts["team_id"].map(lambda t: notes[t][0])
    pts["why"] = [_why(r, notes[r.team_id][1]) for r in pts.itertuples()]
    xi, bench = best_xi(pts)
    order = {"GKP": 0, "DEF": 1, "MID": 2, "FWD": 3}
    ranked = xi.sort_values("pts", ascending=False)
    cap, vice = ranked.iloc[0], ranked.iloc[1]
    out = {
        "gw": gw,
        "xi": xi.assign(o=xi["position"].map(order)).sort_values(["o", "pts"], ascending=[True, False]).drop(columns="o"),
        "bench": bench,
        "captain": cap, "vice": vice,
        "options": ranked.head(CAPTAIN_OPTIONS),
        "formation": "-".join(str(int((xi["position"] == p).sum())) for p in ("DEF", "MID", "FWD")),
        "xi_pts": round(xi["pts"].sum() + cap["pts"], 1),   # captain counted twice
    }
    # closest call: best outfield bench player vs weakest starter he could replace (formation permitting)
    calls = []
    for b in bench[bench["position"] != "GKP"].itertuples():
        for s_ in xi.sort_values("pts").itertuples():
            if s_.position == "GKP":
                continue
            cnt = xi["position"].value_counts().to_dict()
            cnt[s_.position] -= 1
            cnt[b.position] = cnt.get(b.position, 0) + 1
            if all(FORMATION_MIN[k] <= cnt.get(k, 0) <= FORMATION_MAX[k] for k in FORMATION_MIN):
                calls.append((s_.pts - b.pts, b, s_))
                break
    if calls:
        gap, b, s_ = min(calls, key=lambda c: c[0])
        if gap <= CLOSE_CALL:
            out["close_call"] = {"bench": b.web_name, "bench_pts": b.pts, "starter": s_.web_name, "starter_pts": s_.pts}
    gk = bench[bench["position"] == "GKP"]
    if len(gk):
        g_xi = xi[xi["position"] == "GKP"].iloc[0]
        out["gk_gap"] = round(g_xi["pts"] - gk.iloc[0]["pts"], 2)
    return out


def chip_plan(squad: pd.DataFrame, long: pd.DataFrame, outlook: dict, from_gw: int, last_gw: int = 38,
              pool: pd.DataFrame | None = None, budget: float | None = None) -> pd.DataFrame:
    """Per GW: your XI and bench expected points, best captain, blanks/doubles in the squad (confirmed, and expected
    including forecasts weighted by their chance), and the value of each chip (Bench Boost = bench points; Triple
    Captain = captain points; Free Hit = the larger of your XI's shortfall vs a normal week and, given `pool` and
    `budget`, how much a one-week team beats yours, for weeks where a Free Hit is in play: forecast or confirmed
    blanks/doubles, and the last FH_EXPIRY_GWS weeks of a half)."""
    gws = list(range(from_gw, last_gw + 1))
    factors = team_gw_factor(long, outlook, gws)
    pts = squad_gw_points(squad, factors)
    rows = []
    for gw in gws:
        g = pts[pts["gameweek"] == gw]
        if g.empty:
            continue
        xi, bench = best_xi(g)
        cap = xi.sort_values("pts", ascending=False).iloc[0]
        rows.append({
            "gameweek": gw, "half": chip_half(gw),
            "xi_pts": round(xi["pts"].sum(), 1), "bench_pts": round(bench["pts"].sum(), 1),
            "captain": cap["web_name"], "captain_pts": round(cap["pts"], 1),
            "blanking": int((g["factor"] < 0.5).sum()), "doubling": int((g["factor"] > 1.5).sum()),
            "blank_exp": round(float((1 - g["factor"]).clip(0, 1).sum()), 1),
            "double_exp": round(float((g["factor"] - 1).clip(0, 1).sum()), 1),
            "bench_names": ", ".join(bench["web_name"]),
        })
    plan = pd.DataFrame(rows)
    if plan.empty:
        return plan
    normal = plan["xi_pts"].median()
    plan["bb_value"] = plan["bench_pts"]
    plan["tc_value"] = plan["captain_pts"]
    plan["fh_value"] = (normal - plan["xi_pts"]).clip(lower=0).round(1)
    if pool is not None and budget is not None:
        ids = list(squad["player_id"])
        half_end = {1: HALF_SPLIT, 2: 38}
        for i, r in plan.iterrows():
            in_play = (r["blank_exp"] >= 1 or r["double_exp"] >= 1
                       or half_end[int(r["half"])] - int(r["gameweek"]) < FH_EXPIRY_GWS)
            if in_play:
                plan.at[i, "fh_value"] = max(float(r["fh_value"]),
                                             free_hit_gain(pool, ids, factors, int(r["gameweek"]), budget))
    return plan


FH_EXPIRY_GWS = 5     # an unused chip's last weeks in its half: use it or lose it (Free Hit: best one-week gain)
FH_MIN_BLANKING = 2   # Free Hit only when at least this many of your players blank (expected, forecasts included) ...
FH_MIN_SHORTFALL = 4  # ... and your XI is at least this many points short of a normal week
CHIP_ORDER = ["freehit", "bboost", "3xc"]  # placed in this order; one chip per GW


def chip_expiring(hp: pd.DataFrame, half: int) -> bool:
    """True when the plan reaches the half's last FH_EXPIRY_GWS weeks from its start (the chip must go soon)."""
    if hp is None or hp.empty:
        return False
    end = HALF_SPLIT if half == 1 else 38
    return end - int(hp["gameweek"].min()) < FH_EXPIRY_GWS


def _dgw_note(r) -> str:
    """Why this week: confirmed doubles, forecast ones (by expected count), or just the best fixtures."""
    if r.get("doubling", 0):
        return f"; {int(r['doubling'])} of your players double"
    if r.get("double_exp", 0) >= 0.5:
        return (f"; forecast double gameweek ({r['double_exp']:.1f} of your players expected to double): "
                "provisional until FPL confirms it")
    return "; no double gameweek expected, so the best fixtures week"


def best_chip_weeks(plan: pd.DataFrame, available: dict, needed_transfers: int = 0, free_transfers: int = 1) -> list[dict]:
    """Best GW for each available chip within its half (one chip per GW), with a runner-up and the reason."""
    recs, taken = [], set()
    value_col = {"bboost": "bb_value", "3xc": "tc_value", "freehit": "fh_value"}
    current_half = chip_half(int(plan["gameweek"].min())) if len(plan) else 1
    for half in (1, 2):
        hp = plan[plan["half"] == half] if len(plan) else plan
        rebuild_now = needed_transfers >= free_transfers + 2 and half == current_half
        for chip in (["wildcard"] + CHIP_ORDER) if rebuild_now else (CHIP_ORDER + ["wildcard"]):
            if available.get((chip, half)) != "available":
                continue
            if hp.empty:
                recs.append({"chip": chip, "half": half, "gw": None, "value": None, "runner_up": None,
                             "why": "No gameweeks left in this half."})
                continue
            if chip == "wildcard":
                if rebuild_now:
                    gw = next(int(g) for g in hp["gameweek"] if int(g) not in taken)
                    why = f"{needed_transfers} transfers recommended vs {free_transfers} free: rebuild now instead of taking hits"
                else:
                    key = hp.sort_values("bb_value", ascending=False).iloc[0]
                    gw = max(int(hp["gameweek"].min()), int(key["gameweek"]) - 1)
                    while gw in taken and gw > int(hp["gameweek"].min()):
                        gw -= 1
                    why = f"the week before your best Bench Boost week (GW{int(key['gameweek'])}), to set up a full 15 for it"
                taken.add(gw)
                recs.append({"chip": chip, "half": half, "gw": gw, "value": None, "runner_up": None, "why": why})
                continue
            col = value_col[chip]
            cand = hp[~hp["gameweek"].isin(taken)]
            expiring = chip_expiring(hp, half)
            if chip == "freehit":
                blank_n = cand["blank_exp"] if "blank_exp" in cand.columns else cand["blanking"]
                hit = cand[(blank_n >= FH_MIN_BLANKING) & (cand["fh_value"] >= FH_MIN_SHORTFALL)]
                if hit.empty and expiring:
                    hit = cand[cand["fh_value"] > 0]   # use it or lose it: the best one-week gain left in the half
                if hit.empty:
                    recs.append({"chip": chip, "half": half, "gw": None, "value": 0, "runner_up": None,
                                 "why": ("Expires this half, but no week gains anything yet. Use it in the last week "
                                         "of the half at the latest." if expiring else
                                         "No blank gameweek hits your XI hard enough in this half yet. Hold it.")})
                    continue
                cand = hit
            top = cand.sort_values(col, ascending=False)
            if top.empty:
                continue
            best, second = top.iloc[0], (top.iloc[1] if len(top) > 1 else None)
            taken.add(int(best["gameweek"]))
            why = {
                "bboost": f"bench expected {best['bench_pts']:.1f} pts ({best['bench_names']})" + _dgw_note(best),
                "3xc": f"{best['captain']} expected {best['captain_pts']:.1f} pts" + _dgw_note(best),
                "freehit": (f"a one-week team gains {best['fh_value']:.1f} pts on yours"
                            + (f"; {best['blank_exp']:.1f} of your players expected to blank" if best.get("blank_exp", 0) >= 0.5 else "")
                            + (f"; {best['double_exp']:.1f} expected to double" if best.get("double_exp", 0) >= 0.5 else "")),
            }[chip]
            if expiring and chip_half(int(best["gameweek"])) == half:
                why += f". Expires after GW{HALF_SPLIT if half == 1 else 38}: use it or lose it"
            recs.append({"chip": chip, "half": half, "gw": int(best["gameweek"]), "value": float(best[col]),
                         "runner_up": None if second is None else f"GW{int(second['gameweek'])} ({second[col]:.1f})",
                         "why": why})
    return recs


# --------------------------------------------------------------------------- bookings & bans

# Premier League yellow-card bans (2026/27): (yellows, counted up to and including the club's Nth
# league match, ban length). Bans are served in the Premier League only.
YELLOW_BANS = [(5, 19, 1), (10, 32, 2), (15, 38, 3)]


def team_games_played(fixtures: pd.DataFrame) -> dict[int, int]:
    """PL matches each club has played so far (full time counts)."""
    f = played_fixtures(fixtures)
    return pd.concat([f["team_h_id"], f["team_a_id"]]).value_counts().to_dict()


# Ban risk over the fixture horizon. Booking rate = yellows per 90, shrunk towards a typical rate
# (YELLOW_PRIOR_RATE per 90 over YELLOW_PRIOR_GAMES matches) so a few early cards don't over-count.
YELLOW_PRIOR_RATE = 0.15
BAN_NOTE_MIN = 0.10   # mention ban risk in reasons/tables from this chance up (it always counts in the maths)
YELLOW_PRIOR_GAMES = 5


def _p_at_least(k: int, n: int, p: float) -> float:
    """P(at least k successes in n independent tries with chance p)."""
    from math import comb
    if k <= 0:
        return 1.0
    if n < k or p <= 0:
        return 0.0
    return 1.0 - sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k))


def ban_outlook(yellows, minutes, minutes_share, team_played: int, n_fix: float) -> dict:
    """Chance of a yellow-card ban landing inside the next n_fix league games, and the expected league
    matches missed. A ban only counts if the threshold is reached in time to be served inside the horizon
    (booked in the last game of the horizon = ban served after it).
    Returns {prob, missed, needed, ban, cutoff, games_left, rate}; prob/missed are 0 when no ban is reachable."""
    out = {"prob": 0.0, "missed": 0.0, "needed": None, "ban": 0, "cutoff": None, "games_left": None, "rate": np.nan}
    risk = booking_risk(yellows, team_played)
    if not risk or pd.isna(minutes) or pd.isna(n_fix) or n_fix < 1:
        return out
    rate = (float(yellows) + YELLOW_PRIOR_RATE * YELLOW_PRIOR_GAMES) / (float(minutes) / 90 + YELLOW_PRIOR_GAMES)
    share = 0.0 if pd.isna(minutes_share) else float(minutes_share)
    p_match = min(0.9, rate * share)                      # booked in a given match, allowing for not playing
    window = int(min(risk["games_left"], max(int(n_fix) - 1, 0)))
    prob = _p_at_least(risk["needed"], window, p_match)
    games_after = max(int(n_fix) - risk["needed"], 0)     # room left in the horizon to serve it (roughly)
    out.update(prob=round(prob, 3), missed=round(prob * min(risk["ban"], games_after), 3), rate=round(rate, 3),
               needed=risk["needed"], ban=risk["ban"], cutoff=risk["cutoff"], games_left=risk["games_left"])
    return out


def ban_loss_per_gw(p, cover_xp: float, horizon: int) -> float:
    """Expected projected pts/GW lost to a ban over the horizon, after the cover player's points:
    matches missed x (his pts per match - cover's pts per match) / horizon."""
    missed = getattr(p, "ban_missed", 0) or 0
    if missed <= 0 or not p.n_fix:
        return 0.0
    per_match = p.xp * horizon / p.n_fix
    cover = (cover_xp or 0) * horizon / max(p.n_fix, 1)
    return round(missed * max(per_match - cover, 0) / horizon, 3)


def booking_risk(yellows, team_played: int) -> dict | None:
    """Next yellow-card ban the player can still reach: {threshold, needed, ban, cutoff, games_left}.
    None if no further ban is reachable this season (or yellows unknown)."""
    if yellows is None or pd.isna(yellows):
        return None
    y = int(yellows)
    for threshold, cutoff, ban in YELLOW_BANS:
        if y < threshold and team_played < cutoff:
            return {"threshold": threshold, "needed": threshold - y, "ban": ban,
                    "cutoff": cutoff, "games_left": cutoff - team_played}
    return None
