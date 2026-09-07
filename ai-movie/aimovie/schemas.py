"""Data model shared by every stage. Everything on disk is JSON validated by these models."""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class Character(BaseModel):
    name: str
    role: str = Field(description="protagonist, antagonist, ally, mentor, ...")
    age: str = ""
    description: str = Field(description="Who they are and what they want")
    arc: str = Field(default="", description="How they change across the film")
    visual_prompt: str = Field(
        description="Precise, repeatable physical description used in every image prompt "
        "featuring this character (face, hair, build, wardrobe, distinguishing marks)"
    )
    voice: str = Field(
        default="", description="Voice direction: age, timbre, accent, pace, temperament"
    )
    voice_id: str = Field(default="", description="Provider-specific voice id, optional")


class Bible(BaseModel):
    title: str
    logline: str
    genre: str
    tone: str
    theme: str
    world: str = Field(description="Setting, rules, time period, technology, texture")
    visual_style: str = Field(description="Reference look: lensing, palette, lighting, era")
    music_style: str = Field(default="", description="Score direction: instrumentation, motifs")
    characters: List[Character]


class OutlineScene(BaseModel):
    number: int
    slugline: str = Field(description="e.g. INT. LIGHTHOUSE LAMP ROOM - NIGHT")
    act: int = 1
    summary: str
    purpose: str = Field(default="", description="What this scene does for story and character")
    characters: List[str] = Field(default_factory=list)
    mood: str = ""
    location_prompt: str = Field(
        default="", description="Repeatable visual description of the location for image prompts"
    )
    target_minutes: float = Field(default=3.0, gt=0)


class Outline(BaseModel):
    scenes: List[OutlineScene]

    def total_minutes(self) -> float:
        return sum(s.target_minutes for s in self.scenes)


class DialogueLine(BaseModel):
    character: str
    text: str
    emotion: str = "neutral"
    # Filled in by the voice stage
    audio: Optional[str] = None
    duration_s: Optional[float] = None


class Shot(BaseModel):
    id: str = Field(description="Stable id, e.g. s03_sh04")
    scene: int
    index: int
    shot_type: str = Field(description="wide, medium, close-up, over-the-shoulder, insert, aerial")
    camera: str = Field(default="", description="Camera movement: static, slow push-in, handheld, ...")
    description: str = Field(description="What the audience sees, in plain prose")
    image_prompt: str = Field(description="Complete prompt for the keyframe image generator")
    motion_prompt: str = Field(description="Complete prompt for the image-to-video generator")
    duration_s: float = Field(default=5.0, gt=0)
    dialogue: List[DialogueLine] = Field(default_factory=list)
    sfx: str = Field(default="", description="Ambient sound / effects note")
    # Filled in by later stages
    keyframe: Optional[str] = None
    clip: Optional[str] = None


class ShotList(BaseModel):
    shots: List[Shot]

    def for_scene(self, scene: int) -> List[Shot]:
        return [s for s in self.shots if s.scene == scene]

    def scenes(self) -> List[int]:
        return sorted({s.scene for s in self.shots})


class MusicCue(BaseModel):
    scene: int
    prompt: str
    duration_s: float
    audio: Optional[str] = None


# JSON schemas handed to the text model as structured-output formats.
def bible_schema() -> dict:
    return _strict(Bible.model_json_schema())


def outline_schema() -> dict:
    return _strict(Outline.model_json_schema())


def shots_schema() -> dict:
    return _strict(ShotList.model_json_schema())


def _strict(schema: dict) -> dict:
    """Make a pydantic schema acceptable as a strict JSON-schema output format.

    Structured outputs require ``additionalProperties: false`` and every property listed
    in ``required``; runtime-only fields (audio paths etc.) are removed so the model never
    tries to fill them in. Pydantic's ``title``/``default`` annotations are dropped from
    schema nodes (never from the property maps, where a field may itself be called title).
    """
    runtime_only = {"audio", "keyframe", "clip"}

    def walk(node, container: bool = False):
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        if container:  # a `properties` or `$defs` map: keys are names, values are schemas
            for value in node.values():
                walk(value)
            return
        if node.get("type") == "object" and "properties" in node:
            for key in list(node["properties"]):
                if key in runtime_only:
                    del node["properties"][key]
            node["additionalProperties"] = False
            node["required"] = list(node["properties"].keys())
        node.pop("default", None)
        node.pop("title", None)
        for key, value in node.items():
            walk(value, container=key in ("properties", "$defs"))

    walk(schema)
    # DialogueLine.duration_s is filled by the voice stage, not the writer.
    defs = schema.get("$defs", {})
    if "DialogueLine" in defs:
        props = defs["DialogueLine"]["properties"]
        props.pop("duration_s", None)
        defs["DialogueLine"]["required"] = list(props.keys())
    return schema
