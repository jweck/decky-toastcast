"""News feeds (RSS). Regex parsing: Decky's bundled Python may not include xml.etree."""
import html
import re
from email.utils import parsedate_to_datetime

from . import http

# Per source: name, language, what its choice of feeds is called, and the feeds. The first feed is the default.
SOURCES = {
    "bbc": {"name": "BBC News", "language": "English", "label": "Region", "feeds": {
        "world": "Worldwide",
        "world/europe": "Europe",
        "uk": "United Kingdom",
        "world/us_and_canada": "US and Canada",
        "world/latin_america": "Latin America",
        "world/africa": "Africa",
        "world/asia": "Asia",
        "world/middle_east": "Middle East",
    }, "url": "https://feeds.bbci.co.uk/news/{}/rss.xml"},
    # Free for private, non-commercial use: https://www.tagesschau.de/infoservices/rssfeeds
    "tagesschau": {"name": "tagesschau", "language": "German", "label": "Topic", "feeds": {
        "": "Top stories",
        "inland/": "Germany",
        "ausland/": "World",
        "wirtschaft/": "Business",
        "wissen/": "Science",
        "sport/": "Sport",
    }, "url": "https://www.tagesschau.de/{}index~rss2.xml"},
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


def fetch(source: str, feed: str) -> list:
    return parse(http.get(SOURCES[source]["url"].format(feed)).decode("utf-8", "replace"))


def pick_new(items: list, seen, now: float) -> list:
    """Unseen recent stories, newest first. seen=None means first poll: stay silent."""
    if seen is None:
        return []
    fresh = [i for i in items if i["id"] not in seen and now - i["published"] <= MAX_AGE]
    return sorted(fresh, key=lambda i: -i["published"])[:MAX_PER_POLL]
