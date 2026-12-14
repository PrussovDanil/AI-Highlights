"""Read the current Resolve Media Pool without changing its selection or contents."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any


class InventoryError(RuntimeError):
    """A user-facing failure without project metadata or source paths."""


@dataclass(frozen=True, slots=True)
class Clip:
    uid: str
    folder: str
    name: str
    path: str
    kind: str
    fps: str
    duration: str
    available: bool
    video_codec: str
    audio_channels: str


@dataclass(frozen=True, slots=True)
class Inventory:
    project: str
    folders: int
    clips: list[Clip]


def _readable(path: str) -> bool:
    if not path:
        return False
    try:
        source = Path(path)
        if not source.is_file():
            return False
        with source.open("rb"):
            return True
    except (OSError, ValueError):
        return False


def _label(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise InventoryError("Resolve не вернул имя или идентификатор объекта.")
    return value


def _clip(item: Any, folder: str) -> Clip:
    properties = item.GetClipProperty()
    if not isinstance(properties, dict):
        raise InventoryError("Не удалось получить свойства клипа Media Pool.")

    def field(key: str) -> str:
        value = properties.get(key)
        return "" if value is None else str(value)

    path = field("File Path")
    return Clip(
        uid=_label(item.GetUniqueId()),
        folder=folder,
        name=_label(item.GetName()),
        path=path,
        kind=field("Type"),
        fps=field("FPS"),
        duration=field("Duration"),
        available=_readable(path),
        video_codec=field("Video Codec"),
        audio_channels=field("Audio Ch"),
    )


def inventory(resolve: Any) -> Inventory:
    """Return a complete snapshot, including non-file items such as timelines."""
    if resolve is None:
        raise InventoryError("Нет подключения к DaVinci Resolve.")
    try:
        manager = resolve.GetProjectManager()
        if manager is None:
            raise InventoryError("Недоступен менеджер проектов Resolve.")
        project = manager.GetCurrentProject()
        if project is None:
            raise InventoryError("Откройте проект в DaVinci Resolve.")
        name = _label(project.GetName())
        pool = project.GetMediaPool()
        if pool is None:
            raise InventoryError("В текущем проекте недоступен Media Pool.")
        root = pool.GetRootFolder()
        if root is None:
            raise InventoryError("Не удалось получить корневую папку Media Pool.")

        pending = [(root, "")]
        visited: set[str] = set()
        clips: list[Clip] = []
        while pending:
            folder, prefix = pending.pop()
            uid = _label(folder.GetUniqueId())
            if uid in visited:
                raise InventoryError("В дереве Media Pool обнаружен повтор папки.")
            visited.add(uid)
            location = prefix + _label(folder.GetName())
            items = folder.GetClipList()
            children = folder.GetSubFolderList()
            if not isinstance(items, list) or not isinstance(children, list):
                raise InventoryError("Не удалось прочитать содержимое папки Media Pool.")
            clips.extend(_clip(item, location) for item in items)
            pending.extend((child, location + "/") for child in reversed(children))
        return Inventory(name, len(visited), clips)
    except InventoryError:
        raise
    except Exception:
        # The scripting bridge may include local paths in its exception messages.
        raise InventoryError("Ошибка чтения Media Pool. Проверьте подключение к Resolve.") from None
