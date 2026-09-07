"""Production configuration loaded from movie.yaml."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, Field


class ProviderChoice(BaseModel):
    text: str = "anthropic"      # anthropic | mock
    image: str = "mock"          # openai | replicate | mock
    video: str = "mock"          # replicate | mock
    voice: str = "mock"          # elevenlabs | mock
    music: str = "mock"          # replicate | mock


class ModelChoice(BaseModel):
    text: str = "claude-opus-5"
    text_effort: str = "high"
    image: str = "gpt-image-1"
    video: str = "minimax/video-01"
    music: str = "meta/musicgen"
    voice: str = "eleven_multilingual_v2"


class Pricing(BaseModel):
    """Rough unit prices used only for the pre-flight budget estimate (USD)."""
    text_input_per_mtok: float = 5.0
    text_output_per_mtok: float = 25.0
    image_per_call: float = 0.08
    video_per_second: float = 0.10
    voice_per_1k_chars: float = 0.20
    music_per_minute: float = 0.05


class Config(BaseModel):
    title: str
    logline: str
    format: str = Field(default="feature", description="short | feature")
    target_runtime_minutes: float = 90
    genre: str = ""
    tone: str = ""
    visual_style: str = ""
    music_style: str = ""
    language: str = "English"
    resolution: List[int] = Field(default_factory=lambda: [1920, 1080])
    fps: int = 24
    max_shot_seconds: float = 8.0
    min_shot_seconds: float = 2.0
    providers: ProviderChoice = Field(default_factory=ProviderChoice)
    models: ModelChoice = Field(default_factory=ModelChoice)
    pricing: Pricing = Field(default_factory=Pricing)
    voices: Dict[str, str] = Field(default_factory=dict, description="character -> provider voice id")
    seed: int = 7
    workers: int = 4
    credits: List[str] = Field(default_factory=list)
    # Resolved at load time
    root: Optional[Path] = None

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.title.lower()).strip("-")

    @property
    def project_dir(self) -> Path:
        assert self.root is not None
        return self.root

    @property
    def width(self) -> int:
        return int(self.resolution[0])

    @property
    def height(self) -> int:
        return int(self.resolution[1])


def load_config(path: Path) -> Config:
    path = Path(path)
    data = yaml.safe_load(path.read_text()) or {}
    cfg = Config(**data)
    cfg.root = path.parent.resolve()
    return cfg
