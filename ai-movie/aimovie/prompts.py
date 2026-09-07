"""Prompt templates for the writers' room. Keep the system prompt stable across a
production so the provider can cache it; put everything that varies in the user prompt."""
from __future__ import annotations

from typing import List

from .config import Config
from .schemas import Bible, OutlineScene

SCREENPLAY_FORMAT = """Screenplay format (plain text, Fountain-style):
- First line: `## SCENE <n> - <SLUGLINE>`
- Action paragraphs in present tense, separated by blank lines. Each paragraph should
  describe ONE visual beat that could be a single shot.
- Dialogue: the character's NAME IN CAPS on its own line, the spoken line(s) on the next
  line(s), then a blank line. Parentheticals like (quietly) may appear after the name.
- No camera directions, no markdown besides the scene heading."""


def writers_room_system(cfg: Config, bible: Bible | None = None) -> str:
    parts = [
        f"You are the writers' room and director of a {cfg.format} film titled "
        f"\"{cfg.title}\". Language: {cfg.language}.",
        "Write with specificity: concrete images, subtext over exposition, scenes that turn.",
        "Every scene must change something for a character; every shot must be filmable as a "
        "single generated image animated for a few seconds.",
    ]
    if bible:
        parts.append("STORY BIBLE:\n" + bible.model_dump_json(indent=1))
    return "\n\n".join(parts)


def bible_prompt(cfg: Config) -> str:
    return f"""Create the story bible for this film.

Title: {cfg.title}
Logline: {cfg.logline}
Format: {cfg.format}, about {cfg.target_runtime_minutes:.0f} minutes
Genre: {cfg.genre or 'your call, from the logline'}
Tone: {cfg.tone or 'your call'}
Visual style: {cfg.visual_style or 'your call; be specific about lensing, palette and light'}
Music style: {cfg.music_style or 'your call'}

Give 3-7 characters. For each, the visual_prompt must be a precise, repeatable physical
description (age, face, hair, build, wardrobe, distinctive marks) that an image generator
can reproduce identically across hundreds of frames. Voice notes should let a voice
director cast them."""


def outline_prompt(cfg: Config, n_scenes: int) -> str:
    return f"""Write the scene-by-scene outline.

Number of scenes: {n_scenes}
Target runtime minutes: {cfg.target_runtime_minutes:.0f}
Structure: three acts with a clear midpoint reversal and a climax that pays off the theme.
Scene target_minutes must sum to roughly the target runtime. Give each scene a repeatable
location_prompt for image generation and list the characters present by name exactly as
in the bible. Number scenes from 1."""


def scene_prompt(cfg: Config, scene: OutlineScene, previous_scene_text: str | None,
                 next_scene: OutlineScene | None) -> str:
    prev = (f"\n\nPrevious scene (for continuity):\n{previous_scene_text[-3000:]}"
            if previous_scene_text else "")
    nxt = f"\n\nThe next scene will be: {next_scene.slugline} - {next_scene.summary}" if next_scene else ""
    return f"""Write this scene in full.

Scene number: {scene.number}
Slugline: {scene.slugline}
Act: {scene.act}
Summary: {scene.summary}
Purpose: {scene.purpose}
Characters: {', '.join(scene.characters)}
Mood: {scene.mood}
Target length: about {scene.target_minutes:.1f} minutes of screen time (roughly
{int(scene.target_minutes * 130)} words including action).

{SCREENPLAY_FORMAT}{prev}{nxt}"""


def breakdown_prompt(cfg: Config, bible: Bible, scene: OutlineScene, scene_text: str) -> str:
    cast = "\n".join(f"- {c.name}: {c.visual_prompt}" for c in bible.characters
                     if c.name in scene.characters or not scene.characters)
    return f"""Break this scene into shots for AI generation.

Scene number: {scene.number}
Slugline: {scene.slugline}
Location prompt: {scene.location_prompt}
Maximum shot seconds: {cfg.max_shot_seconds}
Minimum shot seconds: {cfg.min_shot_seconds}
Visual style: {bible.visual_style}

Cast visual anchors (paste the relevant anchor VERBATIM into every image_prompt that shows
the character, so they look the same in every frame):
{cast}

Rules:
- Shot ids are s{scene.number:02d}_sh01, s{scene.number:02d}_sh02, ... in order; index starts at 1.
- Every image_prompt is self-contained: subject, action, setting (use the location prompt),
  lighting, lens, style. No references to other shots.
- motion_prompt describes only what moves during the clip and the camera move.
- Attach each dialogue line to the shot in which it is spoken, in order, with the
  character name exactly as in the bible. A shot's duration must be at least long enough
  for its dialogue (about 0.4 s per word plus 1 s).
- Vary shot sizes; cover the scene like a real director would.

=== SCREENPLAY ===
{scene_text}"""


def music_prompt(bible: Bible, scene: OutlineScene) -> str:
    return (f"{bible.music_style or 'cinematic score'}. Scene mood: {scene.mood or 'neutral'}. "
            f"{scene.summary} Instrumental, no vocals, slow build, film score.")


def credits_lines(cfg: Config, bible: Bible) -> List[str]:
    lines = [cfg.title.upper(), "", "written and directed by the aimovie pipeline", ""]
    lines += ["CAST", ""] + [f"{c.name} - voiced by {c.voice_id or 'synthetic voice'}" for c in bible.characters]
    lines += ["", "MODELS", ""]
    lines += [f"story: {cfg.providers.text} ({cfg.models.text})",
              f"keyframes: {cfg.providers.image} ({cfg.models.image})",
              f"footage: {cfg.providers.video} ({cfg.models.video})",
              f"voices: {cfg.providers.voice} ({cfg.models.voice})",
              f"score: {cfg.providers.music} ({cfg.models.music})", ""]
    lines += cfg.credits
    return lines
