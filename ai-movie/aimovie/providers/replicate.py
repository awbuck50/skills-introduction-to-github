"""Image, video and music models hosted on Replicate.

Any model that takes a ``prompt`` (plus ``image``/``first_frame_image`` for video and
``duration`` for music) works; set the model slug in movie.yaml, e.g.

    models:
      image: black-forest-labs/flux-1.1-pro
      video: minimax/video-01
      music: meta/musicgen
"""
from __future__ import annotations

import base64
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import ProviderError
from .http import download, request_json

API = "https://api.replicate.com/v1"


class _Replicate:
    def __init__(self, model: str):
        self.model = model
        self.name = f"replicate:{model}"
        self.token = os.environ.get("REPLICATE_API_TOKEN")
        if not self.token:
            raise ProviderError("REPLICATE_API_TOKEN is not set")
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def run(self, inputs: Dict[str, Any], timeout_s: float = 1800) -> Any:
        if ":" in self.model:  # owner/name:version -> generic predictions endpoint
            slug, version = self.model.split(":", 1)
            body = {"version": version, "input": inputs}
            url = f"{API}/predictions"
        else:
            body = {"input": inputs}
            url = f"{API}/models/{self.model}/predictions"
        pred = request_json("POST", url, headers={**self.headers, "Prefer": "wait=60"}, body=body)
        get_url = pred.get("urls", {}).get("get")
        started = time.time()
        while pred.get("status") not in ("succeeded", "failed", "canceled"):
            if time.time() - started > timeout_s:
                raise ProviderError(f"replicate prediction timed out: {pred.get('id')}")
            time.sleep(5)
            pred = request_json("GET", get_url, headers=self.headers)
        if pred["status"] != "succeeded":
            raise ProviderError(f"replicate prediction {pred['status']}: {pred.get('error')}")
        return pred["output"]

    @staticmethod
    def first_url(output: Any) -> str:
        if isinstance(output, str):
            return output
        if isinstance(output, list) and output:
            return _Replicate.first_url(output[0])
        if isinstance(output, dict):
            for key in ("video", "audio", "image", "url", "output"):
                if key in output:
                    return _Replicate.first_url(output[key])
        raise ProviderError(f"cannot find a file URL in replicate output: {str(output)[:200]}")


def _data_uri(path: Path) -> str:
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


class ReplicateImage(_Replicate):
    def generate(self, prompt: str, out_path: Path, *, width: int, height: int,
                 seed: int = 0, references: Optional[List[Path]] = None) -> Path:
        inputs: Dict[str, Any] = {
            "prompt": prompt, "aspect_ratio": _aspect(width, height), "output_format": "png",
        }
        if seed:
            inputs["seed"] = seed
        output = self.run(inputs)
        return download(self.first_url(output), out_path)


class ReplicateVideo(_Replicate):
    def generate(self, prompt: str, keyframe: Path, out_path: Path, *, duration_s: float,
                 width: int, height: int, fps: int, seed: int = 0) -> Path:
        image = _data_uri(keyframe)
        # Different video models name the conditioning image differently; send both.
        inputs: Dict[str, Any] = {
            "prompt": prompt, "image": image, "first_frame_image": image,
            "duration": max(1, int(round(duration_s))), "aspect_ratio": _aspect(width, height),
        }
        if seed:
            inputs["seed"] = seed
        output = self.run(inputs)
        return download(self.first_url(output), out_path)


class ReplicateMusic(_Replicate):
    def compose(self, prompt: str, out_path: Path, *, duration_s: float, seed: int = 0) -> Path:
        inputs: Dict[str, Any] = {
            "prompt": prompt, "duration": max(1, int(round(duration_s))),
            "output_format": "wav", "model_version": "stereo-large",
        }
        if seed:
            inputs["seed"] = seed
        output = self.run(inputs)
        raw = out_path.with_suffix(".download")
        download(self.first_url(output), raw)
        from ..media import to_wav
        to_wav(raw, out_path)
        raw.unlink(missing_ok=True)
        return out_path


def _aspect(width: int, height: int) -> str:
    ratio = width / height
    table = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, "4:3": 4 / 3, "3:4": 3 / 4, "21:9": 21 / 9}
    return min(table, key=lambda k: abs(table[k] - ratio))
