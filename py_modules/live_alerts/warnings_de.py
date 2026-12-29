"""Official German warnings from the service behind the NINA app (BBK)."""
import json
import time
from datetime import datetime
from urllib.error import HTTPError

from . import http
from .germany import DISTRICTS

LINK = "https://warnung.bund.de/"
LEVELS = {"Minor": "Minor and above", "Moderate": "Moderate and above",
          "Severe": "Severe and extreme", "Extreme": "Extreme only"}
LANGUAGES = {"en": "English", "de": "Deutsch", "fr": "Français", "es": "Español",
             "pl": "Polski", "tr": "Türkçe", "ru": "Русский", "ar": "العربية"}
# Hanau left Main-Kinzig-Kreis in 2026 and the service does not know it yet.
_FORMER = {"06415": "06435"}
_RANK = {name: rank for rank, name in enumerate(LEVELS)}


def rank(severity: str) -> int:
    # An unknown severity counts as severe: better one alert too many.
    return _RANK.get(severity, _RANK["Severe"])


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
        result.append({"id": raw["id"], "provider": data.get("provider", ""), "headline": headline,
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


def title(warning: dict, language: str) -> str:
    return warning["titles"].get(language) or warning["headline"]


def until(warning: dict, now: float) -> str:
    if warning["expires"] is None:
        return ""
    end = time.localtime(warning["expires"])
    same_day = end[:3] == time.localtime(now)[:3]
    return time.strftime("until %H:%M" if same_day else "until %a %H:%M", end)


def _alert(heading: str, body: list) -> dict:
    return {"kind": "warning", "title": heading, "body": " · ".join(filter(None, body)), "link": LINK}


def started(warning: dict, district: str, language: str, now: float) -> dict:
    icon = "🚨" if warning["severity"] == "Extreme" else "⚠️"
    level = warning["severity"] if warning["severity"] in _RANK else "Official"
    return _alert(f"{icon} {level} warning: {DISTRICTS[district]}",
                  [title(warning, language), until(warning, now)])


def ended(warning: dict, district: str, language: str) -> dict:
    return _alert(f"✅ Warning no longer listed: {DISTRICTS[district]}", [title(warning, language)])


class Tracker:
    """Decides which warnings are new and which have ended."""

    def __init__(self):
        self.announced = []
        self.missing = set()  # providers whose warnings were absent last time

    def update(self, active: list, minimum: str) -> tuple:
        new = []
        for warning in active:
            if rank(warning["severity"]) < rank(minimum):
                continue
            # The weather service reissues a warning under a new id every few
            # hours. Alert again only if the text changed or it got worse.
            known = any(old["id"] == warning["id"] or (
                old["provider"] == warning["provider"] and old["headline"] == warning["headline"])
                and rank(old["severity"]) >= rank(warning["severity"]) for old in self.announced)
            if not known:
                new.append(warning)
                self.announced.append(warning)

        # A warning can be replaced by one with another title or level, so say it
        # ended only when its provider lists nothing at all, twice in a row.
        present = {w["provider"] for w in active}
        absent = {w["provider"] for w in self.announced} - present
        gone = absent & self.missing
        self.missing = absent - gone
        over = [w for w in self.announced if w["provider"] in gone]
        self.announced = [w for w in self.announced if w["provider"] not in gone]
        return new, list({w["headline"]: w for w in over}.values())
