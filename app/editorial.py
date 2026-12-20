"""Transcript evidence for a reviewer's attention, not confirmed visual events."""
import re
from dataclasses import dataclass
from math import isfinite

from app.humor_context import CREDIT
from app.scoring import VOICES

PRAISE = re.compile(r"\b(?:молодец|красав(?:ец|чик)|гениальн\w*|прекрасно|отлично|"
                    r"спасибо|браво|заебись|шикарно|идеально|так держать|лайк|супер|поздравляю)\b")
IRONY = re.compile(r"\b(?:ну да|ага конечно|ну конечно|кто бы мог подумать|"
                   r"вот это да|что могло пойти не так|очень вовремя|да ладно|как же так)\b")
FAIL = re.compile(r"\b(?:промаза\w*|промах\w*|обосрал\w*|слил\w*|сдох\w*|умер\w*|"
                  r"застрял\w*|миснул\w*|затупил\w*|опрометчив\w*|зря|не туда|"
                  r"перепутал\w*|ошиб(?:ка|ку|ся|лась|лись)|проморгал\w*|подставил\w*|"
                  r"не (?:могу|можешь|может) (?:попасть|убить|выйти|нажать)|"
                  r"не (?:попал\w*|успел\w*|сработал\w*|получилос\w*|ту кнопку|того))\b")
GAME = re.compile(r"\b(?:ульт\w*|килл\w*|хп|способност\w*|патрон\w*|кнопк\w*|"
                  r"выстрел\w*|перезаряд\w*|стреля\w*|уби\w*|попа[лс]\w*|скилл\w*|"
                  r"промаза\w*|промах\w*|прицел\w*|враг\w*|раунд\w*|спавн\w*|"
                  r"прицелил\w*|ловушк\w*|заряд\w*|кулдаун\w*|стрельб\w*|гранат\w*)\b")
PLAN = re.compile(r"\b(?:хотел\w*|думал\w*|планировал\w*|собирал\w*|смотри|"
                  r"держи|щас|сейчас|пытал\w*|легко|точно)\b")
DISTRESS = re.compile(r"\b(?:бля\w*|сука|пиздец|капец|блин|гандон|сраный|черт|помогите)\b")
KINDS = ("ironic_reply", "ironic_phrase", "game_miss", "failed_plan",
         "repeated_action", "pause_reply", "solo_reaction")
IDEAS = ("Оставить контраст между жалобой и похвалой", "Проверить интонацию ответа",
         "Показать действие перед признанием ошибки", "Сопоставить план с результатом",
         "Сжать повторы и оставить последний", "Сохранить паузу перед ответом",
         "Подвести игровой кадр к реакции")


@dataclass(frozen=True)
class Evidence:
    kind: str
    start: float
    end: float
    idea: str


def evidence(scene: dict, turns: list[dict]) -> list[Evidence]:
    a, peak, b = (scene[k] for k in ("start", "peak", "end"))
    if not (0 <= a <= peak < b <= a + 120 and isfinite(b)):
        raise ValueError("Invalid scene interval")
    found = {}

    def mark(kind: str, start: float, end: float) -> None:
        found.setdefault(kind, Evidence(kind, start, end, IDEAS[KINDS.index(kind)]))

    recent = []
    for s in sorted(turns, key=lambda t: t["start"]):
        start, end, role = s["start"], s["end"], s["role"]
        if (role not in VOICES or s.get("review") or not a <= start < end <= b
                or end < peak - 20 or start > peak + 10 or CREDIT.fullmatch(s["text"].strip())):
            continue
        words = re.findall(r"[а-яa-z]+", s["text"].casefold().replace("ё", "е"))
        if not words:
            continue
        text = " ".join(words)
        miss, game = bool(FAIL.search(text)), bool(GAME.search(text))
        plan, upset = bool(PLAN.search(text)), bool(DISTRESS.search(text))
        praise = PRAISE.search(text)
        if IRONY.search(text) or (praise and miss):
            mark("ironic_phrase", start, end)
        if miss and game:
            mark("game_miss", start, end)
        if miss and plan:
            mark("failed_plan", start, end)
        pairs = list(zip(words, words[1:]))
        repeats = any(pair in pairs[:i] and max(map(len, pair)) >= 4
                      for i, pair in enumerate(pairs))
        if repeats and (game or miss):
            mark("repeated_action", start, end)
        if upset and (miss or game or repeats) and len(words) >= 6 and start <= peak + 2 and end >= peak - 5:
            mark("solo_reaction", start, end)
        recent = [t for t in recent if start - t[1] <= 6]
        for left, right, speaker, error, action, intent, distress in reversed(recent):
            gap = start - right
            if gap < -.5:
                continue
            if role != speaker:
                if (error or distress) and praise:
                    mark("ironic_reply", left, max(right, end))
                if (1 <= gap <= 4 and len(words) <= 7 and (error or distress or intent)
                        and (error or action or game or praise or IRONY.search(text))):
                    mark("pause_reply", left, end)
            elif (intent and miss) or (error and plan):
                mark("failed_plan", left, max(right, end))
            if (action and miss) or (game and error):
                mark("game_miss", left, max(right, end))
        recent.append((start, end, role, miss, game, plan, upset))
    return list(found.values())


def editorial_features(scene: dict, turns: list[dict]) -> list[float]:
    kinds = {cue.kind for cue in evidence(scene, turns)}
    return [float(kind in kinds) for kind in KINDS]
