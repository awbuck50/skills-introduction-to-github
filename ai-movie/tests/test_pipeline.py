"""End-to-end and unit tests. Everything runs offline with the mock providers."""
from __future__ import annotations

import json
import shutil
import wave
from pathlib import Path

import pytest
import yaml

from aimovie.cli import main
from aimovie.config import load_config
from aimovie.project import Project, parse_scene_range
from aimovie.schemas import DialogueLine, Shot, ShotList, bible_schema, outline_schema, shots_schema
from aimovie.stages._common import effective_duration, line_offsets

ROOT = Path(__file__).resolve().parents[1]
AFTERLIGHT = ROOT / "productions" / "afterlight"


def write_config(tmp_path: Path, **overrides) -> Path:
    cfg = {
        "title": "Test Reel",
        "logline": "A tiny film that proves the pipeline works.",
        "format": "short",
        "target_runtime_minutes": 3,
        "resolution": [320, 180],
        "fps": 12,
        "workers": 2,
        "providers": {"text": "mock", "image": "mock", "video": "mock", "voice": "mock", "music": "mock"},
    }
    cfg.update(overrides)
    path = tmp_path / "movie.yaml"
    path.write_text(yaml.safe_dump(cfg))
    return path


def test_full_pipeline_mock(tmp_path: Path):
    cfg_path = write_config(tmp_path)
    assert main(["-p", str(cfg_path), "run"]) == 0
    project = Project(load_config(cfg_path))
    status = project.status()

    assert status["bible"] and status["outline"]
    assert status["scenes_written"] >= 3
    assert status["shots"] > 0 and status["clips"] == status["shots"] == status["keyframes"]
    assert status["voiced_lines"] == status["dialogue_lines"] > 0
    assert status["scored_cues"] == status["music_cues"] == status["scenes_written"]

    final = project.final_path
    assert final.exists() and final.stat().st_size > 10_000
    edl = json.loads((project.stage_dir("assemble") / "edl.json").read_text())
    assert edl[0]["type"] == "title" and edl[-1]["type"] == "credits"
    assert (project.stage_dir("assemble") / "subtitles.srt").read_text().count("-->") == status["dialogue_lines"]
    assert project.ledger.total_cost() == 0.0  # mock providers are free
    assert len(project.ledger.entries) > 0


def test_pipeline_is_resumable(tmp_path: Path):
    cfg_path = write_config(tmp_path)
    assert main(["-p", str(cfg_path), "run", "--to", "breakdown"]) == 0
    project = Project(load_config(cfg_path))
    shots_before = project.shots_path.read_text()
    calls_before = len(project.ledger.entries)

    # Running the same stages again must not regenerate anything.
    assert main(["-p", str(cfg_path), "run", "--to", "breakdown"]) == 0
    project = Project(load_config(cfg_path))
    assert project.shots_path.read_text() == shots_before
    assert len(project.ledger.entries) == calls_before

    # --limit produces exactly that many keyframes and leaves the rest for later.
    assert main(["-p", str(cfg_path), "storyboard", "--limit", "2"]) == 0
    project = Project(load_config(cfg_path))
    assert project.status()["keyframes"] == 2 + 0  # character reference sheets are not shots


def test_scene_selection(tmp_path: Path):
    cfg_path = write_config(tmp_path)
    assert main(["-p", str(cfg_path), "run", "--to", "voice", "--scenes", "1"]) == 0
    project = Project(load_config(cfg_path))
    shots = project.load_shots()
    assert shots.scenes() == [1]
    assert all(s.clip for s in shots.shots)


def test_afterlight_seed_is_valid():
    """The shipped production must load, and its development docs must validate."""
    cfg = load_config(AFTERLIGHT / "movie.yaml")
    assert cfg.format == "feature" and cfg.slug == "afterlight"
    project = Project(cfg)
    bible = project.load_bible()
    outline = project.load_outline()
    names = {c.name for c in bible.characters}
    assert {"Mara", "Tolliver", "Ivo", "Sunniva", "Ashdown"} <= names
    assert len(outline.scenes) >= 24 and 80 <= outline.total_minutes() <= 110
    assert [s.number for s in outline.scenes] == list(range(1, len(outline.scenes) + 1))
    for scene in outline.scenes:
        assert set(scene.characters) <= names, scene.slugline
        assert scene.location_prompt
    for n in (1, 2, 3):
        text = project.load_scene(n)
        assert text.startswith(f"## SCENE {n} - ")
        assert "TOLLIVER" in text and "Mara" in text  # Mara signs; Tolliver speaks


def test_afterlight_preview_breakdown(tmp_path: Path):
    """The mock breakdown must parse the hand-written scenes into shots with dialogue."""
    work = tmp_path / "afterlight"
    shutil.copytree(AFTERLIGHT, work, ignore=shutil.ignore_patterns("0[2-7]_*", "ledger.json", "cache"))
    assert main(["-p", str(work / "movie.preview.yaml"), "breakdown", "--scenes", "1-3"]) == 0
    shots = Project(load_config(work / "movie.preview.yaml")).load_shots()
    assert shots.scenes() == [1, 2, 3]
    lines = [l for s in shots.shots for l in s.dialogue]
    assert any(l.character == "Tolliver" for l in lines)
    assert all(s.duration_s >= 2 for s in shots.shots)


def test_structured_output_schemas_are_strict():
    for schema in (bible_schema(), outline_schema(), shots_schema()):
        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "object" and "properties" in node:
                    assert node["additionalProperties"] is False
                    assert set(node["required"]) == set(node["properties"])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(schema)
    line = shots_schema()["$defs"]["DialogueLine"]["properties"]
    assert "audio" not in line and "duration_s" not in line
    shot = shots_schema()["$defs"]["Shot"]["properties"]
    assert "keyframe" not in shot and "clip" not in shot and "duration_s" in shot


def test_duration_logic():
    from aimovie.config import Config
    cfg = Config(title="t", logline="l", min_shot_seconds=2, max_shot_seconds=8)
    shot = Shot(id="s01_sh01", scene=1, index=1, shot_type="wide", description="d",
                image_prompt="i", motion_prompt="m", duration_s=3.0,
                dialogue=[DialogueLine(character="A", text="one two three", duration_s=1.5),
                          DialogueLine(character="B", text="four", duration_s=4.0)])
    # 0.5 lead-in + 1.5 + 0.3 gap + 4.0 + 0.6 tail = 6.9 > planned 3.0
    assert effective_duration(shot, cfg) == pytest.approx(6.9)
    assert line_offsets(shot) == pytest.approx([0.5, 2.3])
    silent = Shot(id="s01_sh02", scene=1, index=2, shot_type="wide", description="d",
                  image_prompt="i", motion_prompt="m", duration_s=1.0)
    assert effective_duration(silent, cfg) == 2.0  # clamped to the minimum


def test_parse_scene_range():
    assert parse_scene_range(None, [1, 2, 3]) == [1, 2, 3]
    assert parse_scene_range("1-2,5", [1, 2, 3, 4, 5]) == [1, 2, 5]
    assert parse_scene_range("9", [1, 2]) == []


def test_mock_voice_is_real_audio(tmp_path: Path):
    from aimovie.providers.mock import MockVoice
    out = MockVoice().speak("hello there, how far now", tmp_path / "v.wav")
    with wave.open(str(out)) as w:
        assert w.getframerate() == 48000 and w.getnchannels() == 2
        assert w.getnframes() / 48000 == pytest.approx(0.35 + 5 * 0.36, abs=0.01)
