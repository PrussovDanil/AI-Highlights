"""Display ambiguous model references separately from explicit speech cues."""
from app.speech_facts import MARKERS, words


def review(phrases: dict, accepted: dict[str, str]) -> dict:
    roles = dict(accepted)
    flagged = {}
    for field, ref in accepted.items():
        speaker, _, quote = phrases[ref]
        text = " ".join(words(quote))
        if field == "reaction":
            continue
        if speaker != "A1":
            flagged[field] = "speaker"
        elif field == "goal" and not MARKERS["intention"].search(text):
            flagged[field] = "implicit"
        elif field in ("result", "action") and quote.rstrip().endswith(","):
            flagged[field] = "fragment"
    for field in flagged:
        roles.pop(field)
    # Keep the evidence pair separate. Its order in speech can be reversed.
    pairs = []
    for goal, (speaker, at, phrase) in phrases.items():
        text = " ".join(words(phrase))
        if (speaker != "A1" or not text.startswith("я ") or "?" in phrase
                or not MARKERS["intention"].search(text)
                or {"не", "бы"} & set(text.split())):
            continue
        for result, (who, t, quote) in phrases.items():
            other = " ".join(words(quote))
            if (result != goal and speaker == who and t == at and other.startswith("я ")
                    and "?" not in quote and not {"не", "бы"} & set(other.split())
                    and MARKERS["accident"].search(other)
                    and not MARKERS["intention"].search(other)):
                pairs.append(dict(goal=goal, reported_accident=result))
    return dict(candidates=roles, flagged=flagged, explicit_pairs=pairs)
