"""Helpers shared by stages: parallel execution, durations, cost accounting."""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterable, List, Optional, Tuple, TypeVar

from ..config import Config
from ..project import Project
from ..schemas import Shot

log = logging.getLogger("aimovie")
T = TypeVar("T")
R = TypeVar("R")

DIALOGUE_LEAD_IN = 0.5     # seconds before the first line in a shot
DIALOGUE_GAP = 0.3         # seconds between lines
DIALOGUE_TAIL = 0.6        # seconds after the last line


def parallel(items: Iterable[T], fn: Callable[[T], R], *, workers: int,
             label: str = "") -> List[Tuple[T, Optional[R], Optional[BaseException]]]:
    """Run fn over items with a thread pool; never raise, return per-item outcome."""
    items = list(items)
    results: List[Tuple[T, Optional[R], Optional[BaseException]]] = []
    if not items:
        return results
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(fn, item): item for item in items}
        done = 0
        for fut in as_completed(futures):
            item = futures[fut]
            done += 1
            try:
                results.append((item, fut.result(), None))
                log.info("%s %d/%d ok", label, done, len(items))
            except BaseException as e:  # noqa: BLE001 - report, keep going
                results.append((item, None, e))
                log.error("%s %d/%d FAILED: %s", label, done, len(items), e)
    return results


def dialogue_span(shot: Shot) -> float:
    """Seconds needed to play every voiced line in a shot."""
    if not shot.dialogue:
        return 0.0
    total = DIALOGUE_LEAD_IN + DIALOGUE_TAIL
    for line in shot.dialogue:
        total += (line.duration_s or estimate_line_seconds(line.text)) + DIALOGUE_GAP
    return total - DIALOGUE_GAP


def estimate_line_seconds(text: str) -> float:
    return 0.35 + 0.36 * max(1, len(text.split()))


def effective_duration(shot: Shot, cfg: Config) -> float:
    """Final on-screen length: the longer of the planned duration and the dialogue."""
    planned = max(cfg.min_shot_seconds, shot.duration_s)
    return round(max(planned, dialogue_span(shot)), 3)


def line_offsets(shot: Shot) -> List[float]:
    offsets, t = [], DIALOGUE_LEAD_IN
    for line in shot.dialogue:
        offsets.append(t)
        t += (line.duration_s or estimate_line_seconds(line.text)) + DIALOGUE_GAP
    return offsets


class Timer:
    def __enter__(self):
        self.start = time.time()
        return self

    def __exit__(self, *exc):
        self.seconds = time.time() - self.start


def text_cost(cfg: Config, usage: dict) -> float:
    p = cfg.pricing
    return (usage.get("input_tokens", 0) * p.text_input_per_mtok
            + usage.get("output_tokens", 0) * p.text_output_per_mtok) / 1_000_000


def is_mock(provider) -> bool:
    return getattr(provider, "name", "").startswith("mock")


def record(project: Project, stage: str, provider, item: str, seconds: float, cost: float, **extra):
    project.ledger.record(stage, provider.name, item, seconds, 0.0 if is_mock(provider) else cost, **extra)
