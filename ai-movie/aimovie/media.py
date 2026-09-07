"""ffmpeg and WAV helpers. All audio in the pipeline is 48 kHz stereo 16-bit WAV until
the final encode, so durations can be read with the stdlib ``wave`` module (no ffprobe)."""
from __future__ import annotations

import math
import struct
import subprocess
import wave
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

SAMPLE_RATE = 48000


def ffmpeg_exe() -> str:
    import shutil
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def run(args: Sequence[str], *, quiet: bool = True) -> None:
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", *args]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-15:])
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {' '.join(cmd)}\n{tail}")


# ---- WAV --------------------------------------------------------------------
def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def write_wav(path: Path, duration_s: float, sample: Callable[[float], float],
              *, rate: int = SAMPLE_RATE) -> Path:
    """Synthesize a stereo WAV from a function t -> amplitude in [-1, 1]."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(duration_s * rate)
    frames = bytearray()
    for i in range(n):
        v = max(-1.0, min(1.0, sample(i / rate)))
        s = struct.pack("<h", int(v * 32767))
        frames += s + s
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


def to_wav(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    run(["-i", str(src), "-ac", "2", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)])
    return dst


# ---- video ------------------------------------------------------------------
def _video_codec() -> List[str]:
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]


def _audio_codec() -> List[str]:
    return ["-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2"]


def image_to_clip(image: Path, out: Path, *, duration_s: float, width: int, height: int,
                  fps: int, zoom: float = 1.12, pan: str = "in") -> Path:
    """Ken Burns a still into a silent clip: 'in' zooms in, 'out' zooms out, 'static' holds."""
    out.parent.mkdir(parents=True, exist_ok=True)
    frames = max(1, int(round(duration_s * fps)))
    if pan == "static" or zoom <= 1.0:
        vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    else:
        step = (zoom - 1.0) / frames
        if pan == "out":
            z = f"if(eq(on,1),{zoom},max(zoom-{step:.6f},1.0))"
        else:
            z = f"min(zoom+{step:.6f},{zoom})"
        # Upscale first so the zoom does not pixelate, then let zoompan produce the frames.
        vf = (f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
              f"crop={width * 2}:{height * 2},"
              f"zoompan=z='{z}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":s={width}x{height}:fps={fps}")
    run(["-loop", "1", "-framerate", str(fps), "-i", str(image), "-vf", vf,
         "-t", f"{duration_s:.3f}", "-r", str(fps), "-an", *_video_codec(), str(out)])
    return out


def conform_shot(video: Path, out: Path, *, duration_s: float, width: int, height: int, fps: int,
                 audio: Iterable[Tuple[Path, float, float]] = ()) -> Path:
    """Normalize one shot: exact duration (trim or freeze last frame), size, fps, and a
    mixed audio track built from (wav, offset_seconds, gain) tuples. Every conformed shot
    has identical stream parameters, so scenes can be concatenated without re-encoding."""
    out.parent.mkdir(parents=True, exist_ok=True)
    audio = list(audio)
    args: List[str] = ["-i", str(video)]
    for wav, _, _ in audio:
        args += ["-i", str(wav)]
    pad_ms = int(duration_s * 1000) + 1000
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
          f"fps={fps},tpad=stop_mode=clone:stop_duration={pad_ms / 1000:.3f},"
          f"trim=duration={duration_s:.3f},setpts=PTS-STARTPTS,format=yuv420p")
    fc = [f"[0:v]{vf}[v]"]
    if audio:
        labels = []
        for i, (_, offset, gain) in enumerate(audio, start=1):
            delay = int(max(0.0, offset) * 1000)
            fc.append(f"[{i}:a]adelay={delay}|{delay},volume={gain:.3f}[a{i}]")
            labels.append(f"[a{i}]")
        fc.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,"
                  f"apad=whole_dur={duration_s:.3f},atrim=duration={duration_s:.3f}[a]")
        args += ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]"]
    else:
        args += ["-f", "lavfi", "-t", f"{duration_s:.3f}",
                 "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo",
                 "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "1:a"]
    args += ["-t", f"{duration_s:.3f}", "-r", str(fps), "-fps_mode", "cfr",
             *_video_codec(), *_audio_codec(), str(out)]
    run(args)
    return out


def concat(clips: Sequence[Path], out: Path) -> Path:
    """Stream-copy concatenation of clips that share encoding parameters."""
    out.parent.mkdir(parents=True, exist_ok=True)
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{Path(c).resolve()}'\n" for c in clips))
    run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
         "-movflags", "+faststart", str(out)])
    listing.unlink(missing_ok=True)
    return out


def mix_music(video: Path, music: Path, out: Path, *, gain: float = 0.22, fade_s: float = 2.0,
              duration_s: Optional[float] = None) -> Path:
    """Lay a music cue under an already-mixed dialogue track, faded in and out."""
    out.parent.mkdir(parents=True, exist_ok=True)
    fade_out = ""
    if duration_s:
        fade_out = f",afade=t=out:st={max(0.0, duration_s - fade_s):.3f}:d={fade_s:.3f}"
    fc = (f"[1:a]volume={gain:.3f},afade=t=in:st=0:d={fade_s:.3f}{fade_out}[m];"
          f"[0:a][m]amix=inputs=2:normalize=0:duration=first[a]")
    run(["-i", str(video), "-i", str(music), "-filter_complex", fc,
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", *_audio_codec(), str(out)])
    return out


def mux_subtitles(video: Path, srt: Path, out: Path, language: str = "eng") -> Path:
    run(["-i", str(video), "-i", str(srt), "-map", "0", "-map", "1", "-c", "copy",
         "-c:s", "mov_text", f"-metadata:s:s:0", f"language={language}",
         "-movflags", "+faststart", str(out)])
    return out


def srt_timestamp(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def db(x: float) -> float:
    return 10 ** (x / 20)


__all__ = [n for n in dir() if not n.startswith("_")]
