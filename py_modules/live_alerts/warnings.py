"""What official warnings from every country share: levels, texts, and what is new or over."""
import time

LEVELS = {"Minor": "Minor and above", "Moderate": "Moderate and above",
          "Severe": "Severe and extreme", "Extreme": "Extreme only"}
_RANK = {name: rank for rank, name in enumerate(LEVELS)}


def rank(severity: str) -> int:
    # An unknown severity counts as severe: better one alert too many.
    return _RANK.get(severity, _RANK["Severe"])


def title(warning: dict, language: str) -> str:
    return warning["titles"].get(language) or warning["headline"]


def until(warning: dict, now: float) -> str:
    if warning["expires"] is None:
        return ""
    end = time.localtime(warning["expires"])
    same_day = end[:3] == time.localtime(now)[:3]
    return time.strftime("until %H:%M" if same_day else "until %a %H:%M", end)


def _alert(heading: str, body: list, link: str) -> dict:
    return {"kind": "warning", "title": heading, "body": " · ".join(filter(None, body)), "link": link}


def started(warning: dict, place: str, link: str, language: str, now: float) -> dict:
    icon = "🚨" if warning["severity"] == "Extreme" else "⚠️"
    level = warning["severity"] if warning["severity"] in _RANK else "Official"
    return _alert(f"{icon} {level} warning: {warning.get('place') or place}", [title(warning, language), until(warning, now)], link)


def ended(warning: dict, place: str, link: str, language: str) -> dict:
    return _alert(f"✅ Warning no longer listed: {warning.get('place') or place}", [title(warning, language)], link)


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
            # Services reissue a warning under a new id every few hours. Alert
            # again only if it belongs to another series or it got worse.
            known = any(old["id"] == warning["id"] or (
                old["provider"] == warning["provider"] and old["series"] == warning["series"])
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
