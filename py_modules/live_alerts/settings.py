import copy
import json
import os

from .alerts import KINDS
from .countries import COUNTRIES
from .espn import LEAGUES, full_name, sport_of, valid_team
from .news import SOURCES
from .warnings import LEVELS

DEFAULTS = {
    "optional": True,  # False silences sports and news, never warnings
    "teams": [],  # {"id", "name", "league"}
    "leagues": {"soccer": "eng.1", "hockey": "nhl"},  # the ones last looked at in the menu
    "cups": True,
    "lead_minutes": 15,
    "alerts": {sport: {kind: kind != "halftime" for kind in kinds} for sport, kinds in KINDS.items()},
    "news": {"interval": 15, "sources": {key: {"enabled": False, "feed": next(iter(s["feeds"]))} for key, s in SOURCES.items()}},
    "warnings": {"enabled": False, "country": "", "state": "", "district": "",
                 "level": "Severe", "language": "en", "banner": True},
}


def _bounded(value, low, high):
    return type(value) is int and low <= value <= high


def _merge_region(result: dict, patch: dict) -> None:
    """Country, state and district depend on each other, so a change clears what no longer fits."""
    country, state, district = (patch.get(k) if isinstance(patch.get(k), str) else "" for k in ("country", "state", "district"))
    if not country and not result["country"] and district in COUNTRIES["de"].DISTRICTS:
        country = "de"  # saved by 0.1.0, which knew only Germany
    if country in COUNTRIES and country != result["country"]:
        # Codes of two countries can look the same, so none is carried over.
        result.update(country=country, state="", district="", language="en")
    if not result["country"]:
        return
    source = COUNTRIES[result["country"]]
    if state in source.STATES and state != result["state"]:
        inside = [d for d in source.DISTRICTS if d.startswith(state)]
        # Berlin, Hamburg or Washington DC: nothing left to choose.
        result.update(state=state, district=inside[0] if len(inside) == 1 else "")
    if district in source.DISTRICTS:
        result.update(state=district[:2], district=district)


def merge(current: dict, patch: dict) -> dict:
    """Apply only known, valid values, so a damaged file or bad call is harmless."""
    result = copy.deepcopy(current)
    if isinstance(patch.get("teams"), list):
        teams = {}
        for t in patch["teams"]:
            if isinstance(t, dict) and isinstance(t.get("league"), str) and valid_team(str(t.get("id", "")), t["league"]):
                team = {"id": str(t["id"]), "name": full_name(str(t["id"]), str(t.get("name", ""))),
                        "league": t["league"]}
                teams[team["id"]] = team
        result["teams"] = list(teams.values())
    # Up to 0.6.0 there was one "league" and one list of alerts for all sports.
    leagues = patch["leagues"] if isinstance(patch.get("leagues"), dict) else {}
    for league in (patch.get("league"), *leagues.values()):
        if isinstance(league, str) and league in LEAGUES:
            result["leagues"][sport_of(league)] = league
    for key in ("cups", "optional"):
        if isinstance(patch.get(key), bool):
            result[key] = patch[key]
    if _bounded(patch.get("lead_minutes"), 5, 60):
        result["lead_minutes"] = patch["lead_minutes"]
    if isinstance(patch.get("alerts"), dict):
        for sport, chosen in result["alerts"].items():
            own = patch["alerts"].get(sport)
            for source in (patch["alerts"], own if isinstance(own, dict) else {}):
                chosen.update({k: v for k, v in source.items() if k in KINDS[sport] and isinstance(v, bool)})
    if isinstance(patch.get("news"), dict):
        news = patch["news"]
        sources = news["sources"] if isinstance(news.get("sources"), dict) else {}
        # Up to 0.7.0 there was only the BBC, without "sources".
        for key, chosen in (("bbc", {"enabled": news.get("enabled"), "feed": news.get("region")}), *sources.items()):
            if key in SOURCES and isinstance(chosen, dict):
                own = result["news"]["sources"][key]
                if isinstance(chosen.get("enabled"), bool):
                    own["enabled"] = chosen["enabled"]
                if isinstance(chosen.get("feed"), str) and chosen["feed"] in SOURCES[key]["feeds"]:
                    own["feed"] = chosen["feed"]
        if _bounded(news.get("interval"), 5, 60):
            result["news"]["interval"] = news["interval"]
    if isinstance(patch.get("warnings"), dict):
        warnings = patch["warnings"]
        if isinstance(warnings.get("enabled"), bool):
            result["warnings"]["enabled"] = warnings["enabled"]
        if isinstance(warnings.get("banner"), bool):
            result["warnings"]["banner"] = warnings["banner"]
        _merge_region(result["warnings"], warnings)
        source = COUNTRIES.get(result["warnings"]["country"])
        for key, allowed in (("level", LEVELS), ("language", source.LANGUAGES if source else ())):
            if isinstance(warnings.get(key), str) and warnings[key] in allowed:
                result["warnings"][key] = warnings[key]
    return result


def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return merge(DEFAULTS, data if isinstance(data, dict) else {})


def save(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(temp, path)
