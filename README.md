# ToastCast

**Official alerts and live scores, right inside your game.** A free, open source plugin for Steam Deck and other SteamOS devices, built on [Decky Loader](https://decky.xyz).

## Why

You are deep in a gaming session. Headset on, maybe with noise cancellation active, locked in. Your phone is somewhere across the room, and the national alarm system has just pushed a warning to it: severe storm, flood, large fire. You miss it.

ToastCast closes this gap. It checks the official warnings for your area and shows new ones on the screen you are already looking at, on top of your game.

The same mechanism works for happier news too: how your team is doing in your favourite league. Kick-off, goals, red cards and the final score appear as they come in, and you never have to leave the game.

> **ToastCast is an extra, not a safety system.** It only works while you are using the device: it pauses when Steam sees that nobody is there, and cannot reach you while the device is asleep or offline. A running game counts as active. Also, an alert can be late or missing. Always keep the alerts on your phone switched on.

**Status:** 0.8.0, an early version with little testing on real devices so far. Testers are very welcome.

## What it does

**Official warnings** (off by default)

- Warnings for your district, council area or county, with the minimum severity you choose
- Country and state are preset for you, and you can change them
- German warnings in 8 languages
- Extreme warnings also appear as a large red banner over the game for 30 seconds, while the game keeps running. You can switch the banner off
- Tells you when a warning is no longer listed

| Country | Status |
|---|---|
| Germany | Included: civil protection, weather, floods and police, from the service behind the NINA app |
| United Kingdom | Included: Emergency Alerts from GOV.UK, which are only sent when there is a danger to life |
| United States | Included: weather, floods and other warnings from the National Weather Service |
| Your country | [Help add it](CONTRIBUTING.md#add-a-country) |

**One switch for everything optional:** turn off "Sports and news" at the top of the menu and only official warnings remain. Your teams and news sources are kept.

**Your teams**

- One submenu per sport, each with its own teams and alerts
- Follow any number of teams: soccer in 24 leagues and competitions, ice hockey in the NHL and PWHL
- Soccer alerts for match starting soon, kick-off, goals, ruled out goals, yellow and red cards, half time and full time
- Ice hockey alerts for game starting soon, face-off, goals, the end of each period and the final score. The source does not name goal scorers.
- Optional domestic cups and continental competitions
- Live scores and upcoming matches in the Quick Access menu

**News** (off by default)

- BBC News in English, worldwide or by region, and tagesschau in German, by topic
- Open an alert to read the summary on the spot, without a website or cookie notice. The full article is one button away
- The latest five headlines of each source are in the menu

After the Deck wakes from sleep, you get one summary per match instead of a burst of old alerts.

## Join in

ToastCast is open source, and it gets better with every country and every sport somebody adds. You know your national alarm system and your league best, so your help counts:

- **Add your country's alarm system.** This is the most valuable contribution. Even just [pointing to an official public feed](https://github.com/jweck/decky-toastcast/issues) helps.
- **Add a sport or a league.** Soccer and ice hockey are only the start.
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
- News comes from the RSS feeds of the BBC and [tagesschau](https://www.tagesschau.de/infoservices/rssfeeds). tagesschau allows private, non-commercial use only. The feeds do not mark stories as "breaking", so alerts are for new headlines, at most two per source and check.
- A ruled out goal is announced only after two checks agree, because ESPN sometimes returns stale data.
- German warnings come from the service behind the NINA app, UK warnings from [GOV.UK Emergency Alerts](https://www.gov.uk/alerts), US warnings from the National Weather Service (`api.weather.gov`). They are checked once a minute.
- The US source does not carry every non-weather emergency, such as all AMBER or local police alerts.
- A US warning for part of a county is shown for the whole county, and a UK alert for part of a council area for the whole area.
- UK alerts name their area in words. When ToastCast cannot tell which council area is meant, for example for a stretch of a river, it shows the alert everywhere in the UK and says that the area is unclear.
- UK alerts are rare. Ordinary Met Office and flood warnings are not included. National tests count as minor, so you only see them with "Minor and above".
- To preset your state, ToastCast asks [GeoJS](https://www.geojs.io) where your internet address is. This happens only when warnings are on and no country is set yet. Only the country and state are kept, on your device. With a VPN the guess can be wrong.
- No account, API key or root access is needed. Requests go only to ESPN, the BBC and tagesschau if you switch them on, and, if warnings are on, `warnung.bund.de`, `www.gov.uk` or `api.weather.gov` and `get.geojs.io` as described above.

## License

[BSD 3-Clause](LICENSE). Use it, change it and share it.

UK alerts and council names contain public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/), from GOV.UK Emergency Alerts and the Office for National Statistics. Contains OS data © Crown copyright and database right 2026.

Not affiliated with or endorsed by Valve, ESPN, the BBC, tagesschau, the BBK, the UK government, the National Weather Service or any league.
