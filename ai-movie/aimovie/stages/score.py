"""Stage 6: one music cue per scene, sized to the scene's final length."""
from __future__ import annotations

from typing import Dict, List, Optional

from .. import prompts
from ..project import Project, parse_scene_range
from ..providers import music_model
from ..schemas import MusicCue
from ._common import Timer, effective_duration, log, parallel, record

STAGE = "score"


def run(project: Project, *, scenes: Optional[str] = None, force: bool = False,
        workers: Optional[int] = None, limit: Optional[int] = None, **_) -> None:
    cfg = project.config
    model = music_model(cfg)
    bible = project.load_bible()
    outline = {s.number: s for s in project.load_outline().scenes}
    shots = project.load_shots()
    out_dir = project.stage_dir(STAGE)

    existing: Dict[int, MusicCue] = {}
    if project.cues_path.exists():
        existing = {c.scene: c for c in project.load_cues()}

    cues: List[MusicCue] = []
    for n in shots.scenes():
        length = sum(effective_duration(s, cfg) for s in shots.for_scene(n)) + 2.0
        prev = existing.get(n)
        if prev and not force and prev.audio and project.abs(prev.audio).exists() \
                and abs(prev.duration_s - length) < 1.0:
            cues.append(prev)
        else:
            cues.append(MusicCue(scene=n, prompt=prompts.music_prompt(bible, outline[n]),
                                 duration_s=round(length, 2)))

    wanted = set(parse_scene_range(scenes, [c.scene for c in cues]))
    todo = [c for c in cues if c.scene in wanted and not c.audio]
    if limit:
        todo = todo[:limit]
    log.info("scoring %d scenes with %s", len(todo), model.name)

    def work(cue: MusicCue) -> str:
        path = out_dir / f"cue_{cue.scene:02d}.wav"
        with Timer() as t:
            model.compose(cue.prompt, path, duration_s=cue.duration_s, seed=cfg.seed + cue.scene)
        record(project, STAGE, model, f"cue {cue.scene}", t.seconds,
               cfg.pricing.music_per_minute * cue.duration_s / 60)
        return project.rel(path)

    results = parallel(todo, work, workers=workers or cfg.workers, label="score")
    failures = 0
    for cue, rel, err in results:
        if err is not None:
            failures += 1
            continue
        cue.audio = rel
    project.save_cues(cues)
    log.info("score: %d/%d cues ready (%d failures this run)",
             sum(1 for c in cues if c.audio), len(cues), failures)
    if failures:
        raise RuntimeError(f"{failures} cue(s) failed; re-run to retry only those")
