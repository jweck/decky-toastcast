"""Official US warnings from the National Weather Service (api.weather.gov, public domain)."""
import json
import re
from datetime import datetime

from . import http
from .usa import COUNTIES as DISTRICTS
from .usa import POSTAL, STATES  # noqa: F401
from .warnings import rank

NAME = "United States"
STATE_LABEL = "State"
DISTRICT_LABEL = "County"
LINK = "https://www.weather.gov/"
LANGUAGES = {"en": "English"}
# By county, not by state: a warning for a zone in the next state can cover this county too.
_URL = "https://api.weather.gov/alerts/active?zone={}C{}"
# Event code such as /O.CON.KSEW.FL.W.0045.: action, then office, type, level and number.
_VTEC = re.compile(r"/[A-Z]\.([A-Z]{3})\.([A-Z0-9]{4}\.[A-Z]{2}\.[A-Z]\.\d{4})\.")
_OVER = {"CAN", "EXP", "UPG"}  # the service still lists these for a while


def place(district: str) -> str:
    return f"{DISTRICTS[district]}, {POSTAL[district[:2]]}"


def _applies(alert: dict, district: str) -> bool:
    codes = alert["geocode"].get("SAME")
    # Without codes nobody can tell, so better one alert too many. 000 is the whole state.
    return not codes or bool({"0" + district, "0" + district[:2] + "000", "000000"} & set(codes))


def parse(payload: dict, district: str, now: float) -> list:
    """Warnings in force or announced for one county. Cancelled and expired ones are left out."""
    result = []
    for feature in payload["features"]:
        # A malformed entry raises: failing loudly beats dropping a warning.
        alert = feature["properties"]
        if not _applies(alert, district) or alert["status"] != "Actual" or alert["messageType"] == "Cancel":
            continue
        events = _VTEC.findall(" ".join(alert["parameters"].get("VTEC") or []))
        running = [series for action, series in events if action not in _OVER]
        if events and not running:
            continue
        # "expires" only says when this text is replaced. An event without an end is open.
        end = alert.get("ends") or (None if events else alert.get("expires"))
        expires = datetime.fromisoformat(end.replace("Z", "+00:00")).timestamp() if end else None
        if expires is not None and expires <= now:
            continue
        first = min(alert.get("references") or [], key=lambda r: r["sent"], default=None)
        result.append({"id": alert["id"], "provider": "NWS", "headline": alert["event"], "titles": {},
                       "series": running[0] if running else first["identifier"] if first else alert["id"],
                       "severity": alert.get("severity", ""), "expires": expires})
    return sorted(result, key=lambda w: -rank(w["severity"]))


def fetch(district: str, now: float) -> list:
    return parse(json.loads(http.get(_URL.format(POSTAL[district[:2]], district[2:]))), district, now)
