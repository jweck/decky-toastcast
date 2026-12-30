# ToastCast

**Official alerts and live scores, right inside your game.** A free, open source plugin for Steam Deck and other SteamOS devices, built on [Decky Loader](https://decky.xyz).

## Why

You are deep in a gaming session. Headset on, locked in. Your phone is somewhere across the room, and the national alarm system has just pushed a warning to it: severe storm, flood, large fire. You miss it.

ToastCast closes this gap. It checks the official warnings for your area and shows new ones on the screen you are already looking at, on top of your game.

The same mechanism works for happier news too: how your team is doing in your favourite league. Kick-off, goals, red cards and the final score appear as they come in, and you never have to leave the game.

> **ToastCast is an extra, not a safety system.** It cannot reach you while the device is asleep or offline, and an alert can be late or missing. Always keep the alerts on your phone switched on.

**Status:** 0.1.0, an early version that has not been tested on a real Steam Deck yet. Testers are very welcome.

## What it does

**Official warnings** (off by default)

- Civil protection, weather, flood and police warnings for your district
- You choose the minimum severity and one of 8 languages
- Tells you when a warning is no longer listed

| Country | Status |
|---|---|
| Germany | Included, with the warnings behind the NINA app |
| United States | Planned next |
| United Kingdom | Planned |
| Your country | [Help add it](CONTRIBUTING.md#add-a-country) |

**Your teams**

- Follow any number of soccer teams across 24 leagues and competitions
- Alerts for match starting soon, kick-off, goals, ruled out goals, yellow and red cards, half time and full time
- Optional domestic cups and continental competitions
- Live scores and upcoming matches in the Quick Access menu

**News** (off by default)

- BBC headlines, worldwide or by region

After the Deck wakes from sleep, you get one summary per match instead of a burst of old alerts.

## Join in

ToastCast is open source, and it gets better with every country and every sport somebody adds. You know your national alarm system and your league best, so your help counts:

- **Add your country's alarm system.** This is the most valuable contribution. Even just [pointing to an official public feed](https://github.com/jweck/decky-toastcast/issues) helps.
- **Add a sport or a league.** Soccer is only the start.
- **Test it on your device** and report what works and what does not.
- **Share an idea.** What else is worth a toast in the middle of a game?

[CONTRIBUTING.md](CONTRIBUTING.md) shows where to start. If you like the idea, star the project and tell a friend who never hears their phone.

## Install

1. Install [Decky Loader](https://decky.xyz) and turn on Developer Mode in Decky's settings.
2. Build `out/toastcast.zip` (below) and copy it to the Deck.
3. In Decky's Developer settings, choose **Install Plugin from ZIP File**.
4. In Steam Settings > Notifications, set **Show Notification Toasts** to **Anytime**.

Step 4 is required. If toasts are off, or off during games, ToastCast stops completely, official warnings included, and tells you so in a toast and in its menu. It starts again by itself once you change the setting.

## Build

Needs Node, pnpm 9 and Python 3.10 or newer.

```sh
pnpm install
pnpm test
pnpm typecheck
pnpm run package
```

## Data sources and limits

- Scores come from ESPN's public but undocumented API. It has no guarantees and can change. All of its code is in `py_modules/live_alerts/espn.py`, so it can be swapped for another provider.
- Followed matches are checked every 30 seconds when live. Alerts also depend on how fast ESPN updates.
- News comes from BBC RSS feeds. They do not mark stories as "breaking", so alerts are for new headlines, at most two per check.
- A ruled out goal is announced only after two checks agree, because ESPN sometimes returns stale data.
- German warnings come from the service behind the NINA app and are checked once a minute.
- No account, API key or root access is needed. Requests go only to ESPN, the BBC and, if warnings are on, `warnung.bund.de`.

## License

[BSD 3-Clause](LICENSE). Use it, change it and share it.

Not affiliated with Valve, ESPN, the BBC, the BBK or any league.
