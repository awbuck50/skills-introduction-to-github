"""Keyframes via the OpenAI Images API (gpt-image-1)."""
from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import List, Optional

from .base import ProviderError
from .http import request_json


class OpenAIImage:
    def __init__(self, model: str = "gpt-image-1"):
        self.name = f"openai:{model}"
        self.model = model
        self.key = os.environ.get("OPENAI_API_KEY")
        if not self.key:
            raise ProviderError("OPENAI_API_KEY is not set")

    def generate(self, prompt: str, out_path: Path, *, width: int, height: int,
                 seed: int = 0, references: Optional[List[Path]] = None) -> Path:
        # gpt-image-1 supports a fixed set of sizes; pick the closest aspect ratio.
        size = "1536x1024" if width > height else ("1024x1536" if height > width else "1024x1024")
        resp = request_json(
            "POST", "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {self.key}"},
            body={"model": self.model, "prompt": prompt, "size": size, "n": 1,
                  "quality": "high", "output_format": "png"},
        )
        try:
            b64 = resp["data"][0]["b64_json"]
        except (KeyError, IndexError) as e:
            raise ProviderError(f"unexpected image response: {str(resp)[:300]}") from e
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(base64.b64decode(b64))
        return out_path
