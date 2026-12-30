"""Guesses country and state once, so that nobody has to scroll through long lists.

Steam knows the country. Only the state needs a lookup of the internet address, at
geojs.io. Nothing of the answer is kept except the two codes.
"""
import json

from . import http
from .usa import STATES

URL = "https://get.geojs.io/v1/ip/geo.json"
# English names as GeoJS uses them. Longer ones first, because "Saxony" is part of others.
_GERMAN = {"Saxony-Anhalt": "15", "Lower Saxony": "03", "Saxony": "14", "Schleswig-Holstein": "01",
           "Hamburg": "02", "Bremen": "04", "North Rhine-Westphalia": "05", "Hesse": "06",
           "Rhineland-Palatinate": "07", "Baden-W": "08", "Bavaria": "09", "Saarland": "10",
           "Berlin": "11", "Brandenburg": "12", "Mecklenburg": "13", "Thuringia": "16"}
_US_TERRITORIES = {"AS": "60", "GU": "66", "MP": "69", "PR": "72", "VI": "78"}
_US_ZONES = {"New_York", "Detroit", "Chicago", "Denver", "Boise", "Phoenix", "Los_Angeles", "Anchorage",
             "Juneau", "Sitka", "Nome", "Adak", "Menominee", "Metlakatla", "Yakutat"}


def country_of(code: str) -> str:
    code = code.upper()
    if code in ("GB", "UK"):
        return "uk"
    return "de" if code == "DE" else "us" if code == "US" or code in _US_TERRITORIES else ""


def country_of_zone(zone: str) -> str:
    area, _, city = zone.partition("/")
    if zone in ("Europe/Berlin", "Europe/Busingen"):
        return "de"
    if zone in ("Europe/London", "Europe/Belfast"):
        return "uk"
    american = area == "America" and (city in _US_ZONES or city.startswith(("Indiana/", "Kentucky/", "North_Dakota/")))
    return "us" if american or zone == "Pacific/Honolulu" else ""


def state_of(code: str, region: str) -> str:
    if country_of(code) == "de":
        return next((state for name, state in _GERMAN.items() if name in region), "")
    if country_of(code) == "uk":
        # For England the answer names only the nation, so the region stays open.
        return {"Scotland": "S0", "Wales": "W0", "Northern Ireland": "N0"}.get(region, "")
    if code.upper() in _US_TERRITORIES:
        return _US_TERRITORIES[code.upper()]
    return next((state for state, name in STATES.items() if name == region), "")


def locate(steam_country: str, time_zone: str, log) -> tuple:
    """Country and state, each empty when unknown or not supported yet."""
    if steam_country and not country_of(steam_country):
        return "", ""
    try:
        answer = json.loads(http.get(URL))
        code, region = answer.get("country_code") or "", answer.get("region") or ""
        if code:
            country = country_of(code)
            return country, state_of(code, region) if country else ""
    except Exception as error:
        log(f"location lookup failed: {error!r}")
    return country_of(steam_country) or country_of_zone(time_zone), ""
