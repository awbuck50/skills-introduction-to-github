"""Dialogue via ElevenLabs text-to-speech."""
from __future__ import annotations

import os
from pathlib import Path

from .base import ProviderError
from .http import request

DEFAULT_VOICE = "21m00Tcm4TlvDq8ikWAM"  # "Rachel", a stock ElevenLabs voice


class ElevenLabsVoice:
    def __init__(self, model: str = "eleven_multilingual_v2"):
        self.name = f"elevenlabs:{model}"
        self.model = model
        self.key = os.environ.get("ELEVENLABS_API_KEY")
        if not self.key:
            raise ProviderError("ELEVENLABS_API_KEY is not set")

    def speak(self, text: str, out_path: Path, *, voice: str = "", direction: str = "") -> Path:
        voice_id = voice or DEFAULT_VOICE
        audio = request(
            "POST", f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
            headers={"xi-api-key": self.key, "Accept": "audio/mpeg"},
            body={"text": text, "model_id": self.model,
                  "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.35}},
        )
        raw = out_path.with_suffix(".mp3")
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(audio)
        from ..media import to_wav
        to_wav(raw, out_path)
        raw.unlink(missing_ok=True)
        return out_path
