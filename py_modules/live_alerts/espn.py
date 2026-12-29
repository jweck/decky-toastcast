"""ESPN scoreboard client. The API is public but undocumented, so parse defensively."""
import json
from datetime import datetime, timedelta, timezone

from . import http

BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"

LEAGUES = {
    "eng.1": "Premier League",
    "esp.1": "LaLiga",
    "ger.1": "Bundesliga",
    "ita.1": "Serie A",
    "fra.1": "Ligue 1",
    "ned.1": "Eredivisie",
    "por.1": "Primeira Liga",
    "eng.2": "EFL Championship",
    "sco.1": "Scottish Premiership",
    "bel.1": "Belgian Pro League",
    "tur.1": "Turkish Super Lig",
    "usa.1": "MLS",
    "mex.1": "Liga MX",
    "bra.1": "Brazil Serie A",
    "arg.1": "Argentina Primera",
    "ksa.1": "Saudi Pro League",
    "aus.1": "A-League",
    "jpn.1": "J1 League",
    "usa.nwsl": "NWSL",
    "eng.w.1": "Women's Super League",
    "uefa.champions": "Champions League",
    "uefa.europa": "Europa League",
    "uefa.europa.conf": "Conference League",
    "fifa.world": "World Cup",
}

_UEFA = ["uefa.champions", "uefa.europa", "uefa.europa.conf"]
# Other competitions a team from each league can appear in. Team ids are shared.
CUPS = {
    "eng.1": ["eng.fa", "eng.league_cup", *_UEFA],
    "eng.2": ["eng.fa", "eng.league_cup"],
    "esp.1": ["esp.copa_del_rey", *_UEFA],
    "ger.1": ["ger.dfb_pokal", *_UEFA],
    "ita.1": ["ita.coppa_italia", *_UEFA],
    "fra.1": ["fra.coupe_de_france", *_UEFA],
    **{league: _UEFA for league in ("ned.1", "por.1", "sco.1", "bel.1", "tur.1")},
    "usa.1": ["concacaf.champions"],
    "mex.1": ["concacaf.champions"],
    "bra.1": ["conmebol.libertadores", "conmebol.sudamericana"],
    "arg.1": ["conmebol.libertadores", "conmebol.sudamericana"],
}


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _detail(raw: dict):
    if raw.get("shootout"):
        return None
    if raw.get("redCard"):
        kind = "red"
    elif raw.get("yellowCard"):
        kind = "yellow"
    elif raw.get("scoringPlay"):
        kind = "goal"
    else:
        return None
    athletes = raw.get("athletesInvolved") or [{}]
    return {
        "kind": kind,
        "team_id": str((raw.get("team") or {}).get("id", "")),
        "minute": (raw.get("clock") or {}).get("displayValue", ""),
        "player": athletes[0].get("shortName") or athletes[0].get("displayName") or "",
        "note": "own goal" if raw.get("ownGoal") else "pen." if raw.get("penaltyKick") else "",
    }


def parse_event(event: dict, league: str) -> dict:
    competition = event["competitions"][0]
    status = competition.get("status") or event["status"]
    sides = {}
    for competitor in competition["competitors"]:
        team = competitor["team"]
        sides[competitor["homeAway"]] = {
            "id": str(team["id"]),
            "name": team.get("shortDisplayName") or team["displayName"],
            "score": _int(competitor.get("score")),
            "pens": competitor.get("shootoutScore"),
        }
    start = datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return {
        "id": str(event["id"]),
        "league": league,
        "start": start.timestamp(),
        "state": status["type"]["state"],  # pre, in, post
        "status": status["type"].get("name", ""),
        "completed": bool(status["type"].get("completed")),
        "clock": status.get("displayClock", ""),
        "home": sides["home"],
        "away": sides["away"],
        "details": [d for d in map(_detail, competition.get("details") or []) if d],
    }


def parse_scoreboard(payload: dict, league: str) -> list:
    matches = []
    for event in payload.get("events") or []:
        try:
            matches.append(parse_event(event, league))
        except (KeyError, IndexError, TypeError, ValueError):
            continue  # one malformed fixture must not hide the others
    return matches


def date_keys(now: float, live: bool) -> list:
    """The API takes one day or one month per request and rejects ranges.
    Its days follow US time, so a live match can be listed under yesterday."""
    today = datetime.fromtimestamp(now, timezone.utc)
    yesterday = today - timedelta(days=1)
    if live:
        return [yesterday.strftime("%Y%m%d"), today.strftime("%Y%m%d")]
    months = (yesterday.strftime("%Y%m"), (today + timedelta(days=7)).strftime("%Y%m"))
    return list(dict.fromkeys(months))


def fetch_matches(league: str, now: float, live: bool) -> list:
    matches = {}
    for key in date_keys(now, live):
        payload = json.loads(http.get(f"{BASE}/{league}/scoreboard?dates={key}&limit=300"))
        matches.update((m["id"], m) for m in parse_scoreboard(payload, league))
    return [m for m in matches.values() if now - 86400 * 1.5 < m["start"] < now + 86400 * 7]


def parse_teams(payload: dict) -> list:
    teams = [entry["team"] for entry in payload["sports"][0]["leagues"][0]["teams"]]
    return sorted(
        ({"id": str(t["id"]), "name": t["displayName"]} for t in teams),
        key=lambda t: t["name"].casefold(),
    )


def fetch_teams(league: str) -> list:
    return parse_teams(json.loads(http.get(f"{BASE}/{league}/teams?limit=200")))
