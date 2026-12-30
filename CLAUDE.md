# ToastCast: official alerts and live scores for Decky

Decky Loader plugin for Steam Deck and other SteamOS devices. Its purpose: someone deep in a game with a headset on misses the national alarm pushed to their phone, so ToastCast shows it on the game screen. The same mechanism brings live scores of followed teams and, optionally, news headlines. National alarm systems are in scope for every country; Germany is the first one.

## Set up on a Mac

Needs Node 20 or newer, pnpm 9 and Python 3.10 or newer.

```sh
brew install node python
npm install -g pnpm@9
pnpm install
pnpm test
pnpm typecheck
pnpm run package
```

The last command writes `out/toastcast.zip`. The plugin itself only runs inside Decky, so the Mac is for editing, testing and building.

## Try it on the Deck

1. Copy `out/toastcast.zip` to the Deck.
2. In Decky, turn on Developer Mode, then choose Developer > Install Plugin from ZIP File.
3. Open ToastCast and press "Send a test alert".

## Layout

| Path | Purpose |
|---|---|
| `main.py` | Methods the interface can call, plugin start and stop |
| `py_modules/live_alerts/service.py` | What to poll and when |
| `py_modules/live_alerts/alerts.py` | Compares two match snapshots and returns alerts |
| `py_modules/live_alerts/espn.py` | Scores, leagues, cups and teams |
| `py_modules/live_alerts/news.py` | BBC RSS |
| `py_modules/live_alerts/warnings_de.py` | German warnings: fetch, parse, decide what is new or over |
| `py_modules/live_alerts/germany.py` | State and district codes |
| `py_modules/live_alerts/settings.py` | Defaults, validation, saving |
| `py_modules/live_alerts/http.py` | HTTPS GET |
| `src/index.tsx` | Quick Access menu and toasts |
| `tests/` | Unit tests, no network needed |

The backend sends every alert as a `live_alert` event: `{kind, title, body, link?}`. The frontend turns it into a toast.

## Rules worth knowing

- Use only Python modules that ship inside Decky's frozen Python. `xml.etree` may be missing, so RSS is parsed with regular expressions.
- Use wall-clock deadlines, not long `asyncio.sleep` calls. Timers stop while the Deck is suspended.
- ESPN rejects date ranges (HTTP 400). Ask for one month (`YYYYMM`) or one day (`YYYYMMDD`).
- ESPN's API is undocumented and can return stale data. A match that goes backwards must be seen twice before it is believed.
- The score decides goal alerts. Scorer details can arrive later than the score.
- The first sight of a match or news feed is silent. After a gap of more than 5 minutes, send one summary per match.
- A failed or malformed warning response is never an all-clear. Keep the old warnings and show the failure.
- A warning is reported as over only when its provider lists nothing, twice in a row.
- The plugin does not need root. Keep `flags` in `plugin.json` empty.
- Steam must show toasts at any time (`disable_all_toasts` and `disable_toasts_in_game` both off in `settingsStore.clientSettings`). Otherwise the frontend pauses the backend, which then makes no requests, and says why. The backend starts paused until the frontend has checked.
- Validate every setting in `settings.merge`.

## Status

Version 0.1.0.

- Checked against live ESPN data: goal counts matched the final score in 681 finished matches, and live full time and yellow card alerts arrived.
- German warnings: 400 of 401 districts answered live. Hanau is too new for the service, so it falls back to Main-Kinzig-Kreis.
- Not yet checked on a real Steam Deck: menu layout, controller navigation and toast appearance.

## Next

1. Official warnings for the US, then the UK (sources in `CONTRIBUTING.md`).
2. Test on a Steam Deck.
3. More sports.

The tested warning sources for other countries are listed in `CONTRIBUTING.md`.

No terms for reusing the German feed were found. Ask nina@bbk.bund.de before a store release. Warnings here are an extra and must never be presented as a replacement for phone or siren alerts.
