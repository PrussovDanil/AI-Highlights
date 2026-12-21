"""Team kill feed and spoken reports. Neither establishes who got the kill."""
import re

from app.video_motion import FPS, FRAMES, HEIGHT, WIDTH


def _rows(frame: memoryview) -> int:
    # Light attacker label at the left edge, red victim after the icons.
    count = 0
    for y in range(44, 77, 8):
        def pixel(x: int, dy: int) -> tuple[int, int, int]:
            i = ((y+dy)*WIDTH+x)*3
            return frame[i], frame[i+1], frame[i+2]

        if sum(r >= 175 and g >= 165 and b >= 135 and 0 <= r-b <= 65
               for x in range(14, 21) for dy in (-2, 0, 2)
               for r, g, b in [pixel(x, dy)]) < 13:
            continue
        run = 0
        for x in range(40, 109):
            red = sum(r >= 180 and max(g, b) < r*.73 and abs(g-b) < 40
                      for dy in (-2, 0, 2) for r, g, b in [pixel(x, dy)])
            run = run+1 if red >= 2 else 0
            if run >= 7:
                count += 1
                break
    return count


_KILL = re.compile(r"\b(?:его|е[её]|врага|противника) (?:\w+ )?убил[аио]?\b|"
                   r"\b(?:убил[аи]?|добил[аи]?) (?:его|е[её]|врага|противника)\b")
_SKILL = re.compile(r"\b(?:ульт(?:а|у|ой|анул[аи]?)?|скилл\w*|способност\w*|"
                    r"стан(?:ом)?|хук(?:ом)?|обилк\w*|абилк\w*)\b")
_FAIL = re.compile(r"\b(?:промахнул\w*|мимо|в молоко|не попал[аи]?|не сработал[аио]?|"
                   r"впустую|не задел[аио]?|не прожал[аи]?|не прош[её]л|не прошла)\b")
_INTERRUPT = re.compile(r"\b(?:прерву|прервать|сбить|собью)\b.{0,40}\bульт\w*\b"
                        r".{0,55}\b(?:не смог|не вышло|не успел|а прервал себе|не получилось)\b")


def _report(text: str) -> str | None:
    text = text.lower().replace("ё", "е")
    if "?" in text or re.search(r"\b(?:если бы|чуть не|почти|не убил\w*|не промахнул\w*)\b", text):
        return None
    for clause in re.split(r"[.!;]", text):
        if _SKILL.search(clause):
            if _INTERRUPT.search(clause):
                return "failed_interrupt_story"
            if _FAIL.search(clause):
                return "ability_failure_report"
    return "kill_report" if _KILL.search(text) else None


def observations(rgb: bytes, start: float, onset: float, lines: list[dict]) -> dict:
    stride = HEIGHT*WIDTH*3
    if len(rgb) != stride*FRAMES or not 0 <= start <= onset < start+FRAMES/FPS:
        raise ValueError("Invalid feed window")
    data = memoryview(rgb)
    counts = [_rows(data[i*stride:(i+1)*stride]) for i in range(FRAMES)]
    reports = []
    for s in lines:
        a, b = s["start"], s["end"]
        if (s.get("review") or s["role"] not in ("discord", "microphone")
                or not onset-6 <= a < b <= onset+22 or a > onset+12 or b-a > 15):
            continue
        kind = _report(s["text"])
        if kind:
            reports.append(dict(kind=kind, start=a, end=b, role=s["role"],
                                delayed=a > onset+4, confirmed=False))
    kills = []
    for i in range(2, FRAMES-2):
        # A row moving upwards must not be counted again after a brief dropout.
        if min(counts[i:i+3]) <= max(counts[max(0, i-5):i]):
            continue
        at = start+i/FPS
        cues = [s for s in reports if s["kind"] == "kill_report"
                and at-1 <= s["start"] <= at+5]
        row = counts[i] if counts[i] == counts[i-1]+1 else None
        kills.append(dict(event="enemy_kill_candidate", at=at, feed_row=row,
                          lead_seconds=round(onset-at, 3),
                          before_laugh=at < onset, player_credit="unknown", cues=cues))
    return dict(team_kills=kills, speech_reports=reports)
