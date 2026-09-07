"""Stage 3: one keyframe image per shot (plus a reference sheet per character)."""
from __future__ import annotations

from typing import List, Optional

from ..project import Project, parse_scene_range
from ..providers import image_model
from ..schemas import Shot
from ._common import Timer, log, parallel, record

STAGE = "storyboard"


def select(project: Project, scenes: Optional[str], force: bool, limit: Optional[int],
           done) -> List[Shot]:
    shots = project.load_shots()
    wanted = set(parse_scene_range(scenes, shots.scenes()))
    todo = [s for s in shots.shots if s.scene in wanted and (force or not done(s))]
    return todo[:limit] if limit else todo


def run(project: Project, *, scenes: Optional[str] = None, force: bool = False,
        workers: Optional[int] = None, limit: Optional[int] = None, **_) -> None:
    cfg = project.config
    model = image_model(cfg)
    out_dir = project.stage_dir(STAGE)
    bible = project.load_bible()

    # Character reference sheets: generated once, handed to models that accept references.
    refs = {}
    for c in bible.characters:
        path = out_dir / "characters" / f"{c.name.lower().replace(' ', '_')}.png"
        if force or not path.exists():
            prompt = (f"Character reference sheet, neutral pose, front view, plain background. "
                      f"{c.visual_prompt}. {bible.visual_style}")
            with Timer() as t:
                model.generate(prompt, path, width=cfg.width, height=cfg.height, seed=cfg.seed)
            record(project, STAGE, model, f"ref {c.name}", t.seconds, cfg.pricing.image_per_call)
        refs[c.name] = path

    def done(shot: Shot) -> bool:
        return bool(shot.keyframe) and project.abs(shot.keyframe).exists()

    todo = select(project, scenes, force, limit, done)
    log.info("storyboarding %d shots with %s", len(todo), model.name)

    def work(shot: Shot) -> str:
        path = out_dir / f"{shot.id}.png"
        references = [p for name, p in refs.items() if name.lower() in shot.image_prompt.lower()]
        prompt = f"{shot.image_prompt}. {bible.visual_style}. {shot.shot_type} shot, 35mm film still."
        with Timer() as t:
            model.generate(prompt, path, width=cfg.width, height=cfg.height,
                           seed=cfg.seed + shot.scene * 100 + shot.index, references=references)
        record(project, STAGE, model, shot.id, t.seconds, cfg.pricing.image_per_call)
        return project.rel(path)

    results = parallel(todo, work, workers=workers or cfg.workers, label="storyboard")
    _apply(project, results, "keyframe")


def _apply(project: Project, results, field: str) -> None:
    shots = project.load_shots()
    by_id = {s.id: s for s in shots.shots}
    failures = 0
    for shot, rel, err in results:
        if err is not None:
            failures += 1
            continue
        setattr(by_id[shot.id], field, rel)
    project.save_shots(shots)
    ok = sum(1 for s in shots.shots if getattr(s, field))
    log.info("%s: %d/%d shots have a %s (%d failures this run)", field, ok, len(shots.shots), field, failures)
    if failures:
        raise RuntimeError(f"{failures} shot(s) failed; re-run to retry only those")
