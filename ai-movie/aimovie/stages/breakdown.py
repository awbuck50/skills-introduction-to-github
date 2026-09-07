"""Stage 2: screenplay -> shot list with image, motion and dialogue specs per shot."""
from __future__ import annotations

from typing import Dict, List, Optional

from .. import prompts
from ..project import Project, parse_scene_range
from ..providers import text_model
from ..schemas import OutlineScene, Shot, ShotList, shots_schema
from ._common import (Timer, dialogue_span, estimate_line_seconds, log, parallel, record,
                      text_cost)

STAGE = "breakdown"


def run(project: Project, *, scenes: Optional[str] = None, force: bool = False,
        workers: Optional[int] = None, **_) -> None:
    cfg = project.config
    model = text_model(cfg)
    bible = project.load_bible()
    outline = project.load_outline()
    system = prompts.writers_room_system(cfg, bible)

    existing = project.load_shots() if project.shots_path.exists() else ShotList(shots=[])
    have = set(existing.scenes())
    available = [s.number for s in outline.scenes if project.scene_path(s.number).exists()]
    todo = [s for s in outline.scenes
            if s.number in parse_scene_range(scenes, available) and (force or s.number not in have)]
    log.info("breaking down %d scenes with %s", len(todo), model.name)

    def work(scene: OutlineScene) -> List[Shot]:
        text = project.load_scene(scene.number)
        with Timer() as t:
            data = model.complete_json(system, prompts.breakdown_prompt(cfg, bible, scene, text),
                                       shots_schema(), max_tokens=32000)
        shots = ShotList.model_validate(data).shots
        record(project, STAGE, model, f"scene {scene.number}", t.seconds,
               text_cost(cfg, model.last_usage), shots=len(shots))
        return [normalize(s, scene.number, i + 1, cfg) for i, s in enumerate(shots)]

    results = parallel(todo, work, workers=workers or cfg.workers, label="breakdown")
    by_scene: Dict[int, List[Shot]] = {s: existing.for_scene(s) for s in existing.scenes()}
    failures = 0
    for scene, shots, err in results:
        if err is not None:
            failures += 1
            continue
        by_scene[scene.number] = shots or []
    merged = [s for n in sorted(by_scene) for s in by_scene[n]]
    project.save_shots(ShotList(shots=merged))
    log.info("shot list: %d shots across %d scenes (%d failures)", len(merged), len(by_scene), failures)
    if failures:
        raise RuntimeError(f"{failures} scene(s) failed to break down; re-run to retry them")


def normalize(shot: Shot, scene: int, index: int, cfg) -> Shot:
    shot.scene = scene
    shot.index = index
    shot.id = f"s{scene:02d}_sh{index:02d}"
    for line in shot.dialogue:
        line.text = " ".join(line.text.split())
        line.duration_s = None
    needed = dialogue_span(shot)
    shot.duration_s = round(min(max(shot.duration_s, cfg.min_shot_seconds, needed),
                                max(cfg.max_shot_seconds, needed)), 2)
    return shot
