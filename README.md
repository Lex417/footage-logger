<p align="center">
  <img src="docs/banner.svg" alt="Footage Logger: raw clips in, edit-ready brief out" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Lex417/footage-logger/actions/workflows/ci.yml"><img src="https://github.com/Lex417/footage-logger/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Claude-Opus%205.5-D97757" alt="Claude Opus 5.5">
  <img src="https://img.shields.io/badge/Whisper-local%20%26%20free-6e7681" alt="Whisper local">
  <img src="https://img.shields.io/badge/code%20style-ruff-261230" alt="ruff">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT"></a>
</p>

<p align="center">
  <b>Point it at a folder of raw video. Get back a clip-by-clip log, a story structure built on real timestamps,<br>
  and a researched YouTube package before you open your editor.</b>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#real-runs">Real runs</a> ·
  <a href="#why-this-matters-for-agentic-editing">Agentic editing</a> ·
  <a href="#design-decisions">Design decisions</a> ·
  <a href="#cost">Cost</a>
</p>

---

## The problem

I film long format videos for my YouTube channel. One shoot
produces **dozens of clips and hours of footage**. Before a single cut, I used to lose so much time going through everything: finding the good moments, writing down keynotes, working out what the
video was even about, then guessing at titles and tags.

**Footage Logger does that pre-edit pass for me.** It watches and listens to every clip, researches
what works on YouTube for that kind of video, and hands me a plan, but most important, generates a skill for an agentic video editor to follow.

## Features

| | |
|---|---|
| 🎙️ **Local transcription** | faster-whisper on CPU. Free, offline, auto-detects the language. |
| 👁️ **Claude looks at every clip** | Sampled frames plus the transcript go to Claude's vision model and come back as a validated, structured log. |
| ⏱️ **Highlights with timestamps** | The best moments with start and end times, and *why* each one works. |
| 💰 **Prices and items** | Every price said or shown, the products featured, and who's on camera. |
| 🔎 **Grounded web research** | Claude's web search tool finds comparable videos, real search terms and title patterns, and every claim carries a source URL. |
| 🎬 **Story structure** | Style detection, hook candidates, story beats that point to real clips, the payoff to protect, and gaps to fill. |
| 📦 **YouTube package** | Titles, description, tags, keywords, chapters and thumbnail ideas, written in the language spoken in the footage. |
| 💾 **Cached and resumable** | Every step is saved the moment it finishes, so a crash or re-run never pays twice. |

## How it works

```mermaid
flowchart LR
    subgraph RAW["📁 Raw footage"]
        A[("clip_001.mp4<br>clip_002.mp4<br>…")]
    end

    subgraph LOCAL["💻 Local · free"]
        B["ffprobe<br><i>metadata</i>"]
        C["FFmpeg<br><i>6 sampled frames</i>"]
        D["faster-whisper<br><i>transcript</i>"]
    end

    subgraph CLAUDE["🧠 Claude API"]
        E["Vision + structured output<br><b>ClipLog</b> per clip"]
        F["Web search tool<br><b>Research notes</b> + sources"]
        G["Structured output<br><b>ProjectBrief</b>"]
    end

    subgraph RESULT["📄 footage_log/"]
        H["report.md"]
        I["brief.json"]
        J["clips.csv / .json"]
        K["research.md"]
    end

    A --> B & C & D
    B & C & D --> E
    E -->|all clip logs| F
    E -->|all clip logs| G
    F --> G
    G --> H & I
    E --> J
    F --> K

    classDef local fill:#1f2937,stroke:#6e7681,color:#e6edf3
    classDef claude fill:#3b2318,stroke:#d97757,color:#f6e0d6
    classDef out fill:#132a1e,stroke:#3fb950,color:#d2f4dc
    class B,C,D local
    class E,F,G claude
    class H,I,J,K out
```

The pipeline runs in three stages:

1. **Log every clip.** FFmpeg probes the file and samples frames, and Whisper transcribes the audio.
   Claude then gets the frames (each labelled with its timestamp) plus the transcript and fills in a
   strict schema.
2. **Research once per project.** A digest of the best clips goes to Claude with the web search
   tool, which looks up comparable videos, search terms people actually use, title and thumbnail
   patterns, and ideal length.
3. **Write the brief.** Claude gets every clip log plus the research and returns the edit plan and
   the YouTube package, validated against the `ProjectBrief` model.

### What Claude sees, and what it sends back

<p align="center">
  <img src="docs/frames.jpg" alt="Six frames sampled from one clip" width="100%">
  <br><sub>The six frames sampled from a 21-second drive-up clip. These, plus the transcript, are all Claude gets.</sub>
</p>

<details open>
<summary><b>Real output for that clip</b> (<code>footage_log/clips/…0300_D.json</code>, trimmed)</summary>

```json
{
  "clip_type": "establishing",
  "location_guess": "Museo de los Niños (Centro Costarricense de la Ciencia y la Cultura), San José, Costa Rica.",
  "highlights": [
    {
      "start_s": 12.0, "end_s": 20.9, "kind": "b_roll",
      "description": "Final approach as the castle facade grows to fill the frame. 'MUSEO DE LOS NIÑOS' is readable by 16-20s.",
      "why_it_works": "This is the cleanest part of the clip: no dashboard, clear blue sky, and readable signage, so it works as a location reveal."
    }
  ],
  "quality_issues": ["Dashboard edge and windshield are visible in the opening seconds (about 0-3s); trim this out."],
  "energy": 2,
  "usability": 3,
  "suggested_use": "Start the cut at about 4s to drop the dashboard, and favor 12-20.9s for the facade reveal. Speed-ramping 4-12s would help keep the pace up."
}
```

It read the sign on the building, found the usable range, and told me where to cut.
</details>

### Per-clip flow

```mermaid
sequenceDiagram
    autonumber
    participant P as Pipeline
    participant FS as Cache (disk)
    participant FF as FFmpeg
    participant W as Whisper
    participant C as Claude

    P->>FS: clips/{clip}.json exists?
    alt cached
        FS-->>P: ClipLog (no API call)
    else new clip
        P->>FF: probe + extract N frames
        P->>W: transcribe audio
        W-->>FS: transcripts/{clip}.json
        P->>C: frames + transcript + context
        C-->>P: ClipAnalysis (schema-validated)
        P->>FS: clips/{clip}.json
    end
```

## What you get

```text
footage/                          footage/footage_log/
├── C0001.MP4                     ├── report.md        ← read this first
├── C0002.MP4       ───────▶      ├── brief.json       ← machine-readable edit plan
├── C0003.MP4                     ├── clips.csv        ← every clip, sortable in Excel
└── …                             ├── clips.json
                                  ├── research.md      ← web research with sources
                                  ├── usage.json       ← tokens and estimated cost per step
                                  ├── transcripts/     ← per-clip Whisper output (cached)
                                  ├── clips/           ← per-clip Claude logs (cached)
                                  └── frames/          ← sampled stills
```

`brief.json` is the hand-off contract for my separate editing project, so its shape never changes
from run to run.

### Data model

```mermaid
classDiagram
    direction LR
    class ClipLog {
        file, duration_s, fps
        summary
        clip_type
        location_guess
        people[]
        items[]
        prices[] PriceMention
        highlights[] Moment
        quality_issues[]
        audio_quality
        energy 1-5
        usability 1-5
        suggested_use
        tags[]
    }
    class ProjectBrief {
        video_style
        logline
        hook_candidates[] ClipRef
        story_beats[] StoryBeat
        payoff
        pacing_notes[]
        music_mood[]
        clips_to_drop[] ClipRef
        gaps[]
        editor_checklist[]
    }
    class YouTubePackage {
        title_options[]
        description
        tags[] / hashtags[]
        keywords[] Keyword
        chapters_draft[]
        thumbnail_concepts[]
        recommended_length_min
        research_insights[] Insight
    }
    class StoryBeat {
        name, purpose
        clips[] ClipRef
        target_duration_s
    }
    ClipLog "many" --> "1" ProjectBrief : summarised into
    ProjectBrief *-- YouTubePackage
    ProjectBrief *-- StoryBeat
```

## Real runs

Two real shoots from my channel, run as-is. Nothing below is mocked; excerpts are trimmed and
translated where the output was in Spanish.

| | **Pack opening** · Dragon Ball | **Event recap** · THE DRAW card show |
|---|---|---|
| Footage | 2 clips (face cam + tabletop), 48.9 min | 31 clips from one day, 48.8 min |
| Logged | 19 highlights with timestamps | 109 highlights, 15 prices said on camera |
| Style detected | `pack_opening` | `event_recap` |
| Story beats | 8 beats → 12 min target | 14 beats → 15 min target |
| Caught on its own | Two angles of the same session: build a multicam, sync by waveform, use the face-cam mic as master | A 0.3 s accidental tap (skipped) and an `_enhanced` duplicate (keep after an audio A/B) |
| Research + brief cost | $0.65 (99% of research input from cache) | about 84K tokens, roughly $0.34 |

Neither context note said "pack opening" or named the hit card. The style, the story and the
payoff all came from the footage.

### Inside the Dragon Ball brief

**Logline.** *"Lex opens Dragon Ball packs from 2024 back to 2015, from Masters B25 to out-of-print
Panini, chasing the hit of the day: a Gohan & Goten Super Saiyan SPR."*

**Hook it picked** (`hook_candidates[0]`):

> `2026-10-31 22-41-09.mov` **985.0–994.5 s**: face-cam reaction, *"este es el hit del día... una
> SPR"*. Cut on his face and don't show the card clearly. Add a "Más adelante..." text card and a
> whoosh into the intro.

**Story it built**, every beat backed by exact clip ranges:

```mermaid
gantt
    title Dragon Ball pack opening · story beats (target seconds)
    dateFormat X
    axisFormat %M:%S
    Cold open (SPR tease)            :a1, 0, 8s
    Intro + product spread           :a2, after a1, 40s
    Masters B25 & B24                :a3, after a2, 150s
    Masters vs Fusion World          :a4, after a3, 35s
    Perfect Combination              :a5, after a4, 110s
    Critical Blow → SPR (PAYOFF)     :crit, a6, after a5, 140s
    Panini 2015 vintage              :a7, after a6, 200s
    Outro                            :a8, after a7, 30s
```

**Payoff and what not to spoil** (`payoff`, trimmed):

> The payoff is the Gohan & Goten SPR from the last Critical Blow booster (face cam 968–994.5 s,
> DJI 961–995.7 s). Do **not** show the full card, name it on screen, or say which pack it came
> from before the Critical Blow chapter. Avoid a chapter title like "SPR Gohan y Goten"; use
> "Critical Blow" instead. The Panini holo is a smaller second payoff that keeps the last 3 minutes
> worth watching.

**Gaps it flagged** before I opened the editor:

- Clean close-ups or scans of every hit: the face cam is too dark and the tabletop angle has foil glare.
- No timestamps for some pulls. Look between roughly 531 and 819 s on the DJI file.
- A well-lit photo holding the SPR next to a 2015 Panini pack for the thumbnail.

**YouTube package**, researched with sources:

```text
Titles     ¡Saqué a GOHAN y GOTEN SPR! Abriendo sobres de Dragon Ball del 2015 al 2024
           Abrí sobres de Dragon Ball Z de hace MÁS DE 10 AÑOS (Panini 2015) + Masters B25
Chapters   0:00 Intro · 0:48 Abriendo Masters B25 y B24 · 3:18 ¿Masters o Fusion World?
           3:53 Perfect Combination · 5:43 Premium Pack Set Critical Blow · 8:03 Panini 2015
Keyword    "abriendo sobres dragon ball": the most common opener in Spanish comparables
           (youtube.com/watch?v=6AE4p2SQX1U). Volume unverified.
Music      Lo-fi / boom-bap bed under commentary · retro 90s-anime-style synth rock on transitions
           (royalty-free, NOT the original OST, to avoid Content ID) · riser + sting on the SPR
```

Note the honesty: keywords without volume data are marked *unverified* instead of invented.

### Same tool, different video

The event recap got a completely different shape: 14 beats across a day of booths, an
$800 watch, a prize wheel and a pack battle, ending on a binder giveaway. Its payoff guard reads:

> Never show the winner, the binder handoff or the "25" answer before the final chapter. The watch
> price ("más de 800 dólares" at 0309 ~85.9 s) stays out of the cold open. The hook may use
> reactions, not cards.

## Why this matters for agentic editing

The report is for me. **`brief.json` is for an editing agent.** An agent that cuts video can't
watch 49 minutes of footage every time it makes a decision. With the brief, it doesn't have to:
every creative decision is already pinned to a file and a time range, and validated against a schema.

```mermaid
flowchart LR
    A["🎞️ Raw footage<br>49 min, 31 clips"] --> B["Footage Logger"]
    B --> C[("brief.json<br><i>schema-validated</i>")]
    C --> D["🤖 Editing agent"]
    D --> E["timeline.json<br><i>shots, music, graphics</i>"]
    E --> F["FFmpeg render"]
    F --> G["▶️ Rough cut"]
    G -.->|human notes| D

    classDef key fill:#3b2318,stroke:#d97757,color:#f6e0d6
    class C key
```

What each part of the brief does for the agent:

| Brief field | What the editing agent does with it |
|---|---|
| `story_beats[].clips[]` | Becomes the timeline directly: `file` + `start_s`/`end_s` are exact cut points, in story order. |
| `story_beats[].target_duration_s` | Pacing budget per section, so the cut hits the recommended length without guessing. |
| `hook_candidates[]` | The first 5–10 seconds are already chosen, with instructions ("cut on his face, hide the card"). |
| `payoff` | A hard constraint: shots that would spoil the reveal are kept out of earlier sections. |
| `clips_to_drop[]` · `quality_issues` | What never to use: accidental clips, duplicates, shaky or dark ranges. |
| `gaps[]` | A to-do list the agent hands back to the human (pickups, card scans, voice-over lines) instead of faking it. |
| `music_mood[]` · `pacing_notes[]` | Picks music per section and decides cut rhythm (jump cuts, speed ramps). |
| `editor_checklist[]` | Technical setup: multicam sync, master audio, frame-rate conform. |
| `youtube.chapters_draft` | Chapter markers line up with the beats, so the description is ready when the render is. |

For example, one beat from the Dragon Ball brief turns into timeline entries with no extra
interpretation:

```jsonc
// brief.json → story_beats[1] "Intro and product spread"
{ "file": "2026-10-31 22-41-09.mov",       "start_s": 3.0, "end_s": 55.6,
  "note": "Main intro audio and face. Cut the false start at 61–82 s that follows." }
{ "file": "DJI_20261031224055_0282_D.MP4", "start_s": 4.0, "end_s": 22.2,
  "note": "Cut to the product spread on the line about 'un montón de boosters'. Add on-screen labels for each product." }
```

```jsonc
// timeline.json, written by the editing agent
{ "section": "intro", "src": "2026-10-31 22-41-09.mov",       "in": 3.0, "out": 55.6, "role": "a-roll" }
{ "section": "intro", "src": "DJI_20261031224055_0282_D.MP4", "in": 4.0, "out": 22.2, "role": "b-roll",
  "overlay": "product labels" }
```

That split is the point: **Claude does the watching and the judgement once, the result is cached
as data, and every later step (cutting, re-cutting after notes, chapters, metadata) works from that
data instead of from hours of video.**

## Quick start

**You need:** Python 3.10+, [FFmpeg](https://ffmpeg.org/download.html) on your PATH, and an
[Anthropic API key](https://console.anthropic.com/).

```bash
git clone https://github.com/Lex417/footage-logger
cd footage-logger
pip install -e .
cp .env.example .env        # paste your API key into .env
```

```bash
# Cheap test on the first 3 clips
footage-logger "D:/footage/fair-day" --limit 3 \
  -c "Costa Rica geek fair vlog in Spanish, for toy and TCG collectors"

# Full run
footage-logger "D:/footage/fair-day" \
  -c "Costa Rica geek fair vlog in Spanish, for toy and TCG collectors"
```

Then open `D:/footage/fair-day/footage_log/report.md`.

<details>
<summary><b>All options</b></summary>

| Option | What it does |
|---|---|
| `-c, --context` | Who the video is for and what it is. Improves every step. |
| `-o, --out` | Output folder (default `<folder>/footage_log`). |
| `--limit N` | Only process the first N clips. |
| `--frames N` | Frames sampled per clip (default 6). |
| `-r, --recursive` | Include clips in subfolders. |
| `--no-research` | Skip web research (keywords are marked unverified). |
| `--max-searches N` | Web searches allowed for research (default 8). |
| `--clips-only` | Log clips only, no research or brief. |
| `--force` | Ignore the cache and redo everything. |
| `--language es` | Force the spoken language instead of auto-detecting. |
| `--whisper-model` | `tiny`, `base`, `small` (default), `medium`, `large-v3`. |
| `--whisper-device` | `cpu` (default) or `cuda`. |
| `--model` | Claude model id (default `claude-opus-5-5`). |
| `--min-duration S` | Skip clips shorter than S seconds, like accidental taps (default 1.0). |
| `--on EVENT=CMD` | Run a shell command on a pipeline event (repeatable). See [Hooks](#hooks). |

</details>

## Hooks

Run your own code before, during and after a run. Events fire in this order:

```mermaid
flowchart LR
    A([run_start]) --> B([clip_start])
    B --> C{clip}
    C -->|logged| D([clip_done])
    C -->|too short| E([clip_skipped])
    C -->|error| F([clip_failed])
    D & E & F -->|next clip| B
    D & E & F -->|last clip| G([brief_done])
    G --> H([run_done])
```

**From the CLI**, each command gets the event as environment variables: `FL_EVENT`, `FL_DATA`
(every field as JSON) and one `FL_<FIELD>` per simple field.

```powershell
# Open the report when the brief is ready, and beep on every failed clip (Windows)
footage-logger D:\footage --on brief_done="start %FL_REPORT%" --on clip_failed="powershell -c [console]::beep(800,300)"
```

```bash
# Post to a Slack webhook when the run finishes (macOS / Linux)
footage-logger ~/footage --on run_done='curl -s -X POST -d "{\"text\":\"Logged $FL_LOGGED clips\"}" "$SLACK_WEBHOOK"'
```

**From Python**:

```python
from footage_logger.hooks import Hooks

hooks = Hooks()
hooks.on("clip_done", lambda e: print(f"{e.data['file']}: usability {e.data['usability']}/5"))
Pipeline(analyst, transcriber, out_dir, hooks=hooks).run(folder)
```

A hook that raises or exits non-zero is reported and ignored, so a broken hook never costs you a
run. `run_done` fires even when the run errors, with `ok=false`.

## Design decisions

| Decision | Why |
|---|---|
| **Structured outputs everywhere** | Every response is validated against Pydantic models in [`schemas.py`](src/footage_logger/schemas.py). The JSON on disk always has the same shape, so downstream tools can rely on it. |
| **Cache every step** | Transcripts and clip logs are written the moment they finish. Re-runs only process new clips, so you never pay twice for the same footage. |
| **Grounded, not invented** | Prompts require real timestamps from the transcript or frame labels, every story beat must point to clips that exist, and research claims carry URLs. |
| **Local where it's free** | Transcription and frame extraction run on your machine. Only what needs judgement goes to Claude. |
| **Fail loudly, degrade gracefully** | Refusals and truncated output stop with a clear error. One bad clip is logged and skipped instead of sinking the batch. |
| **Testable without the API** | The Claude client sits behind a small `Analyst` protocol, so tests run on a fake client and generated test video. |

## Cost

| Step | Where it runs | Rough cost |
|---|---|---|
| Transcription, frames | Your PC | Free |
| Clip log | Claude, 1 request per clip | About $0.035 per clip (measured, Opus 5.5, 6 frames) |
| Research | Claude + web search, 1 per project | Cents, plus search fees |
| Brief | Claude, 1 per project | Cents |

Every run prints what it spent and saves it to `usage.json`, per step, with how much of the input was served from the prompt cache:

```text
Usage: clips 2x, 8,153 in (25% cached) / 1,802 out. Estimated cost $0.07
```

Clips that come from the cache cost nothing. Run with `--limit 3` first to check quality and cost on your own footage.

## Project layout

```text
src/footage_logger/
├── cli.py          # argument parsing, entry point
├── pipeline.py     # orchestration + on-disk caching
├── media.py        # ffprobe, frame sampling, audio decode
├── transcribe.py   # faster-whisper wrapper
├── claude.py       # Claude client: vision log, web research, brief
├── prompts.py      # system prompts
├── schemas.py      # Pydantic models (the output contract)
└── report.py       # report.md renderer
```

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

CI runs ruff and pytest on every push. To run the same checks before every commit, plus guards
that block raw footage, private keys and Anthropic API keys from ever being committed:

```bash
pip install pre-commit
pre-commit install
```

## Roadmap

- [ ] Message Batches API for clip logging (50% cheaper on big shoots)
- [ ] Scene-change frame sampling instead of evenly spaced frames
- [ ] Direct export to an editing timeline (in the companion editor project)
- [ ] GPU Whisper path for long shoots

## License

[MIT](LICENSE) © Lex417
