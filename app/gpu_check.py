"""Optional isolated CUDA and Whisper smoke test for Windows."""

import argparse
import ctypes
import os
import subprocess
import sys
from pathlib import Path


def configure_cuda() -> None:
    root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    paths = [root / package / "bin" for package in ("cudnn", "cublas", "cuda_nvrtc")]
    for path in paths:
        if not path.is_dir():
            raise RuntimeError(f"Missing NVIDIA package: {path.parent.name}")
    os.environ["PATH"] = os.pathsep.join([*map(str, paths), os.environ.get("PATH", "")])
    # Load the complete distribution before CTranslate2 loads its bundled stub.
    ctypes.WinDLL(str(paths[0] / "cudnn64_9.dll"))


def check_backend() -> None:
    configure_cuda()
    import ctranslate2 as ct

    lib = ctypes.WinDLL("cudnn64_9.dll")
    handle = ctypes.c_void_p()
    status = lib.cudnnCreate(ctypes.byref(handle))
    if status:
        raise RuntimeError(f"cudnnCreate: {status}")
    if lib.cudnnDestroy(handle):
        raise RuntimeError("cudnnDestroy failed")
    types = ct.get_supported_compute_types("cuda", 0)
    if "float16" not in types:
        raise RuntimeError("CUDA FP16 is unavailable")
    print(f"cuDNN {lib.cudnnGetVersion()}, CTranslate2 {ct.__version__}, CUDA FP16 OK")


def check_model(path: Path) -> None:
    if not (path / "model.bin").is_file() or not (path / "tokenizer.json").is_file():
        raise RuntimeError("Missing local Whisper model or tokenizer")
    import ctranslate2 as ct
    import numpy as np
    from faster_whisper import WhisperModel

    model = WhisperModel(
        str(path), device="cuda", compute_type="float16", cpu_threads=2, local_files_only=True
    )
    features = np.ones((1, model.model.n_mels, 3000), dtype=np.float32)
    encoded = model.model.encode(ct.StorageView.from_array(features), to_cpu=True)
    values = np.asarray(encoded, dtype=np.float32)
    if not np.isfinite(values).all() or not values.std() > 0:
        raise RuntimeError("Invalid CTranslate2 encoder output")
    print(f"CTranslate2 encoder OK: {values.shape}")
    signal = np.sin(np.arange(16000) * (440 * 2 * np.pi / 16000)).astype(np.float32) * 0.1
    segments, _ = model.transcribe(signal, language="ru", beam_size=1, vad_filter=False)
    list(segments)  # Decoding is lazy. Silence or a tone may yield no text.
    print(f"Whisper inference OK: {model.model.device}, {model.model.compute_type}")


def main() -> int:
    parser = argparse.ArgumentParser(description="CUDA smoke test for Windows")
    parser.add_argument("--model", type=Path, help="Local Faster Whisper model directory")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        try:
            check_backend()
            if args.model:
                check_model(args.model)
        except (ImportError, RuntimeError, OSError, ValueError) as exc:
            print(f"GPU check failed: {exc}", file=sys.stderr)
            return 1
        return 0
    command = [sys.executable, "-m", "app.gpu_check", "--worker"]
    if args.model:
        command.extend(["--model", str(args.model)])
    try:
        result = subprocess.run(command, timeout=120, check=False)
    except subprocess.TimeoutExpired:
        print("GPU check timed out", file=sys.stderr)
        return 1
    if result.returncode:
        print(f"GPU worker exited with code {result.returncode}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
