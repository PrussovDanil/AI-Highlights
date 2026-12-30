"""Windows-only session controls for a manually started local batch."""
import ctypes
import json
import time
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Iterator

from app.resources import DEFAULT_GPU_LOAD, Guard, ResourceError, ResourceLimit, Sample, emergency, sample, state

COOL_CPU = 65
COOL_GPU = 55
REST_SECONDS = 15
LARGE_REST_SECONDS = 5
LARGE_COOL = (58, 50)
EARLY_STOP = (78, 69)
EXTEND_REST = (75, 67)
RAM_UNLOAD = 1536
RAM_RELOAD = 5120
WHISPER_RELOAD_MIB = 4096
STABLE_SECONDS = 30


def review_pacing(size: str, pace: str) -> tuple[int, bool]:
    """Return the minimum delay and whether to use the adaptive 8B timer."""
    if size not in ("4", "8") or pace not in ("day", "night"):
        raise ValueError("Unknown model or pace")
    if pace == "night":
        return (REST_SECONDS if size == "4" else 10), False
    return LARGE_REST_SECONDS, size == "8"


def adaptive_rest(reading: Sample) -> int:
    """Minimum 8B rest. The independent start and emergency gates still apply."""
    if reading.cpu_c <= 54 and reading.gpu_c <= 47:
        return 2
    if reading.cpu_c <= 56 and reading.gpu_c <= 49:
        return 3
    return LARGE_REST_SECONDS


class Halt(ResourceError):
    """Reason codes only. Do not persist exception payloads from other sources."""


def on_ac() -> bool:
    status = ctypes.create_string_buffer(12)
    if not ctypes.windll.kernel32.GetSystemPowerStatus(status):
        raise Halt("power_sensor")
    return status.raw[0] == 1


@contextmanager
def exclusive(folder: Path) -> Iterator[None]:
    import msvcrt

    with (folder / "night.lock").open("a+b") as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise Halt("busy") from exc
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def awake(*, keep_display: bool = False) -> Iterator[None]:
    """Optionally prevent display idle on Modern Standby machines during a batch."""
    if not on_ac():
        raise Halt("no_ac")
    change = ctypes.windll.kernel32.SetThreadExecutionState
    flags = 0x80000001  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
    if keep_display:
        flags |= 0x00000002  # ES_DISPLAY_REQUIRED
    if not change(flags):
        raise Halt("sleep_guard")
    try:
        yield
    finally:
        change(0x80000000)


class Session:
    gpu_slow_percent = DEFAULT_GPU_LOAD

    def __init__(self, folder: Path, minutes: int):
        if type(minutes) is not int or not 1 <= minutes <= 720:
            raise ValueError("Expected 1 to 720 minutes")
        self.folder = folder
        self.run_started = time.time()
        self.deadline = time.monotonic() + minutes * 60
        self.last: Sample | None = None
        self.peak_cpu = self.peak_gpu = self.pauses = 0
        self.previous = ""
        self.model = ""
        self.reason = ""
        self.cool_until = 0.0
        self.min_ram: int | None = None
        self.memory_waits = 0

    @property
    def required_ram_mib(self) -> int:
        """Only the local Whisper ASR stage has a smaller start threshold."""
        return WHISPER_RELOAD_MIB if self.model == "asr" else RAM_RELOAD

    def watch_model(self, reading: Sample, mode: str) -> None:
        if reading.ram_free_mib < RAM_UNLOAD:
            raise ResourceLimit("low_ram", reading)
        self.observe(reading, mode)

    def wait_memory(self) -> None:
        stable = None
        while True:
            self.check()
            time.sleep(2)
            reading = sample(0)
            try:
                mode = state(reading, gpu_slow_percent=self.gpu_slow_percent)
            except ResourceLimit as exc:
                if exc.code != "low_ram":
                    raise
                mode = "low_ram"
            self.observe(reading, "waiting_ram")
            if mode != "ready" or reading.ram_free_mib < self.required_ram_mib:
                stable = None
                continue
            now = time.monotonic()
            if stable is None:
                stable = now
            if now - stable >= STABLE_SECONDS:
                return

    def check(self) -> None:
        if (self.folder / "STOP").exists():
            raise Halt("manual_stop")
        if time.monotonic() >= self.deadline:
            raise Halt("time_limit")
        if not on_ac():
            raise Halt("no_ac")

    def observe(self, sample: Sample, mode: str) -> None:
        self.min_ram = min(self.min_ram if self.min_ram is not None else sample.ram_free_mib,
                           sample.ram_free_mib)
        self.peak_cpu = max(self.peak_cpu, sample.cpu_c)
        self.peak_gpu = max(self.peak_gpu, sample.gpu_c)
        self.pauses += int(mode == "pause" and self.previous != mode)
        self.previous = mode
        with (self.folder / "samples.jsonl").open("a", encoding="utf8") as log:
            record = dict(t=time.time(), run_started=self.run_started,
                          model=self.model, state=mode, **asdict(sample))
            print(json.dumps(record), file=log)
        try:
            if emergency(sample):
                raise Halt("emergency")
            if sample.cpu_c >= EARLY_STOP[0] or sample.gpu_c >= EARLY_STOP[1]:
                raise Halt("thermal_stop")
            if sample.cpu_c >= EXTEND_REST[0] or sample.gpu_c >= EXTEND_REST[1]:
                self.cool_until = time.monotonic() + 60
            self.check()
        except Halt as exc:
            self.reason = str(exc)
            raise
        self.last = sample

    def wait(self, guard: Guard, rest: int, *, adaptive: bool = False) -> None:
        started = time.monotonic()
        while True:
            self.check()
            guard.checkpoint()
            sample = self.last
            delay = adaptive_rest(sample) if adaptive and sample and self.model == "8" else rest
            cpu, gpu = LARGE_COOL if self.model == "8" else (COOL_CPU, COOL_GPU)
            if (sample and sample.cpu_c <= cpu and sample.gpu_c <= gpu
                    and time.monotonic() >= max(started + delay, self.cool_until)):
                return
            time.sleep(1)
