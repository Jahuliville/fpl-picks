"""
Cup & European fixtures extract (ESPN public scoreboard feed, no key).

Pulls the FA Cup, Carabao Cup, Champions League, Europa League and Conference League for the
season, matches teams to the 20 FPL clubs and writes:

    data/cup_fixtures.parquet   one row per match: competition, round, kickoff, teams, scores,
                                status, FPL team ids (null if not a PL club)
    data/cup_rounds.parquet     one row per competition round: label and date window

How it fetches (checked Dec 2026; the feed is unofficial and can change):
  * the scoreboard rejects date ranges, so it isn't used for fixtures; the default scoreboard
    (no dates) gives each competition's round calendar,
  * eng.1/teams gives ESPN's ids for the 20 PL clubs,
  * for each club and competition: teams/{id}/schedule (results, with correct statuses and
    winners) and teams/{id}/schedule?fixture=true (upcoming fixtures). Clubs not in a competition
    return nothing or an error, which is skipped. About 200 requests in all.

Run on its own:  python extract/cup_extract.py
It is also called from fpl_extract.py; a failure here never stops the FPL extract.
"""

from __future__ import annotations

import difflib
import logging
import re
from pathlib import Path

import pandas as pd
import requests

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
COMPETITIONS = {
    "eng.fa": "FA Cup",
    "eng.league_cup": "Carabao Cup",
    "uefa.champions": "Champions League",
    "uefa.europa": "Europa League",
    "uefa.europa.conf": "Conference League",
}
OUT_DIR = Path(__file__).resolve().parents[1] / "data"

# FPL names/short forms -> the full names ESPN uses. Matching also falls back to fuzzy matching.
ALIASES = {
    "man city": "manchester city", "man utd": "manchester united", "spurs": "tottenham hotspur",
    "nott'm forest": "nottingham forest", "nottm forest": "nottingham forest", "wolves": "wolverhampton wanderers",
    "newcastle": "newcastle united", "brighton": "brighton and hove albion", "west ham": "west ham united",
    "bournemouth": "afc bournemouth", "leeds": "leeds united", "ipswich": "ipswich town",
    "leicester": "leicester city", "coventry": "coventry city", "norwich": "norwich city",
    "sheffield utd": "sheffield united", "luton": "luton town", "hull": "hull city", "stoke": "stoke city",
    "west brom": "west bromwich albion", "swansea": "swansea city", "cardiff": "cardiff city",
    "sheffield wed": "sheffield wednesday", "qpr": "queens park rangers", "derby": "derby county",
}

log = logging.getLogger("cup_extract")


def norm(name: str) -> str:
    s = name.lower().replace("&", "and")
    s = re.sub(r"\b(fc|afc|a\.f\.c\.)\b", lambda m: "afc" if m.group(0).startswith("a") else "", s)
    s = re.sub(r"[^a-z' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def build_team_matcher(teams: pd.DataFrame):
    """Return f(espn_display_name) -> FPL team_id or None, for the 20 PL clubs."""
    targets = {}
    for t in teams.itertuples():
        for raw in {t.name, getattr(t, "short_name", t.name)}:
            n = norm(raw)
            targets[ALIASES.get(n, n)] = t.team_id
            targets[n] = t.team_id
    keys = list(targets)

    def match(espn_name: str):
        n = norm(espn_name)
        n2 = n.replace("afc ", "")
        for cand in (n, n2):
            if cand in targets:
                return targets[cand]
        for k in keys:  # "brighton and hove albion" vs "brighton and hove albion fc"
            if len(k) > 5 and (n.startswith(k) or k.startswith(n2)):
                return targets[k]
        best = difflib.get_close_matches(n, keys, n=1, cutoff=0.88)
        return targets[best[0]] if best else None

    return match


def get(session: requests.Session, path: str, **params) -> dict:
    r = session.get(f"{ESPN_BASE}/{path}", params=params or None, timeout=30)
    r.raise_for_status()
    return r.json()


def pl_team_ids(session: requests.Session) -> dict[str, str]:
    """ESPN team id -> display name for the Premier League clubs."""
    data = get(session, "eng.1/teams")
    out = {}
    for sport in data.get("sports", []):
        for lg in sport.get("leagues", []):
            for t in lg.get("teams", []):
                team = t.get("team", t)
                out[str(team["id"])] = team.get("displayName", "")
    return out


def fetch_competition(session: requests.Session, slug: str, espn_ids: list[str]) -> tuple[list[dict], list[dict]]:
    """Round calendar plus every PL club's results and upcoming fixtures in this competition."""
    errors: list[str] = []
    try:
        calendar = parse_calendar(get(session, f"{slug}/scoreboard"))
    except Exception as exc:  # calendar is only used to name rounds; carry on without it
        errors.append(f"calendar: {type(exc).__name__}: {exc}"[:200])
        calendar = []
    events: dict[str, dict] = {}
    failed = 0
    for tid in espn_ids:
        for params in ({}, {"fixture": "true"}):
            try:
                for e in get(session, f"{slug}/teams/{tid}/schedule", **params).get("events", []) or []:
                    if isinstance(e, dict) and e.get("id"):
                        events[str(e["id"])] = e
            except requests.HTTPError as exc:
                if getattr(exc.response, "status_code", None) not in (400, 404):  # 404 = club not in it
                    failed += 1
                    if len(errors) < 3:
                        errors.append(f"team {tid}: {exc}"[:200])
            except Exception as exc:
                failed += 1
                if len(errors) < 3:
                    errors.append(f"team {tid}: {type(exc).__name__}: {exc}"[:200])
    if failed:
        errors.append(f"{failed} schedule requests failed")
    fetch_competition.errors = errors
    return list(events.values()), calendar


def parse_calendar(payload: dict) -> list[dict]:
    """Round windows from leagues[0].calendar (entries may be nested one level)."""
    rounds = []
    for lg in payload.get("leagues", [])[:1]:
        for item in lg.get("calendar", []) or []:
            if not isinstance(item, dict):  # some competitions list plain dates instead of rounds
                continue
            for entry in (item.get("entries") or [item]):
                if isinstance(entry, dict) and entry.get("label") and entry.get("startDate"):
                    rounds.append({"round": _clean_round(entry["label"]), "start": entry["startDate"], "end": entry.get("endDate")})
    return rounds


def _clean_round(label: str) -> str:
    """Consistent round names: 'Quarterfinal'/'Quarter-final' -> 'Quarterfinals', etc."""
    s = re.sub(r"[-_]", " ", label or "").strip().title()
    s = re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m.group(1) + m.group(2).lower(), s)  # "2Nd" -> "2nd"
    s = re.sub(r"^(Quarter|Semi) ?Finals?$", lambda m: f"{m.group(1)}finals", s, flags=re.IGNORECASE)
    s = re.sub(r"^(Quarter|Semi) ?Final(s)? (.*)$", lambda m: f"{m.group(1)}finals {m.group(3)}", s, flags=re.IGNORECASE)
    return s


def round_label(event: dict, calendar: list[dict]) -> str:
    return _clean_round(_round_raw(event, calendar))


def _round_raw(event: dict, calendar: list[dict]) -> str:
    own = _event_round(event)
    if own:
        return own
    when = pd.Timestamp(event["date"])
    for r in calendar:
        start, end = pd.Timestamp(r["start"]), pd.Timestamp(r["end"] or r["start"])
        when_ = when if when.tzinfo else when.tz_localize("UTC")
        if start <= when_ <= end:
            return r["round"]
    return ""


def _score(v):
    if isinstance(v, dict):
        v = v.get("value", v.get("displayValue"))
    return pd.to_numeric(v, errors="coerce")


def _event_round(event: dict) -> str:
    """Round name from the event itself when the feed provides one (season slug or notes)."""
    slug = (event.get("season") or {}).get("slug") or ""
    if slug and not slug.isdigit():
        return slug.replace("-", " ").title()
    comp = (event.get("competitions") or [{}])[0]
    for note in comp.get("notes", []) or []:
        if note.get("headline"):
            return note["headline"]
    return ""


def parse_events(events: list[dict], competition: str, slug: str, calendar: list[dict], match_team) -> list[dict]:
    rows = []
    bad = 0
    for e in events:
        try:
            rows.append(_parse_event(e, competition, slug, calendar, match_team))
        except Exception as exc:
            bad += 1
            log.warning("%s: skipped event %s (%s: %s)", competition, e.get("id"), type(exc).__name__, exc)
    parse_events.bad = bad
    return rows


def _parse_event(e: dict, competition: str, slug: str, calendar: list[dict], match_team) -> dict:
    if True:
        comp = (e.get("competitions") or [{}])[0]
        sides = {c.get("homeAway"): c for c in comp.get("competitors", [])}
        home, away = sides.get("home", {}), sides.get("away", {})
        status = (e.get("status") or {}).get("type") or {}
        hn = (home.get("team") or {}).get("displayName", "")
        an = (away.get("team") or {}).get("displayName", "")
        winner = hn if home.get("winner") else an if away.get("winner") else None
        ko = pd.Timestamp(e["date"])
        if pd.isna(ko):
            raise ValueError("no kickoff date")
        return {
            "competition": competition, "slug": slug, "event_id": e.get("id"),
            "round": round_label(e, calendar),
            "kickoff_utc": ko.tz_convert("UTC") if ko.tzinfo else ko.tz_localize("UTC"),
            "state": status.get("state"), "completed": bool(status.get("completed")),
            "status": status.get("description") or status.get("name"),
            "home_name": hn, "away_name": an,
            "home_score": _score(home.get("score")),
            "away_score": _score(away.get("score")),
            "winner_name": winner,
            "home_team_id": match_team(hn) if hn else None,
            "away_team_id": match_team(an) if an else None,
        }


def add_gameweek(df: pd.DataFrame, gameweeks: pd.DataFrame) -> pd.DataFrame:
    """FPL gameweek whose window (this deadline to the next) contains the kickoff."""
    dl = gameweeks[["gameweek", "deadline_time"]].dropna().sort_values("deadline_time")
    dl = dl.assign(deadline_time=pd.to_datetime(dl["deadline_time"], utc=True))
    df = df.sort_values("kickoff_utc")
    out = pd.merge_asof(df, dl.rename(columns={"deadline_time": "kickoff_utc"}), on="kickoff_utc", direction="backward")
    return out.rename(columns={"gameweek": "fpl_gw_window"})


def run(teams: pd.DataFrame, gameweeks: pd.DataFrame | None = None, out_dir: Path = OUT_DIR,
        session: requests.Session | None = None) -> dict:
    session = session or requests.Session()
    session.headers.setdefault("User-Agent", "Mozilla/5.0 (personal fpl-picks project)")
    match_team = build_team_matcher(teams)
    espn_teams = pl_team_ids(session)
    unmatched = [n for n in espn_teams.values() if match_team(n) is None]
    if unmatched:
        log.warning("ESPN PL clubs not matched to FPL teams: %s", unmatched)
    rows, rounds = [], []
    by_comp, errors = {}, {}
    for slug, name in COMPETITIONS.items():
        fetch_competition.errors = []
        try:
            events, calendar = fetch_competition(session, slug, list(espn_teams))
            parsed = parse_events(events, name, slug, calendar, match_team)
        except Exception as exc:  # one competition failing shouldn't stop the others
            log.warning("%s failed: %s", name, exc)
            errors[name] = [f"{type(exc).__name__}: {exc}"[:200]]
            by_comp[name] = 0
            continue
        rows += parsed
        rounds += [dict(r, competition=name) for r in calendar]
        by_comp[name] = len(parsed)
        errs = list(getattr(fetch_competition, "errors", [])) + (
            [f"{parse_events.bad} events skipped"] if getattr(parse_events, "bad", 0) else [])
        if errs:
            errors[name] = errs
            log.warning("%s issues: %s", name, errs)
        log.info("%-18s %4d matches, %2d rounds", name, len(parsed), len(calendar))

    cols = ["competition", "slug", "event_id", "round", "kickoff_utc", "state", "completed", "status",
            "home_name", "away_name", "home_score", "away_score", "winner_name", "home_team_id", "away_team_id"]
    df = pd.DataFrame(rows, columns=cols).drop_duplicates("event_id")
    df = df[df["kickoff_utc"].notna()]
    for c in ("home_team_id", "away_team_id"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    if gameweeks is not None and len(df):
        df = add_gameweek(df, gameweeks)
    rd = pd.DataFrame(rounds, columns=["competition", "round", "start", "end"])
    for c in ("start", "end"):
        rd[c] = pd.to_datetime(rd[c], utc=True, errors="coerce")

    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_dir / "cup_fixtures.parquet", index=False)
    rd.to_parquet(out_dir / "cup_rounds.parquet", index=False)
    pl_rows = int((df["home_team_id"].notna() | df["away_team_id"].notna()).sum()) if len(df) else 0
    log.info("wrote cup_fixtures %d rows (%d involve PL clubs), cup_rounds %d rows", len(df), pl_rows, len(rd))
    return {"cup_fixtures": len(df), "cup_fixtures_pl": pl_rows, "cup_rounds": len(rd),
            "cup_espn_clubs": len(espn_teams), "cup_unmatched_clubs": len(unmatched),
            "cup_by_competition": by_comp, "cup_errors": errors}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    teams = pd.read_parquet(OUT_DIR / "teams.parquet")
    gws = pd.read_parquet(OUT_DIR / "gameweeks.parquet")
    run(teams, gws)
