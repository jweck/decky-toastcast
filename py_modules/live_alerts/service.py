"""Decides what to poll and when. Uses wall-clock deadlines because asyncio
timers stop while the Deck is suspended."""
import asyncio
import time

from . import alerts, espn, news, warnings
from .countries import COUNTRIES

SCHEDULE_SECONDS = 30 * 60
LIVE_SECONDS = 30
WARNING_SECONDS = 60
RETRY_SECONDS = 2 * 60
ACTIVE_SECONDS = 6 * 3600  # live polling stops this long after the planned start


class Service:
    def __init__(self, settings: dict, emit, log, clock=time.time):
        self.emit, self.log, self.clock = emit, log, clock
        self.matches = {}   # id -> snapshot
        self.seen_at = {}   # id -> time of that snapshot
        self.held = set()   # matches whose last snapshot went backwards
        self.reminded = set()
        self.news = {}      # source -> what was seen, the latest stories, when to check next
        self.error = ""
        self.paused = False  # True while toasts are off or nobody uses the device
        self.configure(settings)

    def configure(self, settings: dict) -> None:
        old = getattr(self, "settings", None)
        self.settings = settings
        if old is None or (old["teams"], old["cups"]) != (settings["teams"], settings["cups"]):
            self.schedule_due = 0
            self.live_due = 0
        # After a break the first check is silent again, so no old headlines pile up.
        resumed = old is None or old["optional"] != settings["optional"]
        for key, chosen in settings["news"]["sources"].items():
            if resumed or old["news"]["sources"][key] != chosen:
                self.news[key] = {"seen": None, "items": [], "due": 0}
            elif old["news"]["interval"] != settings["news"]["interval"]:
                self.news[key]["due"] = 0
        if resumed:
            self.schedule_due = self.live_due = 0
        if old is None or old["warnings"] != settings["warnings"]:
            self.warnings_due = 0
            self.warnings = []
            self.warnings_ok_at = None
            self.warnings_failed = False
            # A new language alone must not repeat alerts already shown.
            if old is None or any(old["warnings"][k] != settings["warnings"][k]
                                  for k in ("enabled", "country", "district", "level")):
                self.tracker = warnings.Tracker()

    def _followed(self, match: dict) -> bool:
        ids = {t["id"] for t in self.settings["teams"]}
        return match["home"]["id"] in ids or match["away"]["id"] in ids

    def followed_matches(self) -> list:
        return sorted(filter(self._followed, self.matches.values()), key=lambda m: m["start"])

    def _leagues(self) -> list:
        leagues = {}
        for team in self.settings["teams"]:
            leagues[team["league"]] = None
            if self.settings["cups"]:
                leagues.update(dict.fromkeys(espn.CUPS.get(team["league"], [])))
        return list(leagues)

    def _is_active(self, match: dict, now: float) -> bool:
        lead = self.settings["lead_minutes"] * 60
        return match["state"] != "post" and -ACTIVE_SECONDS < match["start"] - now <= lead

    def _active_leagues(self, now: float) -> list:
        return list({m["league"]: None for m in self.followed_matches() if self._is_active(m, now)})

    async def _send(self, alert) -> None:
        if alert and self.settings["optional"] and self.settings["alerts"][alert["sport"]].get(alert["kind"], True):
            await self.emit(alert)

    async def _poll(self, leagues: list, live: bool) -> bool:
        results = await asyncio.gather(
            *(asyncio.to_thread(espn.fetch_matches, league, self.clock(), live)
              for league in leagues), return_exceptions=True)
        now, failed = self.clock(), []
        for league, result in zip(leagues, results):
            if isinstance(result, BaseException):
                failed.append(league)
                self.log(f"score update failed for {league}: {result!r}")
                continue
            for match in filter(self._followed, result):
                key, prev = match["id"], self.matches.get(match["id"])
                if not live and prev and self._is_active(prev, now):
                    continue  # the monthly list can lag behind the live one
                if alerts.regressed(prev, match) and key not in self.held:
                    self.held.add(key)  # believe it only when seen twice in a row
                    continue
                self.held.discard(key)
                changes = alerts.diff(prev, match, now - self.seen_at.get(key, now))
                self.matches[key], self.seen_at[key] = match, now
                for alert in changes:
                    await self._send(alert)
        # One unavailable cup is not an outage worth showing to the user.
        self.error = "Scores are unavailable right now" if failed and len(failed) == len(leagues) else ""
        return not self.error

    async def _remind(self, now: float) -> None:
        for match in self.followed_matches():
            alert = alerts.reminder(match, now, self.settings["lead_minutes"])
            # Keyed with the start time so a rescheduled match reminds again.
            key = (match["id"], match["start"])
            if alert and key not in self.reminded:
                self.reminded.add(key)
                await self._send(alert)

    def _prune(self, now: float) -> None:
        for key in [k for k, m in self.matches.items() if m["start"] < now - 2 * 86400]:
            del self.matches[key]
            self.seen_at.pop(key, None)
        self.reminded = {k for k in self.reminded if k[0] in self.matches}

    async def _poll_news(self, key: str, state: dict, now: float) -> None:
        source, feed = news.SOURCES[key], self.settings["news"]["sources"][key]["feed"]
        state["due"] = now + self.settings["news"]["interval"] * 60
        try:
            items = await asyncio.to_thread(news.fetch, key, feed)
        except Exception as error:
            self.log(f"news update failed for {key}: {error!r}")
            state["due"] = now + RETRY_SECONDS
            return
        if self.news[key] is not state or not self.settings["optional"]:
            return  # changed while loading
        items = [{**item, "source": source["name"]} for item in items]
        state["items"] = sorted(items, key=lambda i: -i["published"])[:5]  # for the menu
        new = news.pick_new(items, state["seen"], now)
        state["seen"] = (state["seen"] or set()) | {i["id"] for i in items}
        for item in new:
            await self.emit({"kind": "news", "title": f"📰 {source['name']}: {source['feeds'][feed]}",
                             "body": item["title"], "story": item})

    async def _poll_warnings(self, now: float) -> None:
        config = self.settings["warnings"]
        self.warnings_due = now + WARNING_SECONDS
        source, district, language = COUNTRIES[config["country"]], config["district"], config["language"]
        try:
            active = await asyncio.to_thread(source.fetch, district, now)
        except Exception as error:
            self.log(f"warning update failed: {error!r}")
            if self.settings["warnings"] == config:
                self.warnings_failed = True
            return  # keep the last known warnings; a failure is not an all-clear
        if self.settings["warnings"] != config:
            return  # settings changed while loading
        self.warnings, self.warnings_ok_at, self.warnings_failed = active, now, False
        new, over = self.tracker.update(active, config["level"])
        for warning in new:
            alert = warnings.started(warning, source.place(district), source.LINK, language, now)
            await self.emit({**alert, "severity": warning["severity"],
                             "banner": config["banner"] and warning["severity"] == "Extreme"})
        for warning in over:
            await self.emit(warnings.ended(warning, source.place(district), source.LINK, language))

    async def tick(self) -> None:
        if self.paused:
            return
        now = self.clock()
        config = self.settings["warnings"]
        if config["enabled"] and config["district"] and now >= self.warnings_due:
            await self._poll_warnings(now)
        if not self.settings["optional"]:
            return
        if self.settings["teams"]:
            if now >= self.schedule_due:
                self.schedule_due = now + SCHEDULE_SECONDS
                if not await self._poll(self._leagues(), live=False):
                    self.schedule_due = min(self.schedule_due, now + RETRY_SECONDS)
                self._prune(now)
            if now >= self.live_due:
                self.live_due = now + LIVE_SECONDS
                active = self._active_leagues(now)
                if active:
                    await self._poll(active, live=True)
            await self._remind(self.clock())
        for key, state in list(self.news.items()):
            if self.settings["news"]["sources"][key]["enabled"] and now >= state["due"]:
                await self._poll_news(key, state, now)

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception as error:
                self.log(f"update failed: {error!r}")
            await asyncio.sleep(3)
