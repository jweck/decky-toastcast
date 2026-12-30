"""Official UK Emergency Alerts (gov.uk/alerts, Open Government Licence): danger to life only.

The feed lists the last 20 alerts, past ones too. It names areas in words, without codes:
councils, counties, nations, or free text such as a stretch of a river.
Regex parsing: Decky's bundled Python may not include xml.etree.
"""
import html
import re

from . import http
from .uk import COUNCILS as DISTRICTS
from .uk import COUNTIES, NATIONS, OFFICIAL, STATES

NAME = "United Kingdom"
STATE_LABEL = "Nation or region"
DISTRICT_LABEL = "Council area"
LINK = "https://www.gov.uk/alerts/current-alerts"
LANGUAGES = {"en": "English"}
_URL = "https://www.gov.uk/alerts/feed.atom"
_EVERYWHERE = {"United Kingdom", "UK"}
_NAMES = {*OFFICIAL.values(), *DISTRICTS.values(), *filter(None, COUNTIES.values()),
          *STATES.values(), *NATIONS.values(), *_EVERYWHERE}
# Longest first, so that "West Devon" is not read as "Devon".
_KNOWN = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(_NAMES, key=len, reverse=True))) + r")(?!\w)")
_TEST = re.compile(r"\bthis is a test of (?:the )?emergency alerts|\bis testing emergency alerts", re.I)
_SENDER = re.compile(r"(?:Issued by|Sent by|From the) [^.\n]{2,90}(?:\.|\n)\s*")
_WELSH = re.compile(r"(?:Cyhoedd|Anfonwyd|Prawf)")
_ENGLISH = re.compile(r"^\s*(?=Issued by|Sent by|From the|This is a test of)", re.M)


def place(district: str) -> str:
    return DISTRICTS[district]


def _names(district: str) -> set:
    return {OFFICIAL[district], DISTRICTS[district], COUNTIES[district],
            STATES[district[:2]], NATIONS[district[:2]], *_EVERYWHERE}


def covers(area: str, district: str):
    """True, False, or None when the text does not say clearly enough."""
    found = _KNOWN.findall(area)
    if _names(district) & set(found):
        return True
    # Free text is clear only when it ends with where it is: "an area in Cornwall".
    rest = re.sub(r"[^,]*\bin \0", "", _KNOWN.sub("\0", area))
    return None if not found or re.search(r"\w", rest.replace("\0", "")) else False


def _tag(entry: str, name: str) -> str:
    # A malformed entry raises: failing loudly beats dropping a warning.
    return html.unescape(re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", entry, re.S)[1]).strip()


def _short(text: str) -> str:
    # Bilingual alerts start in Welsh. Skip to the English part, if there is one.
    english = _ENGLISH.search(text) if _WELSH.match(text) else None
    text = text[english.end():] if english else text
    text = " ".join(_SENDER.sub("", text, count=1).split() if _SENDER.match(text) else text.split())
    return text if len(text) <= 160 else text[:160].rsplit(" ", 1)[0] + "…"


def parse(feed: str, district: str) -> list:
    entries = re.findall(r"<entry\b.*?</entry>", feed, re.S)
    # Past alerts stay listed, so an empty or cut off feed is an error, not an all-clear.
    if not entries or feed.count("<entry") != len(entries) or not feed.rstrip().endswith("</feed>"):
        raise ValueError("unexpected response")
    result = []
    for entry in entries:
        id_, area, summary = _tag(entry, "id"), _tag(entry, "title"), _tag(entry, "summary")
        times = summary[summary.rindex("Sent: "):]
        if "Stopped: " in times:
            continue
        covered = covers(area, district)
        if covered is False:
            continue
        text = html.unescape(re.sub(r"<[^>]*>", " ", re.search(r"<content\b.*?</content>", entry, re.S)[0])).strip()
        headline = _short(text) if covered else f"Area unclear ({area}): {_short(text)}"
        result.append({"id": id_, "series": id_, "provider": "GOV.UK", "headline": headline, "titles": {},
                       "place": None if covered else NAME,
                       "severity": "Minor" if _TEST.search(text) else "Extreme", "expires": None})
    return sorted(result, key=lambda w: w["severity"] == "Minor")


def fetch(district: str, now: float) -> list:
    return parse(http.get(_URL).decode("utf-8"), district)
