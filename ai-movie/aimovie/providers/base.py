"""Provider protocols. Every stage talks to these, never to a vendor SDK directly."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, runtime_checkable


@runtime_checkable
class TextModel(Protocol):
    name: str

    def complete(self, system: str, prompt: str, *, max_tokens: int = 16000) -> str:
        """Free-form text (used for prose: screenplay scenes)."""

    def complete_json(self, system: str, prompt: str, schema: Dict[str, Any],
                      *, max_tokens: int = 16000) -> Dict[str, Any]:
        """Structured JSON validated against ``schema`` by the provider."""


@runtime_checkable
class ImageModel(Protocol):
    name: str

    def generate(self, prompt: str, out_path: Path, *, width: int, height: int,
                 seed: int = 0, references: Optional[List[Path]] = None) -> Path:
        """Write a still image to ``out_path`` (PNG) and return it."""


@runtime_checkable
class VideoModel(Protocol):
    name: str

    def generate(self, prompt: str, keyframe: Path, out_path: Path, *,
                 duration_s: float, width: int, height: int, fps: int, seed: int = 0) -> Path:
        """Animate ``keyframe`` into a clip at ``out_path`` (MP4) and return it."""


@runtime_checkable
class VoiceModel(Protocol):
    name: str

    def speak(self, text: str, out_path: Path, *, voice: str = "", direction: str = "") -> Path:
        """Write speech to ``out_path`` (WAV, 48 kHz) and return it."""


@runtime_checkable
class MusicModel(Protocol):
    name: str

    def compose(self, prompt: str, out_path: Path, *, duration_s: float, seed: int = 0) -> Path:
        """Write a music cue to ``out_path`` (WAV, 48 kHz) and return it."""


class ProviderError(RuntimeError):
    pass
