import asyncio
import os
import time

import decky

from live_alerts import alerts, espn, locate, news, settings, warnings
from live_alerts.countries import COUNTRIES
from live_alerts.service import Service


class Plugin:
    async def _main(self):
        self.path = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")
        self.settings = settings.load(self.path)
        self.service = Service(self.settings, self._emit, decky.logger.warning)
        self.service.paused = True  # until the frontend has checked toasts and activity
        self.task = asyncio.get_running_loop().create_task(self.service.run())

    async def _unload(self):
        self.task.cancel()

    async def _emit(self, alert: dict):
        await decky.emit("live_alert", alert)

    async def set_active(self, on: bool) -> None:
        """False while Steam would not show every toast, or while nobody uses the device."""
        self.service.paused = on is not True

    async def get_options(self) -> dict:
        def options(values):
            return [{"id": key, "name": name} for key, name in values.items()]
        return {"sports": [{"id": key, "name": name, "cups": any(espn.sport_of(league) == key for league in espn.CUPS),
                            "leagues": options({k: v for k, v in espn.LEAGUES.items() if espn.sport_of(k) == key}),
                            "alerts": options(alerts.KINDS[key])} for key, name in espn.SPORTS.items()],
                "news": [{"id": key, "name": s["name"], "language": s["language"], "label": s["label"],
                          "feeds": options(s["feeds"])} for key, s in news.SOURCES.items()],
                "levels": options(warnings.LEVELS),
                "countries": [{"id": key, "name": c.NAME, "state_label": c.STATE_LABEL, "district_label": c.DISTRICT_LABEL,
                               "states": options(c.STATES), "districts": options(c.DISTRICTS),
                               "languages": options(c.LANGUAGES)} for key, c in COUNTRIES.items()]}

    async def get_settings(self) -> dict:
        return self.settings

    async def update_settings(self, patch: dict) -> dict:
        updated = settings.merge(self.settings, patch)
        settings.save(self.path, updated)
        self.settings = updated
        self.service.configure(updated)
        return updated

    async def detect_region(self, steam_country: str, time_zone: str) -> dict:
        """Presets country and state. Never changes a country that is already set."""
        if not self.settings["warnings"]["country"]:
            country, state = await asyncio.to_thread(
                locate.locate, str(steam_country or ""), str(time_zone or ""), decky.logger.warning)
            if country and not self.settings["warnings"]["country"]:
                return await self.update_settings({"warnings": {"country": country, "state": state}})
        return self.settings

    async def get_teams(self, league: str) -> list:
        if league not in espn.LEAGUES:
            raise ValueError("unknown league")
        return await asyncio.to_thread(espn.fetch_teams, league)

    async def get_matches(self) -> dict:
        matches = [{"id": m["id"], "state": m["state"], "start": m["start"], "clock": m["clock"],
                    "text": f"{m['home']['name']} vs {m['away']['name']}" if m["state"] == "pre"
                    else alerts.score_line(m), "badges": alerts.badges(m), "sport": m["sport"]}
                   for m in self.service.followed_matches()]
        # Live first, then upcoming, then the latest results.
        live = [m for m in matches if m["state"] == "in"]
        # Each sport keeps a place, so that frequent games of one do not push out the others.
        planned = [m for m in matches if m["state"] == "pre"]
        first = {m["sport"]: m for m in reversed(planned)}.values()
        others = [m for m in planned if m not in first]
        upcoming = sorted([*first, *others[:max(0, 4 - len(first))]], key=lambda m: m["start"])
        finished = [m for m in matches if m["state"] == "post"][-2:]
        return {"matches": live + upcoming + finished, "error": self.service.error}

    async def get_news(self) -> list:
        stories = [story for state in self.service.news.values() for story in state["items"]]
        return sorted(stories, key=lambda s: -s["published"])

    async def get_warnings(self) -> dict:
        service, now = self.service, time.time()
        language = self.settings["warnings"]["language"]
        return {"checked": service.warnings_ok_at, "failed": service.warnings_failed,
                "warnings": [{"id": w["id"], "title": warnings.title(w, language),
                              "detail": " ".join(filter(None, (w["severity"], warnings.until(w, now))))}
                             for w in service.warnings if w["expires"] is None or w["expires"] > now]}
