"""Russian transcript evidence near a laughter peak, independent of game titles."""
import re
from collections import Counter
from typing import NamedTuple

from app.humor_context import CREDIT
from app.scoring import VOICES

_INTENT = re.compile(r"\b(?:хотел[аи]?|думал[аи]?|решил[аи]?|пытал(?:ся|ась|ись)|"
                     r"собирал(?:ся|ась|ись)|сейчас|щас|давай|спрятал(?:ся|ась|ись))\b")
_FAILURE = re.compile(r"\b(?:не туда|не успел[аи]?|не попал[аи]?|не получилось|"
                      r"не смог(?:ла|ли)?|промахнул(?:ся|ась|ись)|застрял[аи]?|"
                      r"сорвал(?:ся|ась|ись)|умер(?:ла|ли)?|меня убили|я упал[аи]?)\b")
_EXCLAMATION = re.compile(r"\b(?:ой|блин|чёрт|черт|бля(?:дь|ть)?|пипец|пиздец|капец|"
                          r"спасите|помогите|нет|куда|почему)\b")


class ReactionCues(NamedTuple):
    setback: bool
    individual: bool


def reaction_cues(scene: dict, lines: list[dict]) -> ReactionCues:
    """Require a trusted reaction. Link nearby plans and failures within one voice."""
    a, peak, b = (scene[k] for k in ("start", "peak", "end"))
    if not a <= peak < b:
        raise ValueError("Peak outside scene")
    if not scene.get("trusted_laugh"):
        return ReactionCues(False, False)
    turns = sorted((s for s in lines if s["role"] in VOICES and not s.get("review")
                    and a <= s["start"] < s["end"] <= b
                    and s["end"] >= peak - 14 and s["start"] <= peak + 6
                    and s["end"] - s["start"] <= 30
                    and not CREDIT.fullmatch(s["text"].strip())), key=lambda s: s["start"])
    recent = {}
    counts = Counter()
    expressive = set()
    setback = False
    for s in turns:
        role = s["role"]
        words = re.findall(r"[а-яёa-z]+", s["text"].lower())
        text = " ".join(words)
        counts[role] += len(words)
        intent, failure = bool(_INTENT.search(text)), bool(_FAILURE.search(text))
        if role in recent:
            end, plan, miss = recent[role]
            if 0 <= s["start"] - end <= 4:
                setback |= (plan and failure) or (miss and intent)
        setback |= intent and failure
        recent[role] = s["end"], intent, failure
        if s["end"] < peak - 4 or s["start"] > peak + 3:
            continue
        pairs = list(zip(words, words[1:]))
        repeated = len(set(pairs)) < len(pairs)
        markers = set(_EXCLAMATION.findall(text))
        if markers and (repeated or len(markers) >= 2):
            expressive.add(role)
    total = sum(counts.values())
    individual = any(counts[r] >= max(8, .7 * total) for r in expressive)
    return ReactionCues(setback, individual)
