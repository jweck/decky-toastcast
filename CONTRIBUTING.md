# Contributing to ToastCast

Thank you for helping. New countries, sports, bug reports, test results and ideas are all welcome. You do not need to write code to be useful.

- **Found a bug or have an idea?** [Open an issue](https://github.com/jweck/decky-toastcast/issues). For a bug, add your device, SteamOS version and Decky version.
- **Know an official warning feed?** Open an issue with the link, even if you do not want to build it.
- **Want to write code?** Fork the repository, make the change on a branch and open a pull request. For something big, open an issue first, so nobody does the same work twice.

## Set up

You need Node 20 or newer, pnpm 9 and Python 3.10 or newer.

```sh
pnpm install
pnpm test
pnpm typecheck
pnpm run package
```

The last command writes `out/toastcast.zip`, which you can install on your device as described in the [README](README.md#install). The tests need neither a Steam Deck nor a network connection.

[CLAUDE.md](CLAUDE.md) has a map of the files and the technical rules.

## Add a country

Germany, the United Kingdom and the United States are included. These are the sources in use and those that already answered in a test, all without a key:

| Country | Source |
|---|---|
| Germany | `https://warnung.bund.de/api31/dashboard/{ARS}.json`, ARS is 12 digits at district level, for example Hamburg `020000000000` |
| US | `https://api.weather.gov/alerts/active?zone={STATE}C{COUNTY}`, for example `TXC201`. Do not ask by state: a zone in the next state can cover the county too |
| UK | `https://www.gov.uk/alerts/feed.atom`, also lists past alerts, and names areas in words |
| Luxembourg | [LU-Alert on data.public.lu](https://data.public.lu/en/datasets/alertes-du-systeme-lu-alert/), CC BY |
| Europe, weather only | `https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-{country}`, needs credit and has redistribution rules |

Is your country missing? Look for an official feed that is public, free and needs no key. Many countries use the CAP format (Common Alerting Protocol). Check whether its terms allow reuse, and link them in your pull request.

1. **Source:** add a module like `py_modules/live_alerts/warnings_us.py`. It offers `NAME`, `STATE_LABEL`, `DISTRICT_LABEL`, `LINK`, `LANGUAGES`, `STATES`, `DISTRICTS`, `place(district)` and `fetch(district, now)`. A district code starts with the two-character code of its state. Keep the region list in its own file, like `usa.py`.
2. **Register it** in `countries.py`. The settings and the menu pick it up from there.
3. **Preset:** teach `locate.py` the country and its states, if you can.
4. **Tests:** add sample responses to `tests/`, including a failed and a malformed one.

`fetch` returns a list of `{id, provider, headline, titles, series, severity, expires}`. `series` is what stays the same when a warning is only reissued: it decides whether an alert is shown again. `Tracker` in `warnings.py` does the rest for every country.

### Rules for warnings

People may act on what they read here, so these are not optional:

- Use official sources only.
- A failed or malformed response is never an all-clear. Keep the old warnings and show that the update failed.
- When in doubt, alert. An unknown severity counts as severe.
- Never present ToastCast as a replacement for phone or siren alerts.

## Add a league or a sport

- **Soccer league:** add its ESPN code to `LEAGUES` in `py_modules/live_alerts/espn.py`, and its cups to `CUPS`.
- **Ice hockey league:** add its ESPN code to `LEAGUES` and to `HOCKEY` in the same file.
- **Another sport:** add it to `SPORTS` in `espn.py` and its alerts to `KINDS` in `alerts.py`, and the menu gets its own group. Scores, periods and events differ, so please open an issue first to agree on which moments deserve an alert.

## Add a news source

Add it to `SOURCES` in `py_modules/live_alerts/news.py`. It needs a public RSS feed with summaries, and terms that allow this use. The menu gets its own group for it.

## Before you open a pull request

- `pnpm test` and `pnpm typecheck` pass.
- The plugin still works without root, an account or an API key.
- New web addresses the plugin contacts are listed in the README.
- You say what you tested, and on which device.

By contributing, you agree that your work is published under the project's [BSD 3-Clause license](LICENSE).
