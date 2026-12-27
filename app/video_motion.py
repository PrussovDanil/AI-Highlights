"""Offline temporal order probe. Requires the separate video environment."""

import argparse
import json
import os
import re
import time
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Iterator

from app.inference import managed
from app.resources import Sample, monitor

FRAMES, HEIGHT, WIDTH, FPS = 24, 216, 384, 4
DESCRIPTION = ("Describe this gameplay clip in chronological order. What does the player do "
               "and what visibly happens next? Mention only visible evidence, say unknown "
               "if the outcome is unclear. Use at most 30 words.")


def question(options: list[str]) -> str:
    if (len(options) != 2 or not all(isinstance(x, str) and x.strip() for x in options)
            or options[0].strip() == options[1].strip()):
        raise ValueError("Expected two distinct visible states")
    return (f"Which is visible FIRST in this video? A: {options[0]}. B: {options[1]}. "
            "Start with A or B. Briefly describe the change. "
            "Is an attack visibly unsuccessful? Say unknown if unclear.")


def choice(answer: str) -> str:
    match = re.match(r"^\s*[*]*(?:Option\s+)?([AB])(?=[*.,:)\s]|$)", answer)
    return match[1] if match else "?"


def sampled_frames(rgb: bytes, reverse: bool = False) -> list[bytes]:
    """Same 12 midpoints for both image backends, in presentation order."""
    size = HEIGHT * WIDTH * 3
    if len(rgb) != 48 * size:
        raise ValueError("Expected 48 RGB24 frames")
    frames = [rgb[i * size:(i + 1) * size] for i in range(2, 48, 4)]
    return frames[::-1] if reverse else frames


def prepare(processor: Any, family: str, rgb: bytes, reverse: bool, prompt: str,
            fps: int = FPS) -> Any:
    if type(fps) is not int or fps not in (4, 8):
        raise ValueError("Expected 4 or 8 fps")
    count = 6 * fps
    if len(rgb) != count * HEIGHT * WIDTH * 3:
        raise ValueError("Invalid RGB24 video length")
    if family == "qwen-images":
        parts = sampled_frames(rgb, reverse)
        from PIL import Image

        images = [Image.frombytes("RGB", (WIDTH, HEIGHT), part) for part in parts]
        content = [{"type": "image"} for _ in images] + [{"type": "text", "text": prompt}]
        text = processor.apply_chat_template([{"role": "user", "content": content}],
                                             tokenize=False, add_generation_prompt=True)
        return processor(text=[text], images=images, return_tensors="pt")
    import torch
    from transformers.video_utils import VideoMetadata

    frames = torch.frombuffer(bytearray(rgb), dtype=torch.uint8).reshape(count, HEIGHT, WIDTH, 3)
    video = frames.permute(0, 3, 1, 2)
    metadata = VideoMetadata(total_num_frames=count, fps=fps, duration=count / fps,
                             frames_indices=list(range(count)), width=WIDTH, height=HEIGHT)
    if family == "smol":
        text = f"<|im_start|>User:{processor.video_token}\n{prompt}<end_of_utterance>\nAssistant:"
    else:
        content = [{"type": "video"}, {"type": "text", "text": prompt}]
        text = processor.apply_chat_template([{"role": "user", "content": content}],
                                             tokenize=False, add_generation_prompt=True)
    videos = [video.flip(0) if reverse else video]
    return processor(text=[text], videos=[videos] if family == "smol" else videos,
                     video_metadata=[metadata], do_sample_frames=False, return_tensors="pt")


@contextmanager
def engine(family: str, weights: Path) -> Iterator[Callable]:
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "HF_HUB_OFFLINE"):
        os.environ[key] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    free, total = torch.cuda.mem_get_info()
    torch.cuda.set_per_process_memory_fraction((free - 700 * 1024**2) / total)
    opts = {}
    if family in ("qwen", "qwen-images"):
        opts["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
            llm_int8_skip_modules=["lm_head", "visual"])
    processor = AutoProcessor.from_pretrained(weights, local_files_only=True)
    model = AutoModelForImageTextToText.from_pretrained(
        weights, local_files_only=True, dtype=torch.bfloat16, device_map={"": 0},
        attn_implementation="sdpa", **opts).eval()

    @torch.inference_mode()
    def compute(path: Path | None, reverse: bool, prompt: str, limit: int = 48,
                fps: int = FPS) -> dict:
        start = time.monotonic()
        if path is None:
            content = [{"type": "text", "text": prompt}]
            text = processor.apply_chat_template([{"role": "user", "content": content}],
                                                 tokenize=False, add_generation_prompt=True)
            batch = processor(text=[text], return_tensors="pt")
        else:
            batch = prepare(processor, family, path.read_bytes(), reverse, prompt, fps)
        batch = batch.to("cuda", dtype=torch.bfloat16)
        size = batch.input_ids.shape[1]
        output = model.generate(**batch, do_sample=False, max_new_tokens=limit)
        answer = processor.batch_decode(output[:, size:], skip_special_tokens=True)[0]
        generated = output.shape[1] - size
        return dict(answer=answer, choice=choice(answer), tokens=size,
                    reached_limit=generated >= limit,
                    seconds=round(time.monotonic() - start, 2),
                    peak_mib=torch.cuda.max_memory_allocated() // 1024**2)

    yield compute


def run(folder: Path, family: str, weights: Path, *, describe: bool = False) -> None:
    cases = json.loads((folder / "inputs.json").read_bytes())
    options = [None] * len(cases) if describe else json.loads((folder / "questions.json").read_bytes())
    prefix = family + ("-free" if describe else "")
    jobs = []
    for i, (case, pair) in enumerate(zip(cases, options, strict=True)):
        number = case["id"]
        if type(number) is not int:
            raise ValueError("Integer ID required")
        jobs.append((number, DESCRIPTION if describe else question(pair), "AB"[i % 2]))
    if not jobs or len(set(x[0] for x in jobs)) != len(jobs):
        raise ValueError("Expected unique video IDs")

    def observe(sample: Sample, mode: str) -> None:
        with (folder / f"{prefix}-thermal.jsonl").open("a", encoding="utf8") as log:
            print(json.dumps(dict(time=time.time(), mode=mode, **asdict(sample))), file=log)

    with (folder / f"{prefix}.jsonl").open("x", encoding="utf8") as results:
        with monitor("gentle", 0, before_model=True, observe=observe) as check:
            with managed(check, engine, family, weights) as worker:
                for number, prompt, first in jobs:
                    for reverse in ((False,) if describe else (False, True)):
                        check()
                        result = worker(folder / f"{number}.rgb", reverse, prompt)
                        expected = ("B" if first == "A" else "A") if reverse else first
                        row = dict(id=number, reverse=reverse, **result)
                        if describe:
                            row.pop("choice")
                        else:
                            row["expected"] = expected
                        print(json.dumps(row), file=results, flush=True)
                        print(number, reverse, row.get("choice", "-"), result["peak_mib"], flush=True)
                        time.sleep(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("family", choices=["smol", "qwen"])
    parser.add_argument("weights", type=Path)
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.family, args.weights, describe=args.describe)
