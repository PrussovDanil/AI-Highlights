"""Validate and transcribe an explicitly exported local review. No automatic DB writes."""
import argparse
import base64
import hashlib
import json
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from app import speech
from app.humor_feedback import HEADER, parse
from app.inference import managed
from app.resources import monitor
from app.scene_review import _clock
from app.settings import load_settings

MAX_BYTES = 16 * 1024**2
EMPTY = "· юмор – · монтаж – · тип – · контекст –"


def unpack(raw: bytes, data: dict) -> tuple[dict[int, str], dict[int, bytes]]:
    if data["version"] != 1 or data["selection"] != hashlib.sha256(raw).hexdigest():
        raise ValueError("Wrong review")
    groups = json.loads(raw)
    ratings = data["ratings"]
    rows = parse(groups, ratings) if ratings else []
    text = {r[0]: line for r, line in zip(rows, ratings.splitlines()[1:], strict=True)}
    clips = {}
    for item in data["clips"]:
        i = item["id"]
        if type(i) is not int or not 1 <= i <= len(groups) or i in clips:
            raise ValueError("Invalid voice note position")
        g = groups[i-1]
        stamp = _clock(g["start"])+" — "+_clock(g["end"])
        if stamp != item["time"]:
            raise ValueError("Mismatched clip")
        clips[i] = base64.b64decode(item["audio"], validate=True)
        if not 0 < len(clips[i]) <= MAX_BYTES:
            raise ValueError("Invalid audio length")
        text.setdefault(i, f"{i}. {stamp} {EMPTY}")
    if not clips or len(text) > 20:
        raise ValueError("Invalid page")
    return text, clips


def pcm(blob: bytes):
    import numpy as np

    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
           "-protocol_whitelist", "pipe", "-format_whitelist",
           "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,ogg,wav,mp3,aac,flac",
           "-i", "pipe:0", "-map", "0:a:0", "-ac", "1", "-ar", str(speech.RATE),
           "-t", "602", "-f", "s16le", "pipe:1"]
    raw = subprocess.check_output(cmd, input=blob, timeout=60, stderr=subprocess.PIPE)
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32)/32768
    if not 0 < len(audio) <= 601*speech.RATE:
        raise ValueError("Expected at most ten minutes of audio")
    return audio


def merge_note(row: str, words: str) -> str:
    clean = " ".join(words.split())
    if not clean:
        return "" if row.endswith(EMPTY) else row
    separator = " / " if " — " in row.partition(" · контекст ")[2] else " — "
    return row + separator + "Голосом — " + clean


def transcribe(selection: Path, bundle: Path) -> Path:
    if bundle.stat().st_size > 440*1024**2:
        raise ValueError("Oversized review")
    raw = selection.read_bytes()
    text, clips = unpack(raw, json.loads(bundle.read_bytes()))
    cfg = load_settings(Path("config.yaml"))
    Path("workspace").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="voice-", dir="workspace"))
    speech.write_json(folder/"source.json", dict(selection=hashlib.sha256(raw).hexdigest(),
                                                  positions=list(clips)))
    plans = {}
    with monitor("gentle", cfg.runtime.gpu_index, before_model=True) as check:
        with managed(check, speech._vad) as vad:
            for i, blob in clips.items():
                check()
                plans[i] = vad(Fraction(0), pcm(blob))
        speech.write_json(folder/"vad.json", plans)
        model = Path("models/large-v3-turbo")
        hints = speech.vocabulary(extra=cfg.game.terms)
        with managed(check, speech._whisper, model, cfg.runtime, hints) as decode:
            for i, blob in clips.items():
                check()
                track = speech._recognize(decode, "author", pcm(blob), plans[i], check)
                speech.write_json(folder/f"{i:02}.json", dict(track, model=model.name))
                words = " ".join(s["text"] for s in track["segments"])
                text[i] = merge_note(text[i], words)
                if not words.strip():
                    print(f"№ {i} — речь не распознана")
                    if not text[i]:
                        del text[i]
    draft = HEADER+"\n"+"\n".join(text[i] for i in sorted(text))
    if text:
        parse(json.loads(raw), draft)
        (folder/"ratings.txt").write_text(draft, encoding="utf8")
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Локальный черновик оценок с голосовыми заметками")
    parser.add_argument("selection", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    print(transcribe(args.selection, args.bundle))
