"""Exploratory scoring of saved independent answers. No model calls."""
import re


def _words(value: str) -> list[str]:
    return re.findall(r"\w+", value.casefold().replace("ё", "е"))


def quoted_turn(turn: dict, sources: dict) -> bool:
    """Check literal support, not whether the two excerpts express a reversal."""
    phrases = []
    for key in ("goal", "outcome"):
        ref = turn[key + "_ref"]
        phrase = _words(turn[key])
        if not ref.startswith("L") or ref not in sources or len(phrase) < 2:
            return False
        words = _words(sources[ref]["text"])
        if not any(words[i:i + len(phrase)] == phrase for i in range(len(words))):
            return False
        phrases.append(phrase)
    return phrases[0] != phrases[1]


def replay(row: dict, sources: dict, *, require_turn: bool = False) -> str:
    """Require a separate positive game vote and a contribution for both."""
    votes = set()
    for key in ("game", "speech", "adds"):
        answer = row["answers"][key]
        ref = answer["ref"]
        if answer["answer"] not in ("yes", "no", "unknown"):
            raise ValueError("Invalid answer")
        if ref == "0":
            continue
        if ref not in sources or (key != "game" and not ref.startswith("L")):
            raise ValueError("Invalid reference")
        if answer["answer"] == "yes":
            votes.add(key)
    if "game" in votes and (not require_turn or quoted_turn(row["turn"], sources)):
        return "both" if "adds" in votes else "game"
    return "speech" if "speech" in votes else "unknown"
