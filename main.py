import asyncio
import os
import time

import decky

from live_alerts import alerts, espn, germany, news, settings, warnings_de
from live_alerts.service import Service


class Plugin:
    async def _main(self):
        self.path = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")
        self.settings = settings.load(self.path)
        self.service = Service(self.settings, self._emit, decky.logger.warning)
        self.service.paused = True  # until the frontend has checked Steam's toast setting
        self.task = asyncio.get_running_loop().create_task(self.service.run())

    async def _unload(self):
        self.task.cancel()

    async def _emit(self, alert: dict):
        await decky.emit("live_alert", alert)

    async def set_toasts_on(self, on: bool) -> None:
        self.service.paused = on is not True

    async def get_options(self) -> dict:
        def options(values):
            return [{"id": key, "name": name} for key, name in values.items()]
        return {"leagues": options(espn.LEAGUES), "regions": options(news.REGIONS),
                "states": options(germany.STATES), "districts": options(germany.DISTRICTS),
                "levels": options(warnings_de.LEVELS), "languages": options(warnings_de.LANGUAGES)}

    async def get_settings(self) -> dict:
        return self.settings

    async def update_settings(self, patch: dict) -> dict:
        updated = settings.merge(self.settings, patch)
        settings.save(self.path, updated)
        self.settings = updated
        self.service.configure(updated)
        return updated

    async def get_teams(self, league: str) -> list:
        if league not in espn.LEAGUES:
            raise ValueError("unknown league")
        return await asyncio.to_thread(espn.fetch_teams, league)

    async def get_matches(self) -> dict:
        matches = [{"id": m["id"], "state": m["state"], "start": m["start"], "clock": m["clock"],
                    "text": f"{m['home']['name']} vs {m['away']['name']}" if m["state"] == "pre"
                    else alerts.score_line(m)}
                   for m in self.service.followed_matches()]
        # Live first, then upcoming, then the latest results.
        live = [m for m in matches if m["state"] == "in"]
        upcoming = [m for m in matches if m["state"] == "pre"][:4]
        finished = [m for m in matches if m["state"] == "post"][-2:]
        return {"matches": live + upcoming + finished, "error": self.service.error}

    async def get_warnings(self) -> dict:
        service, now = self.service, time.time()
        language = self.settings["warnings"]["language"]
        return {"checked": service.warnings_ok_at, "failed": service.warnings_failed,
                "warnings": [{"id": w["id"], "title": warnings_de.title(w, language),
                              "detail": " ".join(filter(None, (w["severity"], warnings_de.until(w, now))))}
                             for w in service.warnings if w["expires"] is None or w["expires"] > now]}
