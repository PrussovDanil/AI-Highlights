"""Optional longer night review, with a separate checkpoint for semantic checks."""
from collections.abc import Callable
from contextlib import contextmanager
from functools import partial
from typing import Iterator

from app import multipass as mp, verified
from app.expectation_stages import _ask
from app.large_dialogue import WEIGHTS
from app.local_llm import local_model
from app.modal_cause import CLASSES

STAGES = ("plain", "hinted", "roles", "audit", "unfiltered", "linked", "edit")


@contextmanager
def model(size: str) -> Iterator[Callable]:
    with local_model(1, "Vulkan0", weights=WEIGHTS if size == "8" else None) as api:
        generate = partial(api.chat, max_tokens=verified.TOKENS)

        def chat(*args: object) -> dict | None:
            try:
                return generate(*args)
            except ValueError:
                # An incomplete generation is not evidence. Let _ask reject the row.
                return None

        yield chat


def step(chat: Callable, stage: str, source: dict, previous: dict) -> dict:
    if stage == "roles":
        return mp.step(chat, stage, source)
    if stage == "audit":
        if not previous:
            raise ValueError("Invalid stage output")
        return verified.verify(chat, source, previous)
    if stage == "unfiltered":
        return verified.explain(chat, source, previous, [], {})
    if stage == "linked":
        return verified.explain(chat, source, previous.get("accepted", {}), [], {})
    if stage not in ("plain", "hinted", "edit"):
        raise ValueError("Invalid pass")
    body = dict(phrases=source["phrases"])
    if stage != "plain" and source["terms"]:
        body["terms"] = source["terms"]
    ids = ["0", *source["phrases"]]
    if stage == "edit":
        return _ask(chat, mp.EDIT.replace("10 слов", "30 слов"), body,
                    text_limit=verified.LIMIT, setup=ids, reaction=ids,
                    decision=["review", "context", "skip"], note=[])
    answer = _ask(chat, mp.CAUSE.replace("10 слов", "30 слов"), body,
                  text_limit=verified.LIMIT, ref=ids, why=[], cause=list(CLASSES))
    if answer["ref"] == "0":
        answer["cause"] = "unknown"
    return answer
