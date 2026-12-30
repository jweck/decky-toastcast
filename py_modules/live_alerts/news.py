"""BBC News RSS. Regex parsing: Decky's bundled Python may not include xml.etree."""
import html
import re
from email.utils import parsedate_to_datetime

from . import http

REGIONS = {
    "world": "Worldwide",
    "world/europe": "Europe",
    "uk": "United Kingdom",
    "world/us_and_canada": "US and Canada",
    "world/latin_america": "Latin America",
    "world/africa": "Africa",
    "world/asia": "Asia",
    "world/middle_east": "Middle East",
}
MAX_AGE = 2 * 3600
MAX_PER_POLL = 2


def _tag(item: str, name: str) -> str:
    match = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", item, re.S)
    if not match:
        return ""
    text = match.group(1).strip()
    cdata = re.fullmatch(r"<!\[CDATA\[(.*?)\]\]>", text, re.S)
    return (cdata.group(1) if cdata else html.unescape(text)).strip()


def parse(feed: str) -> list:
    items = []
    for raw in re.findall(r"<item\b[^>]*>(.*?)</item>", feed, re.S):
        title, link = _tag(raw, "title"), _tag(raw, "link")
        try:
            published = parsedate_to_datetime(_tag(raw, "pubDate")).timestamp()
        except (TypeError, ValueError, IndexError):
            continue
        if title and link.startswith("https://"):
            items.append({"id": _tag(raw, "guid").split("#")[0] or link,
                          "title": title, "summary": _tag(raw, "description"),
                          "link": link, "published": published})
    return items


def fetch(region: str) -> list:
    return parse(http.get(f"https://feeds.bbci.co.uk/news/{region}/rss.xml").decode("utf-8", "replace"))


def pick_new(items: list, seen, now: float) -> list:
    """Unseen recent stories, newest first. seen=None means first poll: stay silent."""
    if seen is None:
        return []
    fresh = [i for i in items if i["id"] not in seen and now - i["published"] <= MAX_AGE]
    return sorted(fresh, key=lambda i: -i["published"])[:MAX_PER_POLL]
