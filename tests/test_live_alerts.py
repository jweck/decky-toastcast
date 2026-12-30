import asyncio
import copy
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "py_modules"))
from live_alerts import alerts, espn, germany, news, settings, warnings_de  # noqa: E402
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
        self.assertEqual((item["title"], item["id"]), ("A & B", "https://x.test/1"))
        self.assertEqual(news.pick_new([item], None, START), [])
        self.assertEqual(news.pick_new([item], set(), START + 60), [item])
        self.assertEqual(news.pick_new([item], {item["id"]}, START + 60), [])
        self.assertEqual(news.pick_new([item], set(), START + 9000), [])


class Settings(unittest.TestCase):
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
                mock.patch.object(news, "fetch", lambda _: []):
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
        tracker, out = warnings_de.Tracker(), []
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


if __name__ == "__main__":
    unittest.main()
