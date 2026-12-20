"""Game-specific vocabulary and visual hypotheses, independent of user ratings."""
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GameProfile:
    name: str
    terms: tuple[str, ...]
    events: tuple[str, str, str]


GENERAL = GameProfile("general", (), (
    "The player hits the intended target.",
    "The player misses the intended target.",
    "The player is eliminated before attacking.",
))
PRIMARY_GAMES = ("deadlock", "r6siege", "helldivers2")
BUILTINS = {
    p.name: p for p in (
        GENERAL,
        GameProfile("deadlock", ("Лэш", "Вискус", "Дорман", "зиплайн", "души"), (
            "An ability visibly displaces an opponent.",
            "An ability is fired but visibly misses the target.",
            "The player is stunned before using the ability.",
        )),
        GameProfile("r6siege", ("Сидж", "брич", "дрон", "дефьюзер", "роумер",
                               "баррикада", "укрепление", "прострел", "тимкилл"), (
            "A player is shot through a wall or barricade.",
            "A player triggers a trap while entering a room.",
            "A teammate is hit by friendly fire.",
        )),
        GameProfile("helldivers2", ("Хеллдайверс", "стратагема", "Орёл", "терминиды",
                                   "автоматоны", "суперземля", "подкрепление", "эвакуация"), (
            "A friendly airstrike hits a squad member.",
            "A drop pod lands directly on a player.",
            "An explosion throws a player through the air.",
        )),
        GameProfile("cs2", ("флешка", "смок", "дефьюз", "плент", "эвик"), (
            "A flashbang blinds the player.",
            "A smoke grenade blocks the player's view.",
            "The player starts defusing the bomb.",
        )),
        GameProfile("minecraft", ("крипер", "эндермен", "незер", "редстоун"), (
            "A creeper explodes near the player.",
            "The player falls into lava.",
            "The player falls from a height onto solid ground.",
        )),
    )
}


def resolve(name: str, custom: dict) -> GameProfile:
    if not isinstance(custom, dict) or not isinstance(name, str):
        raise ValueError("Проверьте game_profile и game_profiles.")
    profiles = BUILTINS.copy()
    normalized = re.sub(r"[ _-]", "", name.lower())
    if normalized == "rainbowsixsiege":
        normalized = "r6siege"
    if normalized in PRIMARY_GAMES and name not in custom:
        name = normalized
    for key, spec in custom.items():
        if (not isinstance(key, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,31}", key)
                or key in BUILTINS or not isinstance(spec, dict) or set(spec) != {"terms", "events"}):
            raise ValueError("Проверьте имя и поля игрового профиля.")
        terms, events = spec["terms"], spec["events"]
        if not isinstance(terms, list) or any(
                not isinstance(t, str) or not re.fullmatch(r"[\w][\w .'-]{0,47}", t)
                for t in terms):
            raise ValueError("Проверьте словарь игрового профиля.")
        if (not isinstance(events, list) or len(events) != 3 or any(
                not isinstance(e, str) or not e.isprintable() or not e.strip()
                or len(e) > 160 or "<|" in e for e in events)
                or len({e.strip().casefold() for e in events}) != 3):
            raise ValueError("В профиле нужны три разных описания событий.")
        profiles[key] = GameProfile(key, tuple(terms), tuple(events))
    if name not in profiles:
        raise ValueError("Неизвестный game_profile.")
    return profiles[name]


def event_prompt(profile: GameProfile) -> str:
    options = "\n".join(f"{letter}. {event}" for letter, event in zip("ABC", profile.events))
    return (f"Game: {profile.name}. Which ONE event is clearly visible?\n{options}\n"
            "D. None, several, or insufficient information.\nReply with one letter A, B, C or D.")
