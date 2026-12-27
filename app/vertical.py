"""Two vertical versions from the same finished edit. No timeline changes."""
import argparse
import json
import math
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from app.night_runtime import Session, awake, exclusive
from app.resources import monitor
from app.scene_review import preview_mix
from app.settings import Tracks, load_settings


def title_lines(title: str) -> list[str]:
    title = " ".join(title.upper().split())
    if not title:
        raise ValueError("Пустой заголовок")
    if len(title) <= 11 or " " not in title:
        return [title]
    split = min((i for i, c in enumerate(title) if c == " "), key=lambda i: abs(2*i-len(title)))
    return [title[:split], title[split+1:]]


def filters(lines: list[str], length: float, banner: float, audio: list[int], tracks: Tracks) -> str:
    """Generate fixed filter syntax. File names and titles never enter filter expressions."""
    if not math.isfinite(length) or not 0 < banner <= length or not 1 <= len(lines) <= 2:
        raise ValueError("Проверьте длительность клипа и плашки")
    start = min(length-banner, max(5., length/2 - banner/2))
    end = min(start, 5.)
    parts = [
        "[0:v:0]fps=60,split=2[back][front]",
        "[back]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
        "setsar=1,gblur=sigma=9,scale=1080:1920[bg]",
        "[front]scale=1080:1068:force_original_aspect_ratio=increase,"
        "crop=1080:1068,setsar=1[fg]",
        "[bg][fg]overlay=0:426[base]",
    ]
    source = "base"
    if end > .5:
        size = min(146 if len(lines)==1 else 120, max(10, int(1000 / max(map(len,lines)))))
        for i in range(len(lines)):
            y = 224 + (2*i-len(lines)+1)*62
            parts.append(
                f"[{source}]drawtext=fontfile=title.otf:textfile=line{i}.txt:expansion=none:"
                f"fontsize={size}:fontcolor=0xFFEB12:bordercolor=black:borderw=3:"
                f"shadowcolor=black@0.9:shadowx=6:shadowy=8:y={y}-text_h/2:"
                f"x='(w-text_w)/2-(w+text_w)/2*pow(max(0,1-t/0.32),3)"
                f"+(w+text_w)/2*pow(max(0,1-({end:.6f}-t)/0.28),3)':"
                f"enable='lt(t,{end:.6f})'[title{i}]")
            source = f"title{i}"
    parts.extend([
        f"[{source}]format=yuv420p,split=2[tiktok][copy]",
        "[1:v:0]scale=1080:608,format=rgba,colorkey=0x20ff10:0.28:0.08,"
        f"format=yuva420p,setsar=1,setpts=PTS-STARTPTS+{start:.6f}/TB[badge]",
        "[copy][badge]overlay=0:-124:eof_action=pass:repeatlast=0[shorts]",
    ])
    if len(audio) == 1:
        parts.append(f"[0:{audio[0]}]asplit=2[a1][a2]")
    elif len(audio) in (3, 4):
        roles = ("microphone", "discord", "game")
        ids = [getattr(tracks, role) for role in roles]
        if not set(ids) <= set(audio):
            raise ValueError("Нет звуковых дорожек по конфигурации")
        parts.extend([preview_mix([dict(role=r, index=j) for r,j in zip(roles,ids,strict=True)]),
                      "[mix]asplit=2[a1][a2]"])
    elif audio:
        raise ValueError("Неясные роли двух или более четырёх звуковых дорожек")
    return ";".join(parts)


def probe(path: Path) -> list[dict]:
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_streams",
        "-of", "json", str(path)], timeout=30))["streams"]


def video(streams: list[dict]) -> dict:
    rows = [x for x in streams if x["codec_type"] == "video"]
    if len(rows)!=1 or float(rows[0].get("start_time", "0")) > .05:
        raise ValueError("Ожидается один видеопоток с началом в нуле")
    return rows[0]


def local(path: Path) -> Path:
    if path.absolute().drive.upper() != "C:" or path.resolve().drive.upper() != "C:":
        raise ValueError("Используйте локальные файлы на C")
    return path.resolve(strict=True)


def export(source: Path, badge: Path, font: Path, title: str | None = None) -> Path:
    source, badge, font = map(local, (source, badge, font))
    cfg = load_settings(Path("config.yaml"))
    if cfg.runtime.profile != "gentle" or cfg.runtime.gpu_index != 0:
        raise ValueError("Требуется gentle и GPU 0")
    streams = probe(source)
    main = video(streams)
    if main["width"] <= main["height"] or main.get("sample_aspect_ratio") not in ("1:1","N/A",None):
        raise ValueError("Ожидается горизонтальный клип с квадратным пикселем")
    length = float(main["duration"])
    audio = [x["index"] for x in streams if x["codec_type"] == "audio"]
    lines = title_lines(title or source.stem)
    graph = filters(lines, length, float(video(probe(badge))["duration"]), audio, cfg.tracks)
    root = Path("workspace/night")
    root.mkdir(parents=True, exist_ok=True)
    with exclusive(root), awake(), tempfile.TemporaryDirectory(dir=source.parent) as work:
        tmp = Path(work)
        batch = tmp/"pair"
        batch.mkdir()
        shutil.copyfile(font, tmp/"title.otf")
        for i, text in enumerate(lines):
            (tmp/f"line{i}.txt").write_text(text, encoding="utf8")
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-xerror", "-filter_complex_threads", "1"]
        for path in (source, badge):
            cmd.extend(["-protocol_whitelist", "file", "-threads", "1"])
            if path == source:
                cmd.extend(["-readrate", "1"])
            cmd.extend(["-i", str(path)])
        cmd.extend(["-filter_complex", graph])
        outputs = []
        for i, name in enumerate(("TikTok", "Shorts"), 1):
            path = batch/(name+".mp4")
            outputs.append(path)
            cmd.extend(["-map", f"[{name.lower()}]"])
            if audio:
                cmd.extend(["-map", f"[a{i}]", "-c:a", "aac", "-b:a", "192k", "-threads:a", "1"])
            cmd.extend(["-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "h264_nvenc",
                        "-preset", "p4", "-pix_fmt", "yuv420p", "-b:v", "10M", "-g", "120",
                        "-movflags", "+faststart", "-t", str(length), str(path)])
        session = Session(tmp, 120)
        session.model = "vertical"
        with monitor("gentle", 0, before_model=True, observe=session.observe) as guard:
            session.wait(guard, 0)
            with subprocess.Popen(cmd, cwd=tmp) as proc:
                try:
                    while proc.poll() is None:
                        guard()
                        time.sleep(.4)
                    if proc.returncode:
                        raise RuntimeError("Ошибка FFmpeg")
                finally:
                    if proc.poll() is None:
                        proc.terminate()
        for path in outputs:
            result = probe(path)
            v = video(result)
            if ((v["width"],v["height"],v["avg_frame_rate"]) != (1080,1920,"60/1")
                    or len(result) != 1 + bool(audio)
                    or any(abs(float(x["duration"])-length) > .1 or
                           abs(float(x["start_time"])) > .05 for x in result)):
                raise ValueError("Проверьте длительность и синхронизацию")
        target = source.with_name(source.stem+" - Vertical")
        n = 1
        while target.exists():
            n += 1
            target = source.with_name(f"{source.stem} - Vertical {n}")
        batch.rename(target)
        return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("clip", type=Path)
    parser.add_argument("--badge", type=Path, required=True)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--title")
    args = parser.parse_args()
    print(export(args.clip, args.badge, args.font, args.title))
