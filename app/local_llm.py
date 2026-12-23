"""Temporary loopback-only llama.cpp process. No external inference endpoint."""

import hashlib
import json
import re
import secrets
import socket
import subprocess
import time
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from typing import Callable, Iterator

from app.resources import unchecked

MODEL = Path("models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf")
SHA256 = "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"
SERVER = Path("models/llama-b13304/llama-server.exe")
CUDA_SERVER = Path("models/llama-b13304-cuda124/llama-server.exe")
HOST = "127.0.0.1"


def server_for(device: str) -> Path:
    """Select the matching standalone build without changing system DLL paths."""
    if re.fullmatch(r"CUDA[0-9]+", device):
        return CUDA_SERVER
    return SERVER


class LocalModel:
    def __init__(self, port: int, token: str):
        self.port = port
        self.token = token

    def request(self, route: str, body: dict | None = None) -> dict:
        conn = HTTPConnection(HOST, self.port, timeout=120 if body else 2)
        try:
            conn.request("POST" if body else "GET", route,
                         json.dumps(body, ensure_ascii=False).encode() if body else None,
                         {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise ConnectionError(response.status)
            return json.loads(response.read(1_000_000))
        finally:
            conn.close()

    def chat(self, system: str, payload: dict, schema: dict, *, max_tokens: int = 256) -> dict:
        if type(max_tokens) is not int or not 1 <= max_tokens <= 768:
            raise ValueError("Invalid completion budget")
        text = json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")
        prompt = (f"<|im_start|>system\n{system}<|im_end|>\n"
                  f"<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n")
        answer = self.request("/completion", {
            "prompt": prompt, "temperature": 0, "seed": 42, "n_predict": max_tokens,
            "json_schema": schema, "cache_prompt": True, "stream": False,
        })
        if answer.get("stop_type") == "limit" or answer.get("truncated"):
            raise ValueError("Incomplete response")
        return json.loads(answer["content"])


@contextmanager
def local_model(threads: int, device: str,
                checkpoint: Callable[[], None] = unchecked, *,
                weights: tuple[Path, str] | None = None,
                projector: tuple[Path, str] | None = None) -> Iterator[LocalModel]:
    model = weights or (MODEL, SHA256)
    for path, digest in ([model, projector] if projector else [model]):
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Model checksum mismatch")
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    api = LocalModel(port, secrets.token_hex(24))
    args = [str(server_for(device).resolve()), "-m", str(model[0].resolve()), "--host", HOST, "--port", str(port),
            "--api-key", api.token, "-c", "4096", "-np", "1", "-t", str(threads),
            "--reasoning", "off", "--device", device, "-ngl", "0" if device == "none" else "99"]
    if projector:
        args.extend(["--mmproj", str(projector[0].resolve()), "--image-max-tokens", "160",
                     "--cache-ram", "0", "--no-cache-prompt"])
    checkpoint()
    with subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          stdin=subprocess.DEVNULL) as proc:
        try:
            deadline = time.monotonic() + 120
            while proc.poll() is None and time.monotonic() < deadline:
                try:
                    if api.request("/health").get("status") == "ok":
                        break
                except OSError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Local server unavailable")
            yield api
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
