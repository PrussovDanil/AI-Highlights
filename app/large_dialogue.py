"""Pinned local Qwen3-8B comparison using the same prompts as the 4B trial."""
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Callable, Iterator

from app.local_llm import local_model

WEIGHTS = (Path("models/Qwen3-8B-Q4_K_M.gguf"),
           "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785")


@contextmanager
def large_chat(device: str) -> Iterator[Callable]:
    with local_model(1, device, weights=WEIGHTS) as model:
        yield model.chat


def compare_recording(rows: list[dict], texts: list[list[str]], labels: dict[int, int],
                      duration: float, guard: Callable, device: str = "Vulkan0") -> Iterator[dict]:
    """Yield blind decisions, with cooling between calls and no transcript in results."""
    import time
    from app.humor_pairs import compare_with_context, validation_pairs
    from app.inference import managed
    from app.resources import Guard

    if not isinstance(guard, Guard) or len(rows) != len(texts):
        raise ValueError("Expected a live resource guard and aligned transcripts")
    with managed(guard, large_chat, device) as model:
        def ask(*args: object) -> dict:
            guard()
            reply = model(*args)
            time.sleep(1.5)
            return reply

        for slot, a, b, train in validation_pairs(rows, labels, duration):
            answer = compare_with_context(ask, a, b, texts, train)
            yield dict(block=slot, left=a, right=b, decision=answer)
