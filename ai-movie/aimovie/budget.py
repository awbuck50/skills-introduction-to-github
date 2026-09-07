"""Pre-flight estimate of API spend and wall-clock time for a production."""
from __future__ import annotations

from typing import Any, Dict

from .project import Project
from .stages._common import effective_duration, is_mock

# Typical generation latencies per item (seconds), used only for the time estimate.
LATENCY = {"image": 15, "video": 120, "voice": 4, "music": 60, "text_scene": 90}


def estimate(project: Project) -> Dict[str, Any]:
    cfg = project.config
    price = cfg.pricing
    minutes = cfg.target_runtime_minutes

    if project.shots_path.exists():
        shots = project.load_shots()
        n_shots = len(shots.shots)
        video_seconds = sum(min(effective_duration(s, cfg), cfg.max_shot_seconds) for s in shots.shots)
        lines = [l for s in shots.shots for l in s.dialogue]
        n_lines, chars = len(lines), sum(len(l.text) for l in lines)
        n_scenes = len(shots.scenes())
        basis = "shot list on disk"
    else:
        avg_shot = (cfg.min_shot_seconds + cfg.max_shot_seconds) / 2
        n_shots = int(minutes * 60 / avg_shot)
        video_seconds = n_shots * avg_shot
        n_lines = int(n_shots * 0.7)
        chars = n_lines * 60
        n_scenes = max(3, int(round(minutes / (3.5 if cfg.format == "feature" else 1.5))))
        basis = "target runtime (no shot list yet)"

    text_tokens_in = n_scenes * 2 * 12_000 + 30_000
    text_tokens_out = n_scenes * 2 * 4_000 + 8_000
    costs = {
        "text": (text_tokens_in * price.text_input_per_mtok + text_tokens_out * price.text_output_per_mtok) / 1e6,
        "image": (n_shots + 8) * price.image_per_call,
        "video": video_seconds * price.video_per_second,
        "voice": chars / 1000 * price.voice_per_1k_chars,
        "music": minutes * price.music_per_minute,
    }
    providers = {"text": cfg.providers.text, "image": cfg.providers.image, "video": cfg.providers.video,
                 "voice": cfg.providers.voice, "music": cfg.providers.music}
    for k, v in providers.items():
        if v == "mock":
            costs[k] = 0.0
    hours = (n_scenes * 2 * LATENCY["text_scene"] + n_shots * (LATENCY["image"] + LATENCY["video"])
             + n_lines * LATENCY["voice"] + n_scenes * LATENCY["music"]) / cfg.workers / 3600
    return {
        "basis": basis, "scenes": n_scenes, "shots": n_shots, "footage_seconds": round(video_seconds),
        "dialogue_lines": n_lines, "providers": providers,
        "estimated_cost_usd": {k: round(v, 2) for k, v in costs.items()},
        "estimated_total_usd": round(sum(costs.values()), 2),
        "estimated_generation_hours": round(hours, 1),
        "spent_so_far_usd": round(project.ledger.total_cost(), 2),
        "note": "Unit prices come from movie.yaml -> pricing; adjust to your vendors' current rates.",
    }
