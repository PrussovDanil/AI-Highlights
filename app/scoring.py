"""Rank reaction-led scenes on a single source clock, without changing the edit."""

from math import isfinite

from app.laugh_cause import infer
from app.laugh_context import MAX_SCENE, dialogue_bridge, linked_waves, priority_key, story_tail, trace

ALGORITHM_VERSION = "local-v6.4"
VOICES = {"microphone", "discord"}
REACTIONS = {"shout", "gasp", "groan"}
GAME_CONTEXT = {"gunfire", "footsteps", "alarm", "beep"}


def _time(t: float) -> str:
    minutes, seconds = divmod(round(t), 60)
    return f"{minutes // 60:02}:{minutes % 60:02}:{seconds:02}"


def _near(rows: list[dict], left: float, right: float) -> list[dict]:
    if left >= right:
        return []
    return [r for r in rows if r["start"] < right and r["end"] > left]


def _strength(event: dict) -> int:
    if event.get("feedback") == "confirmed":
        return 3
    if event.get("feedback") == "uncertain":
        return 1
    return 2 if event.get("tier") == "confident" else 1


def _groups(laughs: list[dict]) -> list[list[dict]]:
    groups = []
    last_end = float("-inf")
    for laugh in laughs:
        if (laugh["start"] > last_end + 4 or
                (groups and laugh["end"] - groups[-1][0]["start"] > 80)):
            groups.append([])
        groups[-1].append(laugh)
        last_end = max(last_end, laugh["end"])
    return groups


def _divider(left: float, right: float, speech: list[dict]) -> float:
    """Split independent reactions at a pause, preferring room for the next setup."""
    tail = 10 if right - left >= 16 else 2
    preferred = min(left + tail, (left + right) / 2)
    pauses = []
    cursor = left
    for line in _near(speech, left, right):
        if cursor < line["start"]:
            pauses.append((cursor, line["start"]))
        cursor = max(cursor, line["end"])
    if cursor < right:
        pauses.append((cursor, right))
    if not pauses:
        return preferred
    return min(
        (max(a, min(preferred, b)) for a, b in pauses),
        key=lambda t: abs(preferred - t),
    )


def _scene(group: list[dict], speech: list[dict], reactions: list[dict], game: list[dict],
           left: float, right: float) -> dict | None:
    first, last = group[0]["start"], max(e["end"] for e in group)
    peak = max(group, key=lambda e: (_strength(e), e["score"]))
    strength = _strength(peak)
    at = _time(peak["peak"])
    shared = len({e["role"] for e in group}) > 1
    nearby = [e for e in _near(reactions, first - 2, last + 3) if left <= e["peak"] < right]
    lead = [r for r in _near(speech, max(left, first - 6), first) if not r.get("review")]
    if strength == 1 and not (shared or nearby or lead):
        return None

    # Extend through connected speech, preserving whole phrases up to the divider.
    begin, finish = max(left, first - 3), min(right, last + 2.5)
    for row in nearby:
        begin, finish = min(begin, row["start"]), max(finish, row["end"] + 0.5)
    lines = _near(speech, left, right)
    for row in reversed(lines):
        if row["end"] >= max(first - 14, begin - 3) and row["start"] < first:
            begin = min(begin, row["start"])
    for row in lines:
        if row["start"] < min(last + 6, finish + 0.5) and row["end"] > last:
            finish = max(finish, row["end"])
    context_link = trace(lines, first, last, left, right)
    if context_link["setup"] is not None:
        begin = min(begin, context_link["setup"])
    elif strength >= 2:
        begin = min(begin, max(left, first-15))
    if context_link["link"] == "pivot":
        # Keep the preceding attempt, even if the speaker changes their explanation.
        begin = min(begin, max(left, first-24))
    if context_link["follow_end"] is not None:
        finish = max(finish, context_link["follow_end"])
    if strength >= 2:
        extended = story_tail(lines, first, last, finish, min(right, begin+MAX_SCENE-1))
        if extended > finish:
            finish = context_link["follow_end"] = extended
    # Avoid entering partway through a sentence when the visual lead-in was extended.
    for row in reversed(lines):
        if row["start"] < begin < row["end"] and row["start"] >= first-30:
            begin = row["start"]
    # Keep padding in silence when another sentence is just outside the scene.
    before = max((r["end"] for r in lines if r["end"] <= begin), default=left)
    after = min((r["start"] for r in lines if r["start"] >= finish), default=right)
    begin, finish = max(left, before, begin - 0.4), min(right, after, finish + 0.5)
    begin = max(begin, peak["peak"]-MAX_SCENE+1)
    finish = min(finish, begin+MAX_SCENE)
    included = _near(lines, begin, finish)
    reasons, doubts = [], []
    score = {1: 20, 2: 36, 3: 50}[strength]
    if strength == 3:
        reasons.append(f"{at} — смех подтверждён при прослушивании.")
    elif strength == 2:
        reasons.append(f"{at} — модель обнаружила вероятный смех.")
    else:
        doubts.append(f"{at} — проверьте, действительно ли это смех.")
    link = context_link["link"]
    if link in ("echo", "exchange", "callback", "pivot"):
        # Timing alone does not make a routine exchange a punchline.
        score += {"echo": 5, "exchange": 2, "callback": 6, "pivot": 6}[link]
        if context_link["self_answer"]:
            score += 4
            reasons.append(f"{_time(context_link['response'])} — говорящий ответил на свой вопрос.")
        if (link != "callback" and context_link["speaker"] != peak["role"]
                and 0 <= peak["peak"] - context_link["response"] <= 5):
            score += 4
            reasons.append(f"{at} — смех на другой дорожке сразу после ответа.")
        why = {"echo": "повтор темы", "exchange": "вопрос и ответ",
               "callback": "возврат к теме после смеха", "pivot": "смена оценки ситуации"}[link]
        reasons.append(f"{_time(context_link['setup'])} → {_time(context_link['response'])}"
                       f" — возможная завязка, {why}.")
    elif link == "nearby":
        doubts.append(f"{_time(context_link['setup'])} — ближайшая реплика, связь со смехом неясна.")
    else:
        doubts.append(f"{_time(begin)} — причина по речи неясна, проверьте действие в игре.")
    if context_link["follow_end"] is not None:
        reasons.append(f"{_time(context_link['follow_end'])} — сохранено продолжение после смеха.")
    trusted = [e for e in group if _strength(e) >= 2]
    if len(trusted) > 1 and trusted[-1]["peak"]-trusted[0]["peak"] >= 2:
        score += 10
        reasons.append(f"{_time(trusted[-1]['peak'])} — повторный смех.")
    if shared:
        score += 18 if len({event["role"] for event in trusted}) > 1 else 6
        reasons.append(f"{at} — реакция на микрофоне и в Discord в одной сцене.")
    if lead:
        score += 12
        reasons.append(f"{_time(max(begin, lead[0]['start']))} — реплика перед реакцией.")
        if len({r["role"] for r in included if not r.get("review")}) > 1:
            score += 8
            reasons.append(f"{at} — в диалоге слышны обе дорожки.")
    else:
        doubts.append(f"{_time(begin)} — проверьте завязку по видео или более ранней речи.")
    if nearby:
        score += 5
        reasons.append(f"{_time(nearby[0]['peak'])} — рядом голосовая реакция.")
    context = [e for e in _near(game, first - 3, last + 1) if begin <= e["peak"] < finish]
    if context:
        reasons.append(f"{_time(context[0]['peak'])} — возможный игровой контекст.")
    marked = next((r for r in included if r.get("review")), None)
    if marked:
        doubts.append(f"{_time(max(begin, marked['start']))} — сверьте расшифровку со звуком.")
    for boundary, label in ((begin, "начала"), (finish, "конца")):
        if boundary in (left, right) or any(r["start"] < boundary < r["end"] for r in included):
            doubts.append(f"{_time(boundary)} — проверьте границу {label} сцены.")
    cause = infer([s for s in included if begin <= s["start"] and s["end"] <= finish],
                  group, context_link)
    if cause["speech"] is not None:
        reasons.append(f"{_time(cause['speech'])} — возможная причина смеха: ответ в диалоге.")
    for field in ("game_hint", "explanation"):
        if cause[field] is not None:
            label = "пояснение после смеха" if field == "explanation" else "реплика до смеха"
            doubts.append(f"{_time(cause[field])} — {label} об игре. Проверьте событие по видео.")
    context_link.update(first=max(first, begin), last=min(last, finish), cause=cause)
    return dict(start=begin, end=finish, peak=peak["peak"], score=min(100, score),
                trusted_laugh=strength >= 2, laugh_context=[context_link],
                reasons=reasons, doubts=doubts)


def select_scenes(segments: list[dict], events: list[dict], start: float, end: float) -> list[dict]:
    """Return non-overlapping proposals. Scores express priority, not humor probability."""
    if not (isfinite(start) and isfinite(end) and 0 <= start < end):
        raise ValueError("Проверьте границы окна анализа.")
    speech = sorted(
        (s for s in _near(segments, start, end) if s["role"] in VOICES and s["text"].strip()),
        key=lambda s: s["start"],
    )
    voices, game = [], []
    for e in sorted(events, key=lambda e: e["start"]):
        if e.get("feedback") == "rejected" or not start <= e["peak"] < end:
            continue
        if e["role"] in VOICES:
            voices.append(e)
        elif e["role"] == "game" and e["category"] in GAME_CONTEXT:
            game.append(e)
    reactions = [e for e in voices if e["category"] in REACTIONS]
    groups = _groups([e for e in voices if e["category"] == "laughter"])
    connected = []
    for wave in groups:
        if connected:
            prior = connected[-1]
            first = prior[0]["start"]
            last = max(e["end"] for e in prior)
            until = max(e["end"] for e in wave)
            gap = wave[0]["start"] - last
            if (gap <= 24 and until-first <= 80 and (
                    (gap <= 9 and linked_waves(_near(speech, first-10, until+6), first, last, until))
                    or (any(_strength(e) >= 2 for e in prior + wave)
                        and dialogue_bridge(_near(speech, last-2, wave[0]["start"]+10),
                                            last, wave[0]["start"])))):
                prior.extend(wave)
                continue
        connected.append(wave)
    groups = connected
    scenes = []
    left = start
    for i, group in enumerate(groups):
        right = end
        if i + 1 < len(groups):
            last = max(e["end"] for e in group)
            following = groups[i + 1][0]["start"]
            right = _divider(last, following, speech)
            if following-last > 25 and any(_strength(e) >= 2 for e in group):
                # Reserve a lead-in for the next scene while allowing a delayed payoff.
                tail = story_tail(_near(speech, left, following), group[0]["start"],
                                  last, right, following-15)
                if tail > right:
                    right = min(tail+.5, following-15)
        scene = _scene(group, speech, reactions, game, left, right)
        if scene:
            scenes.append(scene)
        left = right
    return sorted(scenes, key=priority_key)
