"""Stage 1: logline -> story bible -> outline -> screenplay (scene by scene)."""
from __future__ import annotations

from typing import List, Optional

from .. import prompts
from ..project import Project, parse_scene_range
from ..providers import text_model
from ..schemas import Bible, Outline, bible_schema, outline_schema
from ._common import Timer, log, record, text_cost

STAGE = "develop"


def scene_count(project: Project) -> int:
    cfg = project.config
    per_scene = 3.5 if cfg.format == "feature" else 1.5
    return max(3, int(round(cfg.target_runtime_minutes / per_scene)))


def run(project: Project, *, scenes: Optional[str] = None, force: bool = False, **_) -> None:
    cfg = project.config
    model = text_model(cfg)

    if force or not project.bible_path.exists():
        log.info("writing story bible with %s", model.name)
        with Timer() as t:
            data = model.complete_json(prompts.writers_room_system(cfg), prompts.bible_prompt(cfg),
                                       bible_schema())
        bible = Bible.model_validate(data)
        project.save_bible(bible)
        record(project, STAGE, model, "bible", t.seconds, text_cost(cfg, model.last_usage))
    bible = project.load_bible()
    system = prompts.writers_room_system(cfg, bible)

    if force or not project.outline_path.exists():
        n = scene_count(project)
        log.info("outlining %d scenes", n)
        with Timer() as t:
            data = model.complete_json(system, prompts.outline_prompt(cfg, n), outline_schema())
        outline = Outline.model_validate(data)
        outline.scenes.sort(key=lambda s: s.number)
        project.save_outline(outline)
        record(project, STAGE, model, "outline", t.seconds, text_cost(cfg, model.last_usage))
    outline = project.load_outline()

    wanted = parse_scene_range(scenes, [s.number for s in outline.scenes])
    previous: Optional[str] = None
    for i, scene in enumerate(outline.scenes):
        path = project.scene_path(scene.number)
        nxt = outline.scenes[i + 1] if i + 1 < len(outline.scenes) else None
        if scene.number in wanted and (force or not path.exists()):
            log.info("writing scene %d: %s", scene.number, scene.slugline)
            with Timer() as t:
                text = model.complete(system, prompts.scene_prompt(cfg, scene, previous, nxt),
                                      max_tokens=16000)
            path.write_text(text.strip() + "\n")
            record(project, STAGE, model, f"scene {scene.number}", t.seconds,
                   text_cost(cfg, model.last_usage))
        previous = path.read_text() if path.exists() else previous

    written: List[str] = []
    for scene in outline.scenes:
        p = project.scene_path(scene.number)
        if p.exists():
            written.append(p.read_text().strip())
    project.screenplay_path.write_text(f"# {bible.title}\n\n" + "\n\n".join(written) + "\n")
    log.info("screenplay: %d/%d scenes on disk", len(written), len(outline.scenes))
