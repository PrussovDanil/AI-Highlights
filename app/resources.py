"""Read-only ASUS/NVIDIA telemetry and cooperative model pacing."""

import argparse
import ctypes
import json
import shutil
import struct
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterator

from app.diagnostics import MIB, memory_status
from app.events import Event, write_event
from app.settings import ConfigError, load_settings


class ResourceError(RuntimeError):
    pass


class SensorError(ResourceError):
    def __init__(self, source: Event, cause: Exception):
        self.source = source
        device = "ASUS" if source == Event.SENSOR_CPU else "NVIDIA"
        super().__init__(f"Сбой чтения {device} ({type(cause).__name__}).")


def unchecked() -> None:
    """No pacing for direct library calls and the standard profile."""


def cpu_temperature() -> int:
    """ASUS ATKACPI DSTS status query for Temp_CPU, no write access."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    raw = kernel.CreateFileW(r"\\.\ATKACPI", 0, 3, None, 3, 0, None)
    if raw == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    handle = wintypes.HANDLE(raw)
    try:
        request = struct.pack("<4sIII", b"DSTS", 8, 0x00120094, 0)
        buf = ctypes.create_string_buffer(16)
        size = wintypes.DWORD()
        if not kernel.DeviceIoControl(handle, 0x0022240C, request, len(request), buf,
                                      len(buf), ctypes.byref(size), None) or size.value < 4:
            raise OSError("ASUS temperature unavailable")
        return struct.unpack_from("<I", buf)[0] - 65536
    finally:
        kernel.CloseHandle(handle)


@dataclass(frozen=True)
class Sample:
    cpu_c: int
    gpu_c: int
    gpu_percent: int
    vram_free_mib: int
    ram_free_mib: int
    disk_free_mib: int


def sample(index: int) -> Sample:
    try:
        gpu = subprocess.run(
            ["nvidia-smi", "-i", str(index), "--query-gpu=temperature.gpu,utilization.gpu,memory.free",
             "--format=csv,noheader,nounits"], capture_output=True, check=True, timeout=4,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        temp, usage, free = map(int, gpu.stdout.split(b","))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise SensorError(Event.SENSOR_GPU, exc) from None
    try:
        cpu = cpu_temperature()
    except OSError as exc:
        raise SensorError(Event.SENSOR_CPU, exc) from None
    try:
        return Sample(cpu, temp, usage, free, memory_status().available // MIB,
                      shutil.disk_usage(Path.cwd()).free // MIB)
    except (AttributeError, ValueError, OSError):
        raise ResourceError("Не удалось проверить память или диск.") from None


def emergency(s: Sample) -> bool:
    return s.cpu_c >= 85 or s.gpu_c >= 75


CPU_SLOW_C = 70
GPU_SLOW_C = 65
DEFAULT_GPU_LOAD = 60
RECORDING_GPU_LOAD = 85
SENSOR_BACKOFF = (.25, .5)
MAX_AGE = 8


class ResourceLimit(ResourceError):
    def __init__(self, code: str, reading: Sample):
        self.code = code
        self.reading = reading
        super().__init__(code)


def state(s: Sample, paused: bool = False, *, gpu_slow_percent: int = DEFAULT_GPU_LOAD) -> str:
    if gpu_slow_percent not in (DEFAULT_GPU_LOAD, RECORDING_GPU_LOAD):
        raise ValueError("Unknown GPU load threshold")
    if not (0 < s.cpu_c <= 125 and 0 < s.gpu_c <= 125 and 0 <= s.gpu_percent <= 100):
        raise ResourceError("Некорректные показания датчиков.")
    if s.disk_free_mib < 2048:
        raise ResourceLimit("low_disk", s)
    if s.vram_free_mib < 256:
        raise ResourceLimit("low_vram", s)
    if s.ram_free_mib < 1024:
        raise ResourceLimit("low_ram", s)
    if s.cpu_c >= 80 or s.gpu_c >= 70 or (paused and (s.cpu_c > 68 or s.gpu_c > 58)):
        return "pause"
    if s.cpu_c >= CPU_SLOW_C or s.gpu_c >= GPU_SLOW_C or s.gpu_percent > gpu_slow_percent:
        return "slow"
    return "ready"


class Guard:
    """Poll independently even during native inference. Gate each new work unit."""
    def __init__(self, read: Callable[[], Sample],
                 observe: Callable[[Sample, str], None] | None = None, *,
                 gpu_slow_percent: int = DEFAULT_GPU_LOAD):
        self.gpu_slow_percent = gpu_slow_percent
        self.read = read
        self.observe = observe
        self.stop = threading.Event()
        self.lock = threading.Condition()
        self.mode = "ready"
        self.error: ResourceError | None = None
        self.updated = 0.0
        self.last = 0.0
        self.max_cpu = self.max_gpu = self.samples = 0
        self.generation = 0

    def _read_fresh(self) -> Sample:
        """Block new work during retries. Never extend the previous sample's lifetime."""
        deadline = (self.updated if self.samples else time.monotonic()) + MAX_AGE
        for attempt in range(len(SENSOR_BACKOFF) + 1):
            try:
                reading = self.read()
            except SensorError as exc:
                with self.lock:
                    self.mode = "pause"
                    self.lock.notify_all()
                write_event(exc.source)
                if attempt == len(SENSOR_BACKOFF) or time.monotonic() >= deadline:
                    raise
                if self.stop.wait(SENSOR_BACKOFF[attempt]) or time.monotonic() >= deadline:
                    raise
                continue
            if time.monotonic() >= deadline:
                raise ResourceError("Нет свежих показаний датчиков.")
            return reading
        raise AssertionError("Unreachable")

    def poll(self, *, before_model: bool = False) -> None:
        try:
            reading = self._read_fresh()
            cooling = before_model and reading.cpu_c > CPU_SLOW_C
            mode = state(reading, self.mode == "pause" or cooling,
                         gpu_slow_percent=self.gpu_slow_percent)
            with self.lock:
                if emergency(reading):
                    self.generation += 1
                self.samples += 1
                self.max_cpu = max(self.max_cpu, reading.cpu_c)
                self.max_gpu = max(self.max_gpu, reading.gpu_c)
                old, self.mode = self.mode, mode
                self.updated = time.monotonic()
                self.lock.notify_all()
            if self.observe:
                self.observe(reading, mode)
            if old != mode:
                print(f"CPU {reading.cpu_c} °C · GPU {reading.gpu_c} °C · {mode}",
                      file=sys.stderr, flush=True)
                if old == "pause":
                    write_event(Event.RESOURCE_RESUME)
                if mode != "ready":
                    write_event(Event.RESOURCE_PAUSE if mode == "pause" else Event.RESOURCE_SLOW)
        except Exception as exc:
            with self.lock:
                self.error = exc if isinstance(exc, ResourceError) else ResourceError("Сбой мониторинга.")
                self.lock.notify_all()

    def watch(self) -> None:
        while not self.stop.wait(2):
            self.poll()
            if self.error:
                return

    def __call__(self) -> None:
        self.checkpoint()

    def checkpoint(self) -> None:
        with self.lock:
            now = time.monotonic()
            duration = max(0, now - self.last) if self.last else 0
            while True:
                if self.error:
                    raise self.error
                if time.monotonic() - self.updated > MAX_AGE:
                    raise ResourceError("Нет свежих показаний датчиков.")
                delay = duration * (1.5 if self.mode == "slow" else 0.7)
                remaining = now + delay - time.monotonic()
                if self.mode != "pause" and remaining <= 0:
                    self.last = time.monotonic()
                    return
                self.lock.wait(1 if self.mode == "pause" else min(1, remaining))


@contextmanager
def monitor(profile: str, index: int, *,
            before_model: bool = False, gpu_slow_percent: int = DEFAULT_GPU_LOAD,
            observe: Callable[[Sample, str], None] | None = None) -> Iterator[Callable[[], None]]:
    if profile == "standard":
        yield unchecked
        return
    guard = Guard(lambda: sample(index), observe, gpu_slow_percent=gpu_slow_percent)
    guard.poll(before_model=before_model)
    thread = threading.Thread(target=guard.watch, daemon=True)
    thread.start()
    try:
        guard.checkpoint()
        yield guard
        if guard.error:
            raise guard.error
        if time.monotonic() - guard.updated > MAX_AGE:
            raise ResourceError("Нет свежих показаний датчиков.")
    except ResourceError:
        write_event(Event.RESOURCE_STOP)
        raise
    finally:
        guard.stop.set()
        thread.join(timeout=5)
        if guard.samples:
            print(f"Замеров: {guard.samples}. Максимумы по замерам CPU {guard.max_cpu} °C, "
                  f"GPU {guard.max_gpu} °C.", file=sys.stderr, flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверить датчики без запуска моделей")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    try:
        runtime = load_settings(args.config).runtime
        reading = sample(runtime.gpu_index)
        print(json.dumps(dict(asdict(reading), profile=runtime.profile, state=state(reading),
                              emergency=emergency(reading))))
        return 0
    except (ResourceError, ConfigError) as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
