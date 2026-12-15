"""FPL Picks: Streamlit app (Scout Report design).

Run locally from the repo root:  streamlit run app/streamlit_app.py
"""

import hmac
import math
import re
import importlib
from html import escape

import pandas as pd
import streamlit as st

import picks
import debrief
import ai_squad

# Streamlit Cloud reruns this file on each push but can keep an old copy of picks.py in memory,
# so new logic/columns silently go missing. Reload it every run (it's small and fast).
picks = importlib.reload(picks)
importlib.reload(debrief)
importlib.reload(ai_squad)

# Cached results must not outlive the code that produced them: Streamlit keys a cache on the cached
# function's own source, not on picks.py/debrief.py, so a model change would serve stale tables
# (e.g. missing new columns). Every model cache is keyed on the data run plus this code hash.
import hashlib
CODE_HASH = hashlib.sha1(b"".join(open(m.__file__, "rb").read() for m in (picks, debrief))).hexdigest()[:12]

st.set_page_config(page_title="FPL Picks · Scout Report", layout="wide")

ACCENT = "#C2410C"
INK = "#111111"
MUTED = "#55524B"
RULE = "#D6D0C2"
FDR_COLOURS = {1: ("#1B7A3D", "#FFFFFF"), 2: ("#57C27A", INK), 3: ("#D6D0C2", INK), 4: ("#E8705A", INK), 5: ("#A3172B", "#FFFFFF")}
POSITION_TITLES = {"GKP": "Goalkeepers", "DEF": "Defenders", "MID": "Midfielders", "FWD": "Forwards"}

# ------------------------------------------------------------------ styles
CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;800&family=Inter:wght@400;500;600&display=swap');
[data-testid="stMainBlockContainer"], .block-container {{ max-width: 1280px; padding-top: 4.25rem; }}
.sr, .sr * {{ font-family: Inter, system-ui, sans-serif; color: {INK}; }}
.sr-cond {{ font-family: 'Barlow Condensed', sans-serif !important; font-weight: 800; text-transform: uppercase; }}
.sr-head {{ border-bottom: 4px solid {INK}; padding-bottom: 14px; margin-bottom: 8px; }}
.sr-help-line {{ margin: 2px 0 8px; }}
.sr-help {{ position: relative; display: inline-flex; align-items: center; gap: 5px; cursor: help; outline: none;
           font-size: 11px; color: {MUTED} !important; }}
.sr-help-q {{ display: inline-flex; align-items: center; justify-content: center; width: 16px; height: 16px; border-radius: 50%;
             border: 1px solid {MUTED}; font-size: 10px; font-weight: 700; line-height: 1; }}
.sr-help-body {{ display: none; position: absolute; top: 20px; left: 0; z-index: 50; width: min(420px, 80vw);
                background: {INK}; color: #F4F1EA !important; padding: 10px 12px; border-radius: 4px; font-size: 12px;
                line-height: 1.45; box-shadow: 0 4px 14px rgba(0,0,0,.25); max-height: 60vh; overflow-y: auto; }}
.sr-help-body * {{ color: #F4F1EA !important; }}
.sr-help:hover .sr-help-body, .sr-help:focus .sr-help-body, .sr-help:focus-within .sr-help-body {{ display: block; }}
.sr-kicker {{ font-size: 13px; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; margin: 0 0 4px; }}
.sr-h1 {{ font-size: 88px; line-height: .9; margin: 0; }}
.sr-h1 span {{ color: {ACCENT}; }}
.sr-h2 {{ font-size: 32px; border-bottom: 2px solid {INK}; padding-bottom: 4px; margin: 8px 0 4px; }}
.sr-chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 8px; }}
.sr-chip {{ border: 1.5px solid {INK}; border-radius: 999px; padding: 6px 14px; font-size: 13px; }}
.sr-row {{ display: flex; align-items: center; gap: 14px; padding: 11px 0; border-bottom: 1px solid {RULE}; }}
.sr-score {{ font-size: 40px; line-height: 1; width: 54px; flex: none; }}
.sr-body {{ flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 5px; }}
.sr-line {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
.sr-name {{ font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.sr-meta {{ font-size: 12px; color: {MUTED} !important; }}
.sr-dots {{ display: flex; gap: 2px; flex: none; }}
.sr-dot {{ display: inline-block; width: 14px; height: 14px; border-radius: 3px; }}
.sr-grid {{ display: grid; gap: 4px; min-width: 640px; }}
.sr-grid-wrap {{ overflow-x: auto; }}
.sr-cell {{ font-size: 13px; font-weight: 600; text-align: center; padding: 9px 2px; border-radius: 4px; }}
.sr-team {{ font-size: 20px; display: flex; align-items: center; }}
.sr-gw {{ font-size: 12px; font-weight: 600; text-align: center; padding: 4px 0; }}
.sr-note {{ font-size: 12px; color: {MUTED} !important; margin-top: 6px; }}
.sr-rank {{ font-family: Inter, sans-serif !important; font-size: 11px; font-weight: 600; color: {MUTED} !important; margin-left: 4px; text-transform: none; }}
.sr-tbl {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
.sr-tbl th {{ text-align: right; font-size: 11px; font-weight: 600; color: {MUTED} !important; padding: 4px 6px; border-bottom: 2px solid {INK}; }}
.sr-tbl td {{ text-align: right; padding: 6px; border-bottom: 1px solid {RULE}; }}
.sr-tbl th:nth-child(-n+2), .sr-tbl td:nth-child(-n+2) {{ text-align: left; }}
.sr-form {{ display: inline-block; width: 16px; height: 16px; line-height: 16px; text-align: center; border-radius: 3px; font-size: 10px; font-weight: 700; margin-left: 2px; }}
.sr-pitch {{ border: 1px solid {RULE}; background: #EEF3EA; padding: 10px 6px; margin: 8px 0 6px; }}
.sr-prow {{ display: flex; justify-content: center; gap: 8px; margin: 6px 0; flex-wrap: wrap; }}
.sr-pl {{ position: relative; width: 112px; background: #fff; border: 1px solid {RULE}; padding: 6px 4px 5px; text-align: center; cursor: default; }}
.sr-pl .n {{ font-weight: 700; font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.sr-pl .f {{ font-size: 11px; color: {MUTED} !important; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.sr-pl .x {{ font-family: 'Barlow Condensed', sans-serif; font-size: 18px; font-weight: 700; line-height: 1.1; }}
.sr-cv {{ position: absolute; top: -7px; right: -7px; width: 20px; height: 20px; line-height: 20px; border-radius: 50%; font-size: 11px; font-weight: 700; color: #fff !important; }}
.sr-benchrow {{ display: flex; justify-content: center; gap: 8px; flex-wrap: wrap; padding: 8px 6px; border: 1px dashed {RULE}; }}
.sr-out {{ color: {MUTED} !important; text-decoration: line-through; font-weight: 500; }}
.sr-stat {{ display: flex; flex-wrap: wrap; gap: 36px; margin: 6px 0 10px; }}
.sr-stat-v {{ font-size: 44px; line-height: 1; }}
.sr-why {{ font-size: 13px; line-height: 1.45; }}
.sr-flagicon {{ display: inline-flex; vertical-align: -2px; margin-right: 5px; cursor: help; }}
.sr-pts {{ display: flex; gap: 3px; }}
.sr-card {{ display: flex; flex-direction: column; gap: 10px; padding: 12px 0 14px; border-bottom: 1px solid {RULE}; }}
.sr-stats4 {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); column-gap: 12px; row-gap: 8px; }}
.sr-stats-sub {{ padding-top: 8px; border-top: 1px dashed {RULE}; }}
.sr-st {{ display: flex; flex-direction: column; gap: 3px; min-width: 0; }}
.sr-lab {{ font-size: 9.5px; font-weight: 600; letter-spacing: .04em; line-height: 1.2; color: {MUTED} !important; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.sr-big {{ font-size: 24px; line-height: 1; }}
.sr-mid {{ font-size: 19px; line-height: 1; }}
.sr-delta {{ font-size: 11px; font-weight: 700; line-height: 1.2; white-space: nowrap; }}
.sr-rec {{ border: 2px solid {INK}; padding: 14px 16px 12px; margin: 14px 0 6px; background: #FAF8F3; }}
.sr-rec-head {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: 12px; border-bottom: 1px solid {RULE}; padding-bottom: 8px; }}
.sr-rec-grid {{ display: flex; flex-wrap: wrap; gap: 16px; align-items: stretch; }}
.sr-rec-side {{ flex: 1 1 300px; min-width: 0; display: flex; flex-direction: column; gap: 4px; padding-top: 10px; }}
.sr-rec-arrow {{ align-self: center; font-size: 34px; color: {ACCENT} !important; }}
.sr-cand td, .sr-cand th {{ white-space: nowrap; }}
.sr-bd {{ display: inline-block; margin: 1px 3px 1px 0; padding: 1px 6px; border-radius: 3px; font-size: 11px; font-weight: 700; white-space: nowrap; cursor: default; }}
.sr-bdt td {{ vertical-align: top; text-align: left !important; }}
.sr-cupmark {{ display: block; font-size: 9.5px; font-weight: 700; letter-spacing: .02em; opacity: .85; margin-top: 2px; cursor: help; }}
.sr-cuptag {{ display: inline-block; margin-left: 6px; padding: 0 5px; border: 1px solid {INK}; border-radius: 3px; opacity: 1; vertical-align: 1px; }}
.sr-tags {{ display: flex; flex-wrap: wrap; gap: 4px; margin-top: -2px; }}
.sr-tags .sr-rot, .sr-tags .sr-ban, .sr-tags .sr-cuptag, .sr-tags .sr-derby, .sr-tags .sr-esub, .sr-tags .sr-pen {{ margin-left: 0; }}
.sr-wmark {{ display: block; font-size: 8px; font-weight: 700; letter-spacing: .06em; color: #fff !important; background: #1F5F8B; margin: 2px auto 0; width: fit-content; padding: 0 3px; border-radius: 2px; }}
.sr-wmark.up {{ background: #A3172B; }}
.sr-chip-fx .sr-wmark {{ display: inline-block; margin: 0 0 0 3px; vertical-align: 1px; }}
.sr-fxgrid .sr-chip-fx .sr-wmark {{ display: block; margin: 1px auto 0; }}
.sr-dmark {{ display: block; font-size: 8px; font-weight: 700; letter-spacing: .06em; color: #fff !important; background: #5B2A86; margin: 2px auto 0; width: fit-content; padding: 0 3px; border-radius: 2px; }}
.sr-derby {{ display: inline-block; margin-left: 6px; padding: 1px 5px; border-radius: 3px; background: #5B2A86; color: #fff !important; font-size: 10px; font-weight: 700; letter-spacing: .04em; cursor: help; }}
.sr-cards {{ display: inline-flex; align-items: center; gap: 2px; margin-left: 6px; font-size: 11px; font-weight: 700; cursor: help; }}
.sr-ban {{ display: inline-block; margin-left: 6px; padding: 1px 5px; border-radius: 3px; background: #C8102E; color: #fff !important;
           font-size: 9px; font-weight: 800; letter-spacing: .05em; vertical-align: 2px; cursor: help; }}
.sr-pen {{ display: inline-block; padding: 1px 5px; border-radius: 3px; background: #1F3A5F; color: #fff !important;
          font-size: 9px; font-weight: 800; letter-spacing: .05em; vertical-align: 2px; cursor: help; }}
.sr-esub {{ display: inline-block; padding: 1px 5px; border-radius: 3px; background: #E07A1F; color: #fff !important;
           font-size: 9px; font-weight: 800; letter-spacing: .05em; vertical-align: 2px; cursor: help; }}
.sr-rot {{ display: inline-block; margin-left: 6px; padding: 1px 5px; border-radius: 3px; background: #F2B705; color: {INK} !important;
           font-size: 9px; font-weight: 800; letter-spacing: .05em; vertical-align: 2px; cursor: help; }}
.sr-price-up, .sr-price-down {{ display: inline-block; margin-left: 6px; padding: 1px 5px; border-radius: 3px;
           font-size: 9px; font-weight: 800; letter-spacing: .05em; vertical-align: 2px; cursor: help; }}
.sr-price-up {{ background: #1B7A3D; color: #F4F1EA !important; }}
.sr-price-down {{ background: #A3172B; color: #F4F1EA !important; }}
.sr-cup {{ font-size: 11px; font-weight: 600; cursor: help; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.sr-tag {{ align-self: flex-start; font-size: 10px; font-weight: 700; letter-spacing: .1em; padding: 2px 8px; border-radius: 3px; }}
.sr-fxgrid {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 3px; margin-top: 4px; }}
.sr-cmp th, .sr-cmp td {{ padding: 6px 8px; }}
.sr-cmp td:not(:first-child), .sr-cmp th:not(:first-child) {{ min-width: 120px; }}
.sr-fxgrid .sr-chip-fx {{ min-width: 0; width: 100%; box-sizing: border-box; padding: 2px 1px 3px; font-size: 10.5px; line-height: 1.15;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.sr-fxgrid .sr-chip-fx small {{ display: block; font-size: 8.5px; font-weight: 600; opacity: .75; letter-spacing: .02em; }}
.sr-chip-fx {{ display: inline-block; min-width: 50px; text-align: center; padding: 3px 4px; border-radius: 4px; font-size: 11px; font-weight: 600; }}
.sr-pt {{ display: inline-block; min-width: 20px; height: 18px; line-height: 18px; text-align: center; border-radius: 3px; font-size: 11px; font-weight: 700; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 8px; }}
.stTabs [data-baseweb="tab"] {{ border: 2px solid {INK}; border-radius: 0; height: 44px; padding: 0 20px; background: transparent; }}
.stTabs [data-baseweb="tab"] p {{ font-weight: 600; text-transform: uppercase; letter-spacing: .06em; }}
.stTabs [aria-selected="true"] {{ background: {INK}; }}
.stTabs [aria-selected="true"] p {{ color: #F4F1EA; }}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{ display: none; }}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ auth
def check_password() -> bool:
    """Simple password gate. Skipped when no password is configured (e.g. running locally)."""
    try:
        expected = st.secrets["app_password"]
    except Exception:
        return True
    if st.session_state.get("authed"):
        return True
    pwd = st.text_input("Password", type="password")
    if pwd:
        if hmac.compare_digest(pwd, expected):
            st.session_state["authed"] = True
            st.rerun()
        st.error("Incorrect password")
    return False


if not check_password():
    st.stop()


# ------------------------------------------------------------------ data
@st.cache_data(ttl=3600)
def get_data(version: str):
    """Cached per data version, so a new extract run (new run_utc) is picked up straight away."""
    d = picks.load()
    d["snapshots"] = picks.load_snapshots()
    d["predictions"] = debrief.load_predictions(picks.DATA_DIR / "predictions")
    d["my"] = debrief.load_my_team(picks.DATA_DIR)
    d["ai"] = ai_squad.load(picks.DATA_DIR / "ai_squad")
    rf = picks.DATA_DIR / "rivals" / "history.parquet"
    d["rivals"] = pd.read_parquet(rf) if rf.exists() else pd.DataFrame()
    tf = picks.DATA_DIR / "debrief" / "tuning.parquet"
    d["tuning"] = pd.read_parquet(tf) if tf.exists() else pd.DataFrame()
    return d, picks.load_metadata()


data, meta = get_data(picks.load_metadata().get("run_utc", ""))


def cache_version() -> str:
    """Cache key for model results: the data run plus the model code hash."""
    return f'{meta.get("run_utc", "")}|{CODE_HASH}'
last_finished, next_gw = picks.gw_context(data["gameweeks"])
# Price sliders go up to £20m, or higher if any player ever costs more (never hide expensive players)
_top_price = float(data["players"]["now_cost"].max()) / 10 if "now_cost" in data["players"] else 0.0
PRICE_CAP = max(20.0, math.ceil(_top_price * 2) / 2)
last_played = picks.last_played_gw(data["player_gw_history"])  # may be the current GW before FPL marks it finished
fixtures_xg = picks.with_team_xg(data["fixtures"], data["player_gw_history"])   # team xG feeds the ratings
long = picks.fixtures_long(data, next_gw)   # incl. weakened / strengthened opponents
strength, league_mu = picks.team_strength(fixtures_xg, data["teams"])
derby_next = picks.next_derby(long, next_gw)
strength_hist = picks.strength_history(fixtures_xg, data["teams"])
TREND_GWS = 3
strength_tr = picks.strength_trend(strength_hist, TREND_GWS).set_index("team_id") if len(strength_hist) else pd.DataFrame()
results = picks.result_log(data["fixtures"], data["teams"], max(picks.RECENT_MATCHES, 5))
fx_detail = ({(int(r.gameweek), r.opp_id, r.label): {"xg_for": r.xg_for, "xg_against": r.xg_against, "cs_prob": r.cs_prob,
                                                     "win_prob": r.win_prob, "fpl_fdr": r.fpl_fdr,
                                                     "derby": getattr(r, "derby", ""),
                                                     "opp_att_mult": getattr(r, "opp_att_mult", 1.0),
                                                     "opp_absence": getattr(r, "opp_absence", "")}
              for r in long.itertuples()} if "xg_for" in long.columns else {})
league = picks.standings(data["fixtures"], data["teams"])
rank_by_id = dict(zip(league["team_id"], league["pos"]))
rank_by_short = dict(zip(league["short_name"], league["pos"]))
team_id_by_short = dict(zip(data["teams"]["short_name"], data["teams"]["team_id"]))
team_short = dict(zip(data["teams"]["team_id"], data["teams"]["short_name"]))
UK = "Europe/London"
games_played = picks.team_games_played(data["fixtures"])


def by_id_row(pid: int):
    """One player's row from the pick table (as a namedtuple-like Series)."""
    return table.loc[table["player_id"] == pid].iloc[0]


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


# ------------------------------------------------------------------ html helpers
HELP_RE = re.compile(r'<p class="sr-note sr-x"[^>]*>(.*?)</p>', re.S)


def updated_label(run_utc) -> str:
    """'14 Dec 09:20 UTC' from the extract's run time (as stored if it can't be read)."""
    try:
        return pd.to_datetime(run_utc, utc=True).strftime("%-d %b %H:%M UTC")
    except Exception:
        return str(run_utc or "n/a")


def help_html(body: str) -> str:
    """A compact "? How this works" line: the explanation shows on hover (desktop) or tap (mobile)."""
    return (f'<div class="sr-help-line"><span class="sr-help" tabindex="0"><span class="sr-help-q">?</span>'
            f'<span class="sr-help-label">How this works</span><span class="sr-help-body">{body}</span></span></div>')


def html(s: str) -> None:
    """Render Scout Report HTML. Explanatory notes (class sr-x) collapse to a "?" unless Show explanations is on."""
    if not st.session_state.get("show_explain", False):
        s = HELP_RE.sub(lambda m: help_html(m.group(1)), s)
    st.markdown(f'<div class="sr">{s}</div>', unsafe_allow_html=True)


def fx_tip(label, fdr, gw, opp_id) -> str:
    """Tooltip for a fixture: league position, model expected goals / clean sheet / win chance, difficulty."""
    rank = ordinal(rank_by_id[opp_id]) if opp_id in rank_by_id else "?"
    d = fx_detail.get((gw, opp_id, label))
    if d is None or pd.isna(d["xg_for"]):
        return f"GW{gw} {label} · {rank} in table · difficulty {fdr:.1f}"
    dn = f"{d['derby'].upper()} · " if d.get("derby") else ""
    ab = absence_mark(d)[1]
    return (f"{dn}GW{gw} {label} · opp {rank} in table · expected goals {d['xg_for']:.1f}–{d['xg_against']:.1f} · "
            f"clean sheet {d['cs_prob']:.0%} · win {d['win_prob']:.0%} · difficulty {fdr:.1f} (FPL {d['fpl_fdr']:.0f})"
            + (f" · {ab}" if ab else ""))


def absence_mark(d) -> tuple[str, str]:
    """(chip marker, tooltip text) when the opponent's attack is adjusted for absences / returns."""
    m = (d or {}).get("opp_att_mult", 1.0)
    if m is None or pd.isna(m) or abs(m - 1) < 1e-9:
        return "", ""
    word = "WEAKENED" if m < 1 else "STRENGTHENED"
    flag = (f'<span class="sr-wmark">↓ WEAK</span>' if m < 1 else f'<span class="sr-wmark up">↑ BOOST</span>')
    return flag, f"{word} opponent: {d.get('opp_absence', '')}"


def dots(fixtures) -> str:
    out = []
    for label, fdr, gw, opp_id in fixtures:
        bg, _ = FDR_COLOURS[int(round(fdr))]
        out.append(f'<span class="sr-dot" style="background:{bg}" title="{escape(fx_tip(label, fdr, gw, opp_id), quote=True)}"></span>')
    return f'<span class="sr-dots">{"".join(out)}</span>'


def form_html(p) -> str:
    """Points per GW, in red when it counts as poor form."""
    if picks.is_poor_form(p):
        return f'<span style="color:#A3172B !important;font-weight:600">{p.pts_per_gw:.1f} pts/gw</span>'
    return f"{p.pts_per_gw:.1f} pts/gw"


FLAG_COLOURS = {"red": "#C8102E", "yellow": "#F2B705"}


def flag_html(p) -> str:
    """FPL-style red/yellow flag; hover shows the news, chance and expected return."""
    info = picks.availability(p, data["gameweeks"], next_gw)
    if not info["flag"]:
        return ""
    colour = FLAG_COLOURS[info["flag"]]
    tip = escape(info["tooltip"], quote=True)
    return (
        f'<span class="sr-flagicon" title="{tip}" aria-label="{tip}" role="img">'
        f'<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">'
        f'<path d="M5 21V4" stroke="{INK}" stroke-width="2" stroke-linecap="round"/>'
        f'<path d="M6 4h12l-3 4.5L18 13H6z" fill="{colour}" stroke="{INK}" stroke-width="1.2" stroke-linejoin="round"/>'
        f'</svg></span>'
    )


def last_points_html(pid: int) -> str:
    """Exact points in each of the last N finished GWs."""
    cells = []
    for gw, pts in recent.get(pid, []):
        if pts is None:
            cells.append(f'<span class="sr-pt" style="background:#EAE4D6;color:{MUTED}" title="GW{gw}: no game">–</span>')
        else:
            bg, fg = ("#1B7A3D", "#FFFFFF") if pts >= 6 else ("#F2C9C1", INK) if pts <= 2 else ("#EAE4D6", INK)
            cells.append(f'<span class="sr-pt" style="background:{bg};color:{fg}" title="GW{gw}: {pts} pts">{pts}</span>')
    return f'<span class="sr-pts">{"".join(cells)}</span>'


ROTATION_MIN_STARTS = 0.8  # "regular starter": started 80%+ of the last N played GWs


def rotation_risk(p):
    """(flag?, tooltip) for a regular starter whose club plays a cup/European game before the
    deadline after next (i.e. around GW next_gw)."""
    if getattr(p, "minutes_share", 0) < ROTATION_MIN_STARTS:
        return False, ""
    g = midweek_games(p.team_id, gws=1)
    if g is None or g.empty:
        return False, ""
    games = "; ".join(g["detail"])
    return True, (f"Rotation risk: regular starter ({p.minutes_share:.0%} of last {n} GWs) and "
                  f"{escape(p.team)} play {games}. May be rested around GW{next_gw}.")


def _card_svg(colour: str) -> str:
    return (f'<svg width="9" height="12" viewBox="0 0 9 12" aria-hidden="true" style="vertical-align:-1px">'
            f'<rect x="0.5" y="0.5" width="8" height="11" rx="1.5" fill="{colour}" stroke="#111" stroke-width="0.6"/></svg>')


def cards_html(p) -> str:
    """Yellow/red card icons with season counts (only shown when a player has any)."""
    y, r = getattr(p, "yellow_cards", None), getattr(p, "red_cards", None)
    out = []
    if y is not None and pd.notna(y) and int(y) > 0:
        out.append(f'<span class="sr-cards" title="{int(y)} yellow card{"s" if int(y) != 1 else ""} this season">'
                   f'{_card_svg("#F2C80F")}{int(y)}</span>')
    if r is not None and pd.notna(r) and int(r) > 0:
        out.append(f'<span class="sr-cards" title="{int(r)} red card{"s" if int(r) != 1 else ""} this season">'
                   f'{_card_svg("#C8102E")}{int(r)}</span>')
    return "".join(out)


def ban_risk(p):
    """(one booking from a ban?, tooltip)."""
    risk = picks.booking_risk(getattr(p, "yellow_cards", None), games_played.get(p.team_id, 0))
    if not risk or risk["needed"] != 1:
        return False, ""
    return True, (f"One booking from a ban: {int(p.yellow_cards)} yellows. A {risk['threshold']}th before "
                  f"{p.team}'s {risk['cutoff']}th PL match ({risk['games_left']} left) = {risk['ban']}-match ban.")


def ban_html(p) -> str:
    on, tip = ban_risk(p)
    return f'<span class="sr-ban" title="{escape(tip, quote=True)}">1 YELLOW FROM BAN</span>' if on else ""


def derby_html(p) -> str:
    d = derby_next.get(p.team_id)
    if not d:
        return ""
    tip = (f"{d}. Derbies are less predictable: expected goals are pulled towards an even game, so the favourite's "
           f"edge and home advantage count for less. Bookings run about {picks.DERBY_CARDS - 1:.0%} higher.")
    if ban_risk(p)[0]:
        tip += " He is one yellow from a ban."
    return f'<span class="sr-derby" title="{escape(tip, quote=True)}">DERBY</span>'


EARLY_SUB_MIN = 2   # starts subbed off before 60' in the form window that earn an EARLY SUB tag


def early_sub_html(p) -> str:
    """EARLY SUB tag: he's regularly taken off before 60', which costs the clean sheet and an appearance point."""
    starts, early = _num(p, "starts_n") or 0, _num(p, "early_off") or 0
    if starts < 2 or early < EARLY_SUB_MIN:
        return ""
    games = picks.early_sub_games(data["player_gw_history"], int(p.player_id), last_played, n)
    gtxt = ", ".join(f"GW{g} {m}'" for g, m in games)
    tip = (f"Subbed off before 60 minutes in {int(early)} of his {int(starts)} starts in the last {n} GWs"
           + (f" ({gtxt})" if gtxt else "") + ". "
           f"Before 60' there's no clean-sheet points and only 1 appearance point, even if his team keeps a clean sheet. "
           f"Average {(_num(p, 'start_mins') or 0):.0f} minutes per start.")
    return f'<span class="sr-esub" title="{escape(tip, quote=True)}">EARLY SUB</span>'


def _order(p, col):
    v = _num(p, col)
    return int(v) if v is not None else None


def setpiece_html(p) -> str:
    """PEN / PEN 2 / SP tags from FPL's taker orders. A stand-in (first choice unavailable) is called out."""
    out = []
    pen, corner, dfk = _order(p, "penalties_order"), _order(p, "corners_and_indirect_freekicks_order"), _order(p, "direct_freekicks_order")
    standin = (_num(p, "pen_standin") or 0) > 0
    if standin:
        tip = (f"Stand-in penalty taker: FPL lists him {pen}{'st' if pen == 1 else 'nd' if pen == 2 else 'rd' if pen == 3 else 'th'} "
               f"choice and the first choice is unavailable, so he's expected to take them (+{p.pen_standin:.2f} pts per match added).")
        out.append(f'<span class="sr-pen" style="background:#B8860B" title="{escape(tip, quote=True)}">PEN (STAND-IN)</span>')
    elif pen in (1, 2):
        tip = ("First-choice penalty taker (FPL). Already reflected in his xG, so no extra points are added." if pen == 1 else
               "Second-choice penalty taker (FPL): takes them if the first choice is off the pitch.")
        out.append(f'<span class="sr-pen" title="{escape(tip, quote=True)}">PEN{"" if pen == 1 else " 2"}</span>')
    sp = [x for x, o in (("corners & indirect free kicks", corner), ("direct free kicks", dfk)) if o == 1]
    if sp:
        out.append(f'<span class="sr-pen" style="background:#4A6A8A" title="{escape("First choice on " + " and ".join(sp) + " (FPL).", quote=True)}">SP</span>')
    return "".join(out)


def tags_html(p, cup: bool = False) -> str:
    """Warning tags on their own line so they never get cut off by long names."""
    t = ((cup_tag(p.team_id) if cup else "") + setpiece_html(p) + derby_html(p) + rotation_html(p) + early_sub_html(p)
         + ban_html(p) + price_html(p))
    return f'<div class="sr-tags">{t}</div>' if t else ""


def price_html(p) -> str:
    """▲ PRICE RISE 54% / ▼ PRICE FALL 43%: chance of a price change by the next deadline (price-change watch)."""
    r, f = getattr(p, "p_rise", None), getattr(p, "p_fall", None)
    net = getattr(p, "net_transfers", None)
    net_txt = "" if net is None or pd.isna(net) else f" Net transfers this window so far: {int(net):+,}."
    tip = ("Chance of a price change before the next deadline, from net transfers this window (absolute and as a share "
           "of his owners), fitted on this season's price changes. It firms up as the window goes on." + net_txt)
    if r is not None and pd.notna(r) and r >= picks.PRICE_FLAG:
        return f'<span class="sr-price-up" title="{escape(tip, quote=True)}">▲ PRICE RISE {r:.0%}</span>'
    if f is not None and pd.notna(f) and f >= picks.PRICE_FLAG:
        return f'<span class="sr-price-down" title="{escape(tip, quote=True)}">▼ PRICE FALL {f:.0%}</span>'
    return ""


def rotation_html(p) -> str:
    risk, tip = rotation_risk(p)
    if not risk:
        return ""
    return f'<span class="sr-rot" title="{escape(tip, quote=True)}">ROTATION RISK</span>'


def cup_tag(team_id: int) -> str:
    g = midweek_games(team_id)
    if g is None or g.empty:
        return ""
    tip = escape(" | ".join(g["detail"]), quote=True)
    return f'<span class="sr-cupmark sr-cuptag" title="{tip}">+{escape(g.iloc[0]["short"])}</span>'


FX_CHOICES = [3, 5, 10]   # fixtures shown on player cards


def cards_k() -> int:
    """How many upcoming fixtures player cards show (Fixtures on cards: 3 / 5 / 10)."""
    return int(st.session_state.get("fx_k", 5))


def fx_k_control(where: str) -> None:
    """'Fixtures on cards' selector; every copy shares one setting."""
    def sync():
        v = st.session_state.get(f"fx_k_{where}")
        if v:
            st.session_state["fx_k"] = int(v)
    st.session_state[f"fx_k_{where}"] = cards_k()
    st.pills("Fixtures on cards", FX_CHOICES, selection_mode="single", key=f"fx_k_{where}", on_change=sync,
             help="Upcoming fixtures shown on each player card (separate from the projection horizon in Filters).")


def fixture_chips(fixtures, k: int = 3, grid: bool = False, compact: bool = False) -> str:
    """Next k fixtures as labelled difficulty chips, e.g. 'bou (A)'. grid=True: 5 per row with the GW on
    each chip (for 5 or 10 fixtures)."""
    out = []
    for label, fdr, gw, opp_id in fixtures[:k]:
        bg, fg = FDR_COLOURS[int(round(fdr))]
        gwtxt = f"<small>GW{int(gw)}</small>" if grid else ""
        shown = label.replace(" (H)", "").replace(" (A)", "") if compact else label   # CAPS = home, lower = away
        mark = absence_mark(fx_detail.get((gw, opp_id, label)))[0]   # ↓ opponent weakened by absences, ↑ boosted by returns
        out.append(f'<span class="sr-chip-fx" style="background:{bg};color:{fg}" '
                   f'title="{escape(fx_tip(label, fdr, gw, opp_id), quote=True)}">{gwtxt}{escape(shown)}{mark}</span>')
    if not out:
        return '<span class="sr-meta">No fixtures</span>'
    return f'<div class="sr-fxgrid">{"".join(out)}</div>' if grid else f'<span class="sr-pts">{"".join(out)}</span>'


def _fpl_form(p):
    v = getattr(p, "form", None)
    return None if v is None or pd.isna(v) else float(v)


# Second stat row: (label, season column, last-N column, tooltip). Keepers get keeper stats.
COUNT_STATS = {
    "outfield": [("GOALS", "goals_scored", "l_goals", "Goals scored"), ("ASSISTS", "assists", "l_assists", "Assists"),
                 ("BONUS", "bonus", "l_bonus", "Bonus points"),
                 ("DEF CON", "defensive_contribution", "l_defcon", "Defensive contributions (CBIT, plus recoveries for MID/FWD)")],
    "GKP": [("CS", "clean_sheets", "l_cs", "Clean sheets"), ("SAVES", "saves", "l_saves", "Saves"),
            ("BONUS", "bonus", "l_bonus", "Bonus points"), ("CONCEDED", "goals_conceded", "l_gc", "Goals conceded")],
}


def _num(p, col):
    v = getattr(p, col, None) if p is not None else None
    return None if v is None or pd.isna(v) else float(v)


def lineup_html(lu: dict) -> str:
    """Best XI on a pitch (GK to FWD), bench below in order, captain options with reasons."""
    cap_id, vice_id = lu["captain"]["player_id"], lu["vice"]["player_id"]

    def pl(r, bench_no=None):
        badge = ""
        if r.player_id == cap_id:
            badge = f'<span class="sr-cv" style="background:{INK}">C</span>'
        elif r.player_id == vice_id:
            badge = f'<span class="sr-cv" style="background:{MUTED}">V</span>'
        num = (f"{bench_no}. " if isinstance(bench_no, int) else f"{bench_no} ") if bench_no else ""
        x = r.pts * (2 if r.player_id == cap_id else 1)
        colour = "#A3172B" if r.pts < 2 else INK
        return (f'<div class="sr-pl" title="{escape(f"{r.web_name}: {r.pts:.1f} expected pts · {r.why}", quote=True)}">{badge}'
                f'<div class="n">{num}{escape(r.web_name)}</div><div class="f">{escape(r.fixture)}</div>'
                f'<div class="x" style="color:{colour} !important">{x:.1f}</div></div>')

    rows = "".join(f'<div class="sr-prow">{"".join(pl(r) for r in lu["xi"][lu["xi"]["position"] == pos].itertuples())}</div>'
                   for pos in ("GKP", "DEF", "MID", "FWD"))
    bench = lu["bench"]
    out_b = [pl(r, i) for i, r in enumerate(bench[bench["position"] != "GKP"].itertuples(), 1)]
    out_b += [pl(r, "GK") for r in bench[bench["position"] == "GKP"].itertuples()]
    own = pd.to_numeric(table.set_index("player_id")["selected_by_percent"], errors="coerce") \
        if "selected_by_percent" in table.columns else pd.Series(dtype=float)
    opts = "".join(
        f'<tr><td><strong>{"C" if r.player_id == cap_id else "V" if r.player_id == vice_id else ""}</strong></td>'
        f'<td><strong>{escape(r.web_name)}</strong></td><td>{r.pts:.1f}</td>'
        f'<td>{"–" if pd.isna(own.get(r.player_id)) else f"{own.get(r.player_id):.0f}%"}</td>'
        f'<td style="text-align:left">{escape(r.why)}</td></tr>' for r in lu["options"].itertuples())
    notes = []
    cc = lu.get("close_call")
    if cc:
        notes.append(f'Closest call: {escape(cc["starter"])} ({cc["starter_pts"]:.1f}) starts over {escape(cc["bench"])} '
                     f'({cc["bench_pts"]:.1f}), close enough to go on news or a gut feel.')
    # rank note: captaining someone other than a heavily owned XI player is a rank gamble either way
    xi_own = own.reindex(lu["xi"]["player_id"]).dropna()
    if len(xi_own):
        top_id = int(xi_own.idxmax())
        if top_id != cap_id and xi_own.max() >= picks.OWN_TEMPLATE:
            top_name = lu["xi"].set_index("player_id").at[top_id, "web_name"]
            notes.append(f'Rank: {escape(top_name)} is owned by {xi_own.max():.0f}% of managers and many will captain him. '
                         f'Captaining {escape(lu["captain"]["web_name"])} instead gains rank if he outscores {escape(top_name)}, '
                         f'and loses it if not.')
    gap = lu["options"]["pts"].iloc[0] - lu["options"]["pts"].iloc[1] if len(lu["options"]) > 1 else 9
    if gap < picks.CLOSE_CALL:
        notes.append(f'Captain is close: {escape(lu["options"].iloc[0]["web_name"])} and '
                     f'{escape(lu["options"].iloc[1]["web_name"])} are within {gap:.1f} pts.')
    return (
        f'<div class="sr-stat"><div><div class="sr-meta">Formation</div><div class="sr-cond sr-stat-v">{lu["formation"]}</div></div>'
        f'<div><div class="sr-meta">Expected pts (incl. captain)</div><div class="sr-cond sr-stat-v">{lu["xi_pts"]:.1f}</div></div>'
        f'<div><div class="sr-meta">Captain</div><div class="sr-cond sr-stat-v">{escape(lu["captain"]["web_name"])}</div></div>'
        f'<div><div class="sr-meta">Vice</div><div class="sr-cond sr-stat-v">{escape(lu["vice"]["web_name"])}</div></div></div>'
        f'<div class="sr-pitch">{rows}</div>'
        f'<div class="sr-meta" style="margin-top:6px">Bench, in order</div><div class="sr-benchrow">{"".join(out_b)}</div>'
        f'<div class="sr-meta" style="margin-top:14px">Captain options</div>'
        f'<table class="sr-tbl"><thead><tr><th></th><th>Player</th><th>Exp pts</th><th title="% of FPL managers who own him">Own</th><th style="text-align:left">Why</th></tr></thead>'
        f'<tbody>{opts}</tbody></table>'
        + "".join(f'<p class="sr-note"><strong>{n}</strong></p>' for n in notes)
        + '<p class="sr-note sr-x">Expected points for this GW = each player\'s underlying points per game (model, form with best and worst '
        'GW dropped, season average; × how often he starts and his chance of playing) × this fixture for his position from the '
        'team-strength model (defenders and keepers on clean-sheet chance, attackers on the team\'s expected goals; doubles count '
        'twice, blanks zero). The captain\'s figure is doubled. Hover a player for the reasons. Bench order = best first, '
        'so the first sub is the one most likely to score if a starter doesn\'t play.</p>'
    )


def squad_card(p, fixtures, vs=None, show_next: int | None = None, reserve: bool = False, cup: bool = False) -> str:
    """Stat-strip card: name line, form stats, season counting stats, last N and next fixtures.

    vs: another player row; when given, each stat shows the difference against it (recommendation cards).
    Counting stats are season totals; the tooltip also gives the last-N figure.
    """
    poor = picks.is_poor_form(p)
    fpl_form_v = _num(p, "form")
    red = "#A3172B"

    def delta(mine, theirs, fmt, lower_is_better=False):
        if vs is None or mine is None or theirs is None:
            # keep rows aligned with a comparison card alongside
            return '<span class="sr-delta">&nbsp;</span>' if (vs is not None or reserve) else ""
        d = mine - theirs
        if abs(d) < 1e-9:
            return '<span class="sr-delta" style="color:#55524B !important">=</span>'
        good = (d < 0) if lower_is_better else (d > 0)
        colour = "#1B7A3D" if good else "#A3172B"
        return f'<span class="sr-delta" style="color:{colour} !important">{"▲" if d > 0 else "▼"} {abs(d):{fmt}}</span>'

    def stat(label, value, colour=INK, tip="", d="", big=True):
        t = f' title="{escape(tip, quote=True)}"' if tip else ""
        cls = "sr-big" if big else "sr-mid"
        return (f'<div class="sr-st"{t}><span class="sr-lab">{label}</span>'
                f'<span class="sr-cond {cls}" style="color:{colour}">{value}</span>{d}</div>')

    row1 = (
        stat("SCORE", f"{p.score:.0f}", ACCENT if p.score >= 80 else INK, "Pick score 0-100 within position",
             delta(p.score, _num(vs, "score"), ".0f"))
        + stat("FORM", "–" if fpl_form_v is None else f"{fpl_form_v:.1f}",
               red if fpl_form_v is not None and fpl_form_v < picks.SELL["form_ppg"] else INK,
               "FPL form: average points per match over the last 30 days", delta(fpl_form_v, _num(vs, "form"), ".1f"))
        + stat("PTS/GW", f"{p.pts_per_gw:.1f}", red if poor else INK, f"Points per gameweek over the last {n} finished GWs",
               delta(p.pts_per_gw, _num(vs, "pts_per_gw"), ".1f"))
        + stat("xGI/90", f"{p.xgi_per_90:.2f}", INK, f"Expected goal involvements per 90 over the last {n} GWs",
               delta(p.xgi_per_90, _num(vs, "xgi_per_90"), ".2f"))
    )
    k = show_next or cards_k()
    row2 = ""
    for label, col, lcol, tip in COUNT_STATS["GKP" if p.position == "GKP" else "outfield"]:
        season, last = _num(p, col), _num(p, lcol)
        value = "–" if season is None else f"{season:.0f}"
        full_tip = f"{tip}: {value} this season" + ("" if last is None else f", {last:.0f} in the last {n} GWs")
        row2 += stat(label, value, INK, full_tip, delta(season, _num(vs, col), ".0f", lower_is_better=(col == "goals_conceded")), big=False)

    return (
        f'<div class="sr-card">'
        f'<div class="sr-line"><span class="sr-name" style="font-size:15px">{flag_html(p)}{escape(p.web_name)}{cards_html(p)}</span></div>'
        # team, position, price and ownership on their own row, so the name never gets cut off
        f'<div class="sr-meta" style="margin-top:1px">{escape(p.team)} · {p.position} · £{p.price:.1f}m'
        + (f' · <span title="Owned by this % of FPL managers (all managers; among top-10k managers popular players are '
           f'owned more). Under {picks.OWN_DIFF:.0f}%: a differential; {picks.OWN_TEMPLATE:.0f}%+: a template pick.">'
           f'{picks.own_pct(p):.1f}% own</span>' if picks.own_pct(p) is not None else "")
        + f'</div>'
        f'{tags_html(p, cup=cup)}'
        f'<div class="sr-stats4">{row1}</div>'
        f'<div class="sr-stats4 sr-stats-sub">{row2}</div>'
        f'<div class="sr-line"><span class="sr-lab">LAST {n}</span>{last_points_html(p.player_id)}</div>'
        + (f'<div class="sr-line"><span class="sr-lab">NEXT {k}</span>{fixture_chips(fixtures, k)}</div>' if k <= 3 else
           f'<div><span class="sr-lab">NEXT {k} FIXTURES</span>{fixture_chips(fixtures, k, grid=True)}</div>')
        + f'{midweek_html(p.team_id)}'
        f'</div>'
    )


def midweek_games(team_id: int, gws: int = 3) -> pd.DataFrame:
    """A club's upcoming cup/European games before the deadline of GW next_gw + gws."""
    g = cups_by_team.get(team_id)
    if g is None or g.empty:
        return g if g is not None else pd.DataFrame()
    end_gw = next_gw + gws
    cutoff = gw_deadline.get(end_gw, gw_deadline.max() if len(gw_deadline) else None)
    return g if cutoff is None or pd.isna(cutoff) else g[g["kickoff"] < cutoff]


def midweek_html(team_id: int) -> str:
    """'MIDWEEK' line for player cards: the next cup/European game, others in the tooltip."""
    g = midweek_games(team_id)
    if g is None or g.empty:
        return ""
    first = g.iloc[0]
    more = f" +{len(g) - 1} more" if len(g) > 1 else ""
    tip = escape(" | ".join(g["detail"]), quote=True)
    return (f'<div class="sr-line"><span class="sr-lab">MIDWEEK</span>'
            f'<span class="sr-cup" title="{tip}">{escape(first["short"])} v {escape(str(first["opponent"]))} ({first["venue"]}) '
            f'{first["kickoff"].tz_convert("Europe/London"):%a %d %b}{more}</span></div>')


def blank_double_html(bd: dict) -> str:
    """Blanks & doubles section: per-GW confirmed/predicted, your squad's exposure, cup progress."""
    conf, pred = bd["confirmed"], bd["predicted"]
    my = table[table["player_id"].isin(squad_now())]
    my_by_team = my.groupby("team_id").size().to_dict()
    deadline = pd.to_datetime(data["gameweeks"].set_index("gameweek")["deadline_time"], utc=True)

    def chip(tid, text, bg, fg=INK, tip=""):
        t = f' title="{escape(tip, quote=True)}"' if tip else ""
        return (f'<span class="sr-bd" style="background:{bg};color:{fg} !important"{t}>'
                f'{escape(str(team_short.get(tid, tid)))} {escape(text)}</span>')

    rows = []
    gws = sorted(set(conf["gameweek"]) | set(pred["gameweek"]) if len(pred) else set(conf["gameweek"]))
    for gw in gws:
        c = conf[conf["gameweek"] == gw]
        pr = pred[pred["gameweek"] == gw] if len(pred) else pred
        cb = "".join(chip(r.team_id, "0", "#A3172B", "#FFFFFF") for r in c[c["kind"] == "blank"].itertuples())
        cd = "".join(chip(r.team_id, f"×{r.n_fix}", "#1B7A3D", "#FFFFFF") for r in c[c["kind"] == "double"].itertuples())
        def chips(sub, bg):
            """Team chips; when 10+ clubs share the same chance (e.g. FA Cup not started), one summary chip."""
            if sub.empty:
                return ""
            sub = sub.sort_values("prob", ascending=False)
            out, rest = [], sub
            common = sub["prob"].round(3).value_counts()
            if len(common) and common.iloc[0] >= 10:
                pv = common.index[0]
                same = sub[sub["prob"].round(3) == pv]
                exp = same["prob"].sum()
                out.append(f'<span class="sr-bd" style="background:{bg}" title="{escape(same["reason"].iloc[0], quote=True)}">'
                           f'{len(same)} clubs {pv:.0%} each (≈{exp:.1f} expected)</span>')
                rest = sub[sub["prob"].round(3) != pv]
            out += [chip(r.team_id, f"{r.prob:.0%}", bg, INK, r.reason) for r in rest.itertuples()]
            return "".join(out)

        pb = chips(pr[pr["kind"] == "blank"], "#F2C9C1")
        pdbl = chips(pr[pr["kind"] == "double"], "#CFE8D6")
        # your squad: confirmed counts, expected counts for predictions
        blanks_c = sum(my_by_team.get(t, 0) for t in c[c["kind"] == "blank"]["team_id"])
        doubles_c = sum(my_by_team.get(t, 0) for t in c[c["kind"] == "double"]["team_id"])
        blanks_p = sum(my_by_team.get(r.team_id, 0) * r.prob for r in pr[pr["kind"] == "blank"].itertuples())
        doubles_p = sum(my_by_team.get(r.team_id, 0) * r.prob for r in pr[pr["kind"] == "double"].itertuples())
        mine = []
        if blanks_c or blanks_p:
            mine.append(f"blank {blanks_c}" + (f" (+{blanks_p:.1f} likely)" if blanks_p else ""))
        if doubles_c or doubles_p:
            mine.append(f"double {doubles_c}" + (f" (+{doubles_p:.1f} likely)" if doubles_p else ""))
        dl = deadline.get(gw)
        rows.append(
            f'<tr><td><strong>GW{gw}</strong><br><span class="sr-meta">{"" if dl is None or pd.isna(dl) else f"{dl.tz_convert(UK):%d %b}"}</span></td>'
            f'<td>{cd or ""}{cb or ""}{"" if (cd or cb) else "<span class=sr-meta>–</span>"}</td>'
            f'<td>{pb or "<span class=sr-meta>–</span>"}</td><td>{pdbl or "<span class=sr-meta>–</span>"}</td>'
            f'<td>{escape(" · ".join(mine)) if mine else "<span class=sr-meta>–</span>"}</td></tr>'
        )
    table_html = (
        '<table class="sr-tbl sr-bdt"><thead><tr><th>GW</th><th>Confirmed (FPL)</th><th>Predicted blanks</th>'
        '<th>Predicted doubles</th><th>Your squad</th></tr></thead>'
        f'<tbody>{"".join(rows) or "<tr><td colspan=5>No blanks or doubles found or predicted.</td></tr>"}</tbody></table>'
    )

    # clash events
    ev_lines = []
    for ev in bd["events"]:
        if ev["gameweek"] is None:
            ev_lines.append(f'<li><strong>{escape(ev["label"])}</strong> ({pd.Timestamp(ev["date"]):%a %d %b %Y}): '
                            f'no PL fixtures that weekend, so no blank.</li>')
        else:
            n_risk = len(ev["fixtures"])
            ev_lines.append(f'<li><strong>{escape(ev["label"])}</strong> ({pd.Timestamp(ev["date"]):%a %d %b %Y}) falls in '
                            f'<strong>GW{ev["gameweek"]}</strong>: {n_risk} PL fixture{"s" if n_risk != 1 else ""} at risk'
                            + (f'; postponed games expected in GW{"/".join(map(str, ev["replay_gws"]))} (published forecast)'
                               if ev["replay_gws"] else "") + '.</li>')

    # cup progress for PL clubs
    stt = bd["cup_status"]
    cup_lines = []
    for comp in picks.STAGES:
        alive = stt[(stt["competition"] == comp) & stt["alive"].astype(bool)]
        target = next((e for e in picks.CLASH_EVENTS if e["competition"] == comp and e["stage"] in ("Final", "Semifinals")), None)
        if alive.empty:
            cup_lines.append(f"<li><strong>{comp}</strong>: no PL clubs left.</li>")
            continue
        parts = []
        if len(alive) >= 10 and alive["stage"].nunique() == 1:  # e.g. FA Cup before PL clubs enter
            r0 = alive.iloc[0]
            pr_ = picks.reach_probability(r0._asdict() if hasattr(r0, "_asdict") else r0.to_dict(), target["stage"], comp) if target else 0
            parts.append(f"all {len(alive)} ({escape(str(r0['stage']))}, {pr_:.0%} each)")
        for r in ([] if parts else alive.sort_values(["stage_idx", "team_id"], ascending=[False, True]).itertuples()):
            pr_ = picks.reach_probability(r._asdict(), target["stage"], comp) if target else 0
            parts.append(f"{escape(str(team_short.get(r.team_id)))} ({escape(str(r.stage))}, {pr_:.0%})")
        tgt = target["stage"].lower() if target else ""
        cup_lines.append(f"<li><strong>{comp}</strong>, PL clubs still in (stage, chance of reaching the {tgt}): "
                         + ", ".join(parts) + "</li>")

    uns = bd["unscheduled"]
    uns_html = ""
    if len(uns):
        lst = ", ".join(f"{team_short.get(r.team_h_id)} v {team_short.get(r.team_a_id)}" for r in uns.itertuples())
        uns_html = f'<p class="sr-why"><strong>Postponed, date to be confirmed:</strong> {escape(lst)} (each will create a double).</p>'

    return (
        '<div class="sr-cond sr-h2" style="margin-top:28px">Blanks &amp; doubles</div>'
        + table_html + uns_html
        + f'<ul class="sr-why" style="margin:8px 0 0 18px">{"".join(ev_lines)}</ul>'
        + f'<ul class="sr-why" style="margin:6px 0 0 18px">{"".join(cup_lines)}</ul>'
        + '<p class="sr-note sr-x"><strong>Confirmed</strong> = FPL\'s own fixture list (green ×2 = double, red 0 = blank). '
          '<strong>Predicted</strong> = chance the team\'s PL fixture is postponed because of a cup date that weekend '
          '(remaining places ÷ teams left in its round, equal odds; hover for the reason). Predicted doubles use the published '
          'forecast slots until FPL confirms the reschedule. "Your squad" = players affected; "likely" = expected number.</p>'
    )


def _cell_tips():
    tips, derbies, weak = {}, set(), {}
    for r in long[~long["finished"]].itertuples():
        tips.setdefault((r.team_id, r.gameweek), []).append(fx_tip(r.label, r.fdr, r.gameweek, r.opp_id))
        flag = absence_mark(fx_detail.get((int(r.gameweek), r.opp_id, r.label)))[0]
        if flag:
            weak[(r.team_id, r.gameweek)] = flag
        if getattr(r, "derby", ""):
            derbies.add((r.team_id, r.gameweek))
    return tips, derbies, weak


def fdr_grid_html(labels: pd.DataFrame, fdr: pd.DataFrame) -> str:
    cell_tips, derby_cells, weak_cells = _cell_tips()
    cols = len(labels.columns)
    parts = ['<span></span>'] + [f'<span class="sr-gw">GW{gw}</span>' for gw in labels.columns]
    for team in labels.index:
        rank = rank_by_short.get(team)
        rank_html = f'<span class="sr-rank">{ordinal(rank)}</span>' if rank else ""
        parts.append(f'<span class="sr-cond sr-team">{escape(team)}{rank_html}</span>')
        for gw in labels.columns:
            v = fdr.loc[team, gw]
            cg = cups_by_team_gw.get((team_id_by_short.get(team), gw))
            cup_html = ""
            if cg is not None and not cg.empty:
                tip = escape(" | ".join(cg["detail"]), quote=True)
                cup_html = f'<span class="sr-cupmark" title="{tip}">+{escape(" +".join(cg["short"]))}</span>'
            tid = team_id_by_short.get(team)
            if pd.isna(v):
                parts.append(f'<span class="sr-cell" style="background:#EAE4D6;color:#55524B" title="GW{gw}: no league fixture">—{cup_html}</span>')
            else:
                bg, fg = FDR_COLOURS[int(round(v))]
                tip = " | ".join(cell_tips.get((tid, gw), []))
                dmark = '<span class="sr-dmark">DERBY</span>' if (tid, gw) in derby_cells else ""
                parts.append(f'<span class="sr-cell" style="background:{bg};color:{fg}" title="{escape(tip, quote=True)}">'
                             f'{escape(labels.loc[team, gw])}{dmark}{weak_cells.get((tid, gw), "")}{cup_html}</span>')
    return (
        f'<div class="sr-grid-wrap"><div class="sr-grid" style="grid-template-columns:96px repeat({cols}, minmax(0,1fr))">'
        f'{"".join(parts)}</div></div>'
    )


STATUS_NAMES = {"a": "Available", "d": "Doubtful", "i": "Injured", "s": "Suspended", "u": "Unavailable", "n": "Not in squad"}
FORM_COLOURS = {"W": ("#1B7A3D", "#FFFFFF"), "D": ("#D6D0C2", INK), "L": ("#A3172B", "#FFFFFF")}


def form_badges(team_id, k: int) -> str:
    """Last k results as W/D/L badges, hover for GW, score, opponent and date."""
    return "".join(f'<span class="sr-form" style="background:{FORM_COLOURS[c][0]};color:{FORM_COLOURS[c][1]}" '
                   f'title="{escape(tip, quote=True)}">{c}</span>' for c, tip in results.get(team_id, [])[-k:])


def strength_html(stn: pd.DataFrame) -> str:
    """Team-strength model table: recent form, attack and defence home/away (1.00 = league average)."""
    if stn.empty or stn["played"].sum() == 0:
        return '<p class="sr-note">No results yet.</p>'
    t = stn.assign(overall=stn["att"] / stn["defn"]).sort_values("overall", ascending=False)
    head = "".join(f"<th>{h}</th>" for h in ["#", "Team", f"Last {picks.RECENT_MATCHES}", "PPG", "Att H", "Att A", "Def H", "Def A", "Trend"])

    def trend(tid):
        if strength_tr.empty or tid not in strength_tr.index:
            return "<td>–</td>"
        r = strength_tr.loc[tid]
        ch = r["change"]
        arrow, c = ("▲", "#1B7A3D") if ch >= 0.05 else ("▼", "#A3172B") if ch <= -0.05 else ("▶", MUTED)
        tip = f"Overall rating {r['overall_then']:.2f} after GW{int(r['since_gw'])} → {r['overall_now']:.2f} now ({ch:+.2f})"
        return f'<td style="color:{c} !important;font-weight:700;cursor:help" title="{escape(tip, quote=True)}">{arrow} {ch:+.2f}</td>'


    def tone(v, good_high=True):
        good = v >= 1.1 if good_high else v <= 0.9
        bad = v <= 0.9 if good_high else v >= 1.1
        c = "#1B7A3D" if good else "#A3172B" if bad else INK
        return f'<td style="color:{c} !important;font-weight:{700 if good or bad else 400}">{v:.2f}</td>'

    body = []
    for i, r in enumerate(t.itertuples(), 1):
        form = form_badges(r.team_id, picks.RECENT_MATCHES)
        body.append(f"<tr><td>{i}</td><td><strong>{escape(str(team_short.get(r.team_id)))}</strong></td><td>{form}</td>"
                    f"<td>{(r.form_ppg if pd.notna(r.form_ppg) else 0):.1f}</td>"
                    + tone(r.att_H) + tone(r.att_A) + tone(r.def_H, False) + tone(r.def_A, False) + trend(r.team_id) + "</tr>")
    return (f'<table class="sr-tbl"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'
            f'<p class="sr-note sr-x">From this season\'s matches: attack = goals scored and defence = goals conceded ({picks.XG_WEIGHT:.0%} expected goals, '
            f'{1 - picks.XG_WEIGHT:.0%} actual goals, since xG is a better guide to what comes next), vs the league average '
            f'for that venue (1.00 = average; green = strong, red = weak; for defence lower is better). The last '
            f'{picks.RECENT_MATCHES} matches count {picks.RECENT_WEIGHT:g}× as much, and small samples are pulled towards the '
            f'team\'s overall rating. These drive each fixture\'s expected goals, clean-sheet and win chance (hover any fixture) '
            f'and the difficulty colours, replacing FPL\'s own rating. Trend = change in overall rating (attack ÷ defence) over the '
            f'last {TREND_GWS} gameweeks.</p>')


def standings_html(t: pd.DataFrame) -> str:
    head = "".join(f"<th>{h}</th>" for h in ["#", "Team", "P", "W", "D", "L", "GD", "Pts", "Form"])
    body = []
    for r in t.itertuples():
        form = form_badges(r.team_id, 5)
        body.append(
            f"<tr><td>{r.pos}</td><td><strong>{escape(r.short_name)}</strong></td><td>{r.P}</td><td>{r.W}</td>"
            f"<td>{r.D}</td><td>{r.L}</td><td>{r.GD:+d}</td><td><strong>{r.Pts}</strong></td><td>{form}</td></tr>"
        )
    return f'<table class="sr-tbl"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'


def ban_mark(c) -> str:
    """Small red marker after a projection that has been cut for yellow-card ban risk."""
    pb = c.get("ban_prob") or 0
    if pb <= 0:
        return ""
    tip = f"Cut from {c.get('xp_raw', c['xp']):.1f} for yellow-card ban risk (~{pb:.0%} chance of a ban within the horizon)"
    return f' <span class="sr-ban" style="margin-left:3px" title="{escape(tip, quote=True)}">BAN {pb:.0%}</span>'


def candidates_html(rows, out_p) -> str:
    """Top candidates checked for this transfer, with why any didn't qualify."""
    if not rows:
        return ""
    head = "".join(f"<th>{h}</th>" for h in ["Player", "£", "Proj", "Model", "Form*", "Season", "Diff", "xGI/90", "Status"])
    body = [
        f'<tr style="color:{MUTED}"><td><em>{escape(out_p.web_name)} (out)</em></td><td>{out_p.price:.1f}</td>'
        f'<td>{out_p.xp:.1f}</td><td>{out_p.model_ppm:.1f}</td><td>{out_p.pts_trim:.1f}</td><td>{out_p.season_ppg:.1f}</td>'
        f'<td>{out_p.avg_fdr:.1f}</td><td>{out_p.xgi_per_90:.2f}</td><td>current</td></tr>'
    ]
    for c in rows:
        st_ = c.get("status") or c.get("fail") or ""
        colour = ("#1B7A3D" if st_.startswith("recommended") else "#A3172B" if st_.startswith("not eligible")
                  else INK if st_ in ("qualifies",) or st_.startswith("suggested") else MUTED)
        weight = "700" if st_.startswith("recommended") else "400"
        body.append(
            f'<tr><td style="font-weight:{weight}">{escape(c["name"])} <span class="sr-meta">{escape(c["team"])}</span></td>'
            f'<td>{c["price"]:.1f}</td><td><strong>{c["xp"]:.1f}</strong>{ban_mark(c)}</td><td>{c["model"]:.1f}</td><td>{c["form"]:.1f}</td>'
            f'<td>{c["season"]:.1f}</td><td>{c["fdr"]:.1f}</td><td>{c["xgi"]:.2f}</td>'
            f'<td style="text-align:left;color:{colour} !important">{escape(st_)}</td></tr>'
        )
    return (
        f'<details class="sr-why" style="margin-top:8px"><summary style="cursor:pointer"><strong>Top candidates checked</strong> '
        f'(projected pts/GW, highest first, including strong players ruled out by budget, club limit, flags or starts)</summary>'
        f'<div class="sr-grid-wrap"><table class="sr-tbl sr-cand" style="margin-top:6px"><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
        f'<p class="sr-note sr-x">Proj = projected pts/GW over the fixture horizon, cut for yellow-card ban risk (BAN % = chance of a ban '
        f'within the horizon; the cut allows for who covers from your bench) · Model = underlying expected pts/match '
        f'(xG, xA, clean sheets, bonus, def con) · Form* = last {n} played GWs excl. best and worst · Season = pts/match.</p></details>'
    )


def scenarios_html(sc, out_name: str) -> str:
    """Forecast table for a signing with ban risk: keep / sign with no ban / sign and banned in each possible
    week, XI points (captain included) per GW, with chances, expected and worst case vs keeping."""
    if not sc or not sc.get("bans"):
        return ""
    gws = sc["gws"]
    head = "".join(f"<th>GW{g}</th>" for g in gws)
    nob = sc["nob"]

    def row(label, weekly, total, chance="", hi=(), bold=False):
        cells = "".join(f'<td style="{"color:#A3172B !important;font-weight:700" if g in hi else ""}">{v:.1f}</td>' for g, v in zip(gws, weekly))
        w = "700" if bold else "400"
        return (f'<tr><td style="text-align:left;font-weight:{w}">{label}</td>{cells}'
                f'<td style="font-weight:700">{total:.1f}</td><td>{chance}</td></tr>')

    rows = []
    if "keep" in sc:
        rows.append(row(f"Keep {escape(out_name)}", sc["keep"], sc["keep_total"]))
    rows.append(row(f"{escape(sc['player'])}, no ban", nob, sc["nob_total"], f"{sc['p_none']:.0%}", bold=True))
    for b in sc["bans"]:
        gwtxt = "+".join(f"GW{g}" for g in b["gws"])
        rows.append(row(f"Banned {gwtxt} <span class=\"sr-meta\">({escape(', '.join(b['in_for']))} in)</span>",
                        b["weekly"], b["total"], f"{b['prob']:.0%}", hi=b["gws"]))
    keep_t = sc.get("keep_total")
    summary = (f"Expected with the transfer <strong>{sc['expected']:.1f}</strong>"
               + (f" vs keeping <strong>{keep_t:.1f}</strong> (<strong>{sc['expected'] - keep_t:+.1f}</strong>); "
                  f"worst case {sc['worst']:.1f} (<strong>{sc['worst'] - keep_t:+.1f}</strong>)" if keep_t is not None else "")
               + f" over {len(gws)} GWs.")
    return (f'<details class="sr-why" open style="margin-top:8px"><summary style="cursor:pointer"><strong>Ban scenarios</strong> '
            f'(XI points per GW, captain included)</summary><div class="sr-grid-wrap">'
            f'<table class="sr-tbl" style="margin-top:6px"><thead><tr><th style="text-align:left">Scenario</th>{head}'
            f'<th>Total</th><th>Chance</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'<p class="sr-note">{summary}</p><p class="sr-note sr-x">Each week re-picks your best XI and captain, so a ban is '
            f'covered by whoever is actually best that week. Red = the week(s) he would miss. Expected = each scenario weighted '
            f'by its chance.</p></details>')


VERDICT_STYLE = {"free": ("#1B7A3D", "USE A FREE TRANSFER"), "hit": ("#B8860B", f"WORTH A −{picks.HIT_PTS} HIT"),
                 "roll": ("#6B665C", "ROLL THE TRANSFER")}


def verdict_html(s, verdict) -> str:
    """Realistic gain and the free-transfer verdict for one recommendation."""
    if verdict is None or pd.isna(getattr(s, "real_total", float("nan"))):
        return ""
    kind, note = verdict
    colour, label = VERDICT_STYLE[kind]
    why = ("replacing a player who's out or not starting: the projected gain has held up in the back-test"
           if s.replacing else
           (f"an upgrade on a player who's playing: shown at {picks.UPGRADE_SHRINK:.0%} of the projected gain, since upgrades "
            f"have been overstated in the back-test (picking the best of many noisy projections flatters the winner)"
            if picks.UPGRADE_SHRINK < 1 else
            "an upgrade on a player who's playing: calibrated upgrade gains have held up in the back-test"))
    return (f'<div class="sr-line" style="justify-content:flex-start;gap:10px;flex-wrap:wrap;margin:8px 0 2px">'
            f'<span class="sr-tag" style="background:{colour};color:#fff !important">{label}</span>'
            f'<span class="sr-name" style="font-size:14px">Realistic gain {s.real_total:+.1f} pts over {horizon} GWs</span>'
            f'<span class="sr-meta" style="text-transform:none;letter-spacing:0">({s.real_gain:+.2f}/GW: {escape(why)}; {escape(note)})</span></div>')


def has_alt(s) -> bool:
    """True when a recommendation carries a close-call alternative (an "OR" signing)."""
    a = getattr(s, "alt_id", None)
    return a is not None and not (isinstance(a, float) and pd.isna(a))


def rec_card(s, out_p, in_p, verdict=None, alt_p=None, alt_note: str = "") -> str:
    """Recommendation: OUT and IN stat-strip cards side by side, with deltas and reasons. With a close-call
    alternative (alt_p), a second IN card follows as an equal choice: OUT → IN or IN."""
    sign = "+" if s.cost_change >= 0 else "−"
    kind = getattr(s, "kind", "needed")
    tag = ('<span class="sr-tag" style="background:#A3172B;color:#fff !important">NEEDED</span>' if kind == "needed"
           else '<span class="sr-tag" style="background:#EAE4D6">OPTIONAL</span>')
    return (
        f'<div class="sr-rec">'
        f'<div class="sr-rec-head">{tag}'
        + (f'<span class="sr-cond" style="font-size:34px;line-height:1;color:{ACCENT}" '
           f'title="Realistic points per GW gained (projected gain, shrunk for upgrades of players who are playing)">{s.real_gain:+.1f}</span>'
           f'<span class="sr-meta" style="margin-left:-8px">pts/GW</span>'
           if pd.notna(getattr(s, "real_gain", float("nan"))) else
           f'<span class="sr-cond" style="font-size:34px;line-height:1;color:{ACCENT}" '
           f'title="Projected points per GW gained over the fixture horizon">+{s.gain:.1f}</span>'
           f'<span class="sr-meta" style="margin-left:-8px">pts/GW</span>')
        + f'<span class="sr-name" style="font-size:16px"><span class="sr-out">{escape(s.out_name)}</span> → {escape(s.in_name)}'
        + (f' <span class="sr-meta" style="font-size:13px">or</span> {escape(s.alt_name)}' if alt_p is not None else "")
        + '</span>'
        f'<span class="sr-meta">{POSITION_TITLES[s.position][:-1]} · projected {s.out_xp:.1f} → {s.in_xp:.1f} pts/GW (+{s.gain:.1f}) · '
        f'{sign}£{abs(s.cost_change):.1f}m · bank after £{s.bank_after:.1f}m</span>'
        f'</div>'
        + verdict_html(s, verdict)
        + f'<div class="sr-rec-grid">'
        f'<div class="sr-rec-side"><span class="sr-tag" style="background:#D6D0C2">OUT</span>'
        f'{squad_card(out_p, fx_cards.get(out_p.team_id, []), reserve=True)}'
        f'<div class="sr-why"><strong>Why sell:</strong> {escape(s.sell_reason)}</div></div>'
        f'<div class="sr-rec-arrow sr-cond" aria-hidden="true">→</div>'
        f'<div class="sr-rec-side"><span class="sr-tag" style="background:{INK};color:#F4F1EA !important">IN</span>'
        f'{squad_card(in_p, fx_cards.get(in_p.team_id, []), vs=out_p)}'
        f'<div class="sr-why"><strong>Why buy:</strong> {escape(s.buy_reason)}</div></div>'
        + (f'<div class="sr-rec-arrow sr-cond" style="font-size:22px" aria-hidden="true">OR</div>'
           f'<div class="sr-rec-side"><span class="sr-tag" style="background:{INK};color:#F4F1EA !important">IN · ALTERNATIVE</span>'
           f'{squad_card(alt_p, fx_cards.get(alt_p.team_id, []), vs=out_p)}'
           f'<span class="sr-meta" style="text-transform:none;letter-spacing:0">projected {s.alt_xp:.1f} pts/GW (+{s.alt_gain:.1f}'
           + (f', realistic {s.alt_real_total:+.1f} over {horizon} GWs' if pd.notna(getattr(s, "alt_real_total", float("nan"))) else "")
           + f') · {"+" if s.alt_cost_change >= 0 else "−"}£{abs(s.alt_cost_change):.1f}m · bank after £{s.alt_bank_after:.1f}m</span>'
           f'<div class="sr-why"><strong>Why buy:</strong> {escape(s.alt_buy_reason or "")}</div>'
           + (f'<div class="sr-why"><em>{escape(alt_note)}</em></div>' if alt_note else "")
           + '</div>' if alt_p is not None else "")
        + f'</div>'
        + (f'<div class="sr-why" style="margin-top:8px"><strong>Close call:</strong> {escape(s.in_name)} and {escape(s.alt_name)} are '
           f'{abs(s.gain - s.alt_gain):.2f} pts/GW apart, within the model\'s margin of error, so either is a sound pick. '
           f'Choose on price, fixtures or who you rate. The verdict above applies to both.</div>' if alt_p is not None else "")
        + (f'<div class="sr-why" style="border-top:1px solid {RULE};margin-top:10px;padding-top:8px">'
           f'<strong>Also considered</strong> (projected gain): {escape(s.alternatives)}</div>' if s.alternatives else "")
        + scenarios_html(getattr(s, "scenarios", None), out_p.web_name)
        + candidates_html(getattr(s, "candidates", None) or [], out_p)
        + '</div>'
    )


# ------------------------------------------------------------------ header + filters
html(
    f'<div class="sr-head"><p class="sr-kicker">FPL Picks · Updated {escape(updated_label(meta.get("run_utc")))}</p>'
    f'<div class="sr-cond sr-h1">Gameweek <span>{next_gw}</span></div></div>'
)

@st.cache_data(show_spinner=False)
def _calibration(version: str, next_gw_: int):
    """Calibration learned from stored predictions before the next GW (None until there's enough evidence)."""
    return debrief.fit_calibration(data["predictions"]["players"], data["player_gw_history"], next_gw_)


cal_fit = _calibration(cache_version(), next_gw)

f1, f2 = st.columns([4, 1], vertical_alignment="center")
with f1:
    positions = st.pills(
        "Positions", list(POSITION_TITLES), selection_mode="multi",
        default=list(POSITION_TITLES), label_visibility="collapsed",
    ) or list(POSITION_TITLES)
with f2:
    with st.popover("Filters"):
        n = st.slider("Form window (last N GWs)", 1, 10, 5)
        horizon = st.slider("Fixture horizon (next N GWs)", 1, 8, 5)
        max_price = st.slider("Max price (£m)", 4.0, PRICE_CAP, PRICE_CAP, 0.5)
        min_minutes = st.slider("Min minutes share", 0.0, 1.0, 0.5, 0.05)
        top_n = st.slider("Players per position", 3, 10, 5)
        only_available = st.toggle("Available only", value=True)
        st.toggle("Show explanations", value=False, key="show_explain",
                  help="Show every how-this-works note in full, instead of behind a ? (hover or tap).")
        use_cal = st.toggle("Calibrated points", value=True, key="use_cal",
                            help="Correct projections with what past gameweeks showed they're worth (see Debrief and LEARNING.md). "
                                 "Off = raw model, which overstates differences between players.")
        if cal_fit:
            lines = cal_fit.get("by_pos") or {}
            per = " · ".join(f"{p_} {c['intercept']:.1f} + {c['slope']:.2f}×" for p_, c in sorted(lines.items()))
            st.caption(f"Learned from GW3–{cal_fit['through_gw']} ({cal_fit['n']} starts): actual ≈ a + b × raw prediction "
                       f"(if he starts). {per or 'All positions: ' + format(cal_fit['intercept'], '.1f') + ' + ' + format(cal_fit['slope'], '.2f') + '×'}")
        else:
            st.caption("Not enough past predictions yet to calibrate: using the raw model.")

picks.set_calibration(cal_fit if use_cal else None)
table = picks.pick_table(data, n, horizon)
fx_by_team = picks.team_fixture_list(long, next_gw, horizon)
fx_cards = picks.team_fixture_list(long, next_gw, max(FX_CHOICES) + 2)   # cards can show up to 10 fixtures
recent = picks.recent_points(data["player_gw_history"], last_played, n)

# Cup & European games for PL clubs (upcoming), by team and by (team, GW window)
cups = picks.team_cup_games(data.get("cup_fixtures"), data["teams"])
cups_by_team = {tid: g for tid, g in cups.groupby("team_id")}
cups_by_team_gw = {(tid, gw): g for (tid, gw), g in cups.dropna(subset=["gameweek"]).groupby(["team_id", "gameweek"])}
gw_deadline = pd.to_datetime(data["gameweeks"].set_index("gameweek")["deadline_time"], utc=True)

f = table[table["price"] <= max_price]
f = f[f["minutes_share"] >= min_minutes]
if only_available:
    f = f[f["available"]]

html(
    '<div class="sr-chips">'
    f'<span class="sr-chip">Max £{max_price:.1f}m</span>'
    f'<span class="sr-chip">Mins ≥ {min_minutes:.0%}</span>'
    f'<span class="sr-chip">Form: last {n} played GWs (up to GW{last_played})</span>'
    f'<span class="sr-chip">Fixtures: next {horizon}</span>'
    f'<span class="sr-chip">{"Available only" if only_available else "Incl. doubts"}</span>'
    '</div>'
)

# ------------------------------------------------------------------ squad state (shared by My Squad and Player tabs)
# Squad is kept in the URL (?squad=1,2,3…) so a bookmark brings it back
if "squad_init" not in st.session_state:
    saved = {int(x) for x in st.query_params.get("squad", "").split(",") if x.strip().isdigit()}
    for pos in picks.SQUAD_SLOTS:
        st.session_state[f"sq_{pos}"] = [pid for pid in table.loc[table["position"] == pos, "player_id"] if pid in saved]
    st.session_state["squad_init"] = True


# Trial swaps ("Try this swap") are tracked so they can be reverted; the URL always keeps the real squad.
st.session_state.setdefault("trial", [])
st.session_state.setdefault("snapshot", None)


@st.cache_data(ttl=600, show_spinner="Fetching your team from FPL…")
def get_fpl_team(team_id: int, gw: int) -> dict:
    return picks.fetch_fpl_team(team_id, gw)


cur = data["gameweeks"].loc[data["gameweeks"]["is_current"].astype(bool), "gameweek"] if "is_current" in data["gameweeks"] else []
current_gw = int(cur.iloc[0]) if len(cur) else max(1, next_gw - 1)

if "fpl_id" not in st.session_state:
    q = st.query_params.get("fpl_id", "")
    st.session_state["fpl_id"] = int(q) if str(q).isdigit() else None


# Free transfers: saved with the GW they apply to; rolled forward +1 per new GW (max 5), minus the
# transfers actually made (from FPL history) when a team ID is known.
if "ft" not in st.session_state:
    try:
        ft0 = int(st.query_params.get("ft", 1))
        ft_gw0 = int(st.query_params.get("ftgw", next_gw))
    except ValueError:
        ft0, ft_gw0 = 1, next_gw
    hist_, chips_ = None, None
    if ft_gw0 < next_gw and st.session_state["fpl_id"]:
        try:
            t_ = get_fpl_team(st.session_state["fpl_id"], current_gw)
            hist_, chips_ = t_["history"], t_["chips"]
        except Exception:
            pass
    st.session_state["ft"] = picks.roll_free_transfers(ft0, ft_gw0, next_gw, hist_, chips_) if ft_gw0 < next_gw else min(ft0, picks.MAX_FREE_TRANSFERS)


def apply_swap(pos: str, out_id: int, in_id: int, cost: float, out_name: str = "", in_name: str = "") -> None:
    """Try a recommended swap in My Squad (app only). The first one saves a snapshot to revert to."""
    if not st.session_state["trial"]:
        st.session_state["snapshot"] = {**{f"sq_{p}": list(st.session_state[f"sq_{p}"]) for p in picks.SQUAD_SLOTS},
                                        "bank": st.session_state.get("bank", 0.0)}
    st.session_state[f"sq_{pos}"] = [in_id if x == out_id else x for x in st.session_state[f"sq_{pos}"]]
    st.session_state["bank"] = round(max(0.0, st.session_state.get("bank", 0.0) - cost), 1)
    st.session_state["trial"] = st.session_state["trial"] + [{"out": out_name, "in": in_name, "cost": cost}]


def apply_team(ids: list[int], chip: str, cost: float, n_moves: int) -> None:
    """Load a recommended Free Hit / Wildcard team into My Squad as a trial (revertable). Chip transfers don't use
    free transfers or cost hits."""
    if not st.session_state["trial"]:
        st.session_state["snapshot"] = {**{f"sq_{p}": list(st.session_state[f"sq_{p}"]) for p in picks.SQUAD_SLOTS},
                                        "bank": st.session_state.get("bank", 0.0)}
    pos = table.set_index("player_id")["position"]
    for p in picks.SQUAD_SLOTS:
        st.session_state[f"sq_{p}"] = [i for i in ids if pos.get(i) == p]
    st.session_state["bank"] = round(max(0.0, st.session_state["snapshot"]["bank"] - cost), 1)
    st.session_state["trial"] = [{"out": f"{n_moves} players", "in": f"{picks.CHIPS[chip]} team", "cost": cost, "chip": chip}]


def trial_chip() -> str | None:
    """The chip behind the current trial (Free Hit / Wildcard team loaded), if any."""
    return next((t.get("chip") for t in st.session_state["trial"] if t.get("chip")), None)


def revert_trial() -> None:
    snap = st.session_state.get("snapshot")
    if snap:
        for k, v in snap.items():
            st.session_state[k] = v
    st.session_state["trial"], st.session_state["snapshot"] = [], None


def keep_trial() -> None:
    """Make the tried swaps the real squad (e.g. after doing them in FPL); uses free transfers."""
    st.session_state["squad_gw"] = current_gw
    if not trial_chip():   # Wildcard transfers don't use free transfers
        st.session_state["ft"] = max(0, st.session_state["ft"] - len(st.session_state["trial"]))
    st.session_state["trial"], st.session_state["snapshot"] = [], None


def import_team(raw: str | None = None, auto: bool = False) -> None:
    """Load your 15 and bank from FPL (button, or automatically once a new GW has started: auto=True)."""
    raw = str(raw if raw is not None else st.session_state.get("fpl_id_input") or "").strip()
    if not raw.isdigit():
        st.session_state["import_msg"] = ("error", "Enter your numeric FPL team ID (in the URL of your Points page: …/entry/1234567/event/…).")
        return
    try:
        team = get_fpl_team(int(raw), current_gw)
    except Exception as exc:  # network, bad ID, FPL down
        st.session_state["import_msg"] = ("error", f"Couldn't fetch team {raw} from FPL ({type(exc).__name__}). "
                                          + ("Showing your saved squad; press Import my squad to try again." if auto
                                             else "Check the ID and try again."))
        return
    ids = set(team["player_ids"])
    found = 0
    for pos in picks.SQUAD_SLOTS:
        st.session_state[f"sq_{pos}"] = [pid for pid in table.loc[table["position"] == pos, "player_id"] if pid in ids]
        found += len(st.session_state[f"sq_{pos}"])
    st.session_state["bank"] = team["bank"]
    st.session_state["fpl_id"] = int(raw)
    st.session_state["trial"], st.session_state["snapshot"] = [], None
    st.session_state["squad_gw"] = current_gw
    st.session_state["import_msg"] = (
        "success",
        ("Updated your squad from FPL (new gameweek since it was saved). " if auto else "")
        + f"Imported {team['team_name']} ({team['manager']}): {found}/15 players from GW{team['gw']}, "
        f"£{team['bank']:.1f}m in the bank, team value £{team['value']:.1f}m."
        + ("" if found == 15 else " Some players weren't in today's data; add them by hand."),
    )



# The saved squad (URL) is stamped with the GW it was saved in. Once a new GW has started, and the team ID is
# known, the squad is refreshed from FPL automatically, so transfers made in FPL since then show up without
# pressing Import (a squad you saved yourself in the current GW is left alone).
if "squad_gw" not in st.session_state:
    q = str(st.query_params.get("sqgw", ""))
    st.session_state["squad_gw"] = int(q) if q.isdigit() else None
    if st.session_state["fpl_id"] and (st.session_state["squad_gw"] is None or st.session_state["squad_gw"] < current_gw):
        import_team(str(st.session_state["fpl_id"]), auto=True)


def add_player(pos: str) -> None:
    """Add the player chosen in the My Squad search box."""
    pid = st.session_state.get(f"add_{pos}")
    add_to_squad(pos, pid)
    st.session_state[f"add_{pos}"] = None


def add_to_squad(pos: str, pid) -> None:
    current = st.session_state[f"sq_{pos}"]
    if pid is not None and pid not in current and len(current) < picks.SQUAD_SLOTS[pos]:
        st.session_state[f"sq_{pos}"] = current + [pid]


def remove_player(pos: str, pid: int) -> None:
    st.session_state[f"sq_{pos}"] = [x for x in st.session_state[f"sq_{pos}"] if x != pid]


def squad_now() -> list[int]:
    return [pid for pos in picks.SQUAD_SLOTS for pid in st.session_state[f"sq_{pos}"]]


@st.cache_data(max_entries=32, show_spinner="Working out transfers and ban scenarios…")
def _suggestions(version, squad_key, bank, n_, horizon_, min_minutes_, calibrated, _table, _long, _bd, _fixtures, next_gw_):
    """Transfer suggestions (with ban scenarios), cached per data version, squad and settings."""
    return picks.transfer_suggestions(_table, list(squad_key), bank, n_, horizon_, min_minutes=min_minutes_,
                                      long=_long, next_gw=next_gw_, outlook=_bd, fixtures=_fixtures)


@st.cache_data(max_entries=16, show_spinner="Planning chips (Free Hit teams for the key weeks)…")
def _chip_plan(version, squad_key, bank, calibrated, _table, _long, _bd, next_gw_):
    """Chip plan for the squad, with Free Hit values from a one-week optimal team, cached per data version and squad."""
    sq = _table[_table["player_id"].isin(squad_key)]
    budget = float(sq["price"].sum()) + bank   # current prices: selling prices may be a little lower
    return picks.chip_plan(sq, _long, _bd, next_gw_, pool=_table, budget=budget)


@st.cache_data(max_entries=16, show_spinner="Building the chip team…")
def _chip_team(version, chip, gw, squad_key, bank, calibrated, _table, _long, _bd):
    """The Free Hit / Wildcard team for a recommended week, cached per data version and squad."""
    sq = _table[_table["player_id"].isin(squad_key)]
    return picks.chip_team(_table, list(squad_key), _long, _bd, chip, gw, float(sq["price"].sum()) + bank)


def real_squad() -> tuple[list[int], float]:
    """Your actual squad and bank (ignoring any trial swaps or loaded chip team)."""
    snap = st.session_state.get("snapshot") if st.session_state["trial"] else None
    ids = [pid for p_ in picks.SQUAD_SLOTS for pid in (snap[f"sq_{p_}"] if snap else st.session_state[f"sq_{p_}"])]
    return ids, float(snap["bank"] if snap else st.session_state.get("bank", 0.0))


def chip_recs(real_ids: list[int], bank_real: float):
    """(plan, recommendations) for your squad and the chips you have left (from FPL plus your ticks)."""
    played = []
    if st.session_state.get("fpl_id"):
        try:
            played = get_fpl_team(st.session_state["fpl_id"], current_gw)["chips"]
        except Exception:
            played = []
    if "chips_used" not in st.session_state:
        st.session_state["chips_used"] = set(x for x in st.query_params.get("chips", "").split(",") if x)
    avail = picks.chips_available(played, st.session_state["chips_used"])
    key = tuple(sorted(int(i) for i in real_ids))
    plan = _chip_plan(cache_version(), key, bank_real, picks.CALIBRATION is not None, table, long, bd, next_gw)
    sugg_c, _ = cached_suggestions(key, bank_real, n, horizon, min_minutes)
    needed = int((sugg_c["kind"] == "needed").sum()) if len(sugg_c) else 0
    return plan, picks.best_chip_weeks(plan, avail, needed, int(st.session_state.get("ft", 1))), avail


def chip_team_view(chip: str, gw: int, real_ids: list[int], bank_real: float) -> tuple[str, list[int], float, int]:
    """HTML for a chip week's team (pitch, expected points vs your usual XI, transfers for Free Hit / Wildcard).
    Returns (html, team ids, cost of the changes, number of players changed)."""
    real = table[table["player_id"].isin(real_ids)]
    key = tuple(sorted(int(i) for i in real_ids))
    ids = (_chip_team(cache_version(), chip, gw, key, bank_real, picks.CALIBRATION is not None, table, long, bd)
           if chip in ("freehit", "wildcard") else list(real_ids))
    if not ids:
        return '<p class="sr-note">Couldn\'t build a team for this week.</p>', [], 0.0, 0
    team = table[table["player_id"].isin(ids)]
    lu, mine = picks.gw_lineup(team, long, bd, gw), picks.gw_lineup(real, long, bd, gw)
    if not lu or not mine:
        return '<p class="sr-note">No fixtures to plan this week yet.</p>', ids, 0.0, 0

    def total(l, cap_x=2, bench=False):
        return float(l["xi"]["pts"].sum() + (cap_x - 1) * l["captain"]["pts"] + (l["bench"]["pts"].sum() if bench else 0))
    ours = total(lu, 3 if chip == "3xc" else 2, chip == "bboost")
    usual = total(mine)
    head = (f'<p class="sr-why"><strong>GW{gw} expected {ours:.1f} pts</strong> with the {picks.CHIPS[chip]} '
            f'vs {usual:.1f} for your usual XI and captain ({ours - usual:+.1f})'
            + (f". Built for GW{gw}–{min(38, gw + picks.WILDCARD_GWS - 1)}; the pitch shows GW{gw}" if chip == "wildcard" else "")
            + ".</p>")
    cost, moves = 0.0, ""
    n_moves = 0
    if chip in ("freehit", "wildcard"):
        outs, ins = real[~real["player_id"].isin(ids)], team[~team["player_id"].isin(real_ids)]
        n_moves = len(ins)
        cost = round(float(ins["price"].sum() - outs["price"].sum()), 1)
        rows = []
        for pos_ in picks.SQUAD_SLOTS:
            o = outs[outs["position"] == pos_]["web_name"].tolist()
            i = ins[ins["position"] == pos_]["web_name"].tolist()
            if o or i:
                rows.append(f"<strong>{pos_}</strong> out: {escape(', '.join(o) or '–')} · in: {escape(', '.join(i) or '–')}")
        moves = ('<p class="sr-note">' + f"{n_moves} change{'s' if n_moves != 1 else ''} · "
                 f"{'+' if cost >= 0 else '−'}£{abs(cost):.1f}m · bank after £{bank_real - cost:.1f}m "
                 "(at current prices; your selling prices may be a little lower)<br>" + "<br>".join(rows) + "</p>")
    note = {"bboost": '<p class="sr-note">Bench Boost: all 15 score, so the bench below counts.</p>',
            "3xc": '<p class="sr-note">Triple Captain: the captain scores ×3.</p>'}.get(chip, "")
    return head + moves + note + lineup_html(lu), ids, cost, n_moves


def cached_suggestions(squad_key, bank, n_, horizon_, min_minutes_):
    return _suggestions(cache_version(), squad_key, bank, n_, horizon_, min_minutes_, picks.CALIBRATION is not None,
                        table, long, bd, data["fixtures"], next_gw)


bd = picks.blank_double_outlook(data["fixtures"], data["gameweeks"], data["teams"], data.get("cup_fixtures"), next_gw)

tab_picks, tab_squad, tab_player, tab_fixtures, tab_chips, tab_debrief, tab_ai = st.tabs(
    ["Picks", "My Squad", "Player", "Fixtures", "Chips", "Debrief", "AI Squad"])

# ------------------------------------------------------------------ picks
with tab_picks:
    cols = st.columns(len(positions), gap="large")
    for col, pos in zip(cols, positions):
        top = f[f["position"] == pos].head(top_n)
        # same card as My Squad and Player, plus cup-match / rotation tags
        rows = "".join(squad_card(p, fx_cards.get(p.team_id, []), cup=True) for p in top.itertuples())
        with col:
            html(f'<div class="sr-cond sr-h2">{POSITION_TITLES[pos]}</div>{rows or "<p class=sr-meta>No players match.</p>"}')

    labels, fdr = picks.fdr_grid(long, data["teams"], next_gw, horizon)
    html(
        f'<div class="sr-cond sr-h2" style="margin-top:32px">Easiest runs · GW{next_gw}–{next_gw + horizon - 1}</div>'
        + fdr_grid_html(labels.head(6), fdr.head(6))
        + '<p class="sr-note sr-x">CAPS = home · lower = away · DERBY = local derby (hover for which) · ↓ WEAK / ↑ BOOST = opponent missing key attackers / getting them back (hover for who) · colour = difficulty 1 (easy) to 5 (hard), from our team-strength model (hover for expected goals, clean-sheet and win chance)</p>'
    )

    with st.expander("Full table"):
        st.dataframe(
            f[f["position"].isin(positions)][[
                "web_name", "team", "position", "price", "score", "pts_per_gw", "xgi_per_90",
                "minutes_share", "total_points", "avg_fdr", "next_fixtures", "news",
            ] + [c for c in ("yellow_cards", "red_cards") if c in f.columns]],
            hide_index=True,
            width="stretch",
            column_config={
                "web_name": "Player", "team": "Team", "position": "Pos",
                "price": st.column_config.NumberColumn("Price", format="£%.1fm"),
                "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
                "pts_per_gw": st.column_config.NumberColumn(f"Pts/GW (L{n})", format="%.1f"),
                "xgi_per_90": st.column_config.NumberColumn("xGI/90", format="%.2f"),
                "minutes_share": st.column_config.NumberColumn("Mins %", format="percent"),
                "total_points": "Season pts",
                "avg_fdr": st.column_config.NumberColumn(f"Avg difficulty (N{horizon})", format="%.1f"),
                "next_fixtures": "Next fixtures", "news": "News",
                "yellow_cards": "Yellows", "red_cards": "Reds",
            },
        )
    html(
        '<p class="sr-note sr-x">Score 0–100, percentile within position: form 35% · xGI/90 25% · '
        'fixtures 25% · minutes 15%. Doubtful players scored at half.</p>'
    )

# ------------------------------------------------------------------ player

# ------------------------------------------------------------------ player comparison

CMP_MAX = 5


def cmp_add(pid: int, pos: str) -> None:
    """'Compare' button on a finder card: switch position if needed, add (max CMP_MAX)."""
    if st.session_state.get("cmp_pos") != pos:
        st.session_state["cmp_pos"], st.session_state["cmp_ids"] = pos, []
    ids = list(st.session_state.get("cmp_ids", []))
    if pid not in ids and len(ids) < CMP_MAX:
        st.session_state["cmp_ids"] = ids + [pid]


def cmp_pos_changed() -> None:
    pos = st.session_state["cmp_pos"]
    st.session_state["cmp_ids"] = [i for i in st.session_state.get("cmp_ids", []) if by_id_row(i).position == pos]


def cmp_add_mine() -> None:
    pos = st.session_state["cmp_pos"]
    mine = [i for i in squad_now() if by_id_row(i).position == pos]
    ids = list(st.session_state.get("cmp_ids", []))
    st.session_state["cmp_ids"] = (ids + [i for i in mine if i not in ids])[:CMP_MAX]


def compare_html(players: list, k: int) -> str:
    """Side-by-side table for up to 5 players: one column each, best value per row highlighted; projected
    points summed over the next k gameweeks and the next k fixtures (Fixtures on cards setting)."""
    gws = list(range(next_gw, next_gw + k))
    sub = table[table["player_id"].isin([p.player_id for p in players])]
    gw_pts = picks.squad_gw_points(sub, picks.team_gw_factor(long, bd, gws)) if len(sub) else pd.DataFrame()
    proj = gw_pts.groupby("player_id")["pts"].sum() if len(gw_pts) else pd.Series(dtype=float)
    mine = set(squad_now())
    played = games_played
    gkp = all(p.position == "GKP" for p in players)

    def val(p, col):
        return _num(p, col)

    def cs_next(p):
        if p.position == "FWD":
            return None
        rows_ = long[(long["team_id"] == p.team_id) & (long["gameweek"] == next_gw) & ~long["finished"]]
        if rows_.empty or "cs_prob" not in rows_.columns:
            return 0.0
        p60 = _num(p, "p60")
        return float(rows_["cs_prob"].iloc[0]) * (p60 if p60 is not None else p.minutes_share)

    # (label, value function, format, better: "hi" / "lo" / None, tooltip)
    rows = [
        ("Price", lambda p: p.price, "£{:.1f}m", None, "Current price"),
        (f"Projected pts, next {k} GWs", lambda p: float(proj.get(p.player_id, 0.0)), "{:.1f}", "hi",
         "Expected points over the next gameweeks: blanks score 0, doubles count twice"
         + (" (calibrated)" if picks.CALIBRATION else " (raw model)")),
        ("Per GW", lambda p: float(proj.get(p.player_id, 0.0)) / k, "{:.2f}", "hi", "Projected points per gameweek over the same window"),
        ("Starts", lambda p: val(p, "starts_n"), lambda v, p: f"{v:.0f} of {(_num(p, 'matches') or 0):.0f}", "hi",
         f"League starts in his club's matches over his last {n} played GWs"),
        ("Played 60+ mins", lambda p: val(p, "p60"), "{:.0%}", "hi",
         "Share of those matches he played 60+ minutes: needed for clean-sheet points (GKP, DEF, MID) and the 2nd appearance point"),
        ("Subbed before 60'", lambda p: val(p, "early_off"), "{:.0f}", "lo",
         "Starts where he went off before 60 minutes (no clean sheet, 1 appearance point): hover his EARLY SUB tag for the games"),
        ("Avg mins per start", lambda p: val(p, "start_mins"), "{:.0f}'", "hi", "Average minutes when he starts"),
        *([("Clean sheet chance, next GW", lambda p: cs_next(p), "{:.0%}", "hi",
             "His club's clean-sheet chance next GW x the chance he plays 60+ (clean-sheet points need 60 minutes)")]
          if not all(p.position == "FWD" for p in players) else []),
        ("Recent form", lambda p: p.pts_trim, "{:.1f}", "hi", f"Points per GW over his last {n} played GWs, best and worst dropped"),
        ("FPL form", lambda p: val(p, "form"), "{:.1f}", "hi", "FPL form: average points per match over the last 30 days"),
        ("Season pts/match", lambda p: p.season_ppg, "{:.1f}", "hi", "Points per appearance this season"),
        ("Underlying pts/match", lambda p: p.model_ppm, "{:.1f}", "hi", "Expected points per match from xG, xA, clean sheets, bonus and def con"),
    ]
    if not gkp:
        rows.append(("xGI per 90", lambda p: p.xgi_per_90, "{:.2f}", "hi", f"Expected goal involvements per 90, last {n} GWs"))
    for label, col, _, tip in COUNT_STATS["GKP" if gkp else "outfield"]:
        rows.append((label.title() if label != "DEF CON" else "Def con", (lambda c: lambda p: val(p, c))(col), "{:.0f}",
                     "lo" if col == "goals_conceded" else "hi", tip + " this season"))
    rows += [
        ("Penalty order", lambda p: val(p, "penalties_order"), lambda v, p: ("1st" if v == 1 else "2nd" if v == 2 else f"{v:.0f}th")
         + (" (stand-in)" if (_num(p, "pen_standin") or 0) > 0 else ""), "lo",
         "FPL's penalty order for his club (1st = takes them). Blank = not on the list"),
        ("Set pieces", lambda p: (1.0 if 1 in (_order(p, "corners_and_indirect_freekicks_order"), _order(p, "direct_freekicks_order")) else None),
         lambda v, p: " + ".join(x for x, c in (("corners", "corners_and_indirect_freekicks_order"), ("direct FKs", "direct_freekicks_order"))
                                 if _order(p, c) == 1), None, "First choice on corners / indirect free kicks and direct free kicks (FPL)"),
        ("Yellow cards", lambda p: val(p, "yellow_cards"), "{:.0f}", "lo", "Yellow cards this season"),
        ("Ban risk", lambda p: val(p, "ban_prob"), "{:.0%}", "lo", "Chance of a yellow-card ban within the projection horizon"),
    ]

    head = '<th style="text-align:left"></th>' + "".join(
        f'<th style="text-align:center;vertical-align:bottom">{flag_html(p)}{escape(p.web_name)}'
        + (' <span class="sr-tag" style="background:#111;color:#fff !important;font-size:9px;padding:1px 5px">YOURS</span>'
           if p.player_id in mine else "")
        + f'<div class="sr-meta" style="text-transform:none;letter-spacing:0;font-weight:400">{escape(p.team)} · {p.position}</div>'
        + (f'<div style="margin-top:2px">{tags_html(p)}</div>' if tags_html(p) else "") + '</th>'
        for p in players)
    body = []
    for label, fn, fmt, better, tip in rows:
        vals = []
        for p in players:
            try:
                v = fn(p)
                vals.append(None if v is None or pd.isna(v) else float(v))
            except Exception:
                vals.append(None)
        present = [v for v in vals if v is not None]
        best = (max(present) if better == "hi" else min(present)) if better and len(present) > 1 and len(set(present)) > 1 else None
        cells = "".join(
            f'<td style="text-align:center;{"color:#1B7A3D !important;font-weight:700;background:#E6F2EA" if v is not None and best is not None and v == best else ""}">'
            f'{"–" if v is None else (fmt(v, pl) if callable(fmt) else fmt.format(v))}</td>' for v, pl in zip(vals, players))
        body.append(f'<tr><td style="text-align:left;white-space:nowrap" title="{escape(tip, quote=True)}">{label}</td>{cells}</tr>')
    fx_row = "".join(f'<td style="vertical-align:top;min-width:150px">{fixture_chips(fx_cards.get(p.team_id, []), k, grid=k > 3, compact=True)}</td>'
                     for p in players)
    body.append(f'<tr><td style="text-align:left;vertical-align:top">Next {k} fixtures</td>{fx_row}</tr>')
    return (f'<div class="sr-grid-wrap"><table class="sr-tbl sr-cmp"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>'
            f'<p class="sr-note sr-x">Green = best of the players compared (lowest for cards, ban risk and goals conceded). '
            f'Fixtures: CAPS = home, lower case = away. Hover a row name for what it measures and any fixture for expected goals, '
            f'clean-sheet and win chance. '
            f'The fixture window follows <em>Fixtures on cards</em> (3 / 5 / 10).</p>')

with tab_player:
    html('<div class="sr-cond sr-h2">Compare players</div>')
    fx_k_control("player")
    if "cmp_pos" not in st.session_state:
        st.session_state["cmp_pos"] = "MID"
    c1, c2, c3 = st.columns([2, 5, 1.6], vertical_alignment="bottom")
    with c1:
        st.pills("Position", list(POSITION_TITLES), selection_mode="single", key="cmp_pos", on_change=cmp_pos_changed)
    pos_c = st.session_state.get("cmp_pos") or "MID"
    mine_ids = [i for i in squad_now() if by_id_row(i).position == pos_c]
    pool_c = table[table["position"] == pos_c].sort_values("score", ascending=False)
    opts = mine_ids + [i for i in pool_c["player_id"] if i not in mine_ids]
    lab = {int(r.player_id): f"{'★ ' if r.player_id in mine_ids else ''}{r.web_name} ({r.team}, £{r.price:.1f}m)" for r in pool_c.itertuples()}
    with c2:
        st.multiselect(f"Players (up to {CMP_MAX}; ★ = your squad)", opts, format_func=lambda i: lab.get(int(i), str(i)),
                       key="cmp_ids", max_selections=CMP_MAX, placeholder="Search players to compare…")
    with c3:
        st.button(f"Add my {pos_c}s", on_click=cmp_add_mine, disabled=not mine_ids, key="cmp_mine")
    chosen = [by_id_row(i) for i in st.session_state.get("cmp_ids", [])]
    if chosen:
        html(compare_html(chosen, cards_k()))
    else:
        html('<p class="sr-note sr-x">Pick players above, use <strong>Add my …s</strong> for your own, or press <strong>Compare</strong> on any card below.</p>')

    html('<div class="sr-cond sr-h2" style="margin-top:28px">Player finder</div>')
    f1, f2, f3, f4 = st.columns([2, 3, 2, 2], vertical_alignment="bottom")
    with f1:
        q = st.text_input("Search name", placeholder="e.g. Saka", key="pf_q")
    with f2:
        pf_pos = st.pills("Position", list(POSITION_TITLES), selection_mode="multi", key="pf_pos") or list(POSITION_TITLES)
    with f3:
        pf_teams = st.multiselect("Team", sorted(table["team"].unique()), key="pf_team", placeholder="All teams")
    with f4:
        pf_price = st.slider("Max price (£m)", 4.0, PRICE_CAP, PRICE_CAP, 0.5, key="pf_price")
    g1, g2, g3, g4, g5, g6 = st.columns(6, vertical_alignment="bottom")
    with g1:
        min_goals = st.number_input("Min goals", 0, 50, 0, key="pf_goals")
    with g2:
        min_assists = st.number_input("Min assists", 0, 50, 0, key="pf_assists")
    with g3:
        min_form = st.slider("Min FPL form", 0.0, 10.0, 0.0, 0.5, key="pf_form")
    with g4:
        min_score = st.slider("Min score", 0, 100, 0, 5, key="pf_score")
    with g5:
        sort_opts = {
            "Score": ("score", False), "FPL form": ("form", False), f"Pts/GW (last {n})": ("pts_per_gw", False),
            "Goals": ("goals_scored", False), "Assists": ("assists", False), "Bonus": ("bonus", False),
            "Def con": ("defensive_contribution", False), "xGI/90": ("xgi_per_90", False),
            "Yellow cards": ("yellow_cards", False), "Red cards": ("red_cards", False),
            "Price (low first)": ("price", True), "Price (high first)": ("price", False),
        }
        sort_opts = {k: v for k, v in sort_opts.items() if v[0] in table.columns}
        sort_by = st.selectbox("Sort by", list(sort_opts), key="pf_sort")
    with g6:
        pf_avail = st.toggle("Available only", value=False, key="pf_avail")
        pf_ban = st.toggle("1 yellow from ban", value=False, key="pf_ban",
                           help="Players one booking away from a yellow-card suspension")

    r = table[table["position"].isin(pf_pos) & (table["price"] <= pf_price) & (table["score"] >= min_score)]
    if q:
        r = r[r["web_name"].str.contains(q, case=False, regex=False)]
    if pf_teams:
        r = r[r["team"].isin(pf_teams)]
    if "goals_scored" in r.columns and min_goals:
        r = r[r["goals_scored"].fillna(0) >= min_goals]
    if "assists" in r.columns and min_assists:
        r = r[r["assists"].fillna(0) >= min_assists]
    if "form" in r.columns and min_form:
        r = r[r["form"].fillna(0) >= min_form]
    if pf_avail:
        r = r[r["available"]]
    if pf_ban:
        r = r[[ban_risk(p_)[0] for p_ in r.itertuples()]]
    col, asc = sort_opts[sort_by]
    r = r.sort_values([col, "score"], ascending=[asc, False], na_position="last")

    # page through results; reset when the filters change
    sig = (q, tuple(pf_pos), tuple(pf_teams), pf_price, min_goals, min_assists, min_form, min_score, sort_by, pf_avail, pf_ban)
    if st.session_state.get("pf_sig") != sig:
        st.session_state["pf_sig"], st.session_state["pf_show"] = sig, 24
    show = st.session_state["pf_show"]

    html(f'<p class="sr-note"><strong>{len(r)} player{"s" if len(r) != 1 else ""}</strong> match · '
         f'showing {min(show, len(r))}. Goals, assists, bonus and def con are season totals (hover for the last {n} GWs).</p>')
    in_squad = set(squad_now())
    club_counts = table[table["player_id"].isin(in_squad)]["team_id"].value_counts()
    rows = list(r.head(show).itertuples())
    for start in range(0, len(rows), 4):
        cols = st.columns(4, gap="medium")
        for c, p in zip(cols, rows[start:start + 4]):
            with c:
                html(squad_card(p, fx_cards.get(p.team_id, [])))
                full = len(st.session_state[f"sq_{p.position}"]) >= picks.SQUAD_SLOTS[p.position]
                club_full = club_counts.get(p.team_id, 0) >= picks.MAX_PER_TEAM
                b1, b2 = st.columns([1.4, 1])
                with b1:
                    if p.player_id in in_squad:
                        st.caption("✓ In your squad")
                    else:
                        reason = ("Position full" if full else f"Already {picks.MAX_PER_TEAM} from {p.team}" if club_full else "")
                        st.button(
                            "Add to My Squad", key=f"pf_add_{p.player_id}", on_click=add_to_squad,
                            args=(p.position, p.player_id), disabled=bool(reason), help=reason or None,
                        )
                with b2:
                    in_cmp = p.player_id in st.session_state.get("cmp_ids", [])
                    cmp_full = len(st.session_state.get("cmp_ids", [])) >= CMP_MAX and st.session_state.get("cmp_pos") == p.position
                    st.button("✓ Comparing" if in_cmp else "Compare", key=f"pf_cmp_{p.player_id}", on_click=cmp_add,
                              args=(p.player_id, p.position), disabled=in_cmp or cmp_full,
                              help="Add to Compare players at the top (switches position if needed)" if not cmp_full else f"Comparing {CMP_MAX} already")
    if len(r) > show:
        def more() -> None:
            st.session_state["pf_show"] += 24
        st.button(f"Show more ({len(r) - show} left)", on_click=more, key="pf_more")

    with st.expander("Player detail: points and xGI by gameweek"):
        names = table.sort_values("web_name")
        label_of = dict(zip(names["player_id"], names["web_name"] + " (" + names["team"] + ")"))
        choice = st.selectbox("Player", names["player_id"], format_func=label_of.get, index=None,
                              placeholder="Search a player…", key="pf_detail")
        if choice is not None:
            p = by_id_row(choice)
            html(squad_card(p, fx_cards.get(p.team_id, [])))
            h = data["player_gw_history"]
            h = h[h["player_id"] == choice].groupby("gameweek", as_index=False).agg(
                points=("total_points", "sum"), xGI=("expected_goal_involvements", "sum"), minutes=("minutes", "sum")
            )
            c1, c2 = st.columns(2)
            with c1:
                html('<div class="sr-cond sr-h2">Points by GW</div>')
                st.bar_chart(h.set_index("gameweek")[["points"]], color=ACCENT)
            with c2:
                html('<div class="sr-cond sr-h2">xGI by GW</div>')
                st.line_chart(h.set_index("gameweek")[["xGI"]], color=INK)
            st.dataframe(h, hide_index=True, width="stretch")

# ------------------------------------------------------------------ fixtures
with tab_player:
    html('<div class="sr-cond sr-h2" style="margin-top:36px">Player history</div>')
    opts = r if len(r) else table
    labels_ph = {int(p_.player_id): f"{p_.web_name} ({p_.team}, {p_.position}, £{p_.price:.1f}m)" for p_ in opts.head(200).itertuples()}
    pid = st.selectbox("Player", list(labels_ph), format_func=labels_ph.get, key="ph_player",
                       help="Lists the players matching the filters above (top 200).")
    if pid is not None:
        hist = data["player_gw_history"]
        ph = picks.price_history(pid, data["snapshots"], hist)
        gh = hist[hist["player_id"] == pid].groupby("gameweek").agg(points=("total_points", "sum"), minutes=("minutes", "sum"))
        c1, c2 = st.columns(2, gap="large")
        with c1:
            html('<div class="sr-meta">Price (£m)</div>')
            if len(ph) >= 2:
                st.line_chart(ph.set_index("when")["price"], height=240, x_label="", y_label="£m")
            else:
                st.caption("Not enough price points yet.")
            if len(ph):
                first, last_ = ph.iloc[0], ph.iloc[-1]
                html(f'<p class="sr-note">£{first.price:.1f}m at {first.when:%d %b} → £{last_.price:.1f}m now '
                     f'({last_.price - first.price:+.1f}). Per GW from FPL; daily from {ph.loc[ph.source == "daily", "when"].min():%d %b} '
                     f'where snapshots exist.</p>' if (ph.source == "daily").any() else
                     f'<p class="sr-note">£{first.price:.1f}m at {first.when:%d %b} → £{last_.price:.1f}m '
                     f'({last_.price - first.price:+.1f}). Per GW from FPL; daily points start once snapshots build up.</p>')
        with c2:
            html('<div class="sr-meta">Points per gameweek</div>')
            if len(gh):
                st.bar_chart(gh["points"], height=240, x_label="Gameweek", y_label="Points")
            else:
                st.caption("No appearances yet.")
        nt = picks.news_timeline(pid, data["snapshots"])
        nt = nt[(nt["news"] != "") | (nt.index > 0)]
        if len(nt):
            rows_nt = "".join(
                f'<tr><td>{x.when:%a %d %b}</td><td>{escape(STATUS_NAMES.get(x.status, x.status or "–"))}</td>'
                f'<td>{"" if pd.isna(x.chance) else f"{x.chance:.0f}%"}</td><td style="text-align:left">{escape(x.news) or "cleared"}</td></tr>'
                for x in nt.iloc[::-1].itertuples())
            html('<div class="sr-meta" style="margin-top:10px">Injury &amp; availability news</div>'
                 f'<table class="sr-tbl"><thead><tr><th>Date</th><th>Status</th><th>Chance</th><th style="text-align:left">News</th></tr></thead>'
                 f'<tbody>{rows_nt}</tbody></table>')
        else:
            since = (f'daily snapshots since {data["snapshots"]["snapshot_utc"].min():%d %b}' if len(data["snapshots"])
                     else "daily snapshots start with the next extract run")
            html(f'<p class="sr-note">No injury or availability news recorded ({since}).</p>')

with tab_fixtures:
    labels, fdr = picks.fdr_grid(long, data["teams"], next_gw, horizon)
    c_grid, c_table = st.columns([3, 2], gap="large")
    with c_grid:
        html(
            f'<div class="sr-cond sr-h2">Fixture difficulty · GW{next_gw}–{next_gw + horizon - 1}</div>'
            + fdr_grid_html(labels, fdr)
            + '<p class="sr-note sr-x">Sorted easiest run first. Small number = league position. '
              '(H) home in CAPS · (A) away in lower case · "+" = double gameweek · — = blank.</p>'
        )
    with c_grid:
        if not cups.empty:
            sched = cups.drop_duplicates(["kickoff", "competition", "team_id"])
            rows_ = "".join(
                f'<tr><td>{r.kickoff.tz_convert("Europe/London"):%a %d %b %H:%M}</td><td>{escape(r.short)}</td>'
                f'<td><strong>{escape(str(team_short.get(r.team_id, "")))}</strong> v {escape(str(r.opponent))} ({r.venue})</td>'
                f'<td>{"GW" + str(r.gameweek) if r.gameweek else ""}</td></tr>'
                for r in sched.head(40).itertuples()
            )
            html(
                '<div class="sr-cond sr-h2" style="margin-top:28px">Cup & European games</div>'
                '<table class="sr-tbl sr-cand"><thead><tr><th>Kick-off (UK)</th><th>Comp</th><th>Match</th><th>FPL window</th></tr></thead>'
                f'<tbody>{rows_}</tbody></table>'
                '<p class="sr-note sr-x">Upcoming cup and European matches for PL clubs (ESPN). FAC = FA Cup, CC = Carabao Cup, '
                'UCL/UEL/UECL = Champions/Europa/Conference League. "FPL window" = the GW whose deadline it falls after. '
                'Shown as "+CC QF" etc. in the grid above and on player cards (hover for details). Regular starters '
                f'(starting {ROTATION_MIN_STARTS:.0%}+ of recent GWs) whose club plays before the GW{next_gw + 1} deadline get a '
                'ROTATION RISK flag. Information only: not yet used in projections.</p>'
            )
        else:
            html('<p class="sr-note" style="margin-top:20px">No upcoming cup/European games found for PL clubs.</p>')
        rc = meta.get("row_counts", {})
        if rc.get("cup_by_competition") or rc.get("cup_errors"):
            per = " · ".join(f"{k}: {v}" for k, v in (rc.get("cup_by_competition") or {}).items())
            errs = "; ".join(f"{k}: {', '.join(v)}" for k, v in (rc.get("cup_errors") or {}).items())
            html(f'<p class="sr-note">Last extract: {escape(per)}' + (f'<br>Issues: {escape(errs)}' if errs else "") + '</p>')
    with c_grid:
        html(blank_double_html(bd))
    with c_table:
        html(
            f'<div class="sr-cond sr-h2">Premier League table</div>'
            + standings_html(league)
            + f'<p class="sr-note sr-x">Calculated from every finished match (including ones already played in the current GW). Form = last 5, oldest first (hover for score and opponent).</p>'
        )
        html('<div class="sr-cond sr-h2" style="margin-top:28px">Team form &amp; strength</div>' + strength_html(strength))
        if strength_hist["gameweek"].nunique() >= 2:
            html('<div class="sr-cond sr-h2" style="margin-top:28px">Team strength over time</div>')
            names = data["teams"].set_index("team_id")["short_name"]
            own = table[table["player_id"].isin(squad_now())]["team"].value_counts().index.tolist()[:4]
            default = own or names.loc[strength_tr["change"].abs().sort_values(ascending=False).index[:4]].tolist()
            c1, c2 = st.columns([3, 2], vertical_alignment="bottom")
            with c1:
                pick_t = st.multiselect("Teams", sorted(names), default=sorted(default), key="sh_teams")
            with c2:
                measure = st.radio("Measure", ["Overall", "Attack", "Defence"], horizontal=True, key="sh_measure",
                                   help="Overall = attack ÷ defence. Defence: lower = better.")
            colm = {"Overall": "overall", "Attack": "att", "Defence": "defn"}[measure]
            sh = strength_hist.assign(team=strength_hist["team_id"].map(names))
            sh = sh[sh["team"].isin(pick_t)].pivot(index="gameweek", columns="team", values=colm)
            if len(sh.columns):
                st.line_chart(sh, x_label="Gameweek", y_label=f"{measure} (1.00 = average)", height=320)
            html('<p class="sr-note sr-x">Ratings as they stood after each gameweek, rebuilt from that point\'s results with the same '
                 'model (recent matches weighted more), so the whole season is covered. Defaults to your squad\'s clubs.</p>')

# ------------------------------------------------------------------ my squad
with tab_squad:
    if "bank" not in st.session_state:
        try:
            st.session_state["bank"] = max(0.0, float(st.query_params.get("bank", 0.0)))
        except ValueError:
            st.session_state["bank"] = 0.0
    st.session_state.setdefault("fpl_id_input", str(st.session_state["fpl_id"] or ""))

    c_id, c_btn, c_ft, c_bank = st.columns([2, 1, 1.3, 1.3], vertical_alignment="bottom")
    with c_id:
        st.text_input("FPL team ID", key="fpl_id_input", placeholder="e.g. 1234567",
                      help="The number in the URL of your FPL Points page: fantasy.premierleague.com/entry/<ID>/event/…")
    with c_btn:
        st.button("Import my squad", on_click=import_team, type="primary")
    with c_ft:
        st.number_input("Free transfers", min_value=0, max_value=picks.MAX_FREE_TRANSFERS, step=1, key="ft",
                        help=f"Free transfers for GW{next_gw}. Goes up by 1 each new GW (max {picks.MAX_FREE_TRANSFERS}); "
                             "with a team ID imported, transfers you made in FPL are taken off automatically.")
    with c_bank:
        bank = st.number_input(
            "In the bank (£m)", min_value=0.0, max_value=50.0, step=0.1, key="bank",
            help="Money left over, as shown in FPL. Transfers are affordable when the incoming player "
                 "costs no more than the outgoing player plus this.",
        )
    msg = st.session_state.pop("import_msg", None)
    if msg:
        (st.success if msg[0] == "success" else st.error)(msg[1])

    trial = st.session_state["trial"]
    ft = int(st.session_state["ft"])
    t_chip = trial_chip()
    planned = 0 if t_chip else len(trial)   # a Free Hit / Wildcard team uses no free transfers and costs no hits
    hit = picks.hit_cost(planned, ft)

    # URL keeps the real squad (not trial swaps), bank, free transfers and team ID
    snap = st.session_state["snapshot"] if trial else None
    real = {pos: (snap[f"sq_{pos}"] if snap else st.session_state[f"sq_{pos}"]) for pos in picks.SQUAD_SLOTS}
    real_ids = [pid for pos in picks.SQUAD_SLOTS for pid in real[pos]]
    if real_ids:
        st.query_params["squad"] = ",".join(map(str, real_ids))
        st.query_params["sqgw"] = str(st.session_state.get("squad_gw") or current_gw)
    elif "squad" in st.query_params:
        del st.query_params["squad"]
    st.query_params["bank"] = f"{(snap['bank'] if snap else bank):.1f}"
    st.query_params["ft"], st.query_params["ftgw"] = str(ft), str(next_gw)
    if st.session_state["fpl_id"]:
        st.query_params["fpl_id"] = str(st.session_state["fpl_id"])

    squad_ids = [pid for pos in picks.SQUAD_SLOTS for pid in st.session_state[f"sq_{pos}"]]
    squad = table[table["player_id"].isin(squad_ids)]
    value = float(squad["price"].sum())
    hit_colour = "#A3172B" if hit else INK
    html(
        '<div class="sr-stat">'
        f'<div><div class="sr-meta">Players</div><div class="sr-cond sr-stat-v">{len(squad)}/15</div></div>'
        f'<div><div class="sr-meta">Squad value*</div><div class="sr-cond sr-stat-v">£{value:.1f}m</div></div>'
        f'<div><div class="sr-meta">In the bank</div><div class="sr-cond sr-stat-v">£{bank:.1f}m</div></div>'
        f'<div><div class="sr-meta">Free transfers</div><div class="sr-cond sr-stat-v">{ft}</div></div>'
        f'<div><div class="sr-meta">Transfers planned</div><div class="sr-cond sr-stat-v">{planned}</div></div>'
        f'<div><div class="sr-meta">Points hit</div><div class="sr-cond sr-stat-v" style="color:{hit_colour}">{"−" + str(hit) if hit else "0"}</div></div>'
        f'<div><div class="sr-meta">Avg score</div><div class="sr-cond sr-stat-v">{squad["score"].mean() if len(squad) else 0:.0f}</div></div>'
        '</div>'
        '<p class="sr-note sr-x">*At current prices. FPL values your squad at selling prices (you keep only half of any rise), '
        'so its figure can be a little lower. It doesn\'t matter if it\'s over £100m: only the bank limits transfers.</p>'
    )

    # price watch: your players likely to rise / fall before the deadline (team value)
    r_ids, r_bank = real_squad()
    if "p_rise" in table.columns and r_ids:
        mine_pw = table[table["player_id"].isin(r_ids)]
        ups = mine_pw[mine_pw["p_rise"] >= picks.PRICE_FLAG].sort_values("p_rise", ascending=False)
        downs = mine_pw[mine_pw["p_fall"] >= picks.PRICE_FLAG].sort_values("p_fall", ascending=False)
        if len(ups) or len(downs):
            html('<p class="sr-why"><strong>Price watch</strong> (chance of a change before the GW'
                 f'{next_gw} deadline): '
                 + " · ".join([f'{escape(r.web_name)} <span style="color:#1B7A3D !important">▲ {r.p_rise:.0%}</span>' for r in ups.itertuples()]
                              + [f'{escape(r.web_name)} <span style="color:#A3172B !important">▼ {r.p_fall:.0%}</span>' for r in downs.itertuples()])
                 + '. If you\'re selling a ▼ player anyway, sooner saves £0.1m; a ▲ player you keep gains value.</p>')

    # chip week: the Chips tab recommends a chip for this GW -> show its team, ready to load (Free Hit / Wildcard)
    if len(r_ids) == 15:
        try:
            _, recs_m, _ = chip_recs(r_ids, r_bank)
        except Exception:
            recs_m = []
        for r in [x for x in recs_m if x.get("gw") == next_gw]:
            body, ids_c, cost_c, n_c = chip_team_view(r["chip"], next_gw, r_ids, r_bank)
            html(f'<div class="sr-rec" style="margin:10px 0 4px;border-color:#F2B705"><div class="sr-rec-head">'
                 f'<span class="sr-tag" style="background:#F2B705;color:{INK} !important">CHIP WEEK</span>'
                 f'<span class="sr-cond" style="font-size:22px">{escape(picks.CHIPS[r["chip"]])} recommended for GW{next_gw}</span></div>'
                 f'<div class="sr-why" style="margin-top:6px">{escape(r["why"])}</div></div>')
            with st.expander(f"Show the {picks.CHIPS[r['chip']]} team"):
                html(body)
            if r["chip"] in ("freehit", "wildcard") and ids_c and t_chip != r["chip"]:
                st.button(f"Load the {picks.CHIPS[r['chip']]} team (try it here)", key=f"load_{r['chip']}_{next_gw}",
                          on_click=apply_team, args=(ids_c, r["chip"], cost_c, n_c),
                          help="Puts the team in My Squad as a trial; Revert brings your squad back.")

    if trial:
        swaps = " · ".join(f"{escape(t['out'])} → {escape(t['in'])}" for t in trial)
        left = max(0, ft - planned)
        html(
            f'<div class="sr-rec" style="margin:8px 0;border-color:{ACCENT}">'
            f'<div class="sr-line" style="justify-content:flex-start;gap:12px;flex-wrap:wrap">'
            f'<span class="sr-tag" style="background:{ACCENT};color:#fff !important">TRYING</span>'
            f'<span class="sr-name">{swaps}</span></div>'
            + (f'<p class="sr-note" style="margin:6px 0 0">{picks.CHIPS[t_chip]} team: play the {picks.CHIPS[t_chip]} chip in FPL '
               f'and make these transfers; no free transfers used, no hits'
               + (". Your usual squad comes back the GW after, so revert here once the GW has started." if t_chip == "freehit" else ".")
               + '</p></div>' if t_chip else
               f'<p class="sr-note" style="margin:6px 0 0">{planned} transfer{"s" if planned != 1 else ""} planned · '
               f'{min(planned, ft)} of {ft} free used · {left} left'
               + (f' · <strong style="color:#A3172B !important">−{hit} pts hit</strong>' if hit else "")
               + '. This is only in the app until you make the transfers in FPL.</p></div>')
        )
        b1, b2, _ = st.columns([1.3, 1.3, 4])
        with b1:
            st.button("↩ Revert to my squad", on_click=revert_trial, type="primary")
        if t_chip != "freehit":   # a Free Hit squad is for one GW only
            with b2:
                st.button("✓ Keep as my squad", on_click=keep_trial,
                          help="Use after making these transfers in FPL: updates your saved squad and free transfers.")

    by_id = table.set_index("player_id")
    fx_k_control("squad")
    sel_cols = st.columns(4, gap="medium")
    for col, (pos, need) in zip(sel_cols, picks.SQUAD_SLOTS.items()):
        chosen = st.session_state[f"sq_{pos}"]
        with col:
            html(f'<div class="sr-cond sr-h2">{POSITION_TITLES[pos]} '
                 f'<span class="sr-rank" style="font-size:14px">{len(chosen)}/{need}</span></div>')
            for pid in sorted(chosen, key=lambda x: -by_id.at[x, "score"]):
                p = table[table["player_id"] == pid].iloc[0]
                r1, r2 = st.columns([6, 1], vertical_alignment="top", gap="small")
                with r1:
                    html(squad_card(p, fx_cards.get(p.team_id, [])))
                with r2:
                    st.button("✕", key=f"rm_{pos}_{pid}", on_click=remove_player, args=(pos, pid),
                              help=f"Remove {p.web_name}")
            opts = table[(table["position"] == pos) & ~table["player_id"].isin(chosen)].sort_values("price", ascending=False)
            label = dict(zip(opts["player_id"], opts["web_name"] + " (" + opts["team"] + ") £" + opts["price"].map("{:.1f}".format) + "m"))
            full = len(chosen) >= need
            st.selectbox(
                f"Add {POSITION_TITLES[pos].lower()}", list(label), format_func=label.get, index=None,
                key=f"add_{pos}", on_change=add_player, args=(pos,), disabled=full,
                placeholder=f"{POSITION_TITLES[pos]} full" if full else "Search to add…",
                label_visibility="collapsed",
            )

    issues = picks.squad_issues(squad)
    if squad.empty:
        st.info("Add your 15 players above: 2 goalkeepers, 5 defenders, 5 midfielders and 3 forwards, "
                "plus your money in the bank. Bookmark the page afterwards to keep your squad.")
    else:
        if issues:
            st.warning(" · ".join(issues))

        if len(squad) == sum(picks.SQUAD_SLOTS.values()):
            lu = picks.gw_lineup(squad, long, bd, next_gw)
            if lu:
                html(f'<div class="sr-cond sr-h2" style="margin-top:32px">Best XI &amp; captain · GW{next_gw}</div>'
                     + lineup_html(lu))
        else:
            st.caption("Best XI and captain appear once all 15 players are in.")

        sugg, flagged = cached_suggestions(tuple(sorted(squad_ids)), float(bank), n, horizon, min_minutes)
        html(
            f'<div class="sr-cond sr-h2" style="margin-top:32px">Recommended transfers · GW{next_gw}</div>'
            f'<p class="sr-note sr-x">Only players with a reason to sell are considered: injured or doubtful, few minutes, '
            f'poor form (under {picks.SELL["form_ppg"]:.1f} pts/GW or bottom {picks.SELL["form_pct"]:.0%} of regular starters) or a tough run of fixtures for their club (vs their usual opposition, since a club\'s own strength is already in its players\' numbers). '
            f'Each replacement is compared like for like with the player going out. Projected points blend an underlying model '
            f'(xG, xA, clean sheets, bonus, def con), recent form with the best and worst GW dropped (so one haul can\'t inflate it) '
            f'and season pts/match, adjusted for fixtures and minutes. The replacement must add at least '
            f'{picks.MIN_XP_GAIN:.1f} projected pts/GW (or {picks.MIN_XP_GAIN_PCT:.0%}) over the next {horizon} GWs, '
            f'be clearly better on at least {picks.MIN_WINS} of those measures (plus consistency, fixtures and xGI/90) '
            f'and not be worse on robust form, season pts/match or the model. It must also be affordable from your £{bank:.1f}m bank '
            f'and keep max {picks.MAX_PER_TEAM} per club. The best is the largest projected gain. Injured or doubtful players come first.</p>'
        )
        plan_ft = picks.ft_plan(sugg, max(0, ft - planned), next_gw)
        if len(sugg):
            make = [r for r in sugg.sort_values("real_total", ascending=False).itertuples() if plan_ft.get((r.out_id, r.in_id), ("",))[0] in ("free", "hit")]
            roll = [r for r in sugg.itertuples() if plan_ft.get((r.out_id, r.in_id), ("",))[0] == "roll"]
            ins = lambda r: r.in_name + (f" or {r.alt_name}" if has_alt(r) else "")
            items = "".join(f'<li><strong>{escape(r.out_name)} → {escape(ins(r))}</strong> realistic {r.real_total:+.1f} pts over {horizon} GWs'
                            + (" · <em>−4 hit</em>" if plan_ft[(r.out_id, r.in_id)][0] == "hit" else "") + "</li>" for r in make)
            html(f'<div class="sr-rec" style="margin:10px 0;border-color:#1B7A3D">'
                 f'<div class="sr-meta">Free-transfer plan · {max(0, ft - planned)} free</div>'
                 + (f'<ul class="sr-note" style="margin:6px 0">{items}</ul>' if make else
                    f'<p class="sr-note" style="margin:6px 0"><strong>Roll your transfer this week:</strong> nothing beats what a banked free transfer is worth (~{picks.FT_VALUE:g} pts).</p>')
                 + (f'<p class="sr-note" style="margin:4px 0 0">Not worth a transfer this week: '
                    + ", ".join(escape(f"{r.out_name} → {ins(r)} ({r.real_total:+.1f})") for r in roll) + '.</p>' if roll else "")
                 + f'<p class="sr-note sr-x" style="margin:4px 0 0">Realistic gain = projected gain (after yellow-card ban risk)'
                 + (f' for replacing a player who\'s out or not starting; {picks.UPGRADE_SHRINK:.0%} of it for upgrading one who\'s playing. '
                    if picks.UPGRADE_SHRINK < 1 else
                    ': in the back-test, calibrated gains have held up for replacements and upgrades alike (with "Calibrated points" on). ')
                 + f'A free transfer is worth ~{picks.FT_VALUE:g} pts banked (what a week\'s best upgrade has delivered), a hit costs {picks.HIT_PTS}. '
                   f'At {picks.MAX_FREE_TRANSFERS} free transfers, any gain is worth taking.</p></div>')

        def show_rec(r) -> None:
            alt = has_alt(r) and bool((table["player_id"] == int(r.alt_id)).any())
            alt_p = by_id_row(int(r.alt_id)) if alt else None
            # the alternative isn't reserved: say so if it's also the main pick for another player
            elsewhere = sugg["out_id"] != r.out_id
            main_for = (sugg.loc[elsewhere & (sugg["in_id"] == int(r.alt_id)), "out_name"].tolist() if alt else [])
            alt_for = (sugg.loc[elsewhere & (pd.to_numeric(sugg["alt_id"], errors="coerce") == int(r.alt_id)), "out_name"].tolist() if alt else [])
            note = " ".join(x for x in [
                f"{r.alt_name} is also the pick to replace {', '.join(main_for)}: choosing him here means another option there." if main_for else "",
                f"{r.alt_name} is also the alternative for {', '.join(alt_for)}: he can only come in once." if alt_for else ""] if x)
            html(rec_card(r, by_id_row(r.out_id), by_id_row(r.in_id), plan_ft.get((r.out_id, r.in_id)), alt_p, note))
            nxt = planned + 1
            cost_txt = f"({nxt} of {ft} free)" if nxt <= ft else "(−4 hit)"
            if alt:
                b1, b2 = st.columns(2)
                with b1:
                    st.button(f"Try {r.out_name} → {r.in_name} {cost_txt}", key=f"swap_{r.out_id}_{r.in_id}", on_click=apply_swap,
                              args=(r.position, r.out_id, r.in_id, r.cost_change, r.out_name, r.in_name))
                with b2:
                    st.button(f"Try {r.out_name} → {r.alt_name} {cost_txt}", key=f"swap_{r.out_id}_{int(r.alt_id)}", on_click=apply_swap,
                              args=(r.position, r.out_id, int(r.alt_id), r.alt_cost_change, r.out_name, r.alt_name))
            else:
                st.button(f"Try this swap {cost_txt}", key=f"swap_{r.out_id}_{r.in_id}", on_click=apply_swap,
                          args=(r.position, r.out_id, r.in_id, r.cost_change, r.out_name, r.in_name))

        html('<p class="sr-note sr-x">One section per position. <strong>Needed</strong> = a player with a reason to sell; '
             '<strong>Optional</strong> = no one needs moving, but this upgrades your weakest projected player there. '
             'Each is a standalone single transfer ("bank after" assumes only that one). '
             '"Try this swap" changes My Squad here only, not in FPL.</p>')
        for pos, title in POSITION_TITLES.items():
            recs = sugg[sugg["position"] == pos].sort_values("priority", ascending=False)
            html(f'<div class="sr-cond sr-h2" style="margin-top:22px">{title}</div>')
            if recs.empty:
                html(f'<p class="sr-why" style="margin:6px 0 2px">No transfer worth making for your {title.lower()} '
                     f'on these numbers. Keep them for GW{next_gw}.</p>')
                continue
            first, rest = recs.iloc[0], recs.iloc[1:]
            show_rec(first)
            if len(rest):
                with st.expander(f"{len(rest)} more {title.lower()} recommendation{'s' if len(rest) != 1 else ''}"):
                    for _, r in rest.iterrows():
                        show_rec(r)

        if not flagged.empty:
            html(
                '<div class="sr-cond" style="font-size:22px;margin-top:24px">Watch list</div>'
                '<p class="sr-note sr-x">Reasons to sell, but no clearly better replacement within your bank yet (or the best one is already recommended above).</p>'
                + "".join(
                    f'<div class="sr-row"><div class="sr-body"><span class="sr-name">{escape(f.out_name)} '
                    f'<span class="sr-meta">({escape(f.out_team)}, {f.position})</span></span>'
                    f'<div class="sr-why">{escape(f.sell_reason)}</div>'
                    f'{candidates_html(f.candidates if isinstance(f.candidates, list) else [], by_id_row(f.out_id))}</div></div>'
                    for f in flagged.itertuples()
                )
            )


# ------------------------------------------------------------------ chips
with tab_chips:
    html('<div class="sr-cond sr-h2">Chip planner</div>')
    real_ids = squad_now() if not st.session_state["trial"] else [
        pid for p_ in picks.SQUAD_SLOTS for pid in st.session_state["snapshot"][f"sq_{p_}"]]
    squad_c = table[table["player_id"].isin(real_ids)]
    if len(squad_c) < 15:
        st.info("Add or import your 15 players in My Squad first; the chip planner uses your squad.")
    else:
        # chips played: from FPL (if a team ID is imported) plus manual ticks
        played = []
        if st.session_state.get("fpl_id"):
            try:
                played = get_fpl_team(st.session_state["fpl_id"], current_gw)["chips"]
            except Exception:
                st.caption("Couldn't fetch your chips from FPL; tick any you've used below.")
        if "chips_used" not in st.session_state:
            st.session_state["chips_used"] = set(x for x in st.query_params.get("chips", "").split(",") if x)
        avail0 = picks.chips_available(played)
        html('<p class="sr-note sr-x">Two sets of chips: the first must be used by the GW'
             f'{picks.HALF_SPLIT} deadline, the second from GW{picks.HALF_SPLIT + 1}. '
             + ("Chips you've played are read from FPL; tick any others you've used." if st.session_state.get("fpl_id")
                else "Tick the chips you've already used (or import your team ID in My Squad to read them from FPL).") + '</p>')
        cols = st.columns(2)
        for h, col in zip((1, 2), cols):
            with col:
                html(f'<div class="sr-cond" style="font-size:22px">{"First" if h == 1 else "Second"} half '
                     f'<span class="sr-rank">GW{1 if h == 1 else picks.HALF_SPLIT + 1}–{picks.HALF_SPLIT if h == 1 else 38}</span></div>')
                for c_key, c_name in picks.CHIPS.items():
                    state = avail0[(c_key, h)]
                    if state.startswith("used GW"):
                        st.checkbox(f"{c_name} ({state}, from FPL)", value=True, disabled=True, key=f"chip_{c_key}{h}_fpl")
                    else:
                        ticked = st.checkbox(f"{c_name} used", value=f"{c_key}{h}" in st.session_state["chips_used"],
                                             key=f"chip_{c_key}{h}")
                        (st.session_state["chips_used"].add if ticked else st.session_state["chips_used"].discard)(f"{c_key}{h}")
        st.query_params["chips"] = ",".join(sorted(st.session_state["chips_used"]))
        r_ids, r_bank = real_squad()
        plan, recs, avail = chip_recs(r_ids, r_bank)

        # first-half expiry warning
        left_h1 = [picks.CHIPS[c] for (c, h), v in avail.items() if h == 1 and v == "available"]
        if left_h1 and next_gw <= picks.HALF_SPLIT:
            st.warning(f"First-half chips still to play: {', '.join(left_h1)}. They expire after GW{picks.HALF_SPLIT} "
                       f"({picks.HALF_SPLIT - next_gw + 1} gameweek{'s' if picks.HALF_SPLIT - next_gw else ''} left).")

        html('<div class="sr-cond sr-h2" style="margin-top:18px">Recommended weeks</div>')
        if not recs:
            html('<p class="sr-why">All chips have been used.</p>')
        rc = st.columns(2, gap="large")
        for i, r in enumerate(recs):
            with rc[i % 2]:
                when = f"GW{r['gw']}" if r["gw"] else "Hold"
                val = f" · ≈{r['value']:.1f} pts" if r.get("value") else ""
                ru = f'<div class="sr-meta">Runner-up: {escape(r["runner_up"])}</div>' if r.get("runner_up") else ""
                html(
                    f'<div class="sr-rec" style="margin:8px 0"><div class="sr-rec-head">'
                    f'<span class="sr-tag" style="background:{INK};color:#F4F1EA !important">{"1ST" if r["half"] == 1 else "2ND"} HALF</span>'
                    f'<span class="sr-cond" style="font-size:24px">{escape(picks.CHIPS[r["chip"]])}</span>'
                    f'<span class="sr-cond" style="font-size:24px;color:{ACCENT}">{when}</span><span class="sr-meta">{val}</span></div>'
                    f'<div class="sr-why" style="margin-top:6px">{escape(r["why"])}</div>{ru}</div>'
                )
                if r["gw"]:
                    with st.expander(f"Show the team · GW{r['gw']}"):
                        html(chip_team_view(r["chip"], int(r["gw"]), r_ids, r_bank)[0])

        # GW table
        if not plan.empty:
            best = {(r["chip"], r["gw"]) for r in recs if r["gw"]}
            def dbl(confirmed, expected):
                """Confirmed count, else the expected count from forecasts (≈), else a dash."""
                return f"{confirmed}" if confirmed else (f"≈{expected:.1f}" if expected >= 0.1 else "–")

            def cell(v, chip, gw):
                on = (chip, gw) in best
                return f'<td style="{"background:#F2B705;font-weight:800" if on else ""}">{v:.1f}</td>'
            body = "".join(
                f'<tr><td><strong>GW{r.gameweek}</strong></td><td>{r.xi_pts:.1f}</td>{cell(r.bb_value, "bboost", r.gameweek)}'
                f'<td>{escape(r.captain)}</td>{cell(r.tc_value, "3xc", r.gameweek)}{cell(r.fh_value, "freehit", r.gameweek)}'
                f'<td>{dbl(r.blanking, r.blank_exp)}</td><td>{dbl(r.doubling, r.double_exp)}</td></tr>'
                for r in plan.itertuples()
            )
            html(
                '<div class="sr-cond sr-h2" style="margin-top:22px">Gameweek by gameweek (your squad)</div>'
                '<div class="sr-grid-wrap"><table class="sr-tbl sr-cand"><thead><tr><th>GW</th><th>XI pts</th><th>Bench (BB)</th>'
                '<th>Captain</th><th>Capt pts (TC)</th><th>Free Hit gain</th><th>Blanking</th><th>Doubling</th></tr></thead>'
                f'<tbody>{body}</tbody></table></div>'
                '<p class="sr-note sr-x">Expected points for your current 15: each player\'s underlying pts/GW × that GW\'s fixtures '
                '(difficulty, confirmed blanks/doubles, predicted ones weighted by their chance). Bench Boost = bench points; '
                'Triple Captain = captain points; Free Hit gain = how much the best one-week team your budget can buy beats yours '
                '(worked out for forecast or confirmed blank/double weeks and a half\'s last 5 weeks; otherwise your XI\'s '
                'shortfall vs a normal week). ≈ = expected number of your players from forecasts (cup clashes). '
                'An unused chip goes to its best remaining week before its half ends (use it or lose it). '
                'Wildcard: before your best Bench Boost week, or now if you need far more transfers than you have free. '
                'Highlighted = recommended. Recalculates as your squad, fixtures and cup results change.</p>'
            )



# ------------------------------------------------------------------ debrief

@st.cache_data(show_spinner="Scoring past predictions…")
def debrief_data(version: str):
    """Accuracy tables for every GW with stored predictions and results (cached per data version)."""
    pr = data["predictions"]
    if pr["players"].empty:
        return None
    hist = data["player_gw_history"]
    acc = debrief.add_calibrated(debrief.player_accuracy(pr["players"], hist))   # + calibrated columns (display only)
    teams_acc = debrief.team_accuracy(pr["teams"], data["fixtures"], hist) if not pr["teams"].empty else pd.DataFrame()
    return {"acc": acc, "teams": teams_acc,
            "by_gw": debrief.summarise(acc, ["gameweek"]) if len(acc) else pd.DataFrame(),
            "by_pos": debrief.summarise(acc, ["gameweek", "position"]) if len(acc) else pd.DataFrame(),
            "absent": debrief.absences(pr["players"], hist)}


def stat_box(label, value, note="") -> str:
    return (f'<div><div class="sr-meta">{label}</div><div class="sr-cond sr-stat-v">{value}</div>'
            + (f'<div class="sr-meta" style="text-transform:none;letter-spacing:0">{note}</div>' if note else "") + '</div>')


def tbl(df: pd.DataFrame, cols: dict, left: tuple = ()) -> str:
    """Scout Report table from a DataFrame: cols = {column: (header, format or None)}."""
    head = "".join(f'<th style="{"text-align:left" if c in left else ""}">{h}</th>' for c, (h, _) in cols.items())
    body = []
    for r in df.itertuples(index=False):
        cells = []
        for c, (_, fmt) in cols.items():
            v = getattr(r, c)
            txt = "–" if v is None or (isinstance(v, float) and pd.isna(v)) else (fmt.format(v) if fmt else str(v))
            cells.append(f'<td style="{"text-align:left" if c in left else ""}">{escape(txt)}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="sr-grid-wrap"><table class="sr-tbl"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


with tab_debrief:
    dd = debrief_data(cache_version())
    if dd is None or dd["by_gw"].empty:
        html('<div class="sr-cond sr-h2">Debrief</div><p class="sr-note">No predictions stored yet. The extract writes them '
             '(and back-tests every past gameweek) on its next run.</p>')
    else:
        done = debrief.complete_gws(data["fixtures"])
        avail = sorted(set(dd["by_gw"]["gameweek"].astype(int)) & set(done))
        gw_d = st.selectbox("Gameweek", avail[::-1], format_func=lambda g: f"GW{g}", key="db_gw") if avail else None
        if gw_d is not None:
            plans = data["predictions"]["plans"]
            src = data["predictions"]["players"].query("gameweek == @gw_d")["source"].iloc[0]
            html(f'<div class="sr-cond sr-h2">Debrief · GW{gw_d}</div>'
                 f'<p class="sr-note sr-x">Predictions {"made live before the deadline" if src == "live" else "rebuilt by back-test from the data available before the deadline (no injury flags were recorded then, so only players who played are scored)"}.</p>')

            # ---- your week
            my = data["my"]
            cal_gw = debrief.fit_calibration(data["predictions"]["players"], data["player_gw_history"], gw_d)
            wk = debrief.my_week(gw_d, my, data["predictions"]["players"], data["player_gw_history"], data["players"], cal_gw)
            html('<div class="sr-cond sr-h2" style="margin-top:24px">Your week</div>')
            if wk is None:
                html('<p class="sr-note">Your team isn\'t loaded yet: add your FPL team ID as the <code>FPL_TEAM_ID</code> '
                     'repository secret and the next extract run will fetch every gameweek.</p>')
            else:
                boxes = [stat_box("Your points", f"{wk['your_pts']:.0f}", f"captain {wk['your_captain']} {wk['your_captain_pts']:.0f}×2"
                                  + (f" · hits −{wk['hits']:.0f}" if wk.get("hits") else ""))]
                if "our_pts" in wk:
                    boxes.append(stat_box("Our XI & captain", f"{wk['our_pts']:.0f}",
                                          f"captain {wk['our_captain']} {wk['our_captain_pts']:.0f}×2 · predicted {wk['predicted_xi_pts']:.0f}"
                                          + (" (calibrated)" if wk.get("predicted_calibrated") else " (raw)")))
                boxes.append(stat_box("Best possible", f"{wk['best_pts']:.0f}", f"captain {wk['best_captain']} {wk['best_captain_pts']:.0f}×2"))
                boxes.append(stat_box("Bench points", f"{wk['bench_pts']:.0f}"))
                html('<div class="sr-stat">' + "".join(boxes) + '</div>'
                     '<p class="sr-note sr-x">All from your actual 15 that week. <strong>Our XI &amp; captain</strong> = what this app would have '
                     'started and captained on predicted points; <strong>best possible</strong> = the best valid XI and captain in hindsight. '
                     'Transfer hits not included except where shown.</p>')

            # ---- our suggestions and your transfers
            plan = plans.get(gw_d, {})
            last_done = max(done)
            sug = debrief.transfer_review(plan, data["player_gw_history"], data["players"], last_done) if plan else pd.DataFrame()
            yours = debrief.my_transfers_review(my, data["player_gw_history"], data["players"], last_done)
            yours = yours[yours["gameweek"] == gw_d] if len(yours) else yours
            html('<div class="sr-cond sr-h2" style="margin-top:24px">Transfers</div>')
            cols_t = {"kind": ("", None), "player_out": ("Out", None), "player_in": ("In", None), "predicted_gain": ("Predicted +/GW", "{:+.1f}"),
                      "gw_out": (f"GW{gw_d} out", "{:.0f}"), "gw_in": (f"GW{gw_d} in", "{:.0f}"),
                      "since_out": ("Since: out", "{:.0f}"), "since_in": ("Since: in", "{:.0f}"), "since_gain": ("Gain", "{:+.0f}"),
                      "gws": ("GWs", "{:.0f}")}
            if len(sug):
                cols_s = dict(cols_t)
                if "player_alt" in sug.columns and sug["player_alt"].notna().any():   # close-call "or" options
                    cols_s.update({"player_alt": ("Or", None), "since_alt": ("Since: or", "{:.0f}")})
                html('<div class="sr-meta">What we suggested</div>' + tbl(sug, cols_s, left=("kind", "player_out", "player_in", "player_alt")))
            else:
                html('<p class="sr-note">No transfer suggestions stored for this gameweek (needs your team loaded).</p>')
            if len(yours):
                html('<div class="sr-meta" style="margin-top:10px">What you did</div>' + tbl(yours, {k: v for k, v in cols_t.items() if k != "predicted_gain"}, left=("kind", "player_out", "player_in")))
            html('<p class="sr-note sr-x">Actual points of the player in vs out, that gameweek and over every gameweek since (up to the '
                 '5-week horizon). One or two weeks is mostly luck; judge on the longer run.</p>')

            # ---- how close
            acc = dd["acc"]
            a_gw = acc[acc["gameweek"] == gw_d]
            g_row = dd["by_gw"].query("gameweek == @gw_d").iloc[0]
            html('<div class="sr-cond sr-h2" style="margin-top:24px">How close we were</div>')
            html('<div class="sr-stat">'
                 + stat_box("Players scored", f"{int(g_row['players'])}", "played 60+ mins")
                 + stat_box("Average miss", f"{g_row['mae']:.2f}", "pts per player")
                 + (stat_box("Bias", f"{g_row['bias_cal']:+.2f}", f"after calibration · raw {g_row['bias']:+.2f} · + = too low")
                    if pd.notna(g_row.get("bias_cal", float("nan"))) else stat_box("Bias", f"{g_row['bias']:+.2f}", "+ = we were too low"))
                 + stat_box("Ranking", f"{g_row['corr']:.2f}", "correlation, 1 = perfect")
                 + '</div>')
            pos = dd["by_pos"].query("gameweek == @gw_d")
            html('<div class="sr-meta" style="margin-top:8px">By position</div>' + tbl(pos, {
                "position": ("Position", None), "players": ("Players", "{:.0f}"), "pred_avg": ("Predicted", "{:.2f}"),
                "act_avg": ("Actual", "{:.2f}"), "mae": ("Avg miss", "{:.2f}"), "bias": ("Bias (raw)", "{:+.2f}"), "bias_cal": ("Bias (calibrated)", "{:+.2f}"),
                "corr": ("Ranking", "{:.2f}")}, left=("position",)))
            reg = a_gw[a_gw["minutes_share"] >= 0.8]
            c1, c2 = st.columns(2, gap="large")
            miss_cols = {"web_name": ("Player", None), "team": ("Team", None), "pts_gw": ("Predicted", "{:.1f}"),
                         "actual": ("Actual", "{:.0f}"), "error": ("Miss", "{:+.1f}")}
            with c1:
                html('<div class="sr-meta">Biggest over-predictions (regulars)</div>'
                     + tbl(reg.sort_values("error").head(6), miss_cols, left=("web_name", "team")))
            with c2:
                html('<div class="sr-meta">Biggest under-predictions (regulars)</div>'
                     + tbl(reg.sort_values("error", ascending=False).head(6), miss_cols, left=("web_name", "team")))
            ab = dd["absent"]
            ab = ab[ab["gameweek"] == gw_d] if len(ab) else ab
            if len(ab):
                html(f'<p class="sr-note"><strong>Expected to play but didn\'t:</strong> '
                     + ", ".join(escape(f"{r.web_name} ({r.pts_gw:.1f})") for r in ab.sort_values("pts_gw", ascending=False).head(10).itertuples()) + "</p>")
            ta = dd["teams"]
            ta_gw = ta[ta["gameweek"] == gw_d] if len(ta) else ta
            if len(ta_gw):
                ta_gw = ta_gw.assign(team=ta_gw["team_id"].map(team_short), opp=ta_gw["opp_id"].map(team_short))
                html('<div class="sr-meta" style="margin-top:10px">Fixtures: predicted vs actual</div>' + tbl(
                    ta_gw.sort_values("xg_for", ascending=False), {
                        "team": ("Team", None), "opp": ("Opp", None), "venue": ("", None), "xg_for": ("Pred xG", "{:.2f}"),
                        "team_xg": ("Actual xG", "{:.2f}"), "team_mix": ("Actual mix", "{:.2f}"), "goals": ("Goals", "{:.0f}"), "cs_prob": ("Pred CS", "{:.0%}"),
                        "cs": ("CS", "{:.0f}"), "win_prob": ("Pred win", "{:.0%}"), "win": ("Won", "{:.0f}")}, left=("team", "opp")))
            html('<p class="sr-note sr-x">Player points are scored as <em>predicted points if he starts</em> vs what he got, for players who '
                 'played 60+ minutes, so the chance of not playing (built into our projections) doesn\'t skew it. Absences are listed '
                 'separately (live weeks only). One gameweek is mostly noise: the season view below is what to judge the model on. '
                 '<strong>Bias after calibration</strong> is what matters: the app decides on calibrated numbers (the line fitted on '
                 'earlier GWs only, as it stood before that deadline); the raw model runs low every week by design and calibration '
                 'corrects it. Average miss, ranking, the miss lists and the position averages are raw. <strong>Actual mix</strong> = '
                 f'{picks.XG_WEIGHT:.0%} actual xG + {1 - picks.XG_WEIGHT:.0%} goals, the same basis as Pred xG (the team ratings use that mix).</p>')

            # ---- season & learning
            html('<div class="sr-cond sr-h2" style="margin-top:28px">Season &amp; learning</div>')
            by = dd["by_gw"].sort_values("gameweek")
            by = by[by["gameweek"].isin(done)]
            if len(by) >= 2:
                ch = by.set_index("gameweek")[["mae", "bias", "bias_cal", "corr"]].rename(
                    columns={"mae": "Average miss", "bias": "Bias (raw)", "bias_cal": "Bias (calibrated)", "corr": "Ranking"})
                st.line_chart(ch, height=240, x_label="Gameweek")
            cal = debrief.learned_calibration(acc, gw_d + 1)
            if pd.notna(cal["slope"]):
                html(f'<p class="sr-note"><strong>Calibration</strong> (regulars, GW3–{cal["through_gw"]}, {cal["n"]} starts): '
                     f'actual ≈ {cal["intercept"]:.2f} + {cal["slope"]:.2f} × predicted. A slope of 1 would be perfect; ours means '
                     f'high predictions are too high and low ones too low, i.e. the model separates players far more than reality does. '
                     f'For example, a predicted 8.0 has been worth about {cal["intercept"] + 8 * cal["slope"]:.1f}, '
                     f'a predicted 3.0 about {cal["intercept"] + 3 * cal["slope"]:.1f}. The ranking still holds, so picks and captains '
                     f'are fine, but projected <em>gains</em> are overstated.</p>')
                bands = acc[(acc["gameweek"] >= 3) & (acc["gameweek"] <= gw_d) & (acc["minutes_share"] >= 0.8)]
                bands = bands.assign(band=pd.cut(bands["pts_gw"], [0, 3, 4, 5, 6, 8, 99], labels=["0–3", "3–4", "4–5", "5–6", "6–8", "8+"]))
                bt = bands.groupby("band", observed=True).agg(n=("actual", "size"), pred=("pts_gw", "mean"), actual=("actual", "mean")).reset_index()
                html(tbl(bt.assign(band=bt["band"].astype(str)), {"band": ("Predicted", None), "n": ("Starts", "{:.0f}"),
                                                                 "pred": ("Avg predicted", "{:.2f}"), "actual": ("Avg actual", "{:.2f}")}, left=("band",)))
            rec = debrief.suggestion_record(plans, data["player_gw_history"], data["players"], gw_d)
            if len(rec):
                rc = rec[rec["calibrated"]]
                band = rc.assign(band=pd.cut(rc["predicted_gain"], [-9, 0.5, 1, 2, 99], labels=["under 0.5", "0.5–1", "1–2", "2+"]))
                bt2 = band.groupby("band", observed=True).agg(n=("actual_per_gw", "size"), pred=("predicted_gain", "mean"),
                                                              act=("actual_per_gw", "mean"), won=("actual_per_gw", lambda x: (x > 0).mean())).reset_index()
                html(f'<div class="sr-meta" style="margin-top:10px">Our transfer suggestions so far (GW3–{gw_d})</div>'
                     + (f'<p class="sr-note">Realistic gain (shown since model 7): predicted <strong>{rec["realistic_gain"].mean():+.2f}</strong> '
                        f'vs actual <strong>{rec.loc[rec["realistic_gain"].notna(), "actual_per_gw"].mean():+.2f}</strong> pts/GW over '
                        f'{int(rec["realistic_gain"].notna().sum())} suggestions.</p>' if "realistic_gain" in rec and rec["realistic_gain"].notna().any() else "")
                     + f'<p class="sr-note">{len(rec)} suggestions: actual gain <strong>{rec["actual_per_gw"].mean():+.2f}</strong> pts/GW each '
                     f'(won {(rec["actual_per_gw"] > 0).mean():.0%}). Calibrated ones ({len(rc)}): predicted '
                     f'<strong>{rc["predicted_gain"].mean():+.2f}</strong> vs actual <strong>{rc["actual_per_gw"].mean():+.2f}</strong>.</p>'
                     + (tbl(bt2.assign(band=bt2["band"].astype(str)), {"band": ("Predicted gain/GW", None), "n": ("Suggestions", "{:.0f}"),
                            "pred": ("Avg predicted", "{:+.2f}"), "act": ("Avg actual", "{:+.2f}"), "won": ("Won", "{:.0%}")}, left=("band",))
                        if len(bt2) else "")
                     + '<p class="sr-note sr-x">If low predicted-gain bands keep losing, the transfer threshold should rise; if they keep '
                       'winning, it can stay. Decided in LEARNING.md once there are enough suggestions.</p>')
            fnd = debrief.findings(by[by["gameweek"] <= gw_d], dd["by_pos"][dd["by_pos"]["gameweek"] <= gw_d],
                                   dd["teams"][dd["teams"]["gameweek"] <= gw_d] if len(dd["teams"]) else dd["teams"])
            if fnd:
                html('<div class="sr-meta" style="margin-top:10px">Patterns (last 5 GWs, consistent only)</div><ul class="sr-note">'
                     + "".join(f"<li>{escape(x)}</li>" for x in fnd) + "</ul>")
            tu = data["tuning"]
            if len(tu):
                html(f'<div class="sr-meta" style="margin-top:10px">Settings back-tested (GW3–{int(tu["through_gw"].max())}, one at a time)</div>'
                     + tbl(tu.assign(now=tu["current"].map({True: "current", False: ""})), {
                         "setting": ("Setting", None), "value": ("Value", None), "now": ("", None), "mae": ("Avg miss", "{:.3f}"),
                         "corr": ("Ranking", "{:.3f}"), "slope": ("Calibration", "{:.2f}"), "bias": ("Bias", "{:+.2f}")}, left=("setting", "value", "now"))
                     + '<p class="sr-note sr-x">Lower average miss and higher ranking = better. Changes are proposed and agreed in '
                       '<code>LEARNING.md</code>, never applied automatically, and only on several weeks of evidence.</p>')


# ------------------------------------------------------------------ AI squad
CHIP_NAMES = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost", "3xc": "Triple Captain"}

with tab_ai:
    html('<div class="sr-cond sr-h2">AI Squad</div>'
         '<p class="sr-note sr-x">What this app would have scored if you\'d followed its own advice all season: £100m at GW1, then '
         'every week the recommended transfers its free-transfer plan says to make, its best XI and captain, and chips when the '
         'Chips tab says so. Same FPL rules as you: 1 free transfer a week (rolls to 5), −4 hits, selling prices, '
         'max 3 per club, auto-subs, vice-captain cover. Just for fun.</p>')
    ai = data.get("ai") or {}
    if not ai:
        html('<p class="sr-note">No AI season yet: it\'s built by the next extract run.</p>')
    else:
        done_ai = debrief.complete_gws(data["fixtures"])
        upto = max([g for g in done_ai if g < next_gw], default=0)
        ss = ai_squad.season(ai, data["player_gw_history"], data["players"], upto)
        my_h = (data["my"].get("history") if data.get("my") else None)
        my_h = my_h if my_h is not None and len(my_h) else pd.DataFrame(columns=["gameweek", "points", "total_points"])
        played_ss = ss[ss["gameweek"] <= upto]
        ai_total = int(played_ss["total"].iloc[-1]) if len(played_ss) else 0
        mine = my_h[my_h["gameweek"] <= upto]
        my_total = int(mine["total_points"].iloc[-1]) if len(mine) else None
        nxt = ai.get(next_gw)
        your_plan = data["predictions"]["plans"].get(next_gw, {})
        boxes = [stat_box(f"AI total · GW{upto}", f"{ai_total}",
                          f"{played_ss['hits'].sum():.0f} pts of hits" if played_ss["hits"].sum() else "no hits")]
        if my_total is not None:
            diff = ai_total - my_total
            boxes.append(stat_box(f"You · GW{upto}", f"{my_total}",
                                  ("AI ahead by " if diff > 0 else "you're ahead by " if diff < 0 else "level") + (f"{abs(diff)}" if diff else "")))
        if nxt:
            boxes.append(stat_box(f"AI predicted · GW{next_gw}", f"{nxt['predicted']:.0f}",
                                  (CHIP_NAMES.get(nxt.get("chip"), "") + " · " if nxt.get("chip") else "") + "incl. captain"
                                  + (f", −{nxt['hits']} hits" if nxt.get("hits") else "")))
        if your_plan.get("xi_pts") is not None:
            boxes.append(stat_box(f"You predicted · GW{next_gw}", f"{your_plan['xi_pts']:.0f}", "our best XI from your squad"))
        rv = data.get("rivals")
        rv = rv[rv["gameweek"] <= upto] if rv is not None and len(rv) else pd.DataFrame()
        for rid, g in (rv.groupby("rival_id") if len(rv) else []):
            g = g.sort_values("gameweek")
            boxes.append(stat_box(f"Leader (ID {rid}) · GW{upto}", f"{int(g['total_points'].iloc[-1])}",
                                  f"rank {int(g['overall_rank'].iloc[-1]):,} · AI {ai_total - int(g['total_points'].iloc[-1]):+d}"))
        html('<div class="sr-stat">' + "".join(boxes) + '</div>')

        # running totals
        chart = ss[ss["gameweek"] <= upto][["gameweek", "total"]].rename(columns={"total": "AI"}).set_index("gameweek")
        if len(mine):
            chart = chart.join(mine.set_index("gameweek")["total_points"].rename("You"), how="outer")
        for rid, g in (rv.groupby("rival_id") if len(rv) else []):
            chart = chart.join(g.set_index("gameweek")["total_points"].rename(f"Leader {rid}"), how="outer")
        if len(chart):
            st.line_chart(chart, x_label="Gameweek", y_label="Total points", height=300,
                          color=[ACCENT, INK, MUTED, "#1B7A3D"][:chart.shape[1]])

        # this week's team
        if nxt:
            html(f'<div class="sr-cond sr-h2" style="margin-top:24px">AI team · GW{next_gw}</div>')
            moves = [t for t in nxt.get("transfers", []) if t.get("in")]
            chip = CHIP_NAMES.get(nxt.get("chip"))
            bits = [f"<strong>{chip}</strong>" + (f": {escape(nxt.get('chip_why') or '')}" if nxt.get("chip_why") else "")] if chip else []
            bits.append(("Transfers: " + ", ".join(f"{escape(t['out_name'])} → {escape(t['in_name'])}" for t in moves)
                         + (f" (−{nxt['hits']} hit)" if nxt.get("hits") else "")) if moves else "No transfers: rolling the free transfer.")
            bits.append(f"Bank £{nxt['bank']:.1f}m · free transfers next week {nxt.get('ft_after', 1)}")
            html('<p class="sr-why">' + " · ".join(bits) + "</p>")
            sq_ids = [int(i) for i in nxt["squad"]]
            lu_ai = picks.gw_lineup(table[table["player_id"].isin(sq_ids)], long, bd, next_gw)
            if lu_ai:
                html(lineup_html(lu_ai))
            html('<p class="sr-note sr-x">Updated every extract run until the deadline, then frozen like yours.</p>')

        # season so far
        html('<div class="sr-cond sr-h2" style="margin-top:24px">Season so far</div>')
        tab_s = ss.merge(my_h[["gameweek", "points"]].rename(columns={"points": "yours"}), on="gameweek", how="left")
        tab_s["chip"] = tab_s["chip"].map(CHIP_NAMES).fillna("")
        tab_s["ai"] = tab_s["points"] if "points" in tab_s else float("nan")
        tab_s["ai"] = tab_s["ai"].where(tab_s["gameweek"] <= upto)
        html(tbl(tab_s.sort_values("gameweek", ascending=False), {
            "gameweek": ("GW", "{:.0f}"), "ai": ("AI pts", "{:.0f}"), "yours": ("Your pts", "{:.0f}"),
            "predicted": ("AI predicted", "{:.0f}"), "captain": ("Captain", None), "chip": ("Chip", None),
            "hits": ("Hits", "{:.0f}"), "transfers": ("Transfers", None)}, left=("captain", "chip", "transfers")))
        html('<p class="sr-note sr-x"><strong>How fair is it?</strong> GW1 has no match data yet, so it\'s picked on last season\'s '
             'points per GW (price for players new to the league) and fixtures, and can start badly. Weeks before the AI went live were replayed with only what was known before each deadline, '
             'except injury flags (not recorded back then), so the AI couldn\'t see who was injured; from now on it sees the real '
             'flags. Points come from the same match data as yours. Details: <code>LOGIC.md</code>.</p>')

