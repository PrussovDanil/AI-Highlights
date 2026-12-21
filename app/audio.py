"""Extract separate local analysis tracks from one validated OBS report entry."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import wave
from fractions import Fraction
from pathlib import Path
from typing import Any

from app.events import Event, write_event
from app.probe import ProbeError, probe
from app.recording_context import obs_clock
from app.settings import ConfigError, Settings, load_settings

RATE = 16000
ROLES = ("microphone", "discord", "game")


class AudioError(RuntimeError):
    pass


def select_source(report: Path, number: int, settings: Settings) -> dict[str, Any]:
    try:
        data = json.loads(report.read_text(encoding="utf-8-sig"))
        sources = data["sources"]
        if data["source_bin"] != settings.source_bin:
            raise AudioError("Ящик изменился. Обновите отчёт Media Pool.")
        if not isinstance(sources, list) or not 1 <= number <= len(sources):
            raise AudioError("Проверьте номер записи в отчёте (от 1).")
        source = sources[number - 1]
        path = Path(source["path"])
        if (
            not path.is_absolute() or str(path).startswith("\\\\")
            or not isinstance(source["uid"], str) or not source["uid"].strip()
            or "metadata" not in source
        ):
            raise AudioError("Выберите доступную запись с полными метаданными.")
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise AudioError("Не удалось прочитать локальный отчёт app.media.") from None
    fresh = probe(path, settings.tracks)
    if fresh != source["metadata"]:
        raise AudioError("Метаданные или роли изменились. Обновите отчёт Media Pool.")
    return {"uid": source["uid"], "path": str(path), "metadata": fresh}


def samples(track: dict[str, Any]) -> int:
    return round(Fraction(track["duration_seconds"]) * RATE)


def command(source: dict[str, Any], output: Path, seconds: int, threads: int) -> list[str]:
    args = [
        "ffmpeg", "-v", "error", "-nostdin", "-n", "-xerror", "-filter_threads", str(threads),
        "-protocol_whitelist", "file", "-threads", str(threads), "-i", source["path"],
    ]
    for track in source["metadata"]["audio"]:
        role = track["role"]
        if role not in ROLES:
            continue
        # Resample once across the entire stream, never restart the filter at a join.
        filters = (
            f"asetpts=PTS-STARTPTS,aresample={RATE},atrim=end_sample={samples(track)},"
            "asetnsamples=n=1600:p=0"
        )
        args.extend([
            "-map", f"0:{track['index']}", "-map_metadata", "-1", "-af", filters,
            "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", "-f", "segment",
            "-segment_time", str(seconds), "-segment_format", "wav",
            str(output / f"{role}-%05d.wav"),
        ])
    return args


def read_chunks(folder: Path, track: dict[str, Any], seconds: int, origin: Fraction) -> list[dict]:
    offset = Fraction(track["time_base"]) * track["start_pts"] - origin
    total = samples(track)
    chunks = []
    files = sorted(folder.glob(f"{track['role']}-*.wav"))
    size = seconds * RATE
    if not total or len(files) != (total + size - 1) // size:
        raise AudioError("Неожиданное число аудиочастей.")
    for index, path in enumerate(files):
        start = index * size
        count = min(size, total - start)
        with wave.open(str(path), "rb") as stream:
            if stream.getparams()[:4] != (1, 2, RATE, count):
                raise AudioError("Формат или число отсчётов WAV не совпадает с расчётом.")
            stream.setpos(count - 1)
            if len(stream.readframes(1)) != 2:
                raise AudioError("Неполный WAV.")
        chunks.append({
            "file": path.name, "start_sample": start, "samples": count,
            "start_seconds": str(offset + Fraction(start, RATE)),
            "end_seconds": str(offset + Fraction(start + count, RATE)),
        })
    return chunks


def verify_pcm(source: dict[str, Any], folder: Path, results: list[dict], threads: int) -> None:
    """Compare each concatenated PCM stream to an unsegmented decode of its own source."""
    args = [
        "ffmpeg", "-v", "error", "-nostdin", "-n", "-xerror", "-filter_threads", str(threads),
        "-protocol_whitelist", "file", "-threads", str(threads), "-i", source["path"],
    ]
    for index, track in enumerate(results):
        args.extend([
            "-map", f"0:{track['index']}", f"-filter:a:{index}",
            f"aresample={RATE},atrim=end_sample={samples(track)}",
        ])
    args.extend([
        "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le",
        "-f", "streamhash", "-hash", "sha256", "pipe:1",
    ])
    output = subprocess.run(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=max(300, int(float(source["metadata"]["duration"])) * 2),
    ).stdout.decode("ascii").splitlines()
    output = [line for line in output if line.strip() and not line.startswith("#")]
    if len(output) != len(results):
        raise AudioError("FFmpeg не вернул контрольные суммы всех дорожек.")
    for index, track in enumerate(results):
        digest = hashlib.sha256()
        for chunk in track["chunks"]:
            with wave.open(str(folder / chunk["file"]), "rb") as stream:
                while block := stream.readframes(65536):
                    digest.update(block)
        # FFmpeg streamhash v2 includes byte count, v1 used a media type prefix.
        fields = [item.strip() for item in output[index].split(",")]
        expected = digest.hexdigest()
        if fields not in (
            [str(index), str(samples(track) * 2), expected],
            [str(index), "a", f"SHA256={expected}"],
        ):
            raise AudioError(f"PCM не совпадает с исходником для A{track['obs']}.")
        track["verified_sha256"] = digest.hexdigest()


def extract(source: dict[str, Any], seconds: int, threads: int, verify: bool = False) -> Path:
    if not 1 <= seconds <= 3600:
        raise AudioError("Размер части должен быть от 1 до 3600 секунд.")
    metadata = source["metadata"]
    tracks = [t for t in metadata["audio"] if t["role"] in ROLES]
    if sorted(t["role"] for t in tracks) != sorted(ROLES):
        raise AudioError("Требуются отдельные дорожки микрофона, Discord и игры.")
    root = Path("workspace")
    root.mkdir(exist_ok=True)
    required = sum(2 * samples(t) + 4096 * (1 + samples(t) // (RATE * seconds)) for t in tracks)
    if shutil.disk_usage(root).free < required + 2**30:
        raise AudioError("Недостаточно места для WAV и резерва 1 ГиБ.")
    folder = Path(tempfile.mkdtemp(prefix="audio-", dir=root))
    video = metadata["video"]
    origin = video["start_pts"] * Fraction(video["time_base"])
    try:
        subprocess.run(
            command(source, folder, seconds, threads), check=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=max(300, int(float(metadata["duration"])) * 2),
        )
        results = [
            {**t, "chunks": read_chunks(folder, t, seconds, origin)} for t in tracks
        ]
        if verify:
            verify_pcm(source, folder, results, threads)
    except (subprocess.SubprocessError, OSError, wave.Error, EOFError, AudioError) as exc:
        reason = str(exc) if isinstance(exc, AudioError) else "Проверьте FFmpeg и доступ к файлам."
        raise AudioError(f"Не завершено ({folder.name}). {reason}") from None
    manifest = {
        "local_start": obs_clock(str(source["path"])),
        "uid": source["uid"], "video": video, "sample_rate": RATE, "channels": 1,
        "format": "pcm_s16le", "tracks": results,
    }
    temp = folder / "manifest.tmp"
    temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    target = folder / "manifest.json"
    temp.rename(target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Подготовка WAV из сохранённого отчёта")
    parser.add_argument("report", type=Path)
    parser.add_argument("--source", type=int, required=True, help="Номер записи от 1")
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--verify", action="store_true", help="Сверить PCM повторным декодированием")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    level = "INFO"
    event = Event.AUDIO_FAILED
    try:
        settings = load_settings(args.config)
        level = settings.log_level
        source = select_source(args.report, args.source, settings)
        manifest = extract(source, args.seconds, settings.runtime.cpu_threads, args.verify)
        print(f"Карта частей: {manifest}")
        event = Event.AUDIO_READY
    except (AudioError, ProbeError, ConfigError) as exc:
        print(exc, file=sys.stderr)
    except OSError:
        print("Проверьте свободное место и доступ к workspace.", file=sys.stderr)
    try:
        write_event(event, level)
    except OSError:
        print("Не удалось записать журнал.", file=sys.stderr)
        return 2
    return int(event is Event.AUDIO_FAILED)


if __name__ == "__main__":
    raise SystemExit(main())
