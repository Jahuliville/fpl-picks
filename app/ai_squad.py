"""AI Squad: what the app would score if you followed its own advice from GW1 with £100m.

GW1: no match data yet, so the squad is picked on last Premier League season's points per GW (FPL's history_past,
known before the season), blended with price for players with few minutes last season, and FPL's fixture
difficulty. From GW2 the "manager" does exactly what the app recommends, using only what was known before each
deadline (debrief.as_of) and the calibration known at the time:
  * transfers: the recommended transfers the free-transfer plan says to make (free or worth a -4 hit), best realistic
    total first, re-running the recommendations after each one (squad and bank change);
  * best XI, bench order, captain and vice from the Best XI logic;
  * chips when the Chips tab's planner names this GW (Wildcard and Free Hit rebuild the squad with an optimiser).
FPL rules: 1 free transfer a GW (max 5, kept on Wildcard/Free Hit weeks), -4 per extra, selling price = purchase
price + half of any rise (rounded down to £0.1m), max 3 per club, auto-subs, vice-captain cover, Bench Boost and
Triple Captain. Back-tested GWs had no injury flags (as_of marks everyone available); live GWs use the real flags.

Stored per GW in data/ai_squad/gw_XX.json. GWs before the next deadline are final; the next GW is rewritten each
run until its deadline. Back-tested GWs are rebuilt from GW1 when MODEL_VERSION changes, until the first live GW
exists; after that the season's history is kept as it was played.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

import debrief
import picks

BUDGET = 100.0
BENCH_WEIGHT = 0.1       # squad optimiser: bench points count this much (they rarely play)
MAX_TRANSFERS_GW = 4     # safety cap on transfers in one GW (the plan rarely asks for more than 2)
GW1_PPG = (0.55, -0.9)   # GW1 fallback: expected pts/GW ≈ 0.55 x price - 0.9 (£4.0 → 1.3, £8 → 3.5, £12 → 5.7, £15 → 7.4)
PAST_FULL_MINS = 1800    # GW1: last season's pts/GW is trusted fully from this many minutes, blended with price below it
AI_VERSION = 3           # bump when the AI's own logic changes (replays the back-tested weeks, like MODEL_VERSION)


# --------------------------------------------------------------------------- squad optimiser

def optimise_squad(pool: pd.DataFrame, budget: float, value: str = "xp", bench_weight: float = BENCH_WEIGHT,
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
    for ps, k in picks.SQUAD_SLOTS.items():
        m = (pos == ps).astype(float)
        add(coef_x=m, lb=k, ub=k)
        add(coef_s=m, lb=picks.FORMATION_MIN[ps], ub=picks.FORMATION_MAX[ps])
    add(coef_s=np.ones(n), lb=picks.XI_SIZE, ub=picks.XI_SIZE)
    add(coef_c=np.ones(n), lb=1, ub=1)
    add(coef_x=p[cost].astype(float).to_numpy(), ub=budget + 1e-6)
    for tid in p["team_id"].unique():
        add(coef_x=(p["team_id"] == tid).astype(float).to_numpy(), ub=picks.MAX_PER_TEAM)
    eye = np.eye(n)   # links: s <= x (starts only if in the squad), c <= s (captain must start)
    A_link = np.vstack([np.hstack([-eye, eye, np.zeros((n, n))]), np.hstack([np.zeros((n, n)), -eye, eye])])
    cons = [LinearConstraint(np.array(rows), lo, hi), LinearConstraint(A_link, -np.inf, 0)]
    res = milp(obj, constraints=cons, integrality=np.ones(3 * n), bounds=Bounds(0, 1),
               options={"time_limit": 60})
    if res.x is None:
        raise RuntimeError(f"squad optimiser found no solution ({res.message})")
    x = res.x[:n] > 0.5
    return [int(i) for i in p.loc[x, "player_id"]]


def selling_price(buy: float, now: float) -> float:
    """FPL selling price: purchase price + half of any rise, rounded down to £0.1m; a fall is passed on in full."""
    if now <= buy:
        return round(now, 1)
    return round(buy + np.floor(round((now - buy) * 10, 6) / 2) / 10, 1)


# --------------------------------------------------------------------------- one gameweek

def _gw1_table(d: dict) -> pd.DataFrame:
    """GW1: no matches yet. Expected pts/GW from last Premier League season (FPL's history_past: points over 38 GWs,
    so it already counts how often he played), blended with a price-based figure for players with few or no minutes
    last season (new to the league, injured, rotated), x FPL's fixture difficulty over the horizon."""
    t = d["players"][["player_id", "web_name", "team_id", "position", "price"]].copy()
    price_xp = (GW1_PPG[0] * t["price"] + GW1_PPG[1]).clip(lower=0.5)
    past = d.get("player_history_past")
    if past is not None and len(past) and {"season_name", "total_points", "minutes"} <= set(past.columns):
        last = past[past["season_name"] == past["season_name"].max()].set_index("player_id")
        mins = t["player_id"].map(pd.to_numeric(last["minutes"], errors="coerce")).fillna(0)
        hist_xp = t["player_id"].map(pd.to_numeric(last["total_points"], errors="coerce")).fillna(0) / 38
        w = (mins / PAST_FULL_MINS).clip(0, 1)
        base = w * hist_xp + (1 - w) * price_xp
    else:
        base = price_xp
    long = picks.team_fixtures_long(d["fixtures"], d["teams"])
    fx = picks.upcoming(long, 1, debrief.HORIZON)
    t = t.merge(fx[["team_id", "n_fix", "avg_fdr"]], on="team_id", how="left").fillna({"n_fix": 0, "avg_fdr": 3.0})
    mult = (picks.FDR_MULT[0] - picks.FDR_MULT[1] * (t["avg_fdr"] - 1)) * t["n_fix"] / debrief.HORIZON
    t["xp"] = (base * mult).round(2)
    return t


def _pool(table: pd.DataFrame, squad: dict) -> pd.DataFrame:
    """Players the optimiser may pick, with cost (selling price for current squad players, else price)."""
    sell = {pid: selling_price(b, float(table.loc[table["player_id"] == pid, "price"].iloc[0]))
            for pid, b in squad.items() if (table["player_id"] == pid).any()}
    ok = table["available"].astype(bool) if "available" in table.columns else pd.Series(True, index=table.index)
    p = table[ok | table["player_id"].isin(squad)].copy()
    p["cost"] = [sell.get(pid, pr) for pid, pr in zip(p["player_id"], p["price"])]
    return p


def _rebuild(table: pd.DataFrame, squad: dict, bank: float, value: str, bench_weight: float) -> tuple[dict, float, list]:
    """Wildcard / Free Hit: best squad within bank + selling value. Returns (squad {id: buy price}, bank, transfers)."""
    pool = _pool(table, squad)
    funds = bank + float(pool.loc[pool["player_id"].isin(squad), "cost"].sum())
    ids = optimise_squad(pool, funds, value=value, bench_weight=bench_weight)
    price = pool.set_index("player_id")
    new = {pid: (squad[pid] if pid in squad else float(price.at[pid, "price"])) for pid in ids}
    spent = float(price.loc[ids, "cost"].sum())
    names, posn = price["web_name"], price["position"].astype(object)
    moves = []
    for ps in picks.SQUAD_SLOTS:   # pair outs and ins within each position, as FPL shows a Wildcard
        outs = [o for o in squad if o not in new and posn.get(o) == ps]
        ins = [i for i in new if i not in squad and posn.get(i) == ps]
        moves += [{"out": int(o), "in": int(i), "out_name": names.get(o, str(o)), "in_name": names.get(i, str(i))}
                  for o, i in zip(outs, ins)]
    return new, round(funds - spent, 1), moves


def _lineup(table: pd.DataFrame, squad_ids: list[int], long: pd.DataFrame, gw: int) -> dict:
    sq = table[table["player_id"].isin(squad_ids)]
    return picks.gw_lineup(sq, long, {}, gw)


def play_gw(d: dict, gw: int, state: dict, calibration: dict | None) -> dict:
    """Decisions for GW gw from the data as it stood before its deadline. state = {"squad": {id: buy price},
    "bank", "ft", "chips": {(chip, half): status}} after the previous GW (empty before GW1). Returns the GW record."""
    rec = {"gameweek": gw, "model_version": debrief.MODEL_VERSION, "ai_version": AI_VERSION, "transfers": [], "hits": 0,
           "chip": None}
    if gw == 1 or not state.get("squad"):
        return _gw1(d, rec)
    squad, bank = {int(k): float(v) for k, v in state["squad"].items()}, float(state["bank"])
    chips = dict(state["chips"])
    rec["ft_before"] = int(state["ft"])

    picks.set_calibration(calibration)
    table = picks.pick_table(d, debrief.N, debrief.HORIZON)
    long = picks.team_fixtures_long(picks.with_team_xg(d["fixtures"], d["player_gw_history"]), d["teams"])
    ft = int(state.get("ft") or 1)

    # what the app would recommend this week, and its chip advice
    sugg, _ = picks.transfer_suggestions(table, list(squad), bank, debrief.N, debrief.HORIZON, long=long,
                                         next_gw=gw, outlook={}, fixtures=d["fixtures"])
    needed = int((sugg["kind"] == "needed").sum()) if len(sugg) else 0
    avail = {(c[:-1], int(c[-1])): s for c, s in chips.items()}
    sq_table = table[table["player_id"].isin(squad)]
    plan = picks.chip_plan(sq_table, long, {}, gw)
    chip_now = None
    if len(plan):
        for r in picks.best_chip_weeks(plan, avail, needed, ft):
            if r.get("gw") == gw and avail.get((r["chip"], picks.chip_half(gw))) == "available":
                chip_now = r["chip"]
                rec["chip_why"] = r.get("why")
                break
    if chip_now in ("wildcard", "freehit"):
        rec["chip"] = chip_now
        if chip_now == "freehit":
            rec["squad_kept"] = {str(k): v for k, v in squad.items()}
            rec["bank_kept"] = bank
            # this GW only: points for this GW's fixtures, no bench value
            pts = picks.squad_gw_points(table, picks.team_gw_factor(long, {}, [gw]))[["player_id", "pts"]]
            t_fh = table.drop(columns=[c for c in ("pts",) if c in table.columns]).merge(pts, on="player_id", how="left")
            squad, bank, moves = _rebuild(t_fh.fillna({"pts": 0}), squad, bank, "pts", 0.0)
        else:
            squad, bank, moves = _rebuild(table, squad, bank, "xp", BENCH_WEIGHT)
        rec["transfers"] = moves
    else:
        if chip_now:
            rec["chip"] = chip_now
        # transfers: follow the free-transfer plan, best realistic total first, re-run after each one
        ft_left, hits = ft, 0
        for _ in range(MAX_TRANSFERS_GW):
            if not len(sugg):
                break
            plan_ft = picks.ft_plan(sugg, ft_left, gw)
            done = False
            for r in sugg.sort_values("real_total", ascending=False).itertuples():
                verdict = plan_ft.get((r.out_id, r.in_id), ("",))[0]
                if verdict not in ("free", "hit") or r.in_id in squad or r.out_id not in squad:
                    continue
                now_out = float(table.loc[table["player_id"] == r.out_id, "price"].iloc[0])
                in_price = float(table.loc[table["player_id"] == r.in_id, "price"].iloc[0])
                sell = selling_price(squad[r.out_id], now_out)
                if bank + sell - in_price < -1e-9:
                    continue
                del squad[r.out_id]
                squad[int(r.in_id)] = in_price
                bank = round(bank + sell - in_price, 1)
                if verdict == "free" and ft_left > 0:
                    ft_left -= 1
                else:
                    hits += picks.HIT_PTS
                rec["transfers"].append({"out": int(r.out_id), "in": int(r.in_id), "out_name": r.out_name,
                                         "in_name": r.in_name, "sell": sell, "buy": in_price,
                                         "real_total": float(r.real_total), "kind": verdict})
                done = True
                break
            if not done:
                break
            sugg, _ = picks.transfer_suggestions(table, list(squad), bank, debrief.N, debrief.HORIZON, long=long,
                                                 next_gw=gw, outlook={}, fixtures=d["fixtures"])
        rec["hits"] = hits
        ft = ft_left

    lu = _lineup(table, list(squad), long, gw)
    xi, bench = lu["xi"], lu["bench"]
    mult = 3 if rec["chip"] == "3xc" else 2
    predicted = float(xi["pts"].sum() + (mult - 1) * lu["captain"]["pts"])
    if rec["chip"] == "bboost":
        predicted += float(bench["pts"].sum())
    if rec["chip"]:
        chips[f"{rec['chip']}{picks.chip_half(gw)}"] = f"used GW{gw}"
    rec.update({"xi": [int(i) for i in xi["player_id"]], "bench": [int(i) for i in bench["player_id"]],
                "captain": int(lu["captain"]["player_id"]), "vice": int(lu["vice"]["player_id"]),
                "predicted": round(predicted - rec["hits"], 1),
                "squad": {str(k): v for k, v in squad.items()}, "bank": round(bank, 1), "chips": chips})
    # free transfers next GW: Wildcard / Free Hit weeks keep them; +1 a GW, max 5
    left = rec["ft_before"] if rec["chip"] in picks.FT_KEEPING_CHIPS else ft
    rec["ft_after"] = min(picks.MAX_FREE_TRANSFERS, int(left) + 1)
    return rec


def _gw1(d: dict, rec: dict) -> dict:
    """GW1: no match data yet. Squad, XI and captain on price and FPL's fixture difficulty; £100m budget."""
    t1 = _gw1_table(d)
    t1["cost"] = t1["price"]
    ids = optimise_squad(t1, BUDGET)
    price = t1.set_index("player_id")["price"]
    squad = {int(i): float(price.loc[i]) for i in ids}
    pts = t1[t1["player_id"].isin(ids)].assign(pts=lambda x: x["xp"])
    xi, bench = picks.best_xi(pts)
    cap = xi.sort_values("pts", ascending=False)
    rec.update({"note": "GW1: picked on last season's points (price for players new to the league) and fixtures", "ft_before": None,
                "xi": [int(i) for i in xi["player_id"]], "bench": [int(i) for i in bench["player_id"]],
                "captain": int(cap.iloc[0]["player_id"]), "vice": int(cap.iloc[1]["player_id"]),
                "predicted": round(float(xi["pts"].sum() + cap.iloc[0]["pts"]), 1),
                "squad": {str(k): v for k, v in squad.items()}, "bank": round(BUDGET - sum(squad.values()), 1),
                "ft_after": 1, "chips": {f"{c}{h}": "available" for c in picks.CHIPS for h in (1, 2)}})
    return rec


def next_state(rec: dict) -> dict:
    """State going into the next GW (a Free Hit squad reverts to the one before it)."""
    if rec.get("chip") == "freehit":
        return {"squad": rec["squad_kept"], "bank": rec["bank_kept"], "ft": rec["ft_after"], "chips": rec["chips"]}
    return {"squad": rec["squad"], "bank": rec["bank"], "ft": rec["ft_after"], "chips": rec["chips"]}


# --------------------------------------------------------------------------- scoring

def score_gw(rec: dict, history: pd.DataFrame, positions: pd.Series) -> dict:
    """Actual points for a GW record: XI with auto-subs (bench order, formation kept, GK for GK), captain x2 (x3 on
    Triple Captain; vice if the captain didn't play), all 15 on Bench Boost, minus hits."""
    gw = rec["gameweek"]
    h = history[history["gameweek"] == gw]
    pts = h.groupby("player_id")["total_points"].sum()
    mins = h.groupby("player_id")["minutes"].sum()
    played = lambda pid: mins.get(pid, 0) > 0
    xi, bench = list(rec["xi"]), list(rec["bench"])
    subs = []
    if rec.get("chip") == "bboost":
        counted = xi + bench
    else:
        counted = list(xi)
        for out in [p for p in xi if not played(p)]:
            for b in bench:
                if b in counted or not played(b):
                    continue
                if (positions.get(out) == "GKP") != (positions.get(b) == "GKP"):
                    continue   # keeper only for keeper
                trial = [p for p in counted if p != out] + [b]
                cnt = positions.reindex(trial).value_counts().to_dict()
                if all(picks.FORMATION_MIN[k] <= cnt.get(k, 0) <= picks.FORMATION_MAX[k] for k in picks.FORMATION_MIN):
                    counted = trial
                    subs.append((out, b))
                    break
    cap = rec["captain"] if played(rec["captain"]) else (rec["vice"] if played(rec["vice"]) else None)
    mult = 3 if rec.get("chip") == "3xc" else 2
    total = sum(int(pts.get(p, 0)) for p in counted) + ((mult - 1) * int(pts.get(cap, 0)) if cap else 0)
    return {"points": total - rec.get("hits", 0), "gross": total, "subs": subs, "captain_played": cap}


# --------------------------------------------------------------------------- season run + storage

def load(folder: Path) -> dict[int, dict]:
    """Stored GW records {gw: record}."""
    if not folder.exists():
        return {}
    out = {}
    for f in sorted(folder.glob("gw*.json")):
        r = json.loads(f.read_text())
        out[int(r["gameweek"])] = r
    return out


def run(data: dict, folder: Path, preds_folder: Path | None = None, reader=pd.read_parquet) -> list[int]:
    """Bring the AI season up to date: every GW up to the next one. Returns the GWs written."""
    folder.mkdir(parents=True, exist_ok=True)
    _, next_gw = picks.gw_context(data["gameweeks"])
    done = load(folder)
    live = [g for g, r in done.items() if r.get("source") == "live" and g < next_gw]
    stale = [g for g, r in done.items() if r.get("source") == "backtest"
             and (r.get("model_version") != debrief.MODEL_VERSION or r.get("ai_version") != AI_VERSION)]
    if stale and not live:   # model changed and no live GW played yet: replay the season
        for f in folder.glob("gw*.json"):
            f.unlink()
        done = {}
    preds = (debrief.load_predictions(preds_folder, reader=reader)["players"]
             if preds_folder is not None and preds_folder.exists() else pd.DataFrame())
    written, state = [], {}
    saved_cal = picks.CALIBRATION
    try:
        for gw in range(1, next_gw + 1):
            if gw in done and gw < next_gw:   # played GWs are final
                state = next_state(done[gw])
                continue
            live_gw = gw == next_gw
            d = data if live_gw else debrief.as_of(data, gw)
            cal = debrief.fit_calibration(preds, data["player_gw_history"], gw) if len(preds) else None
            rec = play_gw(d, gw, state, cal)
            rec["source"] = "live" if live_gw else "backtest"
            (folder / f"gw{gw:02d}.json").write_text(json.dumps(rec, indent=1, default=float))
            written.append(gw)
            state = next_state(rec)
    finally:
        picks.set_calibration(saved_cal)
    return written


def season(folder_or_records, history: pd.DataFrame, players: pd.DataFrame, upto_gw: int) -> pd.DataFrame:
    """One row per GW with the AI's decisions and actual points (finished GWs) or prediction (the next GW)."""
    recs = folder_or_records if isinstance(folder_or_records, dict) else load(folder_or_records)
    pos = players.set_index("player_id")["position"].astype(object)
    names = players.set_index("player_id")["web_name"]
    rows = []
    for gw, r in sorted(recs.items()):
        row = {"gameweek": gw, "source": r.get("source"), "chip": r.get("chip"), "hits": r.get("hits", 0),
               "captain": names.get(r["captain"], r["captain"]), "predicted": r.get("predicted"),
               "transfers": ", ".join(f"{t.get('out_name')} → {t.get('in_name')}" for t in r.get("transfers", [])
                                      if t.get("in")) or ("GW1 squad" if gw == 1 else ""),
               "n_transfers": sum(1 for t in r.get("transfers", []) if t.get("in")), "bank": r.get("bank"),
               "value": round(r.get("bank", 0) + sum(float(v) for v in r["squad"].values()), 1)}
        if gw <= upto_gw:
            row.update(score_gw(r, history, pos))
        rows.append(row)
    df = pd.DataFrame(rows)
    if len(df) and "points" in df.columns:
        df["total"] = df["points"].cumsum()
    return df
