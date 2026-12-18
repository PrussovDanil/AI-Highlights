"""Import local review scores without treating unscored clips as rejections."""

import argparse
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from app.scene_review import _clock


def parse_review(groups: list[dict], text: str) -> list[tuple]:
    lines = text.strip().splitlines()
    if not lines or lines[0].strip() != "Оценки фрагментов" or not groups:
        raise ValueError("Нужны оценки фрагментов и непустая подборка.")
    entries: list[str] = []
    for line in lines[1:]:
        if re.match(r"^\d+\.\s+\d+:", line.strip()):
            entries.append(line.strip())
        elif entries and line.strip():
            entries[-1] += "\n" + line.strip()
        elif line.strip():
            raise ValueError("Неизвестная строка оценок.")
    if len(entries) != len(groups):
        raise ValueError("Количество строк не совпадает с подборкой.")
    rows = []
    for i, (group, line) in enumerate(zip(groups, entries), 1):
        a, b = group["start"], group["end"]
        if not 0 <= a < b or b - a > 120.001:
            raise ValueError("Проверьте границы фрагмента.")
        prefix = f"{i}. {_clock(a)} — {_clock(b)} · "
        value, _, note = line.partition(" · ")[2].partition(" — ")
        if not line.startswith(prefix) or not re.fullmatch(r"(?:[1-9]|10)/10|Без оценки", value):
            raise ValueError(f"Проверьте время и оценку №{i}.")
        score = None if value == "Без оценки" else int(value.split("/")[0])
        if score is not None or note:
            rows.append((i, round(a * 1000), round(b * 1000), score, note))
    return rows


def save(database: Path, selection: bytes, text: str) -> int:
    from app import humor_feedback

    groups = json.loads(selection)
    detailed = text.strip().startswith(humor_feedback.HEADER)
    details = humor_feedback.parse(groups, text) if detailed else []
    rows = [r[:5] for r in details] if detailed else parse_review(groups, text)
    digest = hashlib.sha256(selection).hexdigest()
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS clip_ratings (
            selection_sha256 TEXT NOT NULL, position INTEGER NOT NULL,
            start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
            score INTEGER CHECK(score BETWEEN 1 AND 10), comment TEXT NOT NULL,
            PRIMARY KEY(selection_sha256, position))""")
        db.executemany("""INSERT INTO clip_ratings VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(selection_sha256, position) DO UPDATE SET
            score=coalesce(excluded.score, clip_ratings.score),
            comment=coalesce(nullif(excluded.comment,''), clip_ratings.comment)""",
                       [(digest, *row) for row in rows])
        if detailed:
            humor_feedback.store(db, digest, details)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("selection", type=Path)
    parser.add_argument("review", type=Path)
    args = parser.parse_args()
    try:
        count = save(Path("workspace/ratings.sqlite3"), args.selection.read_bytes(),
                     args.review.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, sqlite3.Error):
        parser.error("Проверьте подборку, таймкоды, оценки и доступ к базе.")
    print(f"Обработано строк с оценками или комментариями — {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
