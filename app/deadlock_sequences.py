"""Chronology of HUD observations before a laugh, without inferring intent."""
from math import isfinite
import re

from app.video_motion import FPS

LOOKBACK = 4.0
_WRONG_KEY = re.compile(r"\b(?:(?:кнопки|клавиши|скиллы|способности) перепутал[аи]?|"
                        r"перепутал[аи]? (?:кнопки|клавиши|скиллы|способности)|"
                        r"не ту (?:кнопку|клавишу|способность) (?:нажал|прожал)[аи]?|"
                        r"(?:нажал|прожал)[аи]? не ту (?:кнопку|клавишу|способность))\b", re.I)


def _links(s: dict, steps: list[dict], visual: dict, onset: float) -> list[dict]:
    links = []
    for index, step in enumerate(steps):
        for item in visual["event_links"]:
            if item["at"] == step["at"]:
                links.extend(dict(step=index, kind=c["relation"])
                             for c in item["cues"] if _same(s, c))
    a = s["start"]
    reports = [r["kind"] for r in visual["speech_reports"] if _same(s, r) and not r["delayed"]]
    if (a <= onset+4 and "?" not in s["text"] and _WRONG_KEY.search(s["text"])
            and not re.search(r"\b(?:если|не перепутал\w*|чуть не|почти)\b", s["text"], re.I)):
        reports.append("wrong_input_report")
    for kind in reports:
        expected = {"kill_report": "enemy_kill_candidate", "wrong_input_report": "cooldown_start",
                    "ability_failure_report": "cooldown_start"}.get(kind)
        # A single remark cannot disambiguate several casts. Link only the
        # latest compatible step as context, never as proof of a missed shot.
        for index in reversed(range(len(steps))):
            step = steps[index]
            if (0 <= a-step["at"] <= 5
                    and any(e["event"] == expected for e in step["events"])):
                context_only = expected == "cooldown_start" and s["role"] == "discord"
                links.append(dict(step=index, kind=kind, context_only=context_only,
                                  actor_confirmed=False))
                break
    return links


def sequence(evidence: dict, lines: list[dict], *, lookback: float = LOOKBACK) -> dict | None:
    visual = evidence["visual"]
    onset = evidence["onset"]
    if not isfinite(lookback) or lookback <= 0:
        raise ValueError("Expected a positive finite lookback")
    if not isfinite(onset) or not 0 <= visual["start"] <= onset < visual["end"]:
        raise ValueError("Reaction outside HUD window")
    events = []
    for item in visual["event_links"]:
        events.append(dict(event=item["event"], at=item["at"]))
    for item in visual.get("abilities", []):
        events.append(dict(event="cooldown_start", at=item["at"], slot=item["slot"]))
    for item in visual["team_kills"]:
        events.append(dict(event="enemy_kill_candidate", at=item["at"],
                           player_credit=item["player_credit"]))

    # Simultaneous changes share a step. Never order them by detector priority.
    steps: list[dict] = []
    for item in sorted(events, key=lambda e: e["at"]):
        at = item["at"]
        if not max(visual["start"], onset-lookback) <= at < onset:
            continue
        if not steps or round(at-steps[-1]["at"], 6) >= 1/FPS:
            steps.append(dict(at=at, events=[]))
        detail = {k: v for k, v in item.items() if k != "at"}
        if detail not in steps[-1]["events"]:
            steps[-1]["events"].append(detail)
    if len(steps) < 2:
        return None

    first = steps[0]["at"]
    speech = []
    for s in sorted(lines, key=lambda line: line["start"]):
        a, b = s["start"], s["end"]
        if (s["role"] not in ("microphone", "discord") or s.get("review")
                or not s.get("text", "").strip() or not first-4 <= a < b <= onset+15
                or a > onset+6 or b-a > 15):
            continue
        if b <= first:
            phase = "setup"
        elif a >= onset:
            phase = "after_laugh_start"
        elif b > onset:
            phase = "overlaps_laugh_start"
        elif a < first:
            phase = "overlaps_first_event"
        else:
            phase = "before_laugh"
        # Only attach a semantic cue to a matching event. Plain proximity
        # remains useful for review, but gives no evidence of a miss or steal.
        links = _links(s, steps, visual, onset)
        speech.append(dict(start=a, end=b, role=s["role"], phase=phase, links=links))
    return dict(steps=steps, speech=speech, laugh_at=onset,
                tracks=evidence.get("tracks", []), cause_confirmed=False,
                close_to_laugh=round(onset-steps[-1]["at"], 6) <= 1/FPS)


def _same(line: dict, cue: dict) -> bool:
    return all(line[key] == cue[key] for key in ("role", "start", "end"))
