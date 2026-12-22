"""Explicit author labels, independent of the decision to keep a clip."""
import re
import sqlite3
from collections import defaultdict
from statistics import mean

from app.scene_review import _clock

HEADER = "Оценки фрагментов · юмор и монтаж"
TYPES = {
    "Подкол": "Кто-то поддевает друга или отвечает ему колкостью.",
    "Сарказм": "Говорит одно, а по тону или ситуации понятно обратное.",
    "Игра слов": "Смешно из-за двойного смысла, созвучия или ослышки.",
    "Абсурд": "Разговор или ситуация неожиданно теряет логику.",
    "Облом": "Ожидали одного, а получилось совсем другое.",
    "Чёрный юмор": "Шутка на тяжёлую или спорную тему. Решение о публикации за тобой.",
    "Локальный мем": "Нужно знать вашу компанию или вспомнить прошлый эпизод.",
    "Игровой момент": "Смешно то, что происходит в игре, даже без слов.",
    "Реакция": "Смешат интонация, крик, пауза или сам смех.",
    "История": "Прикол раскрывается по ходу рассказа.",
    "Другое": "Можно описать свой тип в комментарии.",
    "Без шутки": "Сцена может пригодиться для монтажа, даже если не смешно.",
}
CONTEXT = ("Достаточно", "Начать раньше", "Продлить", "С обеих сторон", "Нужна предыстория")
CAUSES = ("Реплика", "Игровое событие", "Игра и реплика", "Оговорка или ослышка",
          "Интонация или реакция", "Чужой смех", "История", "Локальный мем",
          "Другое", "Неясно", "Смеха нет")
SCORE = r"([1-9]|10|–)"
PATTERN = re.compile(r"(\d+)\. (.+?) · юмор " + SCORE + r" · монтаж " + SCORE
                     + r" · тип ([^·]+?) · контекст ([^·]+?)"
                     + r"(?: · Можно обыграть при монтаже (Да|Нет))?"
                     + r"(?: · причина ([^·]+?))?(?: — (.+))?")


def parse(groups: list[dict], text: str) -> list[tuple]:
    lines = text.strip().splitlines()
    if not lines or lines[0] != HEADER or not 1 <= len(lines)-1 <= 20:
        raise ValueError("Invalid review size or header")
    rows, seen = [], set()
    for line in lines[1:]:
        match = PATTERN.fullmatch(line.strip())
        if not match:
            raise ValueError("Invalid feedback row")
        pos, stamp, humor, edit, tags, context, potential, cause, note = match.groups()
        if cause is not None and cause not in CAUSES:
            raise ValueError("Invalid laughter cause")
        i = int(pos)
        if i in seen or not 1 <= i <= len(groups):
            raise ValueError("Unknown or repeated position")
        seen.add(i)
        a, b = groups[i-1]["start"], groups[i-1]["end"]
        if not 0 <= a < b <= a+120.001 or stamp != f"{_clock(a)} — {_clock(b)}":
            raise ValueError("Clip time mismatch")
        labels = tags.split(", ") if tags != "–" else []
        if (len(set(labels)) != len(labels) or not set(labels) <= TYPES.keys()
                or ("Без шутки" in labels and len(labels) > 1)
                or context not in (*CONTEXT, "–")):
            raise ValueError("Invalid labels")
        row = (i, round(a*1000), round(b*1000), None if edit == "–" else int(edit),
               note or "", None if humor == "–" else int(humor), labels,
               None if context == "–" else context)
        # Preserve the eight-field format of archived reviews.
        if cause is not None:
            rows.append((*row, None if potential is None else potential == "Да", cause))
        else:
            rows.append(row if potential is None else (*row, potential == "Да"))
    return rows


def ensure_edit_tiers(db: sqlite3.Connection) -> None:
    """Derive current buckets from explicit edit ratings, including earlier reviews."""
    db.execute("""CREATE VIEW IF NOT EXISTS edit_tiers AS
        SELECT selection_sha256, position, start_ms, end_ms, humor, score AS edit,
               CASE WHEN score BETWEEN 6 AND 10 THEN 'main'
                    WHEN score = 5 THEN 'reserve'
                    WHEN score BETWEEN 1 AND 4 THEN 'skip' END AS tier
        FROM clip_ratings JOIN clip_details USING(selection_sha256, position)""")


def store(db: sqlite3.Connection, digest: str, rows: list[tuple]) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS clip_details (
      selection_sha256 TEXT, position INTEGER, humor INTEGER CHECK(humor BETWEEN 1 AND 10),
      context TEXT, PRIMARY KEY(selection_sha256,position))""")
    db.execute("""CREATE TABLE IF NOT EXISTS clip_types (
      selection_sha256 TEXT, position INTEGER, category TEXT,
      PRIMARY KEY(selection_sha256,position,category))""")
    ensure_edit_tiers(db)
    # Retain explicit answers only when importing an archived form.
    db.execute("""CREATE TABLE IF NOT EXISTS clip_laugh_causes (
        selection_sha256 TEXT NOT NULL, position INTEGER NOT NULL, cause TEXT NOT NULL,
        PRIMARY KEY(selection_sha256,position))""")
    if any(len(row) >= 9 and row[8] is not None for row in rows):
        db.execute("""CREATE TABLE IF NOT EXISTS clip_potential (
      selection_sha256 TEXT NOT NULL, position INTEGER NOT NULL,
      potential INTEGER NOT NULL CHECK(potential IN (0,1)),
      PRIMARY KEY(selection_sha256,position))""")
    for row in rows:
        i, _, _, _, _, humor, labels, context = row[:8]
        if len(row) == 10:
            db.execute("""INSERT INTO clip_laugh_causes VALUES (?,?,?)
                ON CONFLICT(selection_sha256,position) DO UPDATE SET cause=excluded.cause""",
                       (digest, i, row[9]))
        if len(row) >= 9 and row[8] is not None:
            db.execute("""INSERT INTO clip_potential VALUES (?,?,?)
                ON CONFLICT(selection_sha256,position) DO UPDATE SET potential=excluded.potential""",
                       (digest, i, row[8]))
        db.execute("""INSERT INTO clip_details VALUES (?,?,?,?)
            ON CONFLICT(selection_sha256,position) DO UPDATE SET
            humor=coalesce(excluded.humor,humor), context=coalesce(excluded.context,context)""",
                   (digest, i, humor, context))
        if labels:
            db.execute("DELETE FROM clip_types WHERE selection_sha256=? AND position=?", (digest, i))
            db.executemany("INSERT INTO clip_types VALUES (?,?,?)",
                           [(digest, i, label) for label in labels])


def profile(db: sqlite3.Connection) -> dict:
    """Describe only explicitly labelled clips, retaining each dimension's count."""
    groups = defaultdict(list)
    for category, humor, edit in db.execute("""SELECT category,humor,score FROM clip_types
            JOIN clip_details USING(selection_sha256, position)
            JOIN clip_ratings USING(selection_sha256, position)"""):
        groups[category].append((humor, edit))
    result = {}
    for category, rows in groups.items():
        result[category] = {"clips": len(rows)}
        for key, column in zip(("humor", "edit"), zip(*rows)):
            values = [v for v in column if v is not None]
            result[category][key] = dict(count=len(values), average=mean(values) if values else None)
    return result


def main() -> None:
    import argparse
    from contextlib import closing
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Сводка авторских меток юмора")
    parser.add_argument("database", type=Path, nargs="?", default=Path("workspace/ratings.sqlite3"))
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.database.resolve().as_uri()+"?mode=ro", uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='clip_types'").fetchone():
                print("Пока нет авторских меток юмора.")
                return
            stats = profile(db)
            counts = db.execute("""SELECT count(CASE WHEN score >= 6 THEN 1 END),
                count(CASE WHEN score = 5 THEN 1 END) FROM clip_ratings
                JOIN clip_details USING(selection_sha256,position)""").fetchone()
    except sqlite3.Error:
        parser.error("Не удалось прочитать базу оценок.")
    print(f"Основная подборка — {counts[0]} · Творческий резерв — {counts[1]}")
    if not stats:
        print("Пока нет авторских меток юмора.")
    for category, row in sorted(stats.items()):
        values = []
        for key in ("humor", "edit"):
            score = row[key]
            values.append(f"{score['average']:.1f}/10 ({score['count']})" if score["count"] else "–")
        print(f"{category} · сцен {row['clips']} · юмор {values[0]} · монтаж {values[1]}")


if __name__ == "__main__":
    main()
