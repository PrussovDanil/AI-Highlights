"""Validated, immutable settings for a four-track OBS recording."""

import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from app.game_profiles import GENERAL, GameProfile, resolve


class ConfigError(ValueError):
    """A configuration error safe to show without quoting the input."""


@dataclass(frozen=True, slots=True)
class Tracks:
    microphone: int
    discord: int
    game: int
    other: int


@dataclass(frozen=True, slots=True)
class Runtime:
    cpu_threads: int
    device: str
    gpu_index: int
    compute_type: str
    model: str
    profile: str = "standard"

    @property
    def yamnet_threads(self) -> int:
        return 1 if self.profile == "gentle" else self.cpu_threads


@dataclass(frozen=True, slots=True)
class Laughter:
    candidate: float = 0.05
    confident: float = 0.10

    def __post_init__(self) -> None:
        if (
            type(self.candidate) not in (int, float)
            or type(self.confident) not in (int, float)
            or not 0 < self.candidate < self.confident <= 1
        ):
            raise ConfigError("В laughter требуется 0 < candidate < confident <= 1.")
        object.__setattr__(self, "candidate", float(self.candidate))
        object.__setattr__(self, "confident", float(self.confident))


@dataclass(frozen=True, slots=True)
class Settings:
    tracks: Tracks
    runtime: Runtime
    log_level: str
    source_bin: str = "footage"
    laughter: Laughter = Laughter()
    game: GameProfile = GENERAL


class _SettingsLoader(yaml.SafeLoader):
    def construct_object(self, node: yaml.Node, deep: bool = False) -> object:
        # Reject merge keys and tags outside the supported configuration types.
        valid = (
            isinstance(node, yaml.MappingNode) and node.tag == "tag:yaml.org,2002:map"
        ) or (
            isinstance(node, yaml.SequenceNode) and node.tag == "tag:yaml.org,2002:seq"
        ) or (
            isinstance(node, yaml.ScalarNode)
            and node.tag in (
                "tag:yaml.org,2002:str", "tag:yaml.org,2002:int", "tag:yaml.org,2002:float"
            )
        )
        if not valid:
            raise ConfigError("Допустимы только разделы YAML, списки, строки и числа.")
        if node.tag == "tag:yaml.org,2002:int" and not re.fullmatch(r"0|[1-9][0-9]*", node.value):
            raise ConfigError("Используйте десятичные числа без знака и ведущих нулей.")
        if node.tag == "tag:yaml.org,2002:float" and not re.fullmatch(
            r"(?:0|[1-9][0-9]*)?\.[0-9]+(?:[eE][+-]?[0-9]+)?", node.value
        ):
            raise ConfigError("Запишите дробное число через десятичную точку.")
        return super().construct_object(node, deep=deep)

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[str, object]:
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise ConfigError("Ключи YAML должны быть строками.")
            if key in result:
                raise ConfigError("В YAML обнаружен повторяющийся ключ.")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def _section(data: object, name: str, expected: set[str]) -> dict[str, Any]:
    if not isinstance(data, dict) or data.keys() != expected:
        raise ConfigError(f"Проверьте состав полей в разделе {name}.")
    return data


def _tracks(data: object) -> Tracks:
    roles = _section(data, "tracks", {"microphone", "discord", "game", "other"})
    if any(type(n) is not int for n in roles.values()) or set(roles.values()) != {1, 2, 3, 4}:
        raise ConfigError("В tracks назначьте каждой роли уникальный номер от 1 до 4.")
    return Tracks(**roles)


def _runtime(data: object) -> Runtime:
    fields = {"cpu_threads", "device", "gpu_index", "compute_type", "model"}
    if isinstance(data, dict):
        data.setdefault("profile", "standard")
    runtime = _section(data, "runtime", fields | {"profile"})
    if runtime["profile"] not in ("standard", "gentle"):
        raise ConfigError("Выберите профиль standard или gentle.")
    threads = runtime["cpu_threads"]
    limit = os.cpu_count()
    if type(threads) is not int or threads < 1 or (limit is not None and threads > limit):
        raise ConfigError("Проверьте число потоков runtime.cpu_threads для этого процессора.")
    index = runtime["gpu_index"]
    if type(index) is not int or index < 0:
        raise ConfigError("В runtime.gpu_index укажите целое число от нуля.")
    modes = {"cpu": ("int8", "float32"), "cuda": ("float16", "int8_float16", "float32")}
    device = runtime["device"]
    if not isinstance(device, str) or device not in modes:
        raise ConfigError("В runtime.device укажите cpu или cuda.")
    if runtime["compute_type"] not in modes[device]:
        raise ConfigError("Режим runtime.compute_type несовместим с выбранным устройством.")
    if runtime["model"] not in ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"):
        raise ConfigError("Проверьте название модели runtime.model.")
    if runtime["profile"] == "gentle":
        runtime["cpu_threads"] = min(threads, 2)
    return Runtime(**runtime)


def load_settings(path: Path, *, game: str | None = None) -> Settings:
    """Read a complete local config without loading models or probing GPU devices."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        raise ConfigError("Не удалось прочитать файл настроек в кодировке UTF-8.") from None
    try:
        data = yaml.load(text, Loader=_SettingsLoader)
    except ConfigError:
        raise
    except (yaml.YAMLError, ValueError, IndexError, OverflowError, RecursionError):
        raise ConfigError("Некорректный YAML в файле настроек.") from None

    profile = GENERAL
    if isinstance(data, dict):
        selected = data.pop("game_profile", "general")
        try:
            profile = resolve(selected if game is None else game, data.pop("game_profiles", {}))
        except ValueError as exc:
            raise ConfigError(str(exc)) from None
        data.setdefault("source_bin", "footage")
        data.setdefault("laughter", asdict(Laughter()))
    root = _section(data, "корня YAML", {"tracks", "runtime", "logging", "source_bin", "laughter"})
    laughter = Laughter(**_section(root["laughter"], "laughter", {"candidate", "confident"}))
    source_bin = root["source_bin"]
    if (
        not isinstance(source_bin, str) or not source_bin.isprintable()
        or not source_bin.strip() or source_bin != source_bin.strip()
        or "/" in source_bin or "\\" in source_bin or source_bin in (".", "..")
    ):
        raise ConfigError("В source_bin укажите имя одного ящика в корне Media Pool.")
    tracks = _tracks(root["tracks"])
    runtime = _runtime(root["runtime"])
    level = _section(root["logging"], "logging", {"level"})["level"]
    if level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        raise ConfigError("Проверьте уровень logging.level.")
    return Settings(tracks, runtime, level, source_bin, laughter, profile)
