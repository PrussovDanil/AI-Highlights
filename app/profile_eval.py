"""Offline comparison of event flags by humor group and negative controls."""
import argparse
import json
from pathlib import Path

from app.video_events import decode


def _ids(items: list[int]) -> set[int]:
    if (not isinstance(items, list) or not items or any(type(i) is not int for i in items)
            or len(set(items)) != len(items)):
        raise ValueError("Expected a nonempty list of distinct integer IDs")
    return set(items)


def summarize(reference: dict, rows: list[dict], profile: str) -> dict:
    groups = {name: _ids(reference[name]) for name in ("high", "low", "controls")}
    ids = groups["high"] | groups["low"]
    if groups["high"] & groups["low"] or not groups["controls"] <= ids:
        raise ValueError("Invalid group membership")
    if _ids([r["clip"] for r in rows]) != ids:
        raise ValueError("Incomplete profile run or unexpected clips")
    flags = set()
    invalid = set()
    for row in rows:
        if row["game_profile"] != profile or row["options"] != rows[0]["options"]:
            raise ValueError("Profile or options changed during run")
        answer = row["answer"]
        if row.get("checked") is False and answer is None:
            continue
        if decode(answer, [0, 1, 2]) is not None:
            flags.add(row["clip"])
        elif answer.strip().upper().rstrip(".)") != "D":
            invalid.add(row["clip"])
    return {name: dict(total=len(group), flagged=len(group & flags),
                       invalid=len(group & invalid)) for name, group in groups.items()}


def compare(folder: Path, *, staged: bool = False) -> dict:
    reference = json.loads((folder / "reference.json").read_bytes())
    results = {}
    for name in (("deadlock", "deadlock-staged") if staged else ("general", "deadlock")):
        path = folder / f"game-{name}.jsonl"
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        results[name] = summarize(reference, rows, name.removesuffix("-staged"))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--staged", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.folder, staged=args.staged), indent=2))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))
