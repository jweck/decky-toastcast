"""ESPN scoreboard client. The API is public but undocumented, so parse defensively."""
import json
import re
from datetime import datetime, timedelta, timezone

from . import http

BASE = "https://site.api.espn.com/apis/site/v2/sports"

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
    "nhl": "NHL",
    "pwhl": "PWHL (women)",
}
HOCKEY = {"nhl", "pwhl"}
SPORTS = {"soccer": "Soccer", "hockey": "Ice hockey"}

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


# ESPN translates or shortens the names of some German clubs. By team id: full name, short name.
NAMES = {
    "122": ("1. FC Köln", "Köln"),
    "127": ("Hamburger SV", "HSV"),
    "129": ("Hertha BSC", "Hertha"),
    "130": ("1. FC Kaiserslautern", "Kaiserslautern"),
    "132": ("FC Bayern München", "Bayern"),
    "133": ("FC Schalke 04", "Schalke"),
    "135": ("TSV 1860 München", "1860 München"),
    "270": ("FC St. Pauli", "St. Pauli"),
    "2950": ("1. FSV Mainz 05", "Mainz"),
    "3070": ("SpVgg Greuther Fürth", "Greuther Fürth"),
    "4471": ("Karlsruher SC", "Karlsruher SC"),
    "7013": ("VfL Osnabrück", "Osnabrück"),
    "7017": ("Dynamo Dresden", "Dresden"),
}


CODES = {"122": "KÖL", "124": "BVB", "132": "FCB"}


def _luminance(color: str) -> float:
    parts = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: str, two: str) -> float:
    low, high = sorted((_luminance(one), _luminance(two)))
    return (high + 0.05) / (low + 0.05)


def badge(team: dict):
    """Two club colours and a short code. Never the crest, which belongs to the club."""
    code = CODES.get(str(team["id"])) or str(team.get("abbreviation") or "")[:4].upper()
    color, second = (str(team.get(k) or "").lower() for k in ("color", "alternateColor"))
    if not code or not re.fullmatch("[0-9a-f]{6}", color):
        return None
    if not re.fullmatch("[0-9a-f]{6}", second):
        second = color
    # The second colour is used for the text only when that stays readable.
    text = second if contrast(color, second) >= 4 else max("ffffff", "000000", key=lambda c: contrast(color, c))
    return {"code": code, "color": f"#{color}", "second": f"#{second}", "text": f"#{text}"}


def full_name(team_id: str, name: str) -> str:
    return NAMES.get(team_id, (name,))[0]


def sport_of(league: str) -> str:
    return "hockey" if league in HOCKEY else "soccer"


def team_id(raw, league: str) -> str:
    """Soccer leagues share their team ids. Hockey ids start from 1 again, so they carry the league."""
    return f"{league}:{raw}" if league in HOCKEY else str(raw)


def valid_team(id_: str, league) -> bool:
    prefix, _, number = id_.rpartition(":")
    return league in LEAGUES and number.isdigit() and id_ == team_id(number, league)


def _url(league: str, page: str) -> str:
    return f"{BASE}/{sport_of(league)}/{league}/{page}"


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
        id_ = team_id(team["id"], league)
        sides[competitor["homeAway"]] = {
            "id": id_,
            "name": NAMES[id_][1] if id_ in NAMES
            else team.get("shortDisplayName") or team["displayName"],
            "badge": badge(team),
            "score": _int(competitor.get("score")),
            "pens": competitor.get("shootoutScore"),
        }
    start = datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    period, detail = _int(status.get("period")), status["type"].get("detail") or ""
    # Outside the playoffs, a fifth period in hockey is always the shootout.
    playoffs = (event.get("season") or {}).get("type") == 3
    return {
        "id": team_id(event["id"], league),
        "league": league,
        "sport": sport_of(league),
        "period": period,
        "period_over": status["type"].get("name") == "STATUS_END_PERIOD" or detail.startswith("End"),
        "shootout": league in HOCKEY and ("SO" in detail or "shootout" in detail.lower()
                                           or (period == 5 and not playoffs and "OT" not in detail)),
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
        payload = json.loads(http.get(_url(league, f"scoreboard?dates={key}&limit=300")))
        matches.update((m["id"], m) for m in parse_scoreboard(payload, league))
    return [m for m in matches.values() if now - 86400 * 1.5 < m["start"] < now + 86400 * 7]


def parse_teams(payload: dict, league: str) -> list:
    teams = [entry["team"] for entry in payload["sports"][0]["leagues"][0]["teams"]]
    return sorted(
        ({"id": team_id(t["id"], league), "name": full_name(team_id(t["id"], league), t["displayName"]), "badge": badge(t)}
         for t in teams),
        key=lambda t: t["name"].casefold(),
    )


def fetch_teams(league: str) -> list:
    return parse_teams(json.loads(http.get(_url(league, "teams?limit=200"))), league)
