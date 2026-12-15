"""Debrief: point-in-time data, prediction snapshots, back-test and accuracy measures.

No Streamlit here: the extract (GitHub Actions) uses it to write predictions, the app to show the debrief.

Point in time (as_of): the data as it stood just before a gameweek's deadline, rebuilt from the per-match
history, so a back-test only uses what was known then. Season totals and prices are exact (history sums
match FPL's totals). Injury flags before the daily snapshots began aren't recorded, so for back-tested
weeks a player counts as available (back-test limitation, noted in the app).

Files (data/predictions/):
    players_gwNN.parquet  every player's predicted points for GW NN (and horizon projection)
    teams_gwNN.parquet    every fixture's predicted xG for/against, clean-sheet and win chance
    plan_gwNN.json        for my squad: best XI, captain, vice, predicted XI points, transfer suggestions
Live predictions are rewritten every run until the deadline passes, then frozen (the next GW takes over).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

import picks

SEASON_STATS = ["minutes", "total_points", "expected_goals", "expected_assists", "yellow_cards", "red_cards",
                "goals_scored", "assists", "bonus", "defensive_contribution", "clean_sheets", "saves",
                "goals_conceded", "starts"]
N, HORIZON = 5, 5   # form window and fixture horizon used for stored predictions (the app defaults)


# --------------------------------------------------------------------------- point in time

def deadline(gameweeks: pd.DataFrame, gw: int) -> pd.Timestamp:
    return pd.to_datetime(gameweeks.loc[gameweeks["gameweek"] == gw, "deadline_time"].iloc[0], utc=True)


def as_of(data: dict, gw: int) -> dict:
    """The data as it stood just before GW gw's deadline."""
    dl = deadline(data["gameweeks"], gw)
    out = dict(data)

    f = data["fixtures"].copy()
    ko = pd.to_datetime(f["kickoff_time"], utc=True)
    future = ko.isna() | (ko >= dl)
    for c in ("finished", "finished_provisional"):
        if c in f.columns:
            f[c] = f[c].astype(bool) & ~future
    f.loc[future, ["team_h_score", "team_a_score"]] = np.nan
    out["fixtures"] = f

    h = data["player_gw_history"]
    h = h[pd.to_datetime(h["kickoff_time"], utc=True) < dl].copy()
    out["player_gw_history"] = h

    g = data["gameweeks"].copy()
    g["finished"] = g["gameweek"] < gw
    g["is_next"] = g["gameweek"] == gw
    g["is_current"] = g["gameweek"] == gw - 1
    out["gameweeks"] = g

    p = data["players"].copy()
    stats = [c for c in SEASON_STATS if c in h.columns]
    h[stats] = h[stats].apply(pd.to_numeric, errors="coerce")   # numbers, whatever the storage type
    tot = h.groupby("player_id")[stats].sum()
    for c in tot.columns:
        if c in p.columns or c in SEASON_STATS:
            p[c] = p["player_id"].map(tot[c]).fillna(0)
    # price then: the latest match value before the deadline (else the earliest one we know)
    hp = data["player_gw_history"].sort_values("kickoff_time")
    before = h.sort_values("kickoff_time").groupby("player_id")["price"].last()
    first = hp.groupby("player_id")["price"].first()
    p["price"] = p["player_id"].map(before).fillna(p["player_id"].map(first)).fillna(p["price"])
    # FPL form = average points per match over the last 30 days
    recent = h[pd.to_datetime(h["kickoff_time"], utc=True) >= dl - pd.Timedelta(days=30)]
    p["form"] = p["player_id"].map(recent.groupby("player_id")["total_points"].mean()).fillna(0).round(1)
    # no injury record before daily snapshots: available, unless he didn't play that GW (back-test only)
    p["status"], p["chance_of_playing_next_round"], p["news"] = "a", np.nan, ""
    out["players"] = p
    out["as_of_gw"] = gw   # no injury flags back then: absence-based adjustments stay off unless given absences
    return out


def availability_after(data: dict, gw: int) -> set:
    """Players who played in GW gw (used to mark back-test availability fairly after the fact)."""
    h = data["player_gw_history"]
    return set(h.loc[(h["gameweek"] == gw) & (h["minutes"] > 0), "player_id"])


# --------------------------------------------------------------------------- predictions

MODEL_VERSION = 13   # bump when the model or plan logic changes: back-tested files are rebuilt, live ones kept
MIN_CAL_STARTS = 300  # starts needed before a calibration is trusted
MIN_POS_STARTS = 100  # starts needed before a position gets its own calibration line


def fit_calibration(pred_players: pd.DataFrame, history: pd.DataFrame, before_gw: int) -> dict | None:
    """Calibration learned from every stored prediction before `before_gw` (regulars' starts, GW3 on).
    None until there is enough evidence."""
    if pred_players is None or pred_players.empty:
        return None
    acc = player_accuracy(pred_players[pred_players["gameweek"] < before_gw], history)
    if acc.empty:
        return None
    cal = learned_calibration(acc, before_gw)
    return cal if cal["n"] >= MIN_CAL_STARTS and pd.notna(cal["slope"]) else None


def predict(data: dict, gw: int, squad_ids: list[int] | None = None, bank: float | None = None,
            source: str = "live", calibration: dict | None = None) -> dict:
    """Predictions for GW gw from `data` (already as of before the deadline for a back-test).

    Returns {"players": df, "teams": df, "plan": dict}. players: predicted points for that GW (pts_gw), the
    horizon projection (xp), xp_base and context. teams: each club's fixture(s) that GW with xG, CS and win
    chance. plan (if squad_ids): best XI, captain, vice, predicted XI pts and transfer suggestions.

    Player and team predictions are always raw model output (so calibration can keep being learned from
    them); the plan uses `calibration`, as the app would have shown it at the time. The module's calibration
    setting is restored afterwards."""
    saved = picks.CALIBRATION
    picks.set_calibration(None)
    try:
        return _predict(data, gw, squad_ids, bank, source, calibration)
    finally:
        picks.set_calibration(saved)


def _predict(data, gw, squad_ids, bank, source, calibration):
    table = picks.pick_table(data, N, HORIZON)
    long = picks.fixtures_long(data, gw)
    factors = picks.team_gw_factor(long, {}, [gw])
    pts = picks.squad_gw_points(table, factors)[["player_id", "pts"]].rename(columns={"pts": "pts_gw"})
    keep = ["player_id", "web_name", "team_id", "team", "position", "price", "available", "minutes_share",
            "pts_trim", "season_ppg", "model_ppm", "xp_base", "xp", "n_fix", "avg_fdr", "ban_prob"]
    players = table[[c for c in keep if c in table.columns]].merge(pts, on="player_id", how="left")
    players["pts_gw"] = players["pts_gw"].fillna(0.0)
    # chance he plays exactly as the projection used it (picks.play_factor: start share, injury-return cut,
    # chance of playing); pts_if_starts undoes it
    players["play"] = players["player_id"].map(table.set_index("player_id")["play"]).fillna(0).round(3)
    players["pts_if_starts"] = (players["pts_gw"] / players["play"].where(players["play"] > 0)).round(2)
    players.insert(0, "gameweek", gw)
    players["source"] = source

    cols = ["team_id", "opp_id", "venue", "label", "xg_for", "xg_against", "cs_prob", "win_prob", "fdr", "fpl_fdr", "derby"]
    teams = long[(long["gameweek"] == gw) & ~long["finished"]]
    teams = teams[[c for c in cols if c in teams.columns]].copy()
    teams.insert(0, "gameweek", gw)

    plan = {"gameweek": gw, "source": source, "model_version": MODEL_VERSION, "calibration": calibration}
    if squad_ids:
        if calibration:
            picks.set_calibration(calibration)
            table = picks.pick_table(data, N, HORIZON)
        sq = table[table["player_id"].isin(squad_ids)]
        lu = picks.gw_lineup(sq, long, {}, gw)
        if lu:
            plan.update({
                "squad": [int(i) for i in squad_ids],
                "xi": [int(i) for i in lu["xi"]["player_id"]],
                "bench": [int(i) for i in lu["bench"]["player_id"]],
                "captain": int(lu["captain"]["player_id"]), "vice": int(lu["vice"]["player_id"]),
                "xi_pts": float(lu["xi_pts"]), "formation": lu["formation"],
            })
        if bank is not None and len(sq) == sum(picks.SQUAD_SLOTS.values()):
            s, _ = picks.transfer_suggestions(table, list(squad_ids), float(bank), N, HORIZON,
                                              long=long, next_gw=gw, outlook={}, fixtures=data["fixtures"])
            plan["transfers"] = [{"kind": r.kind, "out": int(r.out_id), "in": int(r.in_id), "gain": float(r.gain),
                                  "real_gain": float(r.real_gain), "replacing": bool(r.replacing),
                                  "out_name": r.out_name, "in_name": r.in_name,
                                  "alt_in": (int(r.alt_id) if pd.notna(r.alt_id) else None) if hasattr(r, "alt_id") else None}
                                 for r in s.itertuples()]
    return {"players": players, "teams": teams, "plan": plan}


def write_predictions(pred: dict, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    gw = pred["plan"]["gameweek"]
    pred["players"].to_parquet(folder / f"players_gw{gw:02d}.parquet", index=False)
    pred["teams"].to_parquet(folder / f"teams_gw{gw:02d}.parquet", index=False)
    (folder / f"plan_gw{gw:02d}.json").write_text(json.dumps(pred["plan"], indent=2))


def load_predictions(folder: Path, reader=pd.read_parquet, suffix: str = ".parquet") -> dict:
    """{"players": df, "teams": df, "plans": {gw: plan}} for every stored GW (empty frames if none)."""
    if not folder.exists():
        return {"players": pd.DataFrame(), "teams": pd.DataFrame(), "plans": {}}
    pl = [reader(f) for f in sorted(folder.glob(f"players_gw*{suffix}"))]
    tm = [reader(f) for f in sorted(folder.glob(f"teams_gw*{suffix}"))]
    plans = {}
    for f in sorted(folder.glob("plan_gw*.json")):
        p = json.loads(f.read_text())
        plans[int(p["gameweek"])] = p
    return {"players": pd.concat(pl, ignore_index=True) if pl else pd.DataFrame(),
            "teams": pd.concat(tm, ignore_index=True) if tm else pd.DataFrame(), "plans": plans}


def squad_before(my: dict, gw: int) -> tuple[list[int] | None, float | None]:
    """My 15 and bank going into GW gw's deadline: last GW's picks (GW1: the GW1 picks) and bank."""
    picks_df, hist = my.get("picks", pd.DataFrame()), my.get("history", pd.DataFrame())
    if picks_df is None or picks_df.empty:
        return None, None
    prev = gw - 1 if (picks_df["gameweek"] == gw - 1).any() else gw
    ids = picks_df.loc[picks_df["gameweek"] == prev, "player_id"].astype(int).tolist()
    bank = None
    if hist is not None and not hist.empty and (hist["gameweek"] == prev).any():
        bank = float(hist.loc[hist["gameweek"] == prev, "bank"].iloc[0]) / 10
    return (ids or None), bank


def backtest(data: dict, folder: Path, my: dict | None = None, upto: int | None = None, force: bool = False) -> list[int]:
    """Write back-test predictions for every GW whose deadline has passed and has no file yet (or all with
    force). Returns the GWs written."""
    g = data["gameweeks"]
    now = pd.Timestamp.now(tz="UTC")
    done = [int(x) for x in g.loc[pd.to_datetime(g["deadline_time"], utc=True) < now, "gameweek"]]
    if upto:
        done = [x for x in done if x <= upto]
    written = []
    stored = load_predictions(folder)
    pp = stored["players"]
    for gw in done:
        plan = stored["plans"].get(gw)
        exists = (folder / f"players_gw{gw:02d}.parquet").exists()
        stale = plan is not None and plan.get("source") == "backtest" and plan.get("model_version") != MODEL_VERSION
        if exists and not force and not stale:
            continue
        if exists and plan is not None and plan.get("source") == "live" and not force:
            continue   # never overwrite what was actually predicted before a deadline
        snap = as_of(data, gw)
        if snap["player_gw_history"].empty:   # nothing played before this deadline (GW1): nothing to predict from
            continue
        ids, bank = squad_before(my or {}, gw)
        cal = fit_calibration(pp, data["player_gw_history"], gw)   # only what was known then
        pred = predict(snap, gw, ids, bank, source="backtest", calibration=cal)
        write_predictions(pred, folder)
        pp = pd.concat([pp[pp["gameweek"] != gw] if len(pp) else pp, pred["players"]], ignore_index=True)
        written.append(gw)
    return written


# --------------------------------------------------------------------------- actuals & accuracy

def actual_points(history: pd.DataFrame) -> pd.DataFrame:
    """Per player per GW: actual points, minutes and goals (doubles summed)."""
    cols = {"total_points": "actual", "minutes": "act_mins", "goals_scored": "act_goals", "assists": "act_assists"}
    return (history.groupby(["player_id", "gameweek"])[[c for c in cols if c in history.columns]].sum()
            .rename(columns=cols).reset_index())


def player_accuracy(pred: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """How close our points were, per player per GW: predicted points *if he starts* (pts_if_starts) vs
    actual, for players who played 60+ minutes. Scoring only players who played against a prediction that
    already discounts the chance of not playing would make us look too low; this compares like with like.
    Whether he plays is scored separately (absences). GWs with no predictions (GW1: no data yet) are skipped.
    Columns add actual, act_mins, error (actual - predicted; + = we were too low); pts_gw is set to the
    if-starts figure for these rows."""
    if pred.empty:
        return pred
    act = actual_points(history)
    has = pred.groupby("gameweek")["pts_gw"].transform("max") > 0
    m = pred[has].merge(act, on=["player_id", "gameweek"], how="left")
    m[["actual", "act_mins"]] = m[["actual", "act_mins"]].fillna(0)
    m = m[(m["act_mins"] >= 60) & m["pts_if_starts"].notna()].copy()
    m["pts_raw"] = m["pts_gw"]
    m["pts_gw"] = m["pts_if_starts"]
    m["error"] = m["actual"] - m["pts_gw"]
    return m


def add_calibrated(acc: pd.DataFrame) -> pd.DataFrame:
    """Display only: adds pts_cal / error_cal = each GW's predictions through the calibration the app had before
    that deadline (fitted on GW3 .. GW-1 by learned_calibration, same rules as picks.set_calibration: enough
    starts, usable slope, a position's own line where it has one). NaN where there was no calibration yet.
    pts_gw / error (raw) are untouched: calibration and tuning keep learning from those."""
    if acc.empty:
        return acc
    out = acc.copy()
    out["pts_cal"] = np.nan
    ok = lambda c: c is not None and pd.notna(c.get("slope")) and picks.MIN_CAL_SLOPE <= c["slope"] <= 1.5
    for gw in sorted(out["gameweek"].unique()):
        cal = learned_calibration(acc, int(gw))
        if cal["n"] < MIN_CAL_STARTS or not ok(cal):
            continue
        rows = out["gameweek"] == gw
        for pos in out.loc[rows, "position"].unique():
            c = cal["by_pos"].get(str(pos))
            c = c if ok(c) else cal
            m = rows & (out["position"] == pos)
            out.loc[m, "pts_cal"] = c["intercept"] + c["slope"] * out.loc[m, "pts_gw"]
    out["error_cal"] = out["actual"] - out["pts_cal"]
    return out


def absences(pred: pd.DataFrame, history: pd.DataFrame, min_pts: float = 3.0) -> pd.DataFrame:
    """Live predictions only (back-tested weeks had no injury flags): players we expected to play (3+
    predicted points) who didn't play at all."""
    if pred.empty or "source" not in pred.columns:
        return pd.DataFrame()
    live = pred[pred["source"] == "live"]
    act = actual_points(history)
    m = live.merge(act, on=["player_id", "gameweek"], how="left")
    m["act_mins"] = m["act_mins"].fillna(0)
    return m[(m["pts_gw"] >= min_pts) & (m["act_mins"] == 0)]


def summarise(acc: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """MAE, bias (actual - predicted; + = we under-predicted), correlation and count per group."""
    def f(g):
        corr = np.corrcoef(g["pts_gw"], g["actual"])[0, 1] if len(g) > 2 and g["pts_gw"].std() > 0 else np.nan
        cal = g["error_cal"] if "error_cal" in g.columns else pd.Series(dtype=float)
        return pd.Series({"players": len(g), "mae": g["error"].abs().mean(), "bias": g["error"].mean(),
                          "corr": corr, "pred_avg": g["pts_gw"].mean(), "act_avg": g["actual"].mean(),
                          "bias_cal": cal.mean() if cal.notna().any() else np.nan})
    return acc.groupby(by).apply(f, include_groups=False).reset_index()


def team_accuracy(teams_pred: pd.DataFrame, fixtures: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Per club per fixture: predicted xG for/against, CS and win chance vs what happened (goals, team xG,
    clean sheet, win). Brier = squared error of the probability (lower = better; 0.25 = coin flip)."""
    if teams_pred.empty:
        return teams_pred
    fx = picks.with_team_xg(fixtures, history)
    played = picks.played_fixtures(fx)
    rows = []
    for r in played.itertuples():
        for tid, oid, gf, ga, xf in ((r.team_h_id, r.team_a_id, r.team_h_score, r.team_a_score, getattr(r, "team_h_xg", np.nan)),
                                     (r.team_a_id, r.team_h_id, r.team_a_score, r.team_h_score, getattr(r, "team_a_xg", np.nan))):
            rows.append({"gameweek": r.gameweek, "team_id": tid, "opp_id": oid, "goals": gf, "conceded": ga, "team_xg": xf})
    act = pd.DataFrame(rows)
    m = teams_pred.merge(act, on=["gameweek", "team_id", "opp_id"], how="inner")
    m["cs"] = (m["conceded"] == 0).astype(int)
    # what the ratings (and so xg_for) are built on: XG_WEIGHT x team xG + the rest actual goals
    m["team_mix"] = (picks.XG_WEIGHT * m["team_xg"] + (1 - picks.XG_WEIGHT) * m["goals"]).fillna(m["goals"])
    m["win"] = (m["goals"] > m["conceded"]).astype(int)
    m["cs_brier"] = (m["cs_prob"] - m["cs"]) ** 2
    m["win_brier"] = (m["win_prob"] - m["win"]) ** 2
    return m


def my_week(gw: int, my: dict, preds: pd.DataFrame, history: pd.DataFrame, players: pd.DataFrame,
            calibration: dict | None = None) -> dict | None:
    """My GW: actual points vs what our plan would have scored with my actual 15, captain comparison, and
    the best possible XI in hindsight. All with actual points; transfer hits excluded."""
    pk = my.get("picks", pd.DataFrame())
    if pk is None or pk.empty or not (pk["gameweek"] == gw).any():
        return None
    mine = pk[pk["gameweek"] == gw].copy()
    act = actual_points(history)
    act = act[act["gameweek"] == gw].set_index("player_id")["actual"]
    mine["actual"] = mine["player_id"].map(act).fillna(0)
    info = players.set_index("player_id")[["web_name", "position"]]
    mine = mine.join(info, on="player_id")
    your_pts = float((mine["actual"] * mine["multiplier"]).sum())
    your_cap = mine.loc[mine["is_captain"].astype(bool)]
    out = {"gameweek": gw, "your_pts": your_pts,
           "your_captain": your_cap["web_name"].iloc[0] if len(your_cap) else None,
           "your_captain_pts": float(your_cap["actual"].iloc[0]) if len(your_cap) else 0.0,
           "bench_pts": float(mine.loc[mine["multiplier"] == 0, "actual"].sum())}
    hist_rows = my.get("history", pd.DataFrame())
    if hist_rows is not None and not hist_rows.empty and (hist_rows["gameweek"] == gw).any():
        h = hist_rows[hist_rows["gameweek"] == gw].iloc[0]
        out.update(fpl_pts=float(h["points"]), hits=float(h.get("event_transfers_cost", 0) or 0),
                   rank=h.get("overall_rank"))
    # our XI and captain for your actual 15, picked on predicted points
    p = preds[(preds["gameweek"] == gw) & preds["player_id"].isin(mine["player_id"])]
    p = p[[c for c in ["player_id", "web_name", "position", "pts_gw", "play", "source"] if c in p.columns]].copy()
    if "source" in p.columns and (p["source"] == "backtest").any():
        # no injury flags back then: a squad player who didn't play counts as known to be out
        mins = history[history["gameweek"] == gw].groupby("player_id")["minutes"].sum()
        p.loc[p["player_id"].map(mins).fillna(0) == 0, "pts_gw"] = 0.0
    if len(p) == len(mine):
        xi, _ = picks.best_xi(p.rename(columns={"pts_gw": "pts"}))
        cap = xi.sort_values("pts", ascending=False).iloc[0]
        ours = xi["player_id"].map(act).fillna(0)
        pred_xi = float(xi["pts"].sum() + cap["pts"])
        if calibration and "play" in xi.columns:
            lines = calibration.get("by_pos") or {}
            a = xi["position"].astype(object).map(lambda p_: (lines.get(p_) or calibration)["intercept"]).astype(float)
            b = xi["position"].astype(object).map(lambda p_: (lines.get(p_) or calibration)["slope"]).astype(float)
            cal_pts = a * xi["play"] * (xi["pts"] > 0) + b * xi["pts"]
            pred_xi = float(cal_pts.sum() + cal_pts.max())
        out.update(our_pts=float(ours.sum() + act.get(cap["player_id"], 0)), our_captain=cap["web_name"],
                   our_captain_pts=float(act.get(cap["player_id"], 0)), predicted_xi_pts=pred_xi,
                   predicted_calibrated=bool(calibration))
    # hindsight: best valid XI and captain with actual points
    h_ = mine[["player_id", "web_name", "position"]].assign(pts=mine["actual"].values)
    xi_b, _ = picks.best_xi(h_)
    out.update(best_pts=float(xi_b["pts"].sum() + xi_b["pts"].max()),
               best_captain=xi_b.sort_values("pts", ascending=False).iloc[0]["web_name"],
               best_captain_pts=float(xi_b["pts"].max()))
    return out


def transfer_review(plan: dict, history: pd.DataFrame, players: pd.DataFrame, upto_gw: int) -> pd.DataFrame:
    """Each suggested transfer in a plan: actual points of the player in vs out, that GW and over the GWs
    since (up to the horizon and the last finished GW)."""
    rows = []
    gw = plan.get("gameweek")
    act = actual_points(history)
    names = players.set_index("player_id")["web_name"]
    for t in plan.get("transfers", []):
        gws = list(range(gw, min(gw + HORIZON, upto_gw + 1)))
        a = lambda pid: act[(act["player_id"] == pid) & act["gameweek"].isin(gws)]["actual"].sum()
        a1 = lambda pid: act[(act["player_id"] == pid) & (act["gameweek"] == gw)]["actual"].sum()
        rows.append({"gameweek": gw, "kind": t["kind"], "realistic_gain": t.get("real_gain", np.nan),
                     "player_out": names.get(t["out"], t["out"]),
                     "player_in": names.get(t["in"], t["in"]),
                     "predicted_gain": t["gain"], "gw_in": a1(t["in"]), "gw_out": a1(t["out"]),
                     "since_in": a(t["in"]), "since_out": a(t["out"]), "gws": len(gws),
                     # close-call alternative offered as an "or" (None if there wasn't one)
                     "player_alt": names.get(t["alt_in"], t["alt_in"]) if t.get("alt_in") else None,
                     "since_alt": a(t["alt_in"]) if t.get("alt_in") else np.nan})
    df = pd.DataFrame(rows)
    if len(df):
        df["since_gain"] = df["since_in"] - df["since_out"]
    return df


def suggestion_record(plans: dict, history: pd.DataFrame, players: pd.DataFrame, upto_gw: int,
                      from_gw: int = 3) -> pd.DataFrame:
    """Every transfer we suggested (all stored plans up to upto_gw): predicted vs actual gain per GW since.
    The evidence for tightening or loosening the transfer thresholds (LEARNING.md)."""
    rows = [transfer_review(p, history, players, upto_gw) for g, p in sorted(plans.items())
            if from_gw <= g <= upto_gw and p.get("transfers")]
    rows = [r for r in rows if len(r)]
    if not rows:
        return pd.DataFrame()
    d = pd.concat(rows, ignore_index=True)
    d["actual_per_gw"] = d["since_gain"] / d["gws"]
    d["calibrated"] = d["gameweek"].map(lambda g: bool(plans[g].get("calibration")))
    return d


def my_transfers_review(my: dict, history: pd.DataFrame, players: pd.DataFrame, upto_gw: int) -> pd.DataFrame:
    """Your actual transfers: points of the player in vs out from that GW onwards (up to the horizon)."""
    tr = my.get("transfers", pd.DataFrame())
    if tr is None or tr.empty:
        return pd.DataFrame()
    plan = {"gameweek": None, "transfers": []}
    out = []
    for gw, g in tr.groupby("gameweek"):
        plan = {"gameweek": int(gw), "transfers": [{"kind": "yours", "out": int(r.element_out), "in": int(r.element_in), "gain": np.nan}
                                                  for r in g.itertuples()]}
        out.append(transfer_review(plan, history, players, upto_gw))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


# --------------------------------------------------------------------------- findings & tuning

def findings(season: pd.DataFrame, pos: pd.DataFrame, team: pd.DataFrame, recent: int = 5) -> list[str]:
    """Plain-language patterns over the last `recent` GWs (only ones that are consistent, not one-week noise)."""
    out = []
    if season.empty:
        return out
    last = season.sort_values("gameweek").tail(recent)
    # judge the numbers the app actually uses: calibrated, where every one of these GWs had a calibration
    col = "bias_cal" if "bias_cal" in last.columns and last["bias_cal"].notna().all() else "bias"
    what = "after calibration" if col == "bias_cal" else "raw model"
    if len(last) >= 3:
        b = last[col]
        if (b > 0).all() or (b < 0).all():
            out.append(f"Points are {'under' if b.mean() > 0 else 'over'}-predicted ({what}) in each of the last {len(last)} GWs "
                       f"(by {abs(b.mean()):.2f} pts per player on average).")
    if not pos.empty:
        p = pos[pos["gameweek"].isin(last["gameweek"])]
        pcol = col if col in p.columns and p[col].notna().all() else "bias"
        for position, g in p.groupby("position"):
            if len(g) >= 3 and ((g[pcol] > 0.4).all() or (g[pcol] < -0.4).all()):
                out.append(f"{position}s are consistently {'under' if g[pcol].mean() > 0 else 'over'}-predicted "
                           f"({'after calibration' if pcol == 'bias_cal' else 'raw model'}; "
                           f"by {abs(g[pcol].mean()):.2f} pts over the last {len(g)} GWs).")
    if not team.empty and "cs_prob" in team.columns:
        t = team[team["gameweek"].isin(last["gameweek"])]
        if len(t) >= 30:
            pred, act = t["cs_prob"].mean(), t["cs"].mean()
            if abs(pred - act) >= 0.07:
                out.append(f"Clean sheets: predicted {pred:.0%} on average vs {act:.0%} actual over the last {len(last)} GWs "
                           f"({'too optimistic' if pred > act else 'too cautious'}).")
            # like for like: the model predicts the xG/goals mix its ratings are built on, not xG alone
            xg = t.dropna(subset=["team_mix"]) if "team_mix" in t.columns else t.iloc[0:0]
            if len(xg) >= 30:
                bias = (xg["team_mix"] - xg["xg_for"]).mean()
                if abs(bias) >= 0.15:
                    out.append(f"Team scoring ({picks.XG_WEIGHT:.0%} xG + {1 - picks.XG_WEIGHT:.0%} goals, what the model "
                               f"predicts) is {'under' if bias > 0 else 'over'}-predicted by {abs(bias):.2f} per side per match.")
    return out


TUNING_GRID = {
    "FIXTURE_DAMP": [0.0, 0.25, 0.5, 1.0],
    "XG_WEIGHT": [0.0, 0.5, 0.7, 0.9],
    "RECENT_WEIGHT": [1.0, 2.0, 3.0],
    "BLEND": [{"model": 0.50, "recent": 0.35, "season": 0.15},
              {"model": 0.70, "recent": 0.15, "season": 0.15},
              {"model": 0.40, "recent": 0.20, "season": 0.40},
              {"model": 0.33, "recent": 0.33, "season": 0.34}],
}


def calibration(acc: pd.DataFrame) -> dict:
    """How spread-out our predictions are vs reality: slope b and intercept a of actual = a + b x predicted
    (b = 1 is perfect; b < 1 means high predictions are too high and low ones too low)."""
    if len(acc) < 20 or acc["pts_gw"].std() == 0:
        return {"slope": np.nan, "intercept": np.nan}
    b, a = np.polyfit(acc["pts_gw"], acc["actual"], 1)
    return {"slope": float(b), "intercept": float(a)}


def tune(data: dict, gws: list[int], grid: dict | None = None) -> pd.DataFrame:
    """Back-test each setting (one at a time, others at their current values) over `gws`: player MAE,
    correlation and calibration slope of predicted vs actual GW points (players who started). Restores
    the settings afterwards. BLEND values show as model/recent/season %."""
    grid = grid or TUNING_GRID
    rows = []
    for name, values in grid.items():
        current = getattr(picks, name)
        for v in values:
            setattr(picks, name, v)
            try:
                accs = []
                for gw in gws:
                    snap = as_of(data, gw)
                    if snap["player_gw_history"].empty:
                        continue
                    pred = predict(snap, gw, source="tune")["players"]
                    accs.append(player_accuracy(pred, data["player_gw_history"]))
                acc = pd.concat(accs, ignore_index=True)
                cal = calibration(acc)
                rows.append({"setting": name, "value": (f"{v:g}" if not isinstance(v, dict) else
                             "/".join(f"{int(x * 100)}" for x in v.values())), "current": v == current,
                             "players": len(acc), "mae": acc["error"].abs().mean(), "bias": acc["error"].mean(),
                             "corr": np.corrcoef(acc["pts_gw"], acc["actual"])[0, 1], "slope": cal["slope"]})
            finally:
                setattr(picks, name, current)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- stored debrief inputs

def load_my_team(data_dir: Path, reader=pd.read_parquet, suffix: str = ".parquet") -> dict:
    """My team tables written by extract/my_team.py (empty frames if FPL_TEAM_ID isn't set up yet)."""
    folder = data_dir / "my_team"
    return {n: (reader(folder / f"{n}{suffix}") if (folder / f"{n}{suffix}").exists() else pd.DataFrame())
            for n in ("history", "picks", "transfers", "chips")}


def complete_gws(fixtures: pd.DataFrame) -> list[int]:
    """GWs whose league fixtures have all been played (full time)."""
    f = fixtures.dropna(subset=["gameweek"])
    played = picks.played_fixtures(f)
    tot, done = f.groupby("gameweek").size(), played.groupby("gameweek").size()
    return sorted(int(g) for g in tot.index if done.get(g, 0) == tot[g])


def learned_calibration(acc: pd.DataFrame, before_gw: int, min_regular: float = 0.8) -> dict:
    """Calibration fitted on regulars' starts in GW3 up to (not including) before_gw: what our predictions
    are worth on past evidence. calibrated = intercept + slope x predicted."""
    past = acc[(acc["gameweek"] >= 3) & (acc["gameweek"] < before_gw) & (acc["minutes_share"] >= min_regular)]
    by_pos = {}
    for pos, g in past.groupby("position"):
        if len(g) >= MIN_POS_STARTS:   # else that position uses the pooled line
            c = calibration(g)
            if pd.notna(c["slope"]):
                by_pos[str(pos)] = {**c, "n": len(g)}
    return {**calibration(past), "n": len(past), "through_gw": before_gw - 1, "by_pos": by_pos}


def maybe_tune(data: dict, folder: Path, grid: dict | None = None) -> int | None:
    """Re-run the tuning back-test when a new GW is complete. Writes folder/tuning.parquet (with the GW it
    covers). Returns the GW tuned through, or None if already up to date."""
    done = [g for g in complete_gws(data["fixtures"]) if g >= 3]
    if not done:
        return None
    last = max(done)
    f = folder / "tuning.parquet"
    if f.exists() and int(pd.read_parquet(f)["through_gw"].max()) >= last:
        return None
    t = tune(data, done, grid).assign(through_gw=last)
    folder.mkdir(parents=True, exist_ok=True)
    t.to_parquet(f, index=False)
    return last
