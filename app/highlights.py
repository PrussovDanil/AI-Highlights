"""Join verified speech and acoustic reports on the source video clock."""

import argparse
import hashlib
import json
import sys
import tempfile
from collections import Counter
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path

from app.laugh_context import priority_key
from app.audio import RATE
from app.events import Event, write_event
from app.moments import extra_scenes, join_wordplay
from app.scene_links import join_related
from app.recording_context import PARTIES, PURPOSES, moment_clock, recording_context
from app.shortlist import DEFAULT_GAP, decisions, shortlist
from app.scene_review import write_review, write_shortlist
from app.scoring import ALGORITHM_VERSION, VOICES, select_scenes
from app.settings import ConfigError, Settings, load_settings
from app.sounds import GAME, MODEL, VOICE
from app.speech_input import SpeechInputError, load_window


class ReportError(ValueError):
    pass


def read(path: Path):
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def key(event):
    return event["role"], event["category"], event["peak"]


def ratings(paths, manifest_hash):
    result = {}
    for path in paths:
        data, _ = read(path)
        source, digest = read(path.with_name("events.json"))
        if (data["manifest_sha256"] != manifest_hash or source["manifest_sha256"] != manifest_hash
                or digest != data["events_sha256"] or source["model_sha256"] != MODEL):
            raise ReportError("Разметка не соответствует записи или файлу событий.")
        for row in data["labels"]:
            index = row["event_index"]
            if type(index) is not int or not 0 <= index < len(source["events"]):
                raise ReportError("Неверный номер события.")
            event = source["events"][index]
            if key(event) != (row["role"], row.get("category", "laughter"), row["peak"]):
                raise ReportError("Метка не совпадает с исходным событием.")
            if "status" in row:
                status = row["status"]
                if status in ("unreviewed", "group_only"):
                    continue
            else:
                status = {True: "confirmed", False: "rejected", None: "uncertain"}[row["confirmed"]]
            if status not in ("confirmed", "rejected", "uncertain") or (
                    result.setdefault(key(event), status) != status):
                raise ReportError("Неверные или противоречивые оценки события.")
    return result


def check_reports(speech, sounds, digest, limits):
    start, seconds = speech["start"], speech["seconds"]
    if type(start) is not int or type(seconds) is not int or start < 0 or not 1 <= seconds <= 600:
        raise ReportError("Недопустимое окно анализа.")
    for report in (speech, sounds):
        if (report["manifest_sha256"], report["start"], report["seconds"],
                report["sample_rate"]) != (digest, start, seconds, RATE):
            raise ReportError("Нужны отчёты для одной записи и одного окна.")
    if sounds.get("laughter") != asdict(limits) or sounds["model_sha256"] != MODEL:
        raise ReportError("Повторите app.sounds с текущими порогами смеха.")
    return start, seconds


def run(manifest: Path, transcript: Path, events: Path, feedback: list[Path], settings: Settings,
        scene_feedback: list[Path] | None = None, gap: float = DEFAULT_GAP,
        whole_window: bool = False, *, purpose: str | None = None,
        party: str | None = None, clock: str | None = None):
    video, digest = read(manifest)
    context = recording_context(video, purpose=purpose, party=party, clock=clock)
    speech, speech_hash = read(transcript)
    sounds, sounds_hash = read(events)
    limits = settings.laughter
    start, seconds = check_reports(speech, sounds, digest, limits)
    end = min(start + seconds, float(Fraction(video["video"]["duration_seconds"])))
    windows = load_window(manifest, settings.tracks, start, seconds, include_game=True)
    labels = ratings(feedback, digest)
    segments, gaps = [], []
    for role, (origin, audio) in windows.items():
        records = [sounds["coverage"][role]]
        if role in VOICES:
            track = speech["tracks"][role]
            records.append(track)
            for line in track["segments"]:
                if line["role"] != role or not start <= line["start"] < line["end"] <= start + seconds:
                    raise ReportError("Проверьте время и дорожку речи.")
                segments.append({k: line[k] for k in ("role", "start", "end", "text", "review")})
            gaps.extend(track["unrecognized"])
        if any(Fraction(r["origin_seconds"]) != origin or r["samples"] != len(audio) for r in records):
            raise ReportError("Дорожки отчётов не совпадают с исходным звуком.")
    segments.sort(key=lambda s: s["start"])
    matched = Counter()
    for event in sounds["events"]:
        role, category, peak = key(event)
        if (role not in windows or category not in (VOICE if role in VOICES else GAME)
                or not start <= event["start"] <= peak < event["end"] <= start + seconds
                or not 0 <= event["score"] <= 1):
            raise ReportError("Повреждены данные звукового события.")
        if category == "laughter":
            if event["score"] < limits.candidate:
                raise ReportError("Событие ниже порога смеха.")
            event["tier"] = "confident" if event["score"] >= limits.confident else "candidate"
        event.pop("feedback", None)
        if key(event) in labels:
            event["feedback"] = labels[key(event)]
            matched[event["feedback"]] += 1
    scenes = select_scenes(segments, sounds["events"], start, end)
    for scene in scenes:
        scene["kind"] = "laughter"
    additional = extra_scenes(segments, sounds["events"], scenes, start, end)
    scenes = sorted(join_related(join_wordplay(scenes + additional, segments), segments),
                    key=priority_key)
    additional = [s for s in scenes if s["kind"] in ("speech", "dialogue")]
    for scene in scenes:
        scene["local_peak"] = moment_clock(context, scene["peak"])
        def overlaps(row):
            return row["start"] < scene["end"] and row["end"] > scene["start"]

        scene["segments"] = list(filter(overlaps, segments))
        if any(map(overlaps, gaps)):
            scene["doubts"].append("Возможен пропуск речи в расшифровке.")
    report = dict(recording_context=context, algorithm=ALGORITHM_VERSION,
                  manifest_sha256=digest, transcript_sha256=speech_hash,
                  events_sha256=sounds_hash, start=start, end=end, laughter=asdict(limits),
                  feedback=dict(matched=matched, supplied=len(labels)), scenes=scenes)
    if scene_feedback:
        rows = [row for path in dict.fromkeys(scene_feedback)
                for row in decisions(path, digest, speech_hash)]
        report["decisions"] = rows
        report["shortlist_options"] = dict(gap_seconds=gap, whole_window=whole_window)
        report["shortlist"] = shortlist(rows, segments, start, end, gap, whole_window=whole_window)
    root = Path("workspace")
    root.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=root, prefix="highlights-"))
    (folder / "scenes.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    if report.get("shortlist"):
        print(write_shortlist(folder, report["shortlist"], windows))
    if additional:
        extra = folder / "speech"
        extra.mkdir()
        print(write_review(extra, additional, windows, speech_only=True))
    return write_review(folder, scenes, windows)


def main():
    parser = argparse.ArgumentParser(description="Предложить сцены для прослушивания")
    for name in ("manifest", "transcript", "events"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--feedback", type=Path, action="append", default=[])
    parser.add_argument("--scene-feedback", type=Path, action="append", default=[])
    parser.add_argument("--purpose", choices=PURPOSES)
    parser.add_argument("--party", choices=PARTIES)
    parser.add_argument("--local-start", metavar="HH:MM:SS")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--merge-gap", type=float, default=DEFAULT_GAP,
                      help="Сохранять паузы между выбранными сценами до указанного числа секунд")
    mode.add_argument("--whole-window", action="store_true",
                      help="Оставить окно анализа целиком с метками выбранных сцен")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    level, event = "INFO", Event.HIGHLIGHTS_FAILED
    try:
        settings = load_settings(args.config)
        level = settings.log_level
        print(run(args.manifest, args.transcript, args.events, args.feedback, settings,
                  args.scene_feedback, args.merge_gap, args.whole_window,
                  purpose=args.purpose, party=args.party, clock=args.local_start))
        event = Event.HIGHLIGHTS_READY
    except (ConfigError, SpeechInputError, ReportError) as exc:
        print(exc, file=sys.stderr)
    except (OSError, ValueError, LookupError, TypeError, ArithmeticError, AttributeError):
        print("Проверьте локальные файлы и структуру отчётов.", file=sys.stderr)
    try:
        write_event(event, level)
    except OSError:
        return 2
    return int(event is Event.HIGHLIGHTS_FAILED)


if __name__ == "__main__":
    raise SystemExit(main())
