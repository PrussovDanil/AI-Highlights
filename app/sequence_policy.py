"""Experimental selection on precomputed windows. Never changes the main ranking."""
from app.deadlock_events import _report
from app.deadlock_sequences import _links as speech_links
from app.sequence_comparison import compare_windows
from app.visual_cause import _links as danger_links


def _support(anchor: float, steps: list[dict], lines: list[dict]) -> list[dict]:
    """Require a relevant cue near an event added by the longer window."""
    visual = dict(event_links=[], speech_reports=[])
    for step in steps:
        for event in step["events"]:
            name = event["event"]
            if name in ("low_health", "death"):
                visual["event_links"].extend(danger_links(
                    {name: dict(state="before", at=step["at"])}, lines, anchor))
    support = []
    for line in lines:
        a, b = line["start"], line["end"]
        if (line["role"] not in ("discord", "microphone") or line.get("review")
                or not anchor-20 <= a < b <= anchor+5 or b-a > 15
                or not line.get("text", "").strip()):
            continue
        kind = _report(line["text"])
        visual["speech_reports"] = [dict(line, kind=kind, delayed=False)] if kind else []
        for link in speech_links(line, steps, visual, anchor):
            at = steps[link["step"]]["at"]
            if (at >= anchor-10 or abs(at-a) > 5 or link.get("context_only")
                    or link["kind"] == "overlap"):
                continue
            support.append(dict(at=at, event_cue=link["kind"], role=line["role"],
                                start=a, end=b))
    return support


def evaluate(anchor: float, windows: list[dict], lines: list[dict] | None = None) -> dict:
    """None indicates unavailable speech. An empty list denotes checked silence."""
    by_length = compare_windows(anchor, windows)
    support = []
    if by_length[10]:
        decision = "direct"
        selected = by_length[10]
    elif not by_length[20]:
        decision, selected = "insufficient_events", []
    elif lines is None:
        decision, selected = "needs_speech", []
    else:
        support = _support(anchor, by_length[20], lines)
        decision = "supported" if support else "no_support"
        selected = by_length[20] if support else []
    context = []
    if selected:
        context = [step for step in by_length[30] if step["at"] < selected[0]["at"]]
    return dict(decision=decision, steps=selected, support=support,
                context=context, cause_confirmed=False)
