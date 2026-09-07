# aimovie: a full-length movie from a logline

`aimovie` is a production pipeline, not a demo. Give it a title and a logline and it
writes the story bible, outlines and scripts every scene, breaks the script into shots,
generates a keyframe and a video clip for each shot, voices every line of dialogue,
scores every scene, and cuts the whole thing together with a title card, credits and
subtitles into one MP4.

It ships with **AFTERLIGHT**, an original 27-scene, ~90-minute science-fiction feature
whose bible, outline and first three scenes are already written, and with offline mock
providers so the entire pipeline runs end to end with **no API keys** in under a minute.

```
logline ──develop──▶ bible + outline + screenplay
                 ──breakdown──▶ shot list (image / motion / dialogue per shot)
                 ──storyboard─▶ one keyframe image per shot
                 ──shoot──────▶ one video clip per shot (image-to-video)
                 ──voice──────▶ speech for every dialogue line
                 ──score──────▶ one music cue per scene
                 ──assemble───▶ title ▸ scenes ▸ credits, subtitles, final MP4
```

## Quick start (no keys, ~1 minute)

```bash
cd ai-movie
pip install -r requirements.txt
python -m aimovie -p productions/afterlight/movie.preview.yaml run --scenes 1-3
python -m aimovie -p productions/afterlight/movie.preview.yaml status
```

You get `productions/afterlight/07_edit/afterlight.mp4`: the three written scenes, cut
from placeholder frames, synthetic voices and a synth drone, with a title card, credits
and a subtitle track. Drop `--scenes 1-3` and the mock writer fills in the remaining 24
scenes too. Everything is a stand-in for real generated media, but the timing, the
edit, the subtitles and the file layout are exactly what the real run produces.

## The real thing

Set the keys for the providers you want, then estimate before you spend:

```bash
export ANTHROPIC_API_KEY=...     # story, screenplay, shot lists (Claude)
export OPENAI_API_KEY=...        # keyframes (gpt-image-1)
export REPLICATE_API_TOKEN=...   # video clips and music (any Replicate model)
export ELEVENLABS_API_KEY=...    # dialogue

python -m aimovie -p productions/afterlight/movie.yaml budget
python -m aimovie -p productions/afterlight/movie.yaml run
```

`budget` prints an estimate of cost and generation time from the unit prices in
`movie.yaml` (update them to your vendors' current rates). For AFTERLIGHT at the default
prices the pre-flight estimate is on the order of a few hundred dollars, dominated by
video seconds. The ledger in `productions/afterlight/ledger.json` records every
generative call, its wall time and its estimated cost as the run proceeds; `status`
shows the running total.

Everything is resumable. Each stage writes files and skips anything that already
exists, so you can stop and continue at any point; a failed call is retried on
the next run and never blocks the rest of the batch. Useful flags on every stage:

| flag | what it does |
| --- | --- |
| `--scenes 1-3,7` | work on those scenes only |
| `--limit 5` | stop after five items (smoke-test a provider before a 800-shot run) |
| `--workers 8` | parallel generations |
| `--force` | regenerate even if the output exists |
| `run --from shoot --to score` | a sub-range of stages |
| `clean` / `clean --from shoot` | delete generated media (never the screenplay) |

`movie.yaml` and `movie.preview.yaml` share the same production folder, and a stage
does not know which provider made the files it finds. After a mock preview, run
`clean` (or `clean --from storyboard` to keep a shot list you have edited) before a
paid run, or the paid run will happily reuse the placeholder frames.

A sensible order for a real production:

1. `develop` with Claude, then **read the screenplay** in `01_development/screenplay.md`
   and edit any scene file by hand. The pipeline treats the files on disk as the truth.
2. `breakdown`, then skim `02_breakdown/shots.json`. Tweak prompts there if you like.
3. `storyboard --limit 10` to check the look before committing to all shots.
4. `shoot --limit 3` to check the motion model, then the full `shoot`.
5. `voice`, `score`, `assemble`.

## Providers

| role | `providers:` value | model (from `models:`) | key |
| --- | --- | --- | --- |
| text | `anthropic` | `claude-opus-5` (default), any Claude model | `ANTHROPIC_API_KEY` |
| image | `openai` | `gpt-image-1` | `OPENAI_API_KEY` |
| image | `replicate` | e.g. `black-forest-labs/flux-1.1-pro` | `REPLICATE_API_TOKEN` |
| video | `replicate` | e.g. `minimax/video-01`, any image-to-video model | `REPLICATE_API_TOKEN` |
| voice | `elevenlabs` | `eleven_multilingual_v2` | `ELEVENLABS_API_KEY` |
| music | `replicate` | e.g. `meta/musicgen` | `REPLICATE_API_TOKEN` |
| any | `mock` | offline placeholders | none |

The Claude writer uses structured outputs (JSON schema) for the bible, outline and
shot lists, streams long screenplay generations, caches the story bible across every
call, and opts into Anthropic's server-side refusal fallback so a declined request is
re-run on a fallback model instead of failing the batch. Mix and match freely: a common
setup is a real writer with mock media to read a whole script for a few dollars before
generating a single frame.

Adding a provider means implementing one of the five small protocols in
`aimovie/providers/base.py` and registering it in `aimovie/providers/__init__.py`.
The vendor adapters use only the standard library, so no new dependencies are needed.

## Project layout

```
productions/afterlight/
  movie.yaml               production config (real providers)
  movie.preview.yaml       same film, offline, small frame
  01_development/          bible.json, bible.md, outline.json, screenplay/scene_NN.md, screenplay.md
  02_breakdown/shots.json  every shot: prompts, duration, dialogue, and later keyframe/clip paths
  03_storyboard/           sNN_shMM.png keyframes, characters/*.png reference sheets
  04_footage/              sNN_shMM.mp4 clips
  05_voice/                sNN_shMM_lKK.wav per dialogue line
  06_score/                cue_NN.wav per scene, cues.json
  07_edit/                 conformed shots, scenes, title, credits, subtitles.srt, edl.json, afterlight.mp4
  ledger.json              every generative call with time and estimated cost
```

Only the development docs are committed; generated media is ignored by git.

## How the edit works

Every shot is conformed to identical parameters (resolution, fps, H.264, AAC 48 kHz)
with its dialogue lines laid in at fixed offsets, so scenes and the final cut are
stream-copied concatenations and take seconds. A shot's on-screen length is the longer
of the planned duration and the time its dialogue needs; clips shorter than that freeze
on their last frame. Each scene's music cue is generated at the scene's exact final
length and mixed under the dialogue with fades. Subtitles are written from the same
timeline and muxed as a soft track, and `edl.json` records where every shot landed.

## Writing your own film

Copy `productions/afterlight/movie.yaml`, change the title and logline, delete the
`01_development` folder, and run `develop`. For a short, set `format: short` and a
runtime of 5 to 15 minutes; the outline will target about one scene per 90 seconds. If
you want to write the script yourself, keep the format the pipeline expects (see
`aimovie/prompts.py`: a `## SCENE n - SLUGLINE` heading, action paragraphs, character
names in CAPS above their lines) and put `bible.json`, `outline.json` and the scene
files in `01_development/`; the breakdown stage takes it from there.

## Tests

```bash
python -m pytest -q
```

The suite runs the whole pipeline on a three-scene mock short, checks that re-running
is a no-op, validates the AFTERLIGHT seed against the schemas, and checks the strict
JSON schemas handed to the writer. The GitHub Actions workflow also renders the
AFTERLIGHT preview and uploads the MP4 as a build artifact.
