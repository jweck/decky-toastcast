"""Official German warnings from the service behind the NINA app (BBK)."""
import json
from datetime import datetime
from urllib.error import HTTPError

from . import http
from .germany import DISTRICTS, STATES  # noqa: F401
from .warnings import rank

NAME = "Germany"
STATE_LABEL = "State"
DISTRICT_LABEL = "District"
LINK = "https://warnung.bund.de/"
LANGUAGES = {"en": "English", "de": "Deutsch", "fr": "Français", "es": "Español",
             "pl": "Polski", "tr": "Türkçe", "ru": "Русский", "ar": "العربية"}
# Hanau left Main-Kinzig-Kreis in 2026 and the service does not know it yet.
_FORMER = {"06415": "06435"}


def place(district: str) -> str:
    return DISTRICTS[district]


def _timestamp(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def parse(payload: list, now: float) -> list:
    """Warnings in force or announced. Cancelled and expired ones are left out."""
    if not isinstance(payload, list):
        raise ValueError("unexpected response")
    result = []
    for raw in payload:
        # A malformed entry raises: failing loudly beats dropping a warning.
        data = raw["payload"]["data"]
        expires = _timestamp(raw.get("expires"))
        if data.get("msgType") == "Cancel" or (expires is not None and expires <= now):
            continue
        titles = raw.get("i18nTitle") or {}
        headline = titles.get("de") or data["headline"]
        result.append({"id": raw["id"], "provider": data.get("provider", ""), "headline": headline, "series": headline,
                       "titles": titles, "severity": data.get("severity", ""), "expires": expires})
    return sorted(result, key=lambda w: -rank(w["severity"]))


def fetch(district: str, now: float) -> list:
    url = "https://warnung.bund.de/api31/dashboard/{}0000000.json"
    try:
        body = http.get(url.format(district))
    except HTTPError as error:
        if error.code != 404 or district not in _FORMER:
            raise
        body = http.get(url.format(_FORMER[district]))
    return parse(json.loads(body), now)
