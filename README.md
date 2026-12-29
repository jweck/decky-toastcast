# ToastCast: live notifications for Decky

Toast notifications in Steam Gaming Mode for your favourite soccer teams, plus optional news headlines and official German warnings.

**Status:** 0.1.0, early version.

## Features

- Follow any number of teams across 24 leagues and competitions
- Alerts for match starting soon, kick-off, goals, ruled out goals, yellow and red cards, half time and full time, each with its own switch
- Optional domestic cups and continental competitions for the teams you follow
- Live scores and upcoming matches in the Quick Access menu
- Official German warnings for your district (civil protection, weather, floods, police), with a minimum severity and a choice of 8 languages (off by default)
- News headlines, worldwide or by region (off by default)
- One summary after the Deck wakes from sleep instead of a burst of old alerts

## Install

1. Install [Decky Loader](https://decky.xyz) and turn on Developer Mode in Decky's settings.
2. Build `out/toastcast.zip` (below) and copy it to the Deck.
3. In Decky's Developer settings, choose **Install Plugin from ZIP File**.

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
- German warnings come from the service behind the NINA app and are checked once a minute. **They are an extra, not a safety system.** Keep phone alerts on.
- Nothing is delivered while the Deck is asleep or offline.
- No account, API key or root access is needed. Requests go only to ESPN, the BBC and, if warnings are on, `warnung.bund.de`.

Not affiliated with Valve, ESPN, the BBC, the BBK or any league.
