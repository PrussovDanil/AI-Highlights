"""Recover approved source intervals and avoid replaying shared context."""

import hashlib
import json
import re
from pathlib import Path


def _seconds(clock: str) -> float:
    hours, minutes, seconds = clock.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def decisions(path: Path, manifest: str, transcript: str) -> list[dict]:
    data = json.loads(path.read_bytes())
    video = data["source"] == "user_video_review"
    folder = path.parent.parent if video else path.parent
    raw = (folder / "scenes.json").read_bytes()
    report = json.loads(raw)
    if (hashlib.sha256(raw).hexdigest() != data["scenes_sha256"]
            or report["manifest_sha256"] != manifest or report["transcript_sha256"] != transcript):
        raise ValueError("Несовместимая подборка.")
    scenes = report["scenes"]
    if video:
        html = (path.parent / "review.html").read_bytes()
        if hashlib.sha256(html).hexdigest() != data["review_sha256"]:
            raise ValueError("Страница изменилась.")
        times = re.findall(r'<article data-time="([^"]+)">', html.decode())
        scenes = [s for s in scenes if s["kind"] in ("speech", "dialogue")]
    result = []
    for label in data["labels"]:
        rank = label["rank"]
        if type(rank) is not int or not 1 <= rank <= len(scenes):
            raise ValueError("Неверный номер оценки.")
        scene = scenes[rank - 1]
        start, end = scene["start"], scene["end"]
        if video:
            if times[rank-1] != label["preview"] or label["peak"] != scene["peak"]:
                raise ValueError("Оценка другого видео.")
            start, end = map(_seconds, label["preview"].split(" — "))
        elif (round(start * 1000), round(end * 1000)) != (label["start_ms"], label["end_ms"]):
            raise ValueError("Оценка другой сцены.")
        if not report["start"] <= start <= scene["peak"] < end <= report["end"]:
            raise ValueError("Проверьте границы.")
        if label["keep"] is not None and type(label["keep"]) is not bool:
            raise ValueError("Неизвестная оценка.")
        result.append(dict(start=start, end=end, peak=scene["peak"], keep=label["keep"],
                           comment=label.get("comment"), rank=rank, source=data["source"]))
    return result


DEFAULT_GAP = 20
TARGET_SECONDS = 60
MAX_SECONDS = 120


def shortlist(rows: list[dict], lines: list[dict], start: float, end: float,
              gap: float = DEFAULT_GAP, *, whole_window: bool = False) -> list[dict]:
    """Keep source material between nearby picks, or the entire analysis window."""
    if not 0 <= gap <= 600:
        raise ValueError("Недопустимый интервал объединения.")
    groups = []
    for row in sorted(rows, key=lambda r: r["start"]):
        if row["keep"] is not True:
            continue
        left, right = row["start"], row["end"]
        # Keep phrases crossing a cut, without following an unbounded conversation.
        for line in lines:
            if line.get("review"):
                continue
            if line["start"] < row["start"] < line["end"]:
                left = min(left, max(start, row["start"] - 6, line["start"]))
            if line["start"] < row["end"] < line["end"]:
                right = max(right, min(end, row["end"] + 6, line["end"]))
        if not whole_window and right - left > MAX_SECONDS:
            left = max(left, min(row["peak"] - MAX_SECONDS / 2, right - MAX_SECONDS))
            right = left + MAX_SECONDS
        groups.append(dict(start=left, end=right, picks=[row]))
    merged = []
    for group in sorted(groups, key=lambda g: g["start"]):
        if merged:
            previous = merged[-1]
            pause = group["start"] - previous["end"]
            length = max(previous["end"], group["end"]) - previous["start"]
            limit = MAX_SECONDS if pause <= 0 else TARGET_SECONDS
        if merged and (whole_window or (pause <= gap and length <= limit)):
            merged[-1]["end"] = max(merged[-1]["end"], group["end"])
            merged[-1]["picks"].extend(group["picks"])
        else:
            merged.append(group)
    if whole_window and merged:
        merged[0].update(start=start, end=end)
    return merged
