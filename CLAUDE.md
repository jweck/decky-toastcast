# ToastCast: official alerts and live scores for Decky

Decky Loader plugin for Steam Deck and other SteamOS devices. Its purpose: someone deep in a game with a headset on misses the national alarm pushed to their phone, so ToastCast shows it on the game screen. The same mechanism brings live scores of followed teams and, optionally, news headlines. National alarm systems are in scope for every country; Germany, the UK and the US are included.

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
3. Open ToastCast and press "Send a test warning" under Warning options, or "Send a test banner" there, or "Send a test goal" under Reminder and test.

## Layout

| Path | Purpose |
|---|---|
| `main.py` | Methods the interface can call, plugin start and stop |
| `py_modules/live_alerts/service.py` | What to poll and when |
| `py_modules/live_alerts/alerts.py` | Compares two match snapshots and returns alerts |
| `py_modules/live_alerts/espn.py` | Scores, leagues, cups and teams |
| `py_modules/live_alerts/news.py` | News sources and their RSS feeds |
| `py_modules/live_alerts/warnings.py` | Shared by all countries: levels, texts, what is new or over |
| `py_modules/live_alerts/countries.py` | List of countries |
| `py_modules/live_alerts/warnings_de.py`, `warnings_uk.py`, `warnings_us.py` | Fetch and parse the warnings of one country |
| `py_modules/live_alerts/germany.py`, `uk.py`, `usa.py` | State or region, and district, council or county codes |
| `py_modules/live_alerts/locate.py` | Presets country and state |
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
- Settings hold `leagues` and `alerts` per sport. `settings.merge` still accepts the single `league` and flat `alerts` of 0.6.0 and earlier.
- `optional` switches off sports and news together. It must never affect warnings.
- A news alert opens `StoryWindow` with the summary from the feed, not the website, because cookie notices are hard to use with a controller. Do not click such notices away for the user.
- The banner and the news window use Steam's internal `CompositionStateStore` to be drawn over a game. Steam can change it, so the toast is always sent too. Every request must be released, or Steam's window stays on top of the game.
- Hockey ids carry the league (`nhl:10`), because soccer uses the same numbers. The winner of a shootout gets one extra goal in the score, which is not a goal alert. In the regular season, period 5 is the shootout.
- The first sight of a match or news feed is silent. After a gap of more than 5 minutes, send one summary per match.
- A failed or malformed warning response is never an all-clear. Keep the old warnings and show the failure.
- A warning is reported as over only when its provider lists nothing, twice in a row.
- The UK feed lists the last 20 alerts, past ones too. Running ones have no "Stopped:" in the summary, and an empty feed is an error. Areas are words, not codes. An unclear area alerts everyone in the UK and says so.
- The US feed still lists upgraded, expired and cancelled events for a while. The event code (VTEC) tells, and its number is the `series`, so a second tornado warning alerts again.
- Decky can take the menu apart at any time. Save every choice to the settings at once, never only in component state.
- The menu has one section per category, in this order: official warnings, news, sports. Inside, settings sit in groups that open and close (`Group`). Each category has its own icon and colour (`ICONS`).
- Match alerts show a badge with the club's two colours and short code. Do not use club crests: they are trademarks. Without colours in the data, the football is shown.
- The plugin does not need root. Keep `flags` in `plugin.json` empty.
- Steam must show toasts at any time (`disable_all_toasts` and `disable_toasts_in_game` both off in `settingsStore.clientSettings`). Otherwise the frontend pauses the backend, which then makes no requests, and says why. The backend starts paused until the frontend has checked.
- ToastCast works only while someone uses the device. Steam's `WebChat.RegisterForComputerActiveStateChange` tells (1 active, 2 idle). Whether every controller counts as use during a game is unchecked, so a running game always counts as active. After a pause, warnings still in force alert once.
- Validate every setting in `settings.merge`.

## Status

Version 0.8.0.

- Checked against live ESPN data: goal counts matched the final score in 681 finished matches, and live full time and yellow card alerts arrived.
- German warnings: 400 of 401 districts answered live. Hanau is too new for the service, so it falls back to Main-Kinzig-Kreis.
- UK warnings: the 18 alerts sent since 2021 were replayed as if running. 16 matched the right councils, 2 river areas were unclear. No alert was running, so a live one is still unseen.
- US warnings: all 56 states and territories answered live, and 100 sampled counties matched the nationwide feed.
- 0.1.0 loads on a Steam Machine. There, choosing a league or state had no effect. Since 0.2.0 both are saved, and on that device the league, team, state and district now stay.

## Next

1. More countries, see `CONTRIBUTING.md`.
2. Test on a Steam Deck and a Steam Machine.
3. More sports.

The tested warning sources for other countries are listed in `CONTRIBUTING.md`.

No terms for reusing the German feed were found. Ask nina@bbk.bund.de before a store release. Warnings here are an extra and must never be presented as a replacement for phone or siren alerts.
