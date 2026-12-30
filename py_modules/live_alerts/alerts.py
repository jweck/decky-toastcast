"""Turns two snapshots of one match into the alerts that explain the difference."""

GAP_SECONDS = 300  # after a longer gap (Deck asleep, offline) send one summary

# What each sport can alert about, as shown in the menu.
KINDS = {
    "soccer": {"reminder": "Match starting soon", "kickoff": "Kick-off", "goal": "Goals", "yellow": "Yellow cards",
               "red": "Red cards", "halftime": "Half time", "fulltime": "Final score"},
    "hockey": {"reminder": "Game starting soon", "kickoff": "Face-off", "goal": "Goals",
               "halftime": "End of period", "fulltime": "Final score"},
}


def score_line(match: dict) -> str:
    home, away = match["home"], match["away"]
    line = f"{home['name']} {home['score']}-{away['score']} {away['name']}"
    if home["pens"] is not None and away["pens"] is not None:
        line += f" ({_num(home['pens'])}-{_num(away['pens'])} pens)"
    return line


def _num(value):
    return int(value) if isinstance(value, float) else value


def badges(match: dict) -> list:
    return [match[s]["badge"] for s in ("home", "away") if match[s]["badge"]]


def _alert(kind: str, title: str, body: str, match: dict, side: str = "") -> dict:
    """Shows the badge of the side it is about, or of both teams."""
    shown = [b for b in [match[side]["badge"]] if b] if side else badges(match)
    return {"kind": kind, "title": title, "body": body, "badges": shown, "sport": match["sport"]}


def _period(match: dict) -> str:
    if match["shootout"]:
        return "Shootout"
    number = match["period"]
    return {1: "1st period", 2: "2nd period", 3: "3rd period", 4: "Overtime"}.get(number, f"Overtime {number - 3}")


def _final(match: dict) -> str:
    if match["sport"] != "hockey":
        return "🏁 Full time"
    return "🏁 Final" + (" after a shootout" if match["shootout"] else " after overtime" if match["period"] > 3 else "")


def _periods(prev: dict, cur: dict) -> list:
    """Hockey: the end of each period, or the start of the next one if the break was missed."""
    if cur["sport"] != "hockey" or cur["state"] != "in" or prev["state"] != "in":
        return []
    if cur["period_over"] and not (prev["period_over"] and prev["period"] == cur["period"]):
        return [_alert("halftime", f"⏸️ End of {_period(cur)}", score_line(cur), cur)]
    if cur["period"] > prev["period"] > 0 and not prev["period_over"]:
        return [_alert("halftime", f"▶️ {_period(cur)}", score_line(cur), cur)]
    return []


def _describe(detail: dict) -> str:
    note = f"({detail['note']})" if detail["note"] else ""
    return " ".join(x for x in (detail["minute"], detail["player"], note) if x)


def _goals(prev: dict, cur: dict) -> list:
    # The score is the source of truth: scorer details can arrive late or change.
    alerts = []
    changes = {s: cur[s]["score"] - prev[s]["score"] for s in ("home", "away")}
    goals = [d for d in cur["details"] if d["kind"] == "goal"]
    total = cur["home"]["score"] + cur["away"]["score"]
    one_goal = sorted(changes.values()) == [0, 1]
    scorer = _describe(goals[-1]) if one_goal and len(goals) == total else ""
    for side, change in changes.items():
        if change and cur["shootout"]:
            continue  # the winner of a shootout gets one extra goal, which the final score explains
        if change > 0:
            body = f"{score_line(cur)} · {scorer}" if scorer else score_line(cur)
            alerts.append(_alert("goal", f"{'🏒' if cur['sport'] == 'hockey' else '⚽'} GOAL! {cur[side]['name']}", body, cur, side))
        elif change < 0:
            alerts.append(_alert("goal", f"❌ Goal ruled out: {cur[side]['name']}", score_line(cur), cur, side))
    return alerts


def _cards(prev: dict, cur: dict) -> list:
    # Compare counts, not contents, so a corrected minute or name never re-alerts.
    alerts = []
    for kind, label in (("yellow", "🟨 Yellow card"), ("red", "🟥 Red card")):
        for side in ("home", "away"):
            def cards(match):
                return [d for d in match["details"]
                        if d["kind"] == kind and d["team_id"] == cur[side]["id"]]
            for card in cards(cur)[len(cards(prev)):]:
                body = " · ".join(x for x in (_describe(card), score_line(cur)) if x)
                alerts.append(_alert(kind, f"{label}: {cur[side]['name']}", body, cur, side))
    return alerts


def regressed(prev, cur: dict) -> bool:
    """True if a match went backwards: a ruled out goal, or just a stale response."""
    if prev is None:
        return False
    order = ("pre", "in", "post")
    return (order.index(cur["state"]) < order.index(prev["state"])
            or any(cur[s]["score"] < prev[s]["score"] for s in ("home", "away"))
            or cur["period"] < prev["period"]
            or len(cur["details"]) < len(prev["details"]))


def diff(prev, cur: dict, gap: float) -> list:
    """Alerts for the change from prev to cur. First sight of a match is silent."""
    if prev is None:
        return []
    ended = cur["state"] == "post" and prev["state"] != "post"
    if ended and not cur["completed"]:
        reason = cur["status"].replace("STATUS_", "").replace("_", " ").capitalize() or "Called off"
        teams = f"{cur['home']['name']} vs {cur['away']['name']}"
        return [_alert("fulltime", f"⚠️ Match {reason.lower()}", teams, cur)]

    if gap > GAP_SECONDS:
        if ended:
            return [_alert("fulltime", _final(cur), score_line(cur), cur)]
        changed = prev["state"] != cur["state"] or any(
            prev[s]["score"] != cur[s]["score"] for s in ("home", "away"))
        if cur["state"] == "in" and changed:
            return [_alert("goal", f"📺 Live now {cur['clock']}".strip(), score_line(cur), cur)]
        return []

    alerts = []
    if prev["state"] == "pre" and cur["state"] == "in":
        alerts.append(_alert("kickoff", "▶️ Face-off" if cur["sport"] == "hockey" else "▶️ Kick-off", f"{cur['home']['name']} vs {cur['away']['name']}", cur))
    alerts += _goals(prev, cur) + _cards(prev, cur)
    if cur["status"] == "STATUS_HALFTIME" and prev["status"] != "STATUS_HALFTIME":
        alerts.append(_alert("halftime", "⏸️ Half time", score_line(cur), cur))
    alerts += _periods(prev, cur)
    if ended:
        alerts.append(_alert("fulltime", _final(cur), score_line(cur), cur))
    return alerts


def reminder(match: dict, now: float, lead_minutes: int):
    left = match["start"] - now
    if match["state"] != "pre" or not 0 < left <= lead_minutes * 60:
        return None
    minutes = max(1, round(left / 60))
    return _alert("reminder", f"⏰ Starts in {minutes} min",
                  f"{match['home']['name']} vs {match['away']['name']}", match)
