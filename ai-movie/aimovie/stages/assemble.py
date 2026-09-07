"""Stage 7: the edit. Conform every shot, cut scenes, lay in the score, add title and
credits, write subtitles, and mux the final MP4."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .. import cards, media, prompts
from ..project import Project, parse_scene_range
from ..schemas import Shot
from ._common import effective_duration, line_offsets, log, parallel

STAGE = "assemble"
TITLE_SECONDS = 5.0
CREDIT_PAGE_SECONDS = 6.0
DIALOGUE_GAIN = 1.0
MUSIC_GAIN = 0.22


def run(project: Project, *, scenes: Optional[str] = None, force: bool = False,
        workers: Optional[int] = None, **_) -> None:
    cfg = project.config
    bible = project.load_bible()
    shots = project.load_shots()
    cues = {c.scene: c for c in project.load_cues()} if project.cues_path.exists() else {}
    edit = project.stage_dir(STAGE)
    shot_dir, scene_dir = edit / "shots", edit / "scenes"
    wanted = parse_scene_range(scenes, shots.scenes())

    ready = [s for s in shots.shots if s.scene in wanted and s.clip and project.abs(s.clip).exists()]
    missing = [s.id for s in shots.shots if s.scene in wanted and s not in ready]
    if missing:
        log.warning("%d shots have no footage and will be skipped: %s", len(missing),
                    ", ".join(missing[:8]) + (" ..." if len(missing) > 8 else ""))
    if not ready:
        raise RuntimeError("nothing to assemble: run the shoot stage first")

    # 1. Conform shots (parallel: each is one ffmpeg process).
    def conform(shot: Shot) -> Path:
        out = shot_dir / f"{shot.id}.mp4"
        if out.exists() and not force:
            return out
        audio = []
        for line, offset in zip(shot.dialogue, line_offsets(shot)):
            if line.audio and project.abs(line.audio).exists():
                audio.append((project.abs(line.audio), offset, DIALOGUE_GAIN))
        return media.conform_shot(project.abs(shot.clip), out, duration_s=effective_duration(shot, cfg),
                                  width=cfg.width, height=cfg.height, fps=cfg.fps, audio=audio)

    results = parallel(ready, conform, workers=workers or cfg.workers, label="conform")
    failed = [s.id for s, _, err in results if err]
    if failed:
        raise RuntimeError(f"conform failed for {failed}")
    conformed = {s.id: path for s, path, _ in results if path}

    # 2. Cut scenes and lay in music.
    scene_clips: List[Tuple[int, Path, float]] = []
    for n in wanted:
        scene_shots = [s for s in ready if s.scene == n]
        if not scene_shots:
            continue
        length = sum(effective_duration(s, cfg) for s in scene_shots)
        raw = media.concat([conformed[s.id] for s in scene_shots], scene_dir / f"scene_{n:02d}_raw.mp4")
        cue = cues.get(n)
        final = scene_dir / f"scene_{n:02d}.mp4"
        if cue and cue.audio and project.abs(cue.audio).exists():
            media.mix_music(raw, project.abs(cue.audio), final, gain=MUSIC_GAIN, duration_s=length)
        else:
            raw.replace(final)
        scene_clips.append((n, final, length))
        log.info("scene %d cut: %d shots, %.1fs", n, len(scene_shots), length)

    # 3. Title card and credits.
    title_png = cards.render_card([bible.title.upper(), "", bible.logline], edit / "title.png",
                                  width=cfg.width, height=cfg.height, title=True)
    title_clip = _card_clip(title_png, edit / "title.mp4", TITLE_SECONDS, cfg)
    credit_clips: List[Path] = []
    for i, page in enumerate(cards.paginate(prompts.credits_lines(cfg, bible))):
        png = cards.render_card(page, edit / f"credits_{i + 1:02d}.png", width=cfg.width, height=cfg.height)
        credit_clips.append(_card_clip(png, edit / f"credits_{i + 1:02d}.mp4", CREDIT_PAGE_SECONDS, cfg))

    # 4. Final cut, subtitles, EDL.
    sequence = [title_clip] + [p for _, p, _ in scene_clips] + credit_clips
    rough = media.concat(sequence, edit / "final_nosubs.mp4")
    srt_path, edl = _timeline(project, ready, scene_clips, edit)
    media.mux_subtitles(rough, srt_path, project.final_path)
    rough.unlink(missing_ok=True)
    total = TITLE_SECONDS + sum(l for _, _, l in scene_clips) + CREDIT_PAGE_SECONDS * len(credit_clips)
    (edit / "edl.json").write_text(json.dumps(edl, indent=1))
    log.info("FINAL: %s (%d scenes, %.1f min)", project.final_path, len(scene_clips), total / 60)


def _card_clip(png: Path, out: Path, seconds: float, cfg) -> Path:
    silent = media.image_to_clip(png, out.with_name(out.stem + "_v.mp4"), duration_s=seconds,
                                 width=cfg.width, height=cfg.height, fps=cfg.fps, pan="static")
    media.conform_shot(silent, out, duration_s=seconds, width=cfg.width, height=cfg.height, fps=cfg.fps)
    silent.unlink(missing_ok=True)
    return out


def _timeline(project: Project, ready: List[Shot], scene_clips, edit: Path):
    cfg = project.config
    t = TITLE_SECONDS
    entries: List[Dict] = [{"type": "title", "start": 0.0, "end": t}]
    subs: List[str] = []
    n_sub = 0
    for n, _, _ in scene_clips:
        for shot in [s for s in ready if s.scene == n]:
            dur = effective_duration(shot, cfg)
            entries.append({"type": "shot", "id": shot.id, "scene": n, "start": round(t, 3),
                            "end": round(t + dur, 3), "clip": shot.clip})
            for line, offset in zip(shot.dialogue, line_offsets(shot)):
                start = t + offset
                end = start + (line.duration_s or 2.0)
                n_sub += 1
                subs.append(f"{n_sub}\n{media.srt_timestamp(start)} --> {media.srt_timestamp(end)}\n"
                            f"{line.character.upper()}: {line.text}\n")
            t += dur
    entries.append({"type": "credits", "start": round(t, 3)})
    srt = edit / "subtitles.srt"
    srt.write_text("\n".join(subs) + "\n" if subs else "1\n00:00:00,000 --> 00:00:01,000\n \n")
    return srt, entries
