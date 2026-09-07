"""Filesystem layout, resumable state and the cost ledger for one production."""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .config import Config
from .schemas import Bible, MusicCue, Outline, ShotList

STAGE_DIRS = {
    "develop": "01_development",
    "breakdown": "02_breakdown",
    "storyboard": "03_storyboard",
    "shoot": "04_footage",
    "voice": "05_voice",
    "score": "06_score",
    "assemble": "07_edit",
}


@dataclass
class Ledger:
    """Append-only record of every generative call: what, how long, estimated cost."""
    path: Path
    entries: List[Dict[str, Any]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @classmethod
    def load(cls, path: Path) -> "Ledger":
        ledger = cls(path=path)
        if path.exists():
            ledger.entries = json.loads(path.read_text())
        return ledger

    def record(self, stage: str, provider: str, item: str, seconds: float, cost: float, **extra):
        entry = {
            "ts": time.time(),
            "stage": stage,
            "provider": provider,
            "item": item,
            "seconds": round(seconds, 2),
            "cost_usd": round(cost, 4),
            **extra,
        }
        with self._lock:
            self.entries.append(entry)
            self.path.write_text(json.dumps(self.entries, indent=1))

    def total_cost(self) -> float:
        return sum(e.get("cost_usd", 0.0) for e in self.entries)

    def by_stage(self) -> Dict[str, Dict[str, float]]:
        out: Dict[str, Dict[str, float]] = {}
        for e in self.entries:
            s = out.setdefault(e["stage"], {"calls": 0, "seconds": 0.0, "cost_usd": 0.0})
            s["calls"] += 1
            s["seconds"] += e.get("seconds", 0.0)
            s["cost_usd"] += e.get("cost_usd", 0.0)
        return out


class Project:
    def __init__(self, config: Config):
        self.config = config
        self.root = config.project_dir
        for d in STAGE_DIRS.values():
            (self.root / d).mkdir(parents=True, exist_ok=True)
        (self.root / "cache").mkdir(exist_ok=True)
        self.ledger = Ledger.load(self.root / "ledger.json")

    # ---- paths -------------------------------------------------------------
    def stage_dir(self, stage: str) -> Path:
        return self.root / STAGE_DIRS[stage]

    @property
    def bible_path(self) -> Path:
        return self.stage_dir("develop") / "bible.json"

    @property
    def bible_md_path(self) -> Path:
        return self.stage_dir("develop") / "bible.md"

    @property
    def outline_path(self) -> Path:
        return self.stage_dir("develop") / "outline.json"

    @property
    def screenplay_dir(self) -> Path:
        d = self.stage_dir("develop") / "screenplay"
        d.mkdir(exist_ok=True)
        return d

    def scene_path(self, number: int) -> Path:
        return self.screenplay_dir / f"scene_{number:02d}.md"

    @property
    def screenplay_path(self) -> Path:
        return self.stage_dir("develop") / "screenplay.md"

    @property
    def shots_path(self) -> Path:
        return self.stage_dir("breakdown") / "shots.json"

    @property
    def cues_path(self) -> Path:
        return self.stage_dir("score") / "cues.json"

    @property
    def final_path(self) -> Path:
        return self.stage_dir("assemble") / f"{self.config.slug}.mp4"

    def rel(self, path: Path) -> str:
        return str(Path(path).resolve().relative_to(self.root))

    def abs(self, rel: str) -> Path:
        return self.root / rel

    # ---- documents ---------------------------------------------------------
    def load_bible(self) -> Bible:
        return Bible.model_validate_json(self.bible_path.read_text())

    def save_bible(self, bible: Bible):
        self.bible_path.write_text(bible.model_dump_json(indent=2))
        self.bible_md_path.write_text(render_bible_md(bible))

    def load_outline(self) -> Outline:
        return Outline.model_validate_json(self.outline_path.read_text())

    def save_outline(self, outline: Outline):
        self.outline_path.write_text(outline.model_dump_json(indent=2))

    def load_scene(self, number: int) -> str:
        return self.scene_path(number).read_text()

    def load_shots(self) -> ShotList:
        return ShotList.model_validate_json(self.shots_path.read_text())

    def save_shots(self, shots: ShotList):
        self.shots_path.write_text(shots.model_dump_json(indent=2))

    def load_cues(self) -> List[MusicCue]:
        data = json.loads(self.cues_path.read_text())
        return [MusicCue.model_validate(c) for c in data]

    def save_cues(self, cues: Iterable[MusicCue]):
        self.cues_path.write_text(json.dumps([c.model_dump() for c in cues], indent=2))

    # ---- status ------------------------------------------------------------
    def status(self) -> Dict[str, Any]:
        st: Dict[str, Any] = {"title": self.config.title, "root": str(self.root)}
        st["bible"] = self.bible_path.exists()
        st["outline"] = self.outline_path.exists()
        scenes = sorted(self.screenplay_dir.glob("scene_*.md"))
        st["scenes_written"] = len(scenes)
        if self.shots_path.exists():
            shots = self.load_shots()
            st["shots"] = len(shots.shots)
            st["keyframes"] = sum(1 for s in shots.shots if s.keyframe and self.abs(s.keyframe).exists())
            st["clips"] = sum(1 for s in shots.shots if s.clip and self.abs(s.clip).exists())
            lines = [l for s in shots.shots for l in s.dialogue]
            st["dialogue_lines"] = len(lines)
            st["voiced_lines"] = sum(1 for l in lines if l.audio and self.abs(l.audio).exists())
        if self.cues_path.exists():
            cues = self.load_cues()
            st["music_cues"] = len(cues)
            st["scored_cues"] = sum(1 for c in cues if c.audio and self.abs(c.audio).exists())
        st["final"] = str(self.final_path) if self.final_path.exists() else None
        st["spend_usd"] = round(self.ledger.total_cost(), 2)
        return st


def render_bible_md(b: Bible) -> str:
    lines = [f"# {b.title}", "", f"**Logline.** {b.logline}", "", f"**Genre.** {b.genre}  ",
             f"**Tone.** {b.tone}  ", f"**Theme.** {b.theme}", "", "## World", "", b.world, "",
             "## Visual style", "", b.visual_style, ""]
    if b.music_style:
        lines += ["## Music", "", b.music_style, ""]
    lines += ["## Characters", ""]
    for c in b.characters:
        lines += [f"### {c.name} ({c.role}{', ' + c.age if c.age else ''})", "", c.description, ""]
        if c.arc:
            lines += [f"*Arc:* {c.arc}", ""]
        lines += [f"*Look:* {c.visual_prompt}", ""]
        if c.voice:
            lines += [f"*Voice:* {c.voice}", ""]
    return "\n".join(lines)


def parse_scene_range(spec: Optional[str], available: List[int]) -> List[int]:
    """'1-3,7' -> [1,2,3,7]; None -> everything available."""
    if not spec:
        return list(available)
    wanted = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            wanted.update(range(int(a), int(b) + 1))
        elif part:
            wanted.add(int(part))
    return [n for n in available if n in wanted]
