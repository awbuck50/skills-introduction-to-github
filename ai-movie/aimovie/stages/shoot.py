"""Stage 4: animate each keyframe into a clip with an image-to-video model."""
from __future__ import annotations

from typing import Optional

from ..project import Project
from ..providers import video_model
from ..schemas import Shot
from ._common import Timer, effective_duration, log, parallel, record
from .storyboard import _apply, select

STAGE = "shoot"


def run(project: Project, *, scenes: Optional[str] = None, force: bool = False,
        workers: Optional[int] = None, limit: Optional[int] = None, **_) -> None:
    cfg = project.config
    model = video_model(cfg)
    out_dir = project.stage_dir(STAGE)

    def done(shot: Shot) -> bool:
        return bool(shot.clip) and project.abs(shot.clip).exists()

    todo = [s for s in select(project, scenes, force, limit, done) if s.keyframe]
    log.info("shooting %d shots with %s", len(todo), model.name)

    def work(shot: Shot) -> str:
        path = out_dir / f"{shot.id}.mp4"
        duration = min(effective_duration(shot, cfg), cfg.max_shot_seconds)
        with Timer() as t:
            model.generate(shot.motion_prompt, project.abs(shot.keyframe), path,
                           duration_s=duration, width=cfg.width, height=cfg.height, fps=cfg.fps,
                           seed=cfg.seed + shot.scene * 100 + shot.index)
        record(project, STAGE, model, shot.id, t.seconds, cfg.pricing.video_per_second * duration)
        return project.rel(path)

    results = parallel(todo, work, workers=workers or cfg.workers, label="shoot")
    _apply(project, results, "clip")
