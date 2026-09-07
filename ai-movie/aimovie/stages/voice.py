"""Stage 5: text-to-speech for every dialogue line."""
from __future__ import annotations

from typing import List, Optional, Tuple

from ..media import wav_duration
from ..project import Project, parse_scene_range
from ..providers import voice_model
from ..schemas import DialogueLine, Shot
from ._common import Timer, log, parallel, record

STAGE = "voice"


def run(project: Project, *, scenes: Optional[str] = None, force: bool = False,
        workers: Optional[int] = None, limit: Optional[int] = None, **_) -> None:
    cfg = project.config
    model = voice_model(cfg)
    bible = project.load_bible()
    cast = {c.name.lower(): c for c in bible.characters}
    out_dir = project.stage_dir(STAGE)
    shots = project.load_shots()
    wanted = set(parse_scene_range(scenes, shots.scenes()))

    todo: List[Tuple[Shot, int, DialogueLine]] = []
    for shot in shots.shots:
        if shot.scene not in wanted:
            continue
        for i, line in enumerate(shot.dialogue):
            if force or not (line.audio and project.abs(line.audio).exists()):
                todo.append((shot, i, line))
    if limit:
        todo = todo[:limit]
    log.info("voicing %d lines with %s", len(todo), model.name)

    def work(item: Tuple[Shot, int, DialogueLine]) -> Tuple[str, float]:
        shot, i, line = item
        path = out_dir / f"{shot.id}_l{i + 1:02d}.wav"
        character = cast.get(line.character.lower())
        voice_id = cfg.voices.get(line.character) or (character.voice_id if character else "")
        direction = f"{line.emotion}. {character.voice if character else ''}".strip()
        with Timer() as t:
            model.speak(line.text, path, voice=voice_id or line.character, direction=direction)
        record(project, STAGE, model, f"{shot.id} line {i + 1}", t.seconds,
               cfg.pricing.voice_per_1k_chars * len(line.text) / 1000)
        return project.rel(path), wav_duration(path)

    results = parallel(todo, work, workers=workers or cfg.workers, label="voice")

    shots = project.load_shots()
    by_id = {s.id: s for s in shots.shots}
    failures = 0
    for (shot, i, _), res, err in results:
        if err is not None:
            failures += 1
            continue
        rel, dur = res
        line = by_id[shot.id].dialogue[i]
        line.audio, line.duration_s = rel, round(dur, 3)
    project.save_shots(shots)
    total = sum(len(s.dialogue) for s in shots.shots)
    voiced = sum(1 for s in shots.shots for l in s.dialogue if l.audio)
    log.info("voice: %d/%d lines voiced (%d failures this run)", voiced, total, failures)
    if failures:
        raise RuntimeError(f"{failures} line(s) failed; re-run to retry only those")
