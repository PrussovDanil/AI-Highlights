"""Read-only Windows hardware and media tool checks."""

import argparse
import csv
import ctypes
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

MIB = 1024**2
GPU_FIELDS = "name,driver_version,memory.total,memory.free,temperature.gpu"


class MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_uint32),
        ("load", ctypes.c_uint32),
        ("total", ctypes.c_uint64),
        ("available", ctypes.c_uint64),
        ("remaining_fields", ctypes.c_uint64 * 5),
    ]


def memory_status() -> MemoryStatus:
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(
        ctypes.byref(status)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return status


def ram() -> str:
    status = memory_status()
    return f"доступно {status.available // MIB} из {status.total // MIB} МиБ"


def cpu() -> str:
    import winreg

    key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
        name = winreg.QueryValueEx(handle, "ProcessorNameString")[0]
    return f"{name.strip()}, логических процессоров {os.cpu_count() or 'н/д'}"


def disk(path: Path) -> str:
    usage = shutil.disk_usage(path)
    return f"свободно {usage.free / 2**30:.1f} из {usage.total / 2**30:.1f} ГиБ"


def run(tool: str, *args: str) -> str:
    result = subprocess.run(
        [tool, *args], capture_output=True, check=True, timeout=10,
        encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
    )
    return result.stdout.strip()


def version(tool: str) -> str:
    parts = run(tool, "-version").split()
    if len(parts) < 3 or parts[:2] != [tool, "version"]:
        raise ValueError
    return parts[2]


def gpu() -> str:
    data = run("nvidia-smi", f"--query-gpu={GPU_FIELDS}", "--format=csv,noheader,nounits")
    devices = []
    for name, driver, total, free, temp in csv.reader(data.splitlines(), skipinitialspace=True):
        if not name or not driver or not 0 <= int(free) <= int(total) or int(total) == 0:
            raise ValueError
        temperature = f"{temp} °C" if temp.isdigit() else "н/д"
        devices.append(
            f"{name}, драйвер {driver}, VRAM свободно {free} из {total} МиБ, "
            f"температура {temperature}"
        )
    if not devices:
        raise ValueError
    return " | ".join(devices)


def collect(path: Path) -> dict[str, dict[str, str]]:
    checks: dict[str, Callable[[], str]] = {
        "CPU": cpu,
        "RAM": ram,
        "Disk": lambda: disk(path),
        "GPU": gpu,
        "FFmpeg": lambda: version("ffmpeg"),
        "FFprobe": lambda: version("ffprobe"),
    }
    report = {}
    for key, check in checks.items():
        try:
            report[key] = {"value": check()}
        except FileNotFoundError:
            report[key] = {"error": "не найден путь или программа"}
        except subprocess.TimeoutExpired:
            report[key] = {"error": "истекло время ожидания"}
        except subprocess.CalledProcessError as exc:
            report[key] = {"error": f"код возврата {exc.returncode}"}
        except (ValueError, csv.Error):
            report[key] = {"error": "неожиданный формат ответа"}
        except (OSError, ImportError):
            report[key] = {"error": "системные данные недоступны"}
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.platform != "win32":
        print("Диагностика поддерживает только Windows", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description="Локальная диагностика AI Highlights")
    parser.add_argument("--disk", type=Path, default=Path.cwd(), help="путь на нужном диске")
    parser.add_argument("--json", action="store_true", help="вывести JSON")
    args = parser.parse_args()
    report = collect(args.disk)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for key, row in report.items():
            message = row["value"] if "value" in row else "Ошибка: " + row["error"]
            print(f"{key}: {message}")
    return int(any("error" in row for row in report.values()))


if __name__ == "__main__":
    raise SystemExit(main())
