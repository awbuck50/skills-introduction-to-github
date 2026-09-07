"""Provider registry: maps the names in movie.yaml to implementations."""
from __future__ import annotations

from ..config import Config
from .base import ImageModel, MusicModel, ProviderError, TextModel, VideoModel, VoiceModel


def text_model(cfg: Config) -> TextModel:
    choice = cfg.providers.text
    if choice == "mock":
        from .mock import MockText
        return MockText(seed=cfg.seed)
    if choice == "anthropic":
        from .anthropic_text import AnthropicText
        return AnthropicText(model=cfg.models.text, effort=cfg.models.text_effort)
    raise ProviderError(f"unknown text provider: {choice}")


def image_model(cfg: Config) -> ImageModel:
    choice = cfg.providers.image
    if choice == "mock":
        from .mock import MockImage
        return MockImage()
    if choice == "openai":
        from .openai_image import OpenAIImage
        return OpenAIImage(model=cfg.models.image)
    if choice == "replicate":
        from .replicate import ReplicateImage
        return ReplicateImage(model=cfg.models.image)
    raise ProviderError(f"unknown image provider: {choice}")


def video_model(cfg: Config) -> VideoModel:
    choice = cfg.providers.video
    if choice == "mock":
        from .mock import MockVideo
        return MockVideo()
    if choice == "replicate":
        from .replicate import ReplicateVideo
        return ReplicateVideo(model=cfg.models.video)
    raise ProviderError(f"unknown video provider: {choice}")


def voice_model(cfg: Config) -> VoiceModel:
    choice = cfg.providers.voice
    if choice == "mock":
        from .mock import MockVoice
        return MockVoice()
    if choice == "elevenlabs":
        from .elevenlabs import ElevenLabsVoice
        return ElevenLabsVoice(model=cfg.models.voice)
    raise ProviderError(f"unknown voice provider: {choice}")


def music_model(cfg: Config) -> MusicModel:
    choice = cfg.providers.music
    if choice == "mock":
        from .mock import MockMusic
        return MockMusic()
    if choice == "replicate":
        from .replicate import ReplicateMusic
        return ReplicateMusic(model=cfg.models.music)
    raise ProviderError(f"unknown music provider: {choice}")


__all__ = [
    "text_model", "image_model", "video_model", "voice_model", "music_model",
    "TextModel", "ImageModel", "VideoModel", "VoiceModel", "MusicModel", "ProviderError",
]
