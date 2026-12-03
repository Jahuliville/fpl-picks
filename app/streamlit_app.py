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
.sr-flag {{ font-size: 11px; font-weight: 600; color: #FFFFFF !important; background: #A3172B; border-radius: 3px; padding: 1px 5px; margin-left: 6px; }}
.sr-dots {{ display: flex; gap: 2px; flex: none; }}
.sr-dot {{ display: inline-block; width: 14px; height: 14px; border-radius: 3px; }}
.sr-grid {{ display: grid; gap: 4px; min-width: 640px; }}
.sr-grid-wrap {{ overflow-x: auto; }}
.sr-cell {{ font-size: 13px; font-weight: 600; text-align: center; padding: 9px 2px; border-radius: 4px; }}
.sr-team {{ font-size: 20px; display: flex; align-items: center; }}
.sr-gw {{ font-size: 12px; font-weight: 600; text-align: center; padding: 4px 0; }}
.sr-note {{ font-size: 12px; color: {MUTED} !important; margin-top: 6px; }}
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


# ------------------------------------------------------------------ html helpers
def html(s: str) -> None:
    st.markdown(f'<div class="sr">{s}</div>', unsafe_allow_html=True)


def dots(fixtures) -> str:
    out = []
    for label, fdr, gw in fixtures:
        bg, _ = FDR_COLOURS[int(round(fdr))]
        out.append(f'<span class="sr-dot" style="background:{bg}" title="GW{gw} {escape(label)} · FDR {fdr:.0f}"></span>')
    return f'<span class="sr-dots">{"".join(out)}</span>'


def player_row(p, fixtures) -> str:
    colour = ACCENT if p.score >= 80 else INK
    flag = "" if p.available else '<span class="sr-flag">DOUBT</span>'
    return (
        f'<div class="sr-row">'
        f'<span class="sr-cond sr-score" style="color:{colour}">{p.score:.0f}</span>'
        f'<div class="sr-body">'
        f'<div class="sr-line"><span class="sr-name">{escape(p.web_name)}{flag}</span><span class="sr-meta">£{p.price:.1f}m</span></div>'
        f'<div class="sr-line"><span class="sr-meta">{escape(p.team)} · {p.pts_per_gw:.1f} pts/gw · {p.xgi_per_90:.2f} xGI/90</span>{dots(fixtures)}</div>'
        f'</div></div>'
    )


def fdr_grid_html(labels: pd.DataFrame, fdr: pd.DataFrame) -> str:
    cols = len(labels.columns)
    parts = ['<span></span>'] + [f'<span class="sr-gw">GW{gw}</span>' for gw in labels.columns]
    for team in labels.index:
        parts.append(f'<span class="sr-cond sr-team">{escape(team)}</span>')
        for gw in labels.columns:
            v = fdr.loc[team, gw]
            if pd.isna(v):
                parts.append('<span class="sr-cell" style="background:#EAE4D6;color:#55524B">—</span>')
            else:
                bg, fg = FDR_COLOURS[int(round(v))]
                parts.append(f'<span class="sr-cell" style="background:{bg};color:{fg}">{escape(labels.loc[team, gw])}</span>')
    return (
        f'<div class="sr-grid-wrap"><div class="sr-grid" style="grid-template-columns:80px repeat({cols}, minmax(0,1fr))">'
        f'{"".join(parts)}</div></div>'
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

tab_picks, tab_player, tab_fixtures = st.tabs(["Picks", "Player", "Fixtures"])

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
    html(
        f'<div class="sr-cond sr-h2">Fixture difficulty · GW{next_gw}–{next_gw + horizon - 1}</div>'
        + fdr_grid_html(labels, fdr)
        + '<p class="sr-note">Sorted easiest run first. CAPS = home · lower = away · "+" = double gameweek · — = blank.</p>'
    )
