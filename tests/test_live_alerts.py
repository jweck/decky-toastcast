import asyncio
import copy
import json
import pathlib
import sys
import tempfile
import unittest
import zlib
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "py_modules"))
from live_alerts import alerts, countries, espn, germany, http, locate, news, settings, uk, usa, warnings, warnings_de, warnings_uk, warnings_us  # noqa: E402
from live_alerts.service import Service  # noqa: E402

START = 1_798_300_800.0  # 2026-12-26T16:00:00Z


def detail(kind, team="1", minute="10'", player="A. Player"):
    flag = {"goal": "scoringPlay", "yellow": "yellowCard", "red": "redCard"}[kind]
    return {flag: True, "team": {"id": team}, "clock": {"displayValue": minute},
            "athletesInvolved": [{"shortName": player}]}


def event(state="in", score=(0, 0), details=(), name="STATUS_IN_PROGRESS", completed=False):
    def side(where, id_, team, goals):
        return {"homeAway": where, "score": str(goals),
                "team": {"id": id_, "displayName": team}}
    return {"id": "9", "date": "2026-12-26T16:00Z", "competitions": [{
        "status": {"displayClock": "10'", "type": {"state": state, "name": name, "completed": completed}},
        "competitors": [side("home", "1", "Reds", score[0]), side("away", "2", "Blues", score[1])],
        "details": list(details)}]}


def match(*args, **kwargs):
    return espn.parse_event(event(*args, **kwargs), "eng.1")


def kinds(prev, cur, gap=30):
    return [a["kind"] for a in alerts.diff(prev, cur, gap)]


class Alerts(unittest.TestCase):
    def test_goal_names_scorer(self):
        [a] = alerts.diff(match(), match(score=(1, 0), details=[detail("goal")]), 30)
        self.assertEqual(a["title"], "⚽ GOAL! Reds")
        self.assertEqual(a["body"], "Reds 1-0 Blues · 10' A. Player")

    def test_late_scorer_details_do_not_repeat_or_mislabel(self):
        bare = match(score=(1, 0))
        self.assertNotIn("·", alerts.diff(match(), bare, 30)[0]["body"])
        self.assertEqual(kinds(bare, match(score=(1, 0), details=[detail("goal")])), [])

    def test_ruled_out_goal(self):
        self.assertIn("ruled out", alerts.diff(match(score=(1, 0)), match(), 30)[0]["title"])

    def test_cards_once_even_if_corrected(self):
        one = match(details=[detail("yellow")])
        self.assertEqual(kinds(match(), one), ["yellow"])
        self.assertEqual(kinds(one, match(details=[detail("yellow", minute="11'", player="B")])), [])
        self.assertEqual(kinds(one, match(details=[detail("yellow"), detail("red", "2")])), ["red"])

    def test_states(self):
        pre = match("pre", name="STATUS_SCHEDULED")
        self.assertEqual(kinds(pre, match()), ["kickoff"])
        half = match(name="STATUS_HALFTIME")
        self.assertEqual(kinds(match(), half), ["halftime"])
        self.assertEqual(kinds(half, half), [])
        self.assertEqual(kinds(match(), match("post", completed=True)), ["fulltime"])
        [a] = alerts.diff(pre, match("post", name="STATUS_POSTPONED"), 30)
        self.assertEqual(a["title"], "⚠️ Match postponed")

    def test_first_sight_silent_and_wake_is_one_alert(self):
        busy = match(score=(2, 1), details=[detail("yellow"), detail("red")])
        self.assertEqual(kinds(None, busy), [])
        self.assertEqual(len(kinds(match(), busy, gap=3600)), 1)


def game(period=1, score=(0, 0), state="in", name="STATUS_IN_PROGRESS", detail="", season=2):
    raw = event(state, score, name=name, completed=state == "post")
    raw["competitions"][0]["status"]["period"] = period
    raw["competitions"][0]["status"]["type"]["detail"] = detail
    raw["season"] = {"type": season}
    return espn.parse_event(raw, "nhl")


class NewsAndOptional(unittest.TestCase):
    def service(self, patch):
        self.now, self.sent, self.calls = [START], [], []

        async def emit(alert):
            self.sent.append(alert)

        def fetch(source, feed):
            self.calls.append((source, feed))
            return [{"id": f"{source}{self.now[0]}", "title": source, "summary": "", "link": "https://x.test", "published": self.now[0]}]

        self.fetch = fetch
        return Service(settings.merge(settings.DEFAULTS, patch), emit, lambda _: None, clock=lambda: self.now[0])

    def tick(self, service, seconds=0):
        self.now[0] += seconds
        self.calls.clear()
        self.sent.clear()
        with mock.patch.object(news, "fetch", self.fetch), \
                mock.patch.object(warnings_de, "fetch", lambda *_: [
                    {"id": str(self.now[0]), "series": str(self.now[0]), "provider": "X", "headline": "h", "titles": {},
                     "severity": "Severe", "expires": None}]), \
                mock.patch.object(espn, "fetch_matches", lambda *_: self.calls.append("scores") or []):
            asyncio.run(service.tick())

    def test_settings_from_0_7_carry_over(self):
        saved = settings.merge(settings.DEFAULTS, {"news": {"enabled": True, "region": "uk", "interval": 30}})
        self.assertEqual(saved["news"], {"interval": 30, "sources": {
            "bbc": {"enabled": True, "feed": "uk"}, "tagesschau": {"enabled": False, "feed": ""}}})
        self.assertIs(saved["optional"], True)
        self.assertEqual(settings.merge(settings.DEFAULTS, saved), saved)
        bad = settings.merge(saved, {"optional": 0, "news": {"sources": {"x": {"enabled": True}, "bbc": {"feed": "../"}, "tagesschau": 1}}})
        self.assertEqual(bad, saved)

    def test_each_source_on_its_own(self):
        both = {"news": {"sources": {"bbc": {"enabled": True}, "tagesschau": {"enabled": True, "feed": "inland/"}}}}
        service = self.service(both)
        self.tick(service)
        self.assertEqual((self.calls, self.sent), ([("bbc", "world"), ("tagesschau", "inland/")], []))  # silent at first
        self.tick(service, 901)
        self.assertEqual([a["title"] for a in self.sent], ["📰 BBC News: Worldwide", "📰 tagesschau: Germany"])
        service.configure(settings.merge(service.settings, {"news": {"sources": {"tagesschau": {"feed": "sport/"}}}}))
        self.tick(service, 1)
        self.assertEqual((self.calls, self.sent), ([("tagesschau", "sport/")], []))

    def test_optional_off_keeps_only_warnings(self):
        service = self.service({"news": {"sources": {"bbc": {"enabled": True}}},
                                "teams": [{"id": "1", "name": "Reds", "league": "eng.1"}],
                                "warnings": {"enabled": True, "country": "de", "district": "02000"}})
        self.tick(service)
        self.assertIn("scores", self.calls)
        service.configure(settings.merge(service.settings, {"optional": False}))
        self.tick(service, 7200)
        self.assertEqual(self.calls, [])
        self.assertIn("warning", [a["kind"] for a in self.sent])
        asyncio.run(service._send(alerts._alert("goal", "", "", game())))
        self.assertNotIn("goal", [a["kind"] for a in self.sent])
        service.configure(settings.merge(service.settings, {"optional": True}))
        self.tick(service, 7200)
        self.assertIn("scores", self.calls)
        self.assertNotIn("news", [a["kind"] for a in self.sent])  # no pile of old headlines


class PerSport(unittest.TestCase):
    def test_settings_from_0_6_carry_over(self):
        old = {"league": "pwhl", "alerts": {"goal": False, "yellow": False, "halftime": True, "bogus": True}}
        saved = settings.merge(settings.DEFAULTS, old)
        self.assertEqual(saved["leagues"], {"soccer": "eng.1", "hockey": "pwhl"})
        self.assertNotIn("league", saved)
        for sport in ("soccer", "hockey"):
            self.assertEqual(set(saved["alerts"][sport]), set(alerts.KINDS[sport]))
            self.assertIs(saved["alerts"][sport]["goal"], False)
            self.assertIs(saved["alerts"][sport]["halftime"], True)
            self.assertIs(saved["alerts"][sport]["fulltime"], True)
        self.assertIs(saved["alerts"]["soccer"]["yellow"], False)
        self.assertEqual(settings.merge(settings.DEFAULTS, saved), saved)

    def test_one_sport_does_not_change_the_other(self):
        saved = settings.merge(settings.DEFAULTS, {"alerts": {"hockey": {"goal": False, "red": True, "x": 1}, "chess": {"goal": True}},
                                                   "leagues": {"soccer": "ger.1", "hockey": ["nhl"]}})
        self.assertEqual((saved["alerts"]["soccer"]["goal"], saved["alerts"]["hockey"]["goal"]), (True, False))
        self.assertNotIn("red", saved["alerts"]["hockey"])
        self.assertNotIn("chess", saved["alerts"])
        self.assertEqual(saved["leagues"], {"soccer": "ger.1", "hockey": "nhl"})
        self.assertIs(settings.DEFAULTS["alerts"]["hockey"]["goal"], True)

    def test_switched_off_alerts_stay_silent(self):
        sent = []

        async def emit(alert):
            sent.append((alert["sport"], alert["kind"]))

        config = settings.merge(settings.DEFAULTS, {"alerts": {"hockey": {"goal": False}}})
        service = Service(config, emit, lambda _: None, clock=lambda: START)
        for match in (game(), espn.parse_event(event("in", (0, 0)), "eng.1")):
            asyncio.run(service._send(alerts._alert("goal", "", "", match)))
        self.assertEqual(sent, [("soccer", "goal")])

    def test_banner_only_for_extreme_warnings_and_when_on(self):
        for on in (True, False):
            sent = []

            async def emit(alert):
                sent.append((alert["severity"], alert["banner"]))

            found = [{"id": level, "series": level, "provider": "X", "headline": level, "titles": {}, "severity": level, "expires": None}
                     for level in ("Extreme", "Severe", "Odd")]
            config = settings.merge(settings.DEFAULTS, {"warnings": {"enabled": True, "country": "us", "district": "48201", "banner": on}})
            service = Service(config, emit, lambda _: None, clock=lambda: START)
            with mock.patch.object(warnings_us, "fetch", lambda *_: found):
                asyncio.run(service.tick())
            self.assertEqual(sorted(sent), [("Extreme", on), ("Odd", False), ("Severe", False)])


class Hockey(unittest.TestCase):
    def titles(self, prev, cur):
        return [a["title"] for a in alerts.diff(prev, cur, 30)]

    def test_game(self):
        self.assertEqual(self.titles(game(0, state="pre", name="STATUS_SCHEDULED"), game()), ["▶️ Face-off"])
        self.assertEqual(self.titles(game(), game(score=(1, 0))), ["🏒 GOAL! Reds"])
        over = game(name="STATUS_END_PERIOD", detail="End of 1st")
        self.assertEqual(self.titles(game(), over), ["⏸️ End of 1st period"])
        self.assertEqual(self.titles(over, over), [])
        self.assertEqual(self.titles(over, game(2)), [])
        self.assertEqual(self.titles(game(1), game(2)), ["▶️ 2nd period"])  # break missed
        self.assertEqual(self.titles(game(3), game(3, state="post", name="STATUS_FINAL", detail="Final")), ["🏁 Final"])

    def test_overtime_and_shootout(self):
        def final(period, detail, season=2):
            return game(period, (3, 2), "post", "STATUS_FINAL", detail, season)
        self.assertEqual(self.titles(game(4, (2, 2)), final(4, "Final/OT")), ["🏒 GOAL! Reds", "🏁 Final after overtime"])
        self.assertEqual(self.titles(game(5, (2, 2)), final(5, "Final/SO")), ["🏁 Final after a shootout"])
        self.assertEqual(self.titles(game(5, (2, 2)), game(5, (3, 2))), [])
        self.assertEqual(self.titles(game(5, (2, 2), season=3), final(5, "Final/2OT", 3)),
                         ["🏒 GOAL! Reds", "🏁 Final after overtime"])

    def test_ids_do_not_clash_with_soccer(self):
        self.assertEqual(game()["home"]["id"], "nhl:1")
        teams = [{"id": "10", "name": "Huracan", "league": "arg.1"}, {"id": "nhl:10", "name": "Montreal", "league": "nhl"},
                 {"id": "10", "name": "bad", "league": "nhl"}, {"id": "nhl:10", "name": "bad", "league": "eng.1"},
                 {"id": "pwhl:x", "name": "bad", "league": "pwhl"}, {"id": "1", "name": "bad", "league": ["nhl"]}]
        saved = settings.merge(settings.DEFAULTS, {"teams": teams})["teams"]
        self.assertEqual([t["name"] for t in saved], ["Huracan", "Montreal"])


class Badges(unittest.TestCase):
    def team(self, **kwargs):
        return {"id": "5", "abbreviation": "abc", "color": "FFFFFF", "alternateColor": "DA0308", **kwargs}

    def test_text_uses_the_second_colour_only_when_readable(self):
        self.assertEqual(espn.badge(self.team()),
                         {"code": "ABC", "color": "#ffffff", "second": "#da0308", "text": "#da0308"})
        self.assertEqual(espn.badge(self.team(alternateColor="ffff00"))["text"], "#000000")
        self.assertEqual(espn.badge(self.team(color="000055", alternateColor=None))["text"], "#ffffff")
        self.assertEqual(espn.badge(self.team(id="122"))["code"], "KÖL")

    def test_bad_data_gives_no_badge(self):
        for bad in ({"color": None}, {"color": "red;x:url(y)"}, {"abbreviation": ""}):
            self.assertIsNone(espn.badge(self.team(**bad)))

    def test_goal_shows_the_scorer_and_kickoff_shows_both(self):
        def colored(*args, **kwargs):
            raw = event(*args, **kwargs)
            for side, code in zip(raw["competitions"][0]["competitors"], ("RED", "BLU")):
                side["team"].update(abbreviation=code, color="112233", alternateColor="ffffff")
            return espn.parse_event(raw, "eng.1")
        [goal] = alerts.diff(colored(), colored(score=(0, 1)), 30)
        self.assertEqual([b["code"] for b in goal["badges"]], ["BLU"])
        [kickoff] = alerts.diff(colored("pre"), colored(), 30)
        self.assertEqual([b["code"] for b in kickoff["badges"]], ["RED", "BLU"])
        self.assertEqual(alerts.diff(match("pre"), match(), 30)[0]["badges"], [])


class Parsing(unittest.TestCase):
    def test_bad_event_is_skipped(self):
        self.assertEqual(len(espn.parse_scoreboard({"events": [{}, event()]}, "eng.1")), 1)

    def test_start_time(self):
        self.assertEqual(match()["start"], START)

    def test_news(self):
        feed = """<item><title><![CDATA[A & B]]></title><link>https://x.test/1</link>
        <guid isPermaLink="false">https://x.test/1#0</guid><pubDate>Sat, 26 Dec 2026 16:00:00 GMT</pubDate></item>
        <item><title>Q &amp; A</title><link>javascript:x</link><pubDate>Sat, 26 Dec 2026 16:00:00 GMT</pubDate></item>"""
        [item] = news.parse(feed)
        self.assertEqual(item["summary"], "")
        with_text = feed.replace("<link>https", "<description><![CDATA[Why & how]]></description><link>https", 1)
        self.assertEqual(news.parse(with_text)[0]["summary"], "Why & how")
        self.assertEqual((item["title"], item["id"]), ("A & B", "https://x.test/1"))
        self.assertEqual(news.pick_new([item], None, START), [])
        self.assertEqual(news.pick_new([item], set(), START + 60), [item])
        self.assertEqual(news.pick_new([item], {item["id"]}, START + 60), [])
        self.assertEqual(news.pick_new([item], set(), START + 9000), [])


class Settings(unittest.TestCase):
    def test_german_clubs_have_their_own_names(self):
        team = {"id": "122", "displayName": "FC Cologne", "shortDisplayName": "Cologne"}
        teams = espn.parse_teams({"sports": [{"leagues": [{"teams": [{"team": team}]}]}]}, "ger.1")
        self.assertEqual(teams, [{"id": "122", "name": "1. FC Köln", "badge": None}])
        raw = event()
        raw["competitions"][0]["competitors"][0]["team"] = team
        match = espn.parse_event(raw, "ger.1")
        self.assertIn("Köln", (match["home"]["name"], match["away"]["name"]))
        # A team followed before the names were corrected.
        saved = settings.merge(settings.DEFAULTS, {"teams": [{"id": "122", "name": "FC Cologne", "league": "ger.1"}]})
        self.assertEqual(saved["teams"][0]["name"], "1. FC Köln")

    def test_round_trip_and_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/a/settings.json"
            good = settings.merge(settings.DEFAULTS, {
                "teams": [{"id": "1", "name": "Reds", "league": "eng.1"}, {"id": "../x", "league": "eng.1"}],
                "lead_minutes": 999, "alerts": {"goal": False, "bogus": True}})
            settings.save(path, good)
            self.assertEqual(settings.load(path), good)
            self.assertEqual((len(good["teams"]), good["lead_minutes"]), (1, 15))
            self.assertNotIn("bogus", good["alerts"])
            pathlib.Path(path).write_text("{broken")
            self.assertEqual(settings.load(path), settings.DEFAULTS)


class Polling(unittest.TestCase):
    def test_full_match(self):
        config = copy.deepcopy(settings.DEFAULTS)
        config["teams"] = [{"id": "1", "name": "Reds", "league": "eng.1"}]
        config["cups"] = False
        now, sent, calls, current = [START - 3600], [], [], [match("pre")]

        async def emit(alert):
            sent.append(alert["kind"])

        def fetch(league, _now, live):
            calls.append(live)
            if isinstance(current[0], Exception):
                raise current[0]
            return [current[0]]

        service = Service(config, emit, lambda _: None, clock=lambda: now[0])

        def step(at, snapshot):
            now[0], current[0] = at, snapshot
            asyncio.run(service.tick())

        with mock.patch.object(espn, "fetch_matches", fetch):
            step(START - 3600, match("pre"))
            step(START - 3500, match("pre"))
            self.assertEqual(calls, [False])  # nothing near: no live polling
            step(START - 600, match("pre"))
            step(START - 560, match("pre"))
            self.assertEqual(sent, ["reminder"])
            step(START - 30, match("pre"))
            step(START + 5, match())
            step(START + 40, OSError("offline"))
            self.assertTrue(service.error)
            step(START + 80, match(score=(0, 1)))
            self.assertFalse(service.error)
            step(START + 115, match())  # one stale response
            step(START + 150, match(score=(0, 1)))
            self.assertEqual(sent[-1], "goal")
            step(START + 185, match("post", score=(0, 1), completed=True))
            count = len(calls)
            step(START + 220, match("post", score=(0, 1), completed=True))
            self.assertEqual(len(calls), count)  # finished: stop live polling
        self.assertEqual(sent[0], "reminder")
        self.assertEqual(sent, ["reminder", "kickoff", "goal", "fulltime"])

    def test_paused_makes_no_requests_and_catches_up(self):
        config = settings.merge(settings.DEFAULTS, {
            "teams": [{"id": "1", "name": "Reds", "league": "eng.1"}], "cups": False, "news": {"enabled": True},
            "warnings": {"enabled": True, "district": "02000"}})
        now, sent, calls = [START], [], []

        async def emit(alert):
            sent.append(alert["kind"])

        def fetch(*_):
            calls.append("scores")
            return [match(score=(0, 0) if now[0] == START else (2, 1))]

        def get(_url):
            calls.append("warnings")
            return json.dumps([warning()] if now[0] > START else []).encode()

        service = Service(config, emit, lambda _: None, clock=lambda: now[0])
        with mock.patch.object(espn, "fetch_matches", fetch), mock.patch.object(warnings_de.http, "get", get), \
                mock.patch.object(news, "fetch", lambda *_: []):
            asyncio.run(service.tick())
            self.assertTrue(calls)
            calls.clear()
            service.paused, now[0] = True, START + 1800
            asyncio.run(service.tick())
            self.assertEqual((calls, sent), ([], []))
            service.paused = False
            asyncio.run(service.tick())
        self.assertEqual(sent.count("warning"), 1)
        self.assertEqual(len(sent), 2)  # and one summary for the match

    def test_ruled_out_goal_needs_two_polls(self):
        config = copy.deepcopy(settings.DEFAULTS)
        config["teams"] = [{"id": "1", "name": "Reds", "league": "eng.1"}]
        now, sent, current = [START], [], [None]

        async def emit(alert):
            sent.append(alert["title"])

        service = Service(config, emit, lambda _: None, clock=lambda: now[0])
        with mock.patch.object(espn, "fetch_matches", lambda *_: [current[0]]):
            for n, score in enumerate([(1, 0), (0, 0), (0, 0), (0, 0)]):
                now[0], current[0] = START + n * 31, match(score=score)
                asyncio.run(service.tick())
        self.assertEqual(sent, ["❌ Goal ruled out: Reds"])

    def test_date_keys(self):
        self.assertEqual(espn.date_keys(START, True), ["20261225", "20261226"])
        self.assertEqual(espn.date_keys(START, False), ["202612", "202701"])
        self.assertEqual(espn.date_keys(START - 10 * 86400, False), ["202612"])


def warning(id_="a", severity="Severe", title="STURM", provider="DWD", kind="Alert", expires="2026-12-26T20:00:00+01:00"):
    return {"id": id_, "i18nTitle": {"de": title, "en": "Storm"}, "expires": expires,
            "payload": {"data": {"headline": title, "provider": provider, "severity": severity, "msgType": kind}}}


class Warnings(unittest.TestCase):
    def run_polls(self, *polls, level="Severe"):
        tracker, out = warnings.Tracker(), []
        for poll in polls:
            new, over = tracker.update(warnings_de.parse(poll, START), level)
            out.append(([w["id"] for w in new], [w["id"] for w in over]))
        return out

    def test_districts(self):
        self.assertEqual(len(germany.DISTRICTS), 401)
        self.assertEqual({d[:2] for d in germany.DISTRICTS}, set(germany.STATES))

    def test_parse_skips_cancelled_and_expired(self):
        old = "2026-12-26T10:00:00+01:00"
        self.assertEqual(warnings_de.parse([warning(kind="Cancel"), warning(expires=old)], START), [])
        self.assertEqual(len(warnings_de.parse([warning(expires=None)], START)), 1)
        for bad in ({}, [{}]):
            with self.assertRaises((ValueError, KeyError)):
                warnings_de.parse(bad, START)

    def test_new_district_falls_back_to_former_one(self):
        def get(url):
            if "/06435" in url:
                return json.dumps([warning()]).encode()
            raise HTTPError(url, 404, "Not Found", {}, None)

        with mock.patch.object(warnings_de.http, "get", get):
            self.assertEqual(len(warnings_de.fetch("06415", START)), 1)
            with self.assertRaises(HTTPError):
                warnings_de.fetch("02000", START)

    def test_level_and_unknown_severity(self):
        self.assertEqual(self.run_polls([warning(severity="Moderate")]), [([], [])])
        self.assertEqual(self.run_polls([warning(severity="Unknown")]), [(["a"], [])])

    def test_reissue_is_silent_but_escalation_is_not(self):
        self.assertEqual(self.run_polls([warning("a")], [warning("b")], [warning("c", "Extreme")]),
                         [(["a"], []), ([], []), (["c"], [])])

    def test_end_needs_two_polls_and_no_remaining_warning(self):
        self.assertEqual(self.run_polls([warning()], [], []), [(["a"], []), ([], []), ([], ["a"])])
        self.assertEqual(self.run_polls([warning()], [], [warning()], []), [(["a"], []), ([], []), ([], []), ([], [])])
        downgraded = [warning("b", "Moderate")]
        self.assertEqual(self.run_polls([warning()], downgraded, downgraded)[1:], [([], []), ([], [])])

    def test_service_failure_is_not_an_all_clear(self):
        config = settings.merge(settings.DEFAULTS, {"warnings": {"enabled": True, "district": "02000"}})
        now, sent, reply = [START], [], [None]

        async def emit(alert):
            sent.append((alert["title"], alert["body"]))

        def get(_url):
            if isinstance(reply[0], Exception):
                raise reply[0]
            return json.dumps(reply[0]).encode()

        service = Service(config, emit, lambda _: None, clock=lambda: now[0])
        with mock.patch.object(warnings_de.http, "get", get):
            for step in ([warning()], OSError("offline"), OSError("offline"), OSError("offline")):
                reply[0] = step
                asyncio.run(service.tick())
                now[0] += 61
            self.assertTrue(service.warnings_failed)
            self.assertEqual((len(service.warnings), len(sent)), (1, 1))
            self.assertEqual(sent[0][0], "⚠️ Severe warning: Hamburg")
            self.assertTrue(sent[0][1].startswith("Storm · until "))
            service.configure(settings.merge(config, {"warnings": {"language": "de"}}))
            reply[0] = [warning()]
            asyncio.run(service.tick())
            self.assertEqual(len(sent), 1)


def us_alert(id_="a", action="NEW", number="0001", event="Tornado Warning", severity="Extreme", same=("048201",),
             ends="2026-12-26T18:00:00Z", vtec=True, **extra):
    codes = {"VTEC": [f"/O.{action}.KHGX.TO.W.{number}.261226T1600Z-261226T1800Z/"]} if vtec else {}
    return {"properties": {"id": id_, "status": "Actual", "messageType": "Alert", "event": event,
                           "severity": severity, "geocode": {"SAME": list(same)}, "parameters": codes,
                           "references": [], "ends": ends, "expires": "2026-12-26T17:00:00Z", **extra}}


class UnitedStates(unittest.TestCase):
    def parse(self, *found, now=START):
        return warnings_us.parse({"features": list(found)}, "48201", now)

    def test_counties(self):
        self.assertEqual((len(usa.STATES), len(usa.COUNTIES)), (56, 3233))
        self.assertEqual({c[:2] for c in usa.COUNTIES}, set(usa.STATES))
        self.assertEqual(warnings_us.place("48201"), "Harris County, TX")

    def test_only_own_county(self):
        self.assertEqual(self.parse(us_alert(same=["048203"])), [])
        for codes in (["048203", "048201"], ["048000"], []):
            self.assertEqual(len(self.parse(us_alert(same=codes))), 1)

    def test_tests_cancelled_upgraded_and_expired_are_left_out(self):
        self.assertEqual(self.parse(us_alert(status="Test"), us_alert(messageType="Cancel"), us_alert(action="CAN"),
                                    us_alert(action="EXP"), us_alert(action="UPG"),
                                    us_alert(ends="2026-12-26T15:00:00Z")), [])

    def test_end(self):
        self.assertIsNone(self.parse(us_alert(ends=None))[0]["expires"])  # until further notice
        self.assertEqual(self.parse(us_alert(ends=None, vtec=False))[0]["expires"], START + 3600)
        self.assertEqual(self.parse(us_alert(ends=None, vtec=False), now=START + 3600), [])

    def test_malformed_response_raises(self):
        for bad in ({}, [], {"features": [{}]}):
            with self.assertRaises((KeyError, TypeError)):
                warnings_us.parse(bad, "48201", START)

    def test_update_is_silent_but_a_second_tornado_is_not(self):
        tracker, new = warnings.Tracker(), []
        for poll in (us_alert("a"), us_alert("b", "CON"), us_alert("c", number="0002")):
            new.append([w["id"] for w in tracker.update(self.parse(poll), "Severe")[0]])
        self.assertEqual(new, [["a"], [], ["c"]])

    def test_update_without_event_code_follows_references(self):
        first = [{"identifier": "a", "sent": "2026-12-26T15:00:00Z"}, {"identifier": "b", "sent": "2026-12-26T15:30:00Z"}]
        self.assertEqual([self.parse(us_alert(i, vtec=False, references=r))[0]["series"] for i, r in (("a", []), ("c", first))],
                         ["a", "a"])

    def test_changing_country_clears_the_region(self):
        german = settings.merge(settings.DEFAULTS, {"warnings": {"district": "08111", "language": "tr"}})
        american = settings.merge(german, {"warnings": {"country": "us"}})
        self.assertIn("08111", usa.COUNTIES)  # the same code in both countries
        self.assertEqual((american["warnings"]["district"], american["warnings"]["language"]), ("", "en"))
        saved = settings.merge(american, {"warnings": {"district": "48201"}})
        self.assertEqual(settings.merge(settings.DEFAULTS, saved), saved)
        old = {"enabled": True, "district": "02000", "level": "Severe", "language": "de"}  # saved by 0.1.0
        self.assertEqual(settings.merge(settings.DEFAULTS, {"warnings": old})["warnings"],
                         {**old, "country": "de", "state": "02", "banner": True})

    def test_state_clears_or_fills_the_district(self):
        def after(*patches):
            result = settings.DEFAULTS
            for patch in patches:
                result = settings.merge(result, {"warnings": patch})
            return result["warnings"]["state"], result["warnings"]["district"]

        self.assertEqual(after({"state": "09"}), ("", ""))  # no country yet
        self.assertEqual(after({"country": "de"}, {"state": "09"}), ("09", ""))
        self.assertEqual(after({"country": "de"}, {"district": "09162"}, {"state": "09"}), ("09", "09162"))
        self.assertEqual(after({"country": "de"}, {"district": "09162"}, {"state": "08"}), ("08", ""))
        self.assertEqual(after({"country": "de"}, {"state": "02"}), ("02", "02000"))  # only one district

    def test_service_alert(self):
        config, sent = settings.merge(settings.DEFAULTS, {"warnings": {"enabled": True, "country": "us", "district": "48201"}}), []

        async def emit(alert):
            sent.append(alert)

        with mock.patch.object(warnings_us.http, "get", lambda url: json.dumps({"features": [us_alert()]}).encode()
                               if url.endswith("?zone=TXC201") else b""):
            asyncio.run(Service(config, emit, lambda _: None, clock=lambda: START).tick())
        self.assertEqual(sent[0]["title"], "🚨 Extreme warning: Harris County, TX")
        self.assertTrue(sent[0]["body"].startswith("Tornado Warning · until "))

    def test_every_country_offers_the_same(self):
        for source in countries.COUNTRIES.values():
            for name in ("NAME", "DISTRICT_LABEL", "LINK", "LANGUAGES", "STATES", "DISTRICTS", "place", "fetch"):
                self.assertTrue(hasattr(source, name), name)
            self.assertIn("en", source.LANGUAGES)


def uk_feed(*alerts_):
    """Each alert is (area, text, still running)."""
    entries = "".join(f"""<entry><id>https://www.gov.uk/alerts/{i}</id><title>{area}</title>
      <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>{text}</p></div></content>
      <summary>Alert area: {area}. Sent: 5:00pm (GMT) on Thursday 08 January 2026 [2026-01-08 17:00 GMT].{
        "" if running else " Stopped: 11:06pm (GMT) on Thursday 08 January 2026 [2026-01-08 23:06 GMT]"}</summary></entry>"""
                      for i, (area, text, running) in enumerate(alerts_))
    return f"<feed><title>Emergency Alerts</title>{entries}</feed>\n"


class UnitedKingdom(unittest.TestCase):
    CORNWALL, BRISTOL, HIGH_PEAK = "E9E06000052", "E9E06000023", "E4E07000037"

    def test_every_council(self):
        self.assertEqual(len(uk.COUNCILS), 361)
        self.assertEqual(len(set(uk.COUNCILS.values())), 361)
        for code in uk.COUNCILS:
            self.assertIn(code[:2], uk.STATES)
            self.assertIs(warnings_uk.covers(uk.OFFICIAL[code], code), True)

    def test_areas(self):
        covers = warnings_uk.covers
        listed = "Bath and North East Somerset, Bristol, City of, Devon, North Somerset"
        self.assertIs(covers(listed, self.BRISTOL), True)
        self.assertIs(covers(listed, self.CORNWALL), False)
        self.assertIs(covers("West Devon", self.CORNWALL), False)
        self.assertIs(covers("Derbyshire", self.HIGH_PEAK), True)  # its county
        self.assertIs(covers("England, Wales", self.CORNWALL), True)
        self.assertIs(covers("Wales", self.CORNWALL), False)
        self.assertIs(covers("2km around the postcode PL1 1AA in Cornwall", self.CORNWALL), True)
        self.assertIs(covers("2km around the postcode PL1 1AA in Cornwall", self.BRISTOL), False)
        for unclear in ("River Soar at caravan parks near Barrow upon Soar", "", "River Soar, Wales"):
            self.assertIsNone(covers(unclear, self.CORNWALL))

    def test_running_and_past(self):
        text = "Issued by the UK Government.\n\nA RED warning for wind &amp; rain. Stopped: is only a word."
        [w] = warnings_uk.parse(uk_feed(("Cornwall", text, True), ("Cornwall", text, False)), self.CORNWALL)
        self.assertEqual((w["headline"], w["severity"]),
                         ("A RED warning for wind & rain. Stopped: is only a word.", "Extreme"))
        self.assertIn("Cornwall", warnings.started(w, "Cornwall", "", "en", START)["title"])

    def test_unclear_area_alerts_and_says_so(self):
        [w] = warnings_uk.parse(uk_feed(("River Soar", "From 6pm. Flooding.", True)), self.CORNWALL)
        self.assertEqual(w["headline"], "Area unclear (River Soar): From 6pm. Flooding.")
        self.assertNotIn("Cornwall", warnings.started(w, "Cornwall", "", "en", START)["title"])

    def test_national_test_is_minor_and_english_comes_first(self):
        text = "Prawf o wasanaeth yw hwn.\n\nThis is a test of Emergency Alerts, a UK service."
        [w] = warnings_uk.parse(uk_feed(("England, Wales", text, True)), self.CORNWALL)
        self.assertEqual((w["severity"], w["headline"]), ("Minor", "This is a test of Emergency Alerts, a UK service."))

    def test_bad_answers_are_errors(self):
        good = uk_feed(("Cornwall", "x", True))
        for bad in ("", "<html></html>", "<feed></feed>", good[:-20], good.replace("<summary>", "<other>")):
            with self.assertRaises((ValueError, TypeError)):
                warnings_uk.parse(bad, self.CORNWALL)


class Locating(unittest.TestCase):
    def test_united_kingdom(self):
        self.assertEqual(locate.country_of("GB"), "uk")
        self.assertEqual(locate.country_of_zone("Europe/London"), "uk")
        self.assertEqual(locate.state_of("GB", "Scotland"), "S0")
        self.assertEqual(locate.state_of("GB", "England"), "")

    def locate(self, steam, answer, zone="Europe/Paris"):
        def get(_url):
            self.asked = True
            if isinstance(answer, Exception):
                raise answer
            return json.dumps(answer).encode()

        self.asked = False
        with mock.patch.object(locate.http, "get", get):
            return locate.locate(steam, zone, lambda _: None)

    def test_states(self):
        self.assertEqual(sorted(locate._GERMAN.values()), sorted(germany.STATES))
        for name, state in {"Saxony": "14", "Saxony-Anhalt": "15", "Lower Saxony": "03", "State of Berlin": "11",
                            "Free and Hanseatic City of Hamburg": "02", "Baden-Wurttemberg": "08"}.items():
            self.assertEqual(self.locate("DE", {"country_code": "DE", "region": name}), ("de", state))
        self.assertEqual(self.locate("US", {"country_code": "US", "region": "Texas"}), ("us", "48"))
        self.assertEqual(self.locate("", {"country_code": "PR", "region": None}), ("us", "72"))

    def test_unsupported_country_is_not_looked_up(self):
        self.assertEqual(self.locate("ES", {"country_code": "DE", "region": "Bavaria"}), ("", ""))
        self.assertFalse(self.asked)
        self.assertEqual(self.locate("", {"country_code": "ES", "region": "Balearic Islands"}, "Europe/Berlin"), ("", ""))

    def test_failed_lookup_falls_back_to_steam_then_time_zone(self):
        for steam, zone, country in (("DE", "", "de"), ("", "Europe/Berlin", "de"), ("", "America/Chicago", "us"),
                                     ("", "America/Indiana/Knox", "us"), ("", "America/Toronto", ""), ("", "", "")):
            self.assertEqual(self.locate(steam, OSError("offline"), zone), (country, ""))


class Http(unittest.TestCase):
    def test_gzip(self):
        packer = zlib.compressobj(wbits=31)
        packed = packer.compress(b"x" * 5000) + packer.flush()

        def answer(body):
            response = mock.MagicMock()
            response.__enter__.return_value = mock.Mock(read=lambda _: body, headers={"Content-Encoding": "gzip"})
            return mock.patch.object(http.urllib.request, "urlopen", lambda *_, **__: response)

        with answer(packed):
            self.assertEqual(http.get("https://x.test"), b"x" * 5000)
            with mock.patch.object(http, "MAX_BYTES", 100), self.assertRaises(ValueError):
                http.get("https://x.test")
        with answer(packed[:-9]), self.assertRaises(ValueError):
            http.get("https://x.test")


if __name__ == "__main__":
    unittest.main()
