"""FPL Picks: Streamlit app. Run locally with:  streamlit run app/streamlit_app.py"""

import hmac

import pandas as pd
import streamlit as st

import picks

st.set_page_config(page_title="FPL Picks", layout="wide")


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


@st.cache_data(ttl=3600)
def get_data():
    return picks.load(), picks.load_metadata()


data, meta = get_data()
last_finished, next_gw = picks.gw_context(data["gameweeks"])

# ------------------------------------------------------------------ sidebar
st.sidebar.title("FPL Picks")
st.sidebar.caption(
    f"Picking for **GW{next_gw}** · data refreshed {meta.get('run_utc', 'n/a')} UTC"
)
n = st.sidebar.slider("Form window (last N gameweeks)", 1, 10, 5)
horizon = st.sidebar.slider("Fixture horizon (next N gameweeks)", 1, 8, 5)

table = picks.pick_table(data, n, horizon)

positions = st.sidebar.multiselect("Position", ["GKP", "DEF", "MID", "FWD"], default=["GKP", "DEF", "MID", "FWD"])
price_min, price_max = float(table["price"].min()), float(table["price"].max())
max_price = st.sidebar.slider("Max price (£m)", price_min, price_max, price_max, 0.5)
team_filter = st.sidebar.multiselect("Team", sorted(table["team"].unique()))
min_minutes = st.sidebar.slider("Min minutes share", 0.0, 1.0, 0.5, 0.05)
only_available = st.sidebar.checkbox("Available only", value=True)

f = table[
    table["position"].isin(positions)
    & (table["price"] <= max_price)
    & (table["minutes_share"] >= min_minutes)
]
if team_filter:
    f = f[f["team"].isin(team_filter)]
if only_available:
    f = f[f["available"]]

# ------------------------------------------------------------------ tabs
tab_picks, tab_player, tab_fixtures = st.tabs(["Picks", "Player", "Fixtures"])

with tab_picks:
    st.subheader(f"Top picks for GW{next_gw}")
    st.caption(
        f"Score 0–100, percentile within position: form {picks.WEIGHTS['form']:.0%}, "
        f"xGI/90 {picks.WEIGHTS['xgi']:.0%}, fixtures {picks.WEIGHTS['fixtures']:.0%}, "
        f"minutes {picks.WEIGHTS['minutes']:.0%}. Form uses GW{last_finished - n + 1}–{last_finished}. "
        "Fixtures: CAPS = home."
    )
    st.dataframe(
        f[[
            "web_name", "team", "position", "price", "score", "pts_per_gw", "xgi_per_90",
            "minutes_share", "total_points", "avg_fdr", "next_fixtures", "news",
        ]],
        hide_index=True,
        width="stretch",
        height=650,
        column_config={
            "web_name": "Player",
            "team": "Team",
            "position": "Pos",
            "price": st.column_config.NumberColumn("Price", format="£%.1fm"),
            "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.1f"),
            "pts_per_gw": st.column_config.NumberColumn(f"Pts/GW (L{n})", format="%.1f"),
            "xgi_per_90": st.column_config.NumberColumn("xGI/90", format="%.2f"),
            "minutes_share": st.column_config.NumberColumn("Mins %", format="percent"),
            "total_points": "Season pts",
            "avg_fdr": st.column_config.NumberColumn(f"Avg FDR (N{horizon})", format="%.1f"),
            "next_fixtures": "Next fixtures",
            "news": "News",
        },
    )

with tab_player:
    names = table.sort_values("web_name")
    choice = st.selectbox(
        "Player",
        names["player_id"],
        format_func=lambda pid: f"{names.loc[names.player_id == pid, 'web_name'].iat[0]} "
                                f"({names.loc[names.player_id == pid, 'team'].iat[0]})",
        index=None,
        placeholder="Search a player…",
    )
    if choice is not None:
        p = table[table["player_id"] == choice].iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Price", f"£{p.price:.1f}m")
        c2.metric("Season points", int(p.total_points))
        c3.metric(f"Pts/GW (last {n})", f"{p.pts_per_gw:.1f}")
        c4.metric("Pick score", f"{p.score:.1f}")
        if p.news:
            st.warning(p.news)

        h = data["player_gw_history"]
        h = h[h["player_id"] == choice].groupby("gameweek", as_index=False).agg(
            points=("total_points", "sum"), xGI=("expected_goal_involvements", "sum"), minutes=("minutes", "sum")
        )
        st.caption("Points and xGI by gameweek")
        st.bar_chart(h.set_index("gameweek")[["points"]])
        st.line_chart(h.set_index("gameweek")[["xGI"]])
        st.dataframe(h, hide_index=True, width="stretch")

with tab_fixtures:
    long = picks.team_fixtures_long(data["fixtures"], data["teams"])
    labels, fdr = picks.fdr_grid(long, data["teams"], next_gw, horizon)
    colours = {1: "#1b7a3d", 2: "#57c27a", 3: "#d9d9d9", 4: "#e8705a", 5: "#a3172b"}

    def colour(v):
        if pd.isna(v):
            return "background-color: #f0f0f0; color: #999"
        c = colours[int(round(v))]
        text = "white" if int(round(v)) in (1, 4, 5) else "black"
        return f"background-color: {c}; color: {text}"

    styled = labels.style.apply(lambda _: fdr.map(colour), axis=None)
    st.subheader(f"Fixture difficulty, GW{next_gw}–GW{next_gw + horizon - 1}")
    st.caption("Sorted easiest run first. CAPS = home, lower = away, '+' = double gameweek, — = blank.")
    st.dataframe(styled, width="stretch", height=740)
