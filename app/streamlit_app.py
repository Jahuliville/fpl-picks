"""FPL Picks: Streamlit app (Scout Report design).

Run locally from the repo root:  streamlit run app/streamlit_app.py
"""

import hmac
from html import escape

import pandas as pd
import streamlit as st

import picks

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
[data-testid="stMainBlockContainer"], .block-container {{ max-width: 1280px; padding-top: 2rem; }}
.sr, .sr * {{ font-family: Inter, system-ui, sans-serif; color: {INK}; }}
.sr-cond {{ font-family: 'Barlow Condensed', sans-serif !important; font-weight: 800; text-transform: uppercase; }}
.sr-head {{ border-bottom: 4px solid {INK}; padding-bottom: 14px; margin-bottom: 8px; }}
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
.sr-out {{ color: {MUTED} !important; text-decoration: line-through; font-weight: 500; }}
.sr-stat {{ display: flex; flex-wrap: wrap; gap: 36px; margin: 6px 0 10px; }}
.sr-stat-v {{ font-size: 44px; line-height: 1; }}
.sr-why {{ font-size: 13px; line-height: 1.45; }}
.sr-flagicon {{ display: inline-flex; vertical-align: -2px; margin-right: 5px; cursor: help; }}
.sr-pts {{ display: flex; gap: 3px; }}
.sr-card {{ display: flex; flex-direction: column; gap: 8px; padding: 10px 0 12px; border-bottom: 1px solid {RULE}; }}
.sr-stats4 {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 4px; }}
.sr-st {{ display: flex; flex-direction: column; }}
.sr-lab {{ font-size: 10px; font-weight: 600; letter-spacing: .08em; color: {MUTED} !important; white-space: nowrap; }}
.sr-big {{ font-size: 26px; line-height: 1; }}
.sr-delta {{ font-size: 11px; font-weight: 700; }}
.sr-rec {{ border: 2px solid {INK}; padding: 14px 16px 12px; margin: 14px 0 6px; background: #FAF8F3; }}
.sr-rec-head {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: 12px; border-bottom: 1px solid {RULE}; padding-bottom: 8px; }}
.sr-rec-grid {{ display: flex; flex-wrap: wrap; gap: 16px; align-items: stretch; }}
.sr-rec-side {{ flex: 1 1 300px; min-width: 0; display: flex; flex-direction: column; gap: 4px; padding-top: 10px; }}
.sr-rec-arrow {{ align-self: center; font-size: 34px; color: {ACCENT} !important; }}
.sr-tag {{ align-self: flex-start; font-size: 10px; font-weight: 700; letter-spacing: .1em; padding: 2px 8px; border-radius: 3px; }}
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
def get_data():
    return picks.load(), picks.load_metadata()


data, meta = get_data()
last_finished, next_gw = picks.gw_context(data["gameweeks"])
long = picks.team_fixtures_long(data["fixtures"], data["teams"])
league = picks.standings(data["fixtures"], data["teams"])
rank_by_id = dict(zip(league["team_id"], league["pos"]))
rank_by_short = dict(zip(league["short_name"], league["pos"]))


def by_id_row(pid: int):
    """One player's row from the pick table (as a namedtuple-like Series)."""
    return table.loc[table["player_id"] == pid].iloc[0]


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


# ------------------------------------------------------------------ html helpers
def html(s: str) -> None:
    st.markdown(f'<div class="sr">{s}</div>', unsafe_allow_html=True)


def dots(fixtures) -> str:
    out = []
    for label, fdr, gw, opp_id in fixtures:
        bg, _ = FDR_COLOURS[int(round(fdr))]
        rank = ordinal(rank_by_id[opp_id]) if opp_id in rank_by_id else "?"
        out.append(
            f'<span class="sr-dot" style="background:{bg}" '
            f'title="GW{gw} {escape(label)} · {rank} in table · FDR {fdr:.0f}"></span>'
        )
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


def player_row(p, fixtures) -> str:
    """Compact row (Picks tab)."""
    colour = ACCENT if p.score >= 80 else INK
    fpl_form = getattr(p, "form", None)
    fpl_form = "" if fpl_form is None or pd.isna(fpl_form) else f'<span title="FPL form: average points per match over the last 30 days">FPL form {float(fpl_form):.1f}</span> · '
    return (
        f'<div class="sr-row">'
        f'<span class="sr-cond sr-score" style="color:{colour}">{p.score:.0f}</span>'
        f'<div class="sr-body">'
        f'<div class="sr-line"><span class="sr-name">{flag_html(p)}{escape(p.web_name)}</span><span class="sr-meta">£{p.price:.1f}m</span></div>'
        f'<div class="sr-line"><span class="sr-meta">{escape(p.team)} · {fpl_form}{form_html(p)} · {p.xgi_per_90:.2f} xGI/90</span>{dots(fixtures)}</div>'
        f'</div></div>'
    )


def fixture_chips(fixtures, k: int = 3) -> str:
    """Next k fixtures as labelled FDR chips, e.g. 'bou (A)'."""
    out = []
    for label, fdr, gw, opp_id in fixtures[:k]:
        bg, fg = FDR_COLOURS[int(round(fdr))]
        rank = ordinal(rank_by_id[opp_id]) if opp_id in rank_by_id else "?"
        out.append(f'<span class="sr-chip-fx" style="background:{bg};color:{fg}" '
                   f'title="GW{gw} {escape(label)} · {rank} in table · FDR {fdr:.0f}">{escape(label)}</span>')
    return f'<span class="sr-pts">{"".join(out) or "<span class=sr-meta>No fixtures</span>"}</span>'


def _fpl_form(p):
    v = getattr(p, "form", None)
    return None if v is None or pd.isna(v) else float(v)


def squad_card(p, fixtures, vs=None) -> str:
    """Stat-strip card (My Squad): name line, four labelled stats, last 5 and next 3.

    vs: another player row; when given, each stat shows the difference against it (recommendation cards).
    """
    poor = picks.is_poor_form(p)
    fpl_form_v = _fpl_form(p)

    def delta(mine, theirs, fmt):
        if vs is None or mine is None or theirs is None:
            return ""
        d = mine - theirs
        if abs(d) < 1e-9:
            return '<span class="sr-delta" style="color:#55524B">=</span>'
        colour = "#1B7A3D" if d > 0 else "#A3172B"
        return f'<span class="sr-delta" style="color:{colour} !important">{"▲" if d > 0 else "▼"} {abs(d):{fmt}}</span>'

    def stat(label: str, value: str, colour: str = INK, tip: str = "", d: str = "") -> str:
        t = f' title="{escape(tip, quote=True)}"' if tip else ""
        return (f'<div class="sr-st"{t}><span class="sr-lab">{label}</span>'
                f'<span class="sr-cond sr-big" style="color:{colour}">{value}</span>{d}</div>')

    red = "#A3172B"
    stats = (
        stat("SCORE", f"{p.score:.0f}", ACCENT if p.score >= 80 else INK, "Pick score 0-100 within position",
             delta(p.score, getattr(vs, "score", None), ".0f"))
        + stat("FPL FORM", "–" if fpl_form_v is None else f"{fpl_form_v:.1f}",
               red if fpl_form_v is not None and fpl_form_v < picks.SELL["form_ppg"] else INK,
               "FPL form: average points per match over the last 30 days",
               delta(fpl_form_v, _fpl_form(vs) if vs is not None else None, ".1f"))
        + stat(f"PTS/GW L{n}", f"{p.pts_per_gw:.1f}", red if poor else INK, f"Points per gameweek over the last {n} finished GWs",
               delta(p.pts_per_gw, getattr(vs, "pts_per_gw", None), ".1f"))
        + stat("xGI/90", f"{p.xgi_per_90:.2f}", INK, f"Expected goal involvements per 90 over the last {n} GWs",
               delta(p.xgi_per_90, getattr(vs, "xgi_per_90", None), ".2f"))
    )
    return (
        f'<div class="sr-card">'
        f'<div class="sr-line"><span class="sr-name" style="font-size:15px">{flag_html(p)}{escape(p.web_name)}</span>'
        f'<span class="sr-meta">{escape(p.team)} · £{p.price:.1f}m</span></div>'
        f'<div class="sr-stats4">{stats}</div>'
        f'<div class="sr-line"><span class="sr-lab">LAST {n}</span>{last_points_html(p.player_id)}</div>'
        f'<div class="sr-line"><span class="sr-lab">NEXT 3</span>{fixture_chips(fixtures)}</div>'
        f'</div>'
    )


def fdr_grid_html(labels: pd.DataFrame, fdr: pd.DataFrame) -> str:
    cols = len(labels.columns)
    parts = ['<span></span>'] + [f'<span class="sr-gw">GW{gw}</span>' for gw in labels.columns]
    for team in labels.index:
        rank = rank_by_short.get(team)
        rank_html = f'<span class="sr-rank">{ordinal(rank)}</span>' if rank else ""
        parts.append(f'<span class="sr-cond sr-team">{escape(team)}{rank_html}</span>')
        for gw in labels.columns:
            v = fdr.loc[team, gw]
            if pd.isna(v):
                parts.append('<span class="sr-cell" style="background:#EAE4D6;color:#55524B">—</span>')
            else:
                bg, fg = FDR_COLOURS[int(round(v))]
                parts.append(f'<span class="sr-cell" style="background:{bg};color:{fg}">{escape(labels.loc[team, gw])}</span>')
    return (
        f'<div class="sr-grid-wrap"><div class="sr-grid" style="grid-template-columns:96px repeat({cols}, minmax(0,1fr))">'
        f'{"".join(parts)}</div></div>'
    )


FORM_COLOURS = {"W": ("#1B7A3D", "#FFFFFF"), "D": ("#D6D0C2", INK), "L": ("#A3172B", "#FFFFFF")}


def standings_html(t: pd.DataFrame) -> str:
    head = "".join(f"<th>{h}</th>" for h in ["#", "Team", "P", "W", "D", "L", "GD", "Pts", "Form"])
    body = []
    for r in t.itertuples():
        form = "".join(
            f'<span class="sr-form" style="background:{FORM_COLOURS[c][0]};color:{FORM_COLOURS[c][1]}">{c}</span>'
            for c in r.form
        )
        body.append(
            f"<tr><td>{r.pos}</td><td><strong>{escape(r.short_name)}</strong></td><td>{r.P}</td><td>{r.W}</td>"
            f"<td>{r.D}</td><td>{r.L}</td><td>{r.GD:+d}</td><td><strong>{r.Pts}</strong></td><td>{form}</td></tr>"
        )
    return f'<table class="sr-tbl"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'


def rec_card(s, out_p, in_p) -> str:
    """Recommendation: OUT and IN stat-strip cards side by side, with deltas and reasons."""
    sign = "+" if s.cost_change >= 0 else "−"
    return (
        f'<div class="sr-rec">'
        f'<div class="sr-rec-head">'
        f'<span class="sr-cond" style="font-size:34px;line-height:1;color:{ACCENT}">+{s.gain:.0f}</span>'
        f'<span class="sr-name" style="font-size:16px"><span class="sr-out">{escape(s.out_name)}</span> → {escape(s.in_name)}</span>'
        f'<span class="sr-meta">{POSITION_TITLES[s.position][:-1]} · {sign}£{abs(s.cost_change):.1f}m · bank after £{s.bank_after:.1f}m</span>'
        f'</div>'
        f'<div class="sr-rec-grid">'
        f'<div class="sr-rec-side"><span class="sr-tag" style="background:#D6D0C2">OUT</span>'
        f'{squad_card(out_p, fx_by_team.get(out_p.team_id, []))}'
        f'<div class="sr-why"><strong>Why sell:</strong> {escape(s.sell_reason)}</div></div>'
        f'<div class="sr-rec-arrow sr-cond" aria-hidden="true">→</div>'
        f'<div class="sr-rec-side"><span class="sr-tag" style="background:{INK};color:#F4F1EA !important">IN</span>'
        f'{squad_card(in_p, fx_by_team.get(in_p.team_id, []), vs=out_p)}'
        f'<div class="sr-why"><strong>Why buy:</strong> {escape(s.buy_reason)}</div></div>'
        f'</div></div>'
    )


# ------------------------------------------------------------------ header + filters
html(
    f'<div class="sr-head"><p class="sr-kicker">FPL Picks · Scout report · refreshed {escape(str(meta.get("run_utc", "n/a")))} UTC</p>'
    f'<div class="sr-cond sr-h1">Gameweek <span>{next_gw}</span></div></div>'
)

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
        max_price = st.slider("Max price (£m)", 4.0, 15.5, 15.5, 0.5)
        min_minutes = st.slider("Min minutes share", 0.0, 1.0, 0.5, 0.05)
        top_n = st.slider("Players per position", 3, 10, 5)
        only_available = st.toggle("Available only", value=True)

table = picks.pick_table(data, n, horizon)
fx_by_team = picks.team_fixture_list(long, next_gw, horizon)
recent = picks.recent_points(data["player_gw_history"], last_finished, n)

f = table[table["price"] <= max_price]
f = f[f["minutes_share"] >= min_minutes]
if only_available:
    f = f[f["available"]]

html(
    '<div class="sr-chips">'
    f'<span class="sr-chip">Max £{max_price:.1f}m</span>'
    f'<span class="sr-chip">Mins ≥ {min_minutes:.0%}</span>'
    f'<span class="sr-chip">Form: last {n} (GW{max(1, last_finished - n + 1)}–{last_finished})</span>'
    f'<span class="sr-chip">Fixtures: next {horizon}</span>'
    f'<span class="sr-chip">{"Available only" if only_available else "Incl. doubts"}</span>'
    '</div>'
)

tab_picks, tab_squad, tab_player, tab_fixtures = st.tabs(["Picks", "My Squad", "Player", "Fixtures"])

# ------------------------------------------------------------------ picks
with tab_picks:
    cols = st.columns(len(positions), gap="large")
    for col, pos in zip(cols, positions):
        top = f[f["position"] == pos].head(top_n)
        rows = "".join(player_row(p, fx_by_team.get(p.team_id, [])) for p in top.itertuples())
        with col:
            html(f'<div class="sr-cond sr-h2">{POSITION_TITLES[pos]}</div>{rows or "<p class=sr-meta>No players match.</p>"}')

    labels, fdr = picks.fdr_grid(long, data["teams"], next_gw, horizon)
    html(
        f'<div class="sr-cond sr-h2" style="margin-top:32px">Easiest runs · GW{next_gw}–{next_gw + horizon - 1}</div>'
        + fdr_grid_html(labels.head(6), fdr.head(6))
        + '<p class="sr-note">CAPS = home · lower = away · colour = FDR 1 (easy) to 5 (hard)</p>'
    )

    with st.expander("Full table"):
        st.dataframe(
            f[f["position"].isin(positions)][[
                "web_name", "team", "position", "price", "score", "pts_per_gw", "xgi_per_90",
                "minutes_share", "total_points", "avg_fdr", "next_fixtures", "news",
            ]],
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
                "avg_fdr": st.column_config.NumberColumn(f"Avg FDR (N{horizon})", format="%.1f"),
                "next_fixtures": "Next fixtures", "news": "News",
            },
        )
    html(
        '<p class="sr-note">Score 0–100, percentile within position: form 35% · xGI/90 25% · '
        'fixtures 25% · minutes 15%. Doubtful players scored at half.</p>'
    )

# ------------------------------------------------------------------ player
with tab_player:
    names = table.sort_values("web_name")
    label_of = dict(zip(names["player_id"], names["web_name"] + " (" + names["team"] + ")"))
    choice = st.selectbox("Player", names["player_id"], format_func=label_of.get, index=None, placeholder="Search a player…")
    if choice is not None:
        p = table[table["player_id"] == choice].iloc[0]
        html(
            f'<div class="sr-cond sr-h2">{escape(p.web_name)} · {escape(p.team)} · {p.position}</div>'
            f'<div class="sr-line" style="justify-content:flex-start;gap:40px;margin:8px 0 12px">'
            + "".join(
                f'<div><div class="sr-meta">{k}</div><div class="sr-cond" style="font-size:44px;line-height:1">{v}</div></div>'
                for k, v in [
                    ("Score", f"{p.score:.0f}"), ("Price", f"£{p.price:.1f}m"), ("Season pts", int(p.total_points)),
                    (f"Pts/GW L{n}", f"{p.pts_per_gw:.1f}"), ("xGI/90", f"{p.xgi_per_90:.2f}"),
                ]
            )
            + f'<div><div class="sr-meta">Next {horizon}</div><div style="margin-top:14px">{dots(fx_by_team.get(p.team_id, []))}</div></div>'
            + "</div>"
        )
        if p.news:
            st.warning(p.news)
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
with tab_fixtures:
    labels, fdr = picks.fdr_grid(long, data["teams"], next_gw, horizon)
    c_grid, c_table = st.columns([3, 2], gap="large")
    with c_grid:
        html(
            f'<div class="sr-cond sr-h2">Fixture difficulty · GW{next_gw}–{next_gw + horizon - 1}</div>'
            + fdr_grid_html(labels, fdr)
            + '<p class="sr-note">Sorted easiest run first. Small number = league position. '
              '(H) home in CAPS · (A) away in lower case · "+" = double gameweek · — = blank.</p>'
        )
    with c_table:
        html(
            f'<div class="sr-cond sr-h2">Premier League table</div>'
            + standings_html(league)
            + f'<p class="sr-note">Calculated from finished fixtures up to GW{last_finished}. Form = last 5, oldest first.</p>'
        )

# ------------------------------------------------------------------ my squad
with tab_squad:
    # Squad is kept in the URL (?squad=1,2,3…) so a bookmark brings it back
    if "squad_init" not in st.session_state:
        saved = {int(x) for x in st.query_params.get("squad", "").split(",") if x.strip().isdigit()}
        for pos in picks.SQUAD_SLOTS:
            st.session_state[f"sq_{pos}"] = [
                pid for pid in table.loc[table["position"] == pos, "player_id"] if pid in saved
            ]
        st.session_state["squad_init"] = True

    if "bank" not in st.session_state:
        try:
            st.session_state["bank"] = max(0.0, float(st.query_params.get("bank", 0.0)))
        except ValueError:
            st.session_state["bank"] = 0.0
    bank = st.number_input(
        "In the bank (£m)", min_value=0.0, max_value=50.0, step=0.1, key="bank",
        help="Money left over, as shown in FPL. Transfers are affordable when the incoming player "
             "costs no more than the outgoing player plus this.",
    )
    squad_ids = [pid for pos in picks.SQUAD_SLOTS for pid in st.session_state[f"sq_{pos}"]]
    if squad_ids:
        st.query_params["squad"] = ",".join(map(str, squad_ids))
    elif "squad" in st.query_params:
        del st.query_params["squad"]
    st.query_params["bank"] = f"{bank:.1f}"

    squad = table[table["player_id"].isin(squad_ids)]
    value = float(squad["price"].sum())
    html(
        '<div class="sr-stat">'
        f'<div><div class="sr-meta">Players</div><div class="sr-cond sr-stat-v">{len(squad)}/15</div></div>'
        f'<div><div class="sr-meta">Squad value*</div><div class="sr-cond sr-stat-v">£{value:.1f}m</div></div>'
        f'<div><div class="sr-meta">In the bank</div><div class="sr-cond sr-stat-v">£{bank:.1f}m</div></div>'
        f'<div><div class="sr-meta">Team value*</div><div class="sr-cond sr-stat-v">£{value + bank:.1f}m</div></div>'
        f'<div><div class="sr-meta">Avg score</div><div class="sr-cond sr-stat-v">{squad["score"].mean() if len(squad) else 0:.0f}</div></div>'
        '</div>'
        '<p class="sr-note">*At current prices. FPL values your squad at selling prices (you keep only half of any rise), '
        'so its figure can be a little lower. It doesn\'t matter if it\'s over £100m: only the bank limits transfers.</p>'
    )

    def add_player(pos: str) -> None:
        pid = st.session_state.get(f"add_{pos}")
        current = st.session_state[f"sq_{pos}"]
        if pid is not None and pid not in current and len(current) < picks.SQUAD_SLOTS[pos]:
            st.session_state[f"sq_{pos}"] = current + [pid]
        st.session_state[f"add_{pos}"] = None

    def remove_player(pos: str, pid: int) -> None:
        st.session_state[f"sq_{pos}"] = [x for x in st.session_state[f"sq_{pos}"] if x != pid]

    by_id = table.set_index("player_id")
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
                    html(squad_card(p, fx_by_team.get(p.team_id, [])))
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

        sugg, flagged = picks.transfer_suggestions(table, squad_ids, bank, n, horizon, min_minutes=min_minutes)
        html(
            f'<div class="sr-cond sr-h2" style="margin-top:32px">Recommended transfers · GW{next_gw}</div>'
            f'<p class="sr-note">Only players with a reason to sell are considered: injured or doubtful, few minutes, '
            f'poor form (under {picks.SELL["form_ppg"]:.1f} pts/GW or bottom {picks.SELL["form_pct"]:.0%} of regular starters) or a tough run of fixtures. '
            f'A replacement must score at least {picks.MIN_GAIN:.0f} higher (and be 1.5+ pts/GW better when selling for form), '
            f'have at least {picks.MIN_BUY_REASONS} clear positives, be affordable from your £{bank:.1f}m bank '
            f'and keep max {picks.MAX_PER_TEAM} per club. Injured or doubtful players come first.</p>'
        )
        if sugg.empty:
            html(f'<p style="font-size:15px;margin:8px 0"><strong>No transfers recommended for GW{next_gw}.</strong> '
                 'Nothing in your squad needs moving on these numbers, so consider saving the free transfer.</p>')
        else:
            def apply_swap(pos: str, out_id: int, in_id: int, cost: float) -> None:
                st.session_state[f"sq_{pos}"] = [in_id if x == out_id else x for x in st.session_state[f"sq_{pos}"]]
                st.session_state["bank"] = round(max(0.0, st.session_state["bank"] - cost), 1)

            html(f'<p class="sr-note"><strong>{len(sugg)} recommendation{"s" if len(sugg) != 1 else ""}.</strong> '
                 'Each is a standalone single transfer: "bank after" assumes only that one is made. '
                 '"Try this swap" updates My Squad here only. It doesn\'t change anything in FPL.</p>')
            for r in sugg.itertuples():
                html(rec_card(r, by_id_row(r.out_id), by_id_row(r.in_id)))
                st.button("Try this swap in My Squad", key=f"swap_{r.out_id}_{r.in_id}", on_click=apply_swap,
                          args=(r.position, r.out_id, r.in_id, r.cost_change))

        if not flagged.empty:
            html(
                '<div class="sr-cond" style="font-size:22px;margin-top:24px">Watch list</div>'
                '<p class="sr-note">Reasons to sell, but no clearly better replacement within your bank yet (or the best one is already recommended above).</p>'
                + "".join(
                    f'<div class="sr-row"><div class="sr-body"><span class="sr-name">{escape(f.out_name)} '
                    f'<span class="sr-meta">({escape(f.out_team)}, {f.position})</span></span>'
                    f'<div class="sr-why">{escape(f.sell_reason)}</div></div></div>'
                    for f in flagged.itertuples()
                )
            )
