"""Offline hypotheses from HUD and conversation, independent of author notes."""
import re
from math import isfinite

from app.sequence_comparison import merge_windows


def situations(anchor: float, windows: list[dict], lines: list[dict]) -> dict:
    """Look back 30 seconds and allow 20 seconds of retrospective explanation."""
    hud = merge_windows(anchor, windows)
    events = [(s["at"], s["event"]) for s in hud["event_links"]]
    events += [(s["at"], "enemy_kill_candidate") for s in hud["team_kills"]]
    events += [(s["at"], "cooldown_start") for s in hud["abilities"]]
    events.sort()
    speech = []
    for s in sorted(lines, key=lambda x: x["start"]):
        a, b = s["start"], s["end"]
        if not 0 <= a < b or not isfinite(b):
            raise ValueError("Invalid speech times")
        if (not s.get("review") and s["role"] in ("microphone", "discord")
                and anchor-30 <= a <= anchor+20 and b <= anchor+25):
            speech.append((a, s["role"], s["text"].lower().replace("ё", "е")))

    def mentions(pattern: str) -> list[tuple]:
        return [s for s in speech if re.search(pattern, s[2])]

    def times(kind: str) -> list[float]:
        return [a for a, name in events if name == kind]

    hits = []

    def add(kind: str, cue: tuple, earlier: float | None = None, *, contrast=False) -> None:
        if not any(h["kind"] == kind for h in hits):
            hits.append(dict(kind=kind, setup_at=earlier, cue_at=cue[0], role=cue[1],
                             after_onset=cue[0] >= anchor, contrast=contrast))

    kills = times("enemy_kill_candidate")
    deaths = times("death")
    low = times("low_health")
    for cue in mentions(r"\b(?:стан|оглушени\w*|застанил\w*)\b"):
        near = [t for t in kills if abs(t-cue[0]) <= 4]
        if near:
            add("stun_near_kill", cue, min(near, key=lambda t: abs(t-cue[0])))
    for cue in mentions(r"\b(?:башн\w*|вышк\w*)\b"):
        if (re.search(r"\b(?:умер\w*|подыха\w*|сдох\w*|убил\w*|погиб\w*)\b", cue[2])
                and not re.search(r"\b(?:чуть не|если|почти|не (?:умер|сдох|убил|погиб)\w*)\b", cue[2])):
            add("tower_death_report", cue)
            for follow in mentions(r"\b(?:должен|надо было|мог бы)\b"):
                if (cue[0] < follow[0] <= cue[0]+20 and re.search(r"башн|вышк", follow[2])
                        and re.search(r"убега|убеж|отход|отойти|уйти|уход|отступ", follow[2])):
                    add("expected_retreat", follow, cue[0], contrast=True)
    for cue in mentions(r"\b(?:обидел\w*|бесполезн\w*|не помог\w*|издева\w*)\b"):
        for follow in mentions(r"\b(?:лайк|похвал\w*|молодец|красава|спасибо)\b"):
            if cue[1] != follow[1] and cue[0] < anchor <= follow[0] <= cue[0]+23:
                add("complaint_then_praise", follow, cue[0], contrast=True)
    for cue in mentions(r"\b(?:ура|наконец\w*|получилось)\b"):
        if re.search(r"\b(?:ульт\w*|попал\w*|смог\w*)\b", cue[2]):
            for follow in mentions(r"\b(?:так себе|мимо|не очень|не попал\w*)\b"):
                if cue[0] < follow[0] <= cue[0]+8:
                    add("success_undercut", follow, cue[0], contrast=True)
    for cue in mentions(r"\b(?:[1-9]\d? (?:хп|hp)|мало хп|лоу хп)\b"):
        danger = [t for t in low if abs(cue[0]-t) <= 10]
        if danger and cue[1] == "microphone":
            add("low_health_report", cue, danger[-1])
            for follow in mentions(r"\b(?:я выжил|я ушел|я спасся|я убежал)\b"):
                if (follow[1] == cue[1] and cue[0] < follow[0] <= cue[0]+18
                        and not any(cue[0] <= t <= follow[0] for t in deaths)):
                    add("escape_report", follow, cue[0], contrast=True)
    for cue in mentions(r"\b(?:капкан\w*|ловушк\w*)\b"):
        add("trap_mention", cue)
        prior = [t for t in kills if cue[0]-6 <= t <= cue[0]+2]
        if prior and any(prior[-1] < t <= prior[-1]+12 for t in deaths):
            add("possible_reversal", cue, prior[-1], contrast=True)
    for cue in mentions(r"\b(?:настак\w*|стаков|стаки)\b"):
        if re.search(r"\b(?:сколько|столько|много|[0-9]+)\b", cue[2]):
            add("stack_count", cue)
    for cue in mentions(r"\b(?:легендарк\w*|легендарн\w*)\b"):
        if re.search(r"\b(?:двумя|две|сразу|опять|три|2|3)\b", cue[2]):
            add("multiple_legendary_items", cue)
    for cue in mentions(r"\b(?:выпал\w*|предмет\w*|патрон\w*|лут\w*)\b"):
        if re.search(r"\b(?:как так|а это как|не должно|откуда|почему)\b", cue[2]):
            add("unexpected_item_report", cue, contrast=True)
    return dict(hypotheses=hits, cause_confirmed=False, features={
        "combat": bool(kills or deaths), "danger": bool(low or deaths),
        "skill": bool(times("cooldown_start")), "several_kills": len(kills) >= 2,
        "commentary": bool(hits), "contrast": any(h["contrast"] for h in hits),
        "reaction_context": any(h["after_onset"] for h in hits),
        "game_terms": bool(mentions(r"\b(?:ульт\w*|башн\w*|стан|хп|способност\w*|капкан\w*|"
                                    r"убил\w*|умер\w*|настак\w*|патрон\w*)\b"))})
