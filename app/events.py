"""JSON Lines events with a closed schema. Never serialize arbitrary payloads."""

import json
import logging
from datetime import datetime, timezone
from enum import Enum
from logging.handlers import RotatingFileHandler
from pathlib import Path


class Event(Enum):
    RESOURCE_INTERRUPT = (logging.WARNING, "resource.interrupt")
    RESOURCE_RETRY = (logging.INFO, "resource.retry")
    SENSOR_GPU = (logging.WARNING, "sensor.nvidia.read_failed")
    SENSOR_CPU = (logging.WARNING, "sensor.asus.read_failed")
    RESOURCE_PAUSE = (logging.WARNING, "resource.pause")
    RESOURCE_RESUME = (logging.INFO, "resource.resume")
    RESOURCE_SLOW = (logging.INFO, "resource.slow")
    RESOURCE_STOP = (logging.ERROR, "resource.stop")
    CONFIG_VALID = (logging.INFO, "config.valid")
    CONFIG_INVALID = (logging.ERROR, "config.invalid")
    MEDIA_VALID = (logging.INFO, "media.valid")
    MEDIA_FAILED = (logging.ERROR, "media.failed")
    AUDIO_READY = (logging.INFO, "audio.ready")
    AUDIO_FAILED = (logging.ERROR, "audio.failed")
    SPEECH_READY = (logging.INFO, "speech.ready")
    SPEECH_FAILED = (logging.ERROR, "speech.failed")
    SOUNDS_READY = (logging.INFO, "sounds.ready")
    SOUNDS_FAILED = (logging.ERROR, "sounds.failed")
    HIGHLIGHTS_READY = (logging.INFO, "highlights.ready")
    HIGHLIGHTS_FAILED = (logging.ERROR, "highlights.failed")
    DIALOGUE_READY = (logging.INFO, "dialogue.ready")
    DIALOGUE_FAILED = (logging.ERROR, "dialogue.failed")


class _EventHandler(RotatingFileHandler):
    def handleError(self, record: logging.LogRecord) -> None:
        raise OSError("Event log write failed") from None


def write_event(event: Event, level: str = "INFO") -> None:
    severity, code = event.value
    if severity < logging.getLevelNamesMapping()[level]:
        return
    directory = Path("logs")
    directory.mkdir(exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": logging.getLevelName(severity),
        "event": code,
    }
    handler = _EventHandler(
        directory / "app.jsonl", maxBytes=2**20, backupCount=3, encoding="utf-8"
    )
    try:
        handler.handle(logging.LogRecord(
            "ai_highlights", severity, "", 0, json.dumps(record), (), None
        ))
    finally:
        handler.close()
