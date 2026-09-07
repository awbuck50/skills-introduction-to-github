"""Offline providers. They produce real files with the right shapes so the whole
pipeline (including the edit) can run end-to-end with no API keys. Use them to
dry-run a production, estimate timings, and test the assembly before spending money."""
from __future__ import annotations

import hashlib
import math
import random
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont

from .. import media


def _hash(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode()).hexdigest()[:8], 16)


# ---- text -------------------------------------------------------------------
class MockText:
    name = "mock:text"

    def __init__(self, seed: int = 0):
        self.seed = seed
        self.last_usage = {"input_tokens": 0, "output_tokens": 0}

    def complete(self, system: str, prompt: str, *, max_tokens: int = 16000) -> str:
        number = _find(r"Scene number:\s*(\d+)", prompt, "1")
        slug = _find(r"Slugline:\s*(.+)", prompt, "INT. SOMEWHERE - DAY")
        chars = [c.strip() for c in _find(r"Characters:\s*(.+)", prompt, "ALEX").split(",") if c.strip()]
        summary = _find(r"Summary:\s*(.+)", prompt, "Something happens.")
        rng = random.Random(self.seed + int(number))
        lines = [f"## SCENE {int(number)} - {slug}", "", summary, ""]
        beats = ["The wind picks up.", "A long silence.", "Light shifts across the room.",
                 "Somewhere, a machine hums.", "Nobody moves."]
        for i in range(3):
            lines += [rng.choice(beats), ""]
            speaker = chars[i % len(chars)] if chars else "ALEX"
            lines += [speaker.upper(), f"{_mock_line(rng, i, summary)}", ""]
        lines += ["They look at each other. Cut.", ""]
        return "\n".join(lines)

    def complete_json(self, system: str, prompt: str, schema: Dict[str, Any],
                      *, max_tokens: int = 16000) -> Dict[str, Any]:
        props = schema.get("properties", {})
        if "characters" in props:
            return self._bible(prompt)
        if "scenes" in props:
            return self._outline(prompt)
        if "shots" in props:
            return self._shots(prompt)
        raise ValueError("mock text model does not know this schema")

    def _bible(self, prompt: str) -> Dict[str, Any]:
        title = _find(r"Title:\s*(.+)", prompt, "Untitled")
        logline = _find(r"Logline:\s*(.+)", prompt, "A story.")
        return {
            "title": title, "logline": logline, "genre": "drama", "tone": "quiet, hopeful",
            "theme": "what we owe the people who come after us",
            "world": "A coastline at the edge of a long winter.",
            "visual_style": "anamorphic 35mm, cold blues against tungsten interiors",
            "music_style": "sparse piano, cello, low synth drones",
            "characters": [
                {"name": "Mara", "role": "protagonist", "age": "34",
                 "description": "A lighthouse engineer who fixes things because talking is harder.",
                 "arc": "Learns that asking for help is not failure.",
                 "visual_prompt": "woman in her 30s, cropped dark hair, weathered orange work parka, "
                                  "pale scar across left eyebrow, grey eyes",
                 "voice": "low, dry, unhurried"},
                {"name": "Tolliver", "role": "ally", "age": "unknown",
                 "description": "A salvaged weather-buoy AI with a cracked speaker and boundless curiosity.",
                 "arc": "Chooses a person over its mission.",
                 "visual_prompt": "rusted yellow spherical buoy with a single blue lens, "
                                  "trailing cables, mounted on a sled",
                 "voice": "warm, slightly synthetic, curious, fast"},
            ],
        }

    def _outline(self, prompt: str) -> Dict[str, Any]:
        n = int(_find(r"Number of scenes:\s*(\d+)", prompt, "6"))
        minutes = float(_find(r"Target runtime minutes:\s*([\d.]+)", prompt, "12"))
        per = round(minutes / n, 2)
        places = ["INT. LIGHTHOUSE LAMP ROOM - NIGHT", "EXT. FROZEN SHORE - DAWN",
                  "EXT. ICE FIELD - DAY", "INT. ABANDONED RELAY STATION - NIGHT",
                  "EXT. MIRROR ARRAY BASE - DUSK", "EXT. ORBITAL MIRROR CONTROL - NIGHT"]
        scenes = []
        for i in range(n):
            scenes.append({
                "number": i + 1, "slugline": places[i % len(places)],
                "act": 1 if i < n / 4 else (3 if i >= 3 * n / 4 else 2),
                "summary": f"Beat {i + 1}: Mara and Tolliver push further toward the mirror.",
                "purpose": "advance the journey and test the partnership",
                "characters": ["Mara", "Tolliver"], "mood": ["cold", "tense", "wondrous"][i % 3],
                "location_prompt": "vast ice under a dim brown sky, distant steel towers",
                "target_minutes": per,
            })
        return {"scenes": scenes}

    def _shots(self, prompt: str) -> Dict[str, Any]:
        scene = int(_find(r"Scene number:\s*(\d+)", prompt, "1"))
        max_s = float(_find(r"Maximum shot seconds:\s*([\d.]+)", prompt, "8"))
        text = prompt.split("=== SCREENPLAY ===", 1)[-1]
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
        shots: List[Dict[str, Any]] = []
        types = ["wide", "medium", "close-up", "over-the-shoulder", "insert"]
        cameras = ["static", "slow push-in", "handheld drift", "slow pan left", "static"]
        pending_dialogue: List[Dict[str, str]] = []
        for block in blocks:
            if block.startswith("#"):
                continue
            lines = block.splitlines()
            if len(lines) >= 2 and re.fullmatch(r"[A-Z][A-Z0-9 .'\-]+", lines[0].strip()):
                pending_dialogue.append({"character": lines[0].strip().title(),
                                         "text": " ".join(l.strip() for l in lines[1:]),
                                         "emotion": "neutral"})
                continue
            i = len(shots)
            shots.append({
                "id": f"s{scene:02d}_sh{i + 1:02d}", "scene": scene, "index": i + 1,
                "shot_type": types[i % len(types)], "camera": cameras[i % len(cameras)],
                "description": block.replace("\n", " "),
                "image_prompt": f"{block.replace(chr(10), ' ')}, cinematic still, anamorphic, cold light",
                "motion_prompt": f"{cameras[i % len(cameras)]}, subtle natural motion, cinematic",
                "duration_s": min(max_s, 4.0 + (i % 3)),
                "dialogue": pending_dialogue, "sfx": "wind, distant ice cracking",
            })
            pending_dialogue = []
        if pending_dialogue:
            if shots:
                shots[-1]["dialogue"].extend(pending_dialogue)
            else:
                shots.append({"id": f"s{scene:02d}_sh01", "scene": scene, "index": 1,
                              "shot_type": "medium", "camera": "static", "description": "Two figures talk.",
                              "image_prompt": "two figures talking, cinematic", "motion_prompt": "static",
                              "duration_s": 5.0, "dialogue": pending_dialogue, "sfx": ""})
        return {"shots": shots}


def _find(pattern: str, text: str, default: str) -> str:
    m = re.search(pattern, text)
    return m.group(1).strip() if m else default


def _mock_line(rng: random.Random, i: int, summary: str) -> str:
    stock = ["We keep going.", "How far now?", "Far enough that turning back costs the same.",
             "I can hear it. The mirror. It's still up there.", "Then we make it hear us.",
             "You don't have to do this alone.", "I know. I'd just rather."]
    return stock[(i + _hash(summary)) % len(stock)]


# ---- image ------------------------------------------------------------------
class MockImage:
    name = "mock:image"

    def generate(self, prompt: str, out_path: Path, *, width: int, height: int,
                 seed: int = 0, references: Optional[List[Path]] = None) -> Path:
        h = _hash(prompt, str(seed))
        hue = (h % 360) / 360.0
        top = _hsv(hue, 0.55, 0.35)
        bottom = _hsv((hue + 0.08) % 1.0, 0.5, 0.12)
        img = Image.new("RGB", (width, height))
        px = img.load()
        for y in range(height):
            t = y / max(1, height - 1)
            row = tuple(int(top[c] * (1 - t) + bottom[c] * t) for c in range(3))
            for x in range(width):
                px[x, y] = row
        draw = ImageDraw.Draw(img)
        rng = random.Random(h)
        for _ in range(12):  # a few "set pieces" so frames are distinguishable
            x0, y0 = rng.randint(0, width), rng.randint(height // 3, height)
            w, hh = rng.randint(width // 20, width // 5), rng.randint(height // 12, height // 3)
            shade = tuple(max(0, c - rng.randint(20, 60)) for c in bottom)
            draw.rectangle([x0, y0 - hh, x0 + w, y0], fill=shade)
        _text(draw, prompt, width, height)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, "PNG")
        return out_path


def _hsv(h: float, s: float, v: float):
    import colorsys
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (int(r * 255), int(g * 255), int(b * 255))


def _text(draw: ImageDraw.ImageDraw, text: str, width: int, height: int):
    font = _font(max(12, height // 30))
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) > width * 0.86 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
        if len(lines) >= 6:
            break
    if cur and len(lines) < 6:
        lines.append(cur)
    y = height * 0.07
    for line in lines:
        draw.text((width * 0.07, y), line, fill=(235, 235, 225), font=font)
        y += font.size * 1.35


def _font(size: int):
    from ..cards import load_font
    return load_font(size)


# ---- video ------------------------------------------------------------------
class MockVideo:
    name = "mock:video"

    def generate(self, prompt: str, keyframe: Path, out_path: Path, *, duration_s: float,
                 width: int, height: int, fps: int, seed: int = 0) -> Path:
        pan = "out" if "pull" in prompt.lower() or "out" in prompt.lower() else "in"
        if "static" in prompt.lower():
            pan = "static"
        return media.image_to_clip(keyframe, out_path, duration_s=duration_s, width=width,
                                   height=height, fps=fps, zoom=1.10, pan=pan)


# ---- voice ------------------------------------------------------------------
class MockVoice:
    """Speech-shaped noise: one short burst per word so timing matches real dialogue."""
    name = "mock:voice"

    def speak(self, text: str, out_path: Path, *, voice: str = "", direction: str = "") -> Path:
        words = max(1, len(text.split()))
        duration = 0.35 + words * 0.36
        base = 110 + (_hash(voice or "default") % 120)
        rng = random.Random(_hash(text))
        pitches = [base * (1 + rng.uniform(-0.15, 0.15)) for _ in range(words)]

        def sample(t: float) -> float:
            idx = min(words - 1, int(t / 0.36))
            phase = (t % 0.36) / 0.36
            env = math.sin(math.pi * phase) ** 2 if phase < 0.8 else 0.0
            f = pitches[idx]
            return 0.28 * env * (math.sin(2 * math.pi * f * t) + 0.4 * math.sin(2 * math.pi * f * 2.02 * t))

        return media.write_wav(out_path, duration, sample)


# ---- music ------------------------------------------------------------------
class MockMusic:
    """A slow synth drone rendered by ffmpeg's expression evaluator (fast at any length)."""
    name = "mock:music"

    def compose(self, prompt: str, out_path: Path, *, duration_s: float, seed: int = 0) -> Path:
        rng = random.Random(_hash(prompt, str(seed)))
        root = rng.choice([55.0, 61.7, 65.4, 73.4])
        chord = [root, root * 1.5, root * 2, root * 2.4]
        lfo = rng.uniform(0.05, 0.12)
        voices = "+".join(f"sin(2*PI*{f:.2f}*t)/{i + 1}" for i, f in enumerate(chord))
        expr = f"0.12*(0.5+0.5*sin(2*PI*{lfo:.3f}*t))*({voices})"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        media.run(["-f", "lavfi", "-i", f"aevalsrc={expr}|{expr}:s={media.SAMPLE_RATE}:d={duration_s:.3f}",
                   "-c:a", "pcm_s16le", str(out_path)])
        return out_path
