# Footage Logger

**Turn a folder of raw video clips into an edit-ready brief, before you open your editor.**

I film long days at geek fairs and conventions in Costa Rica for my YouTube channel. A single
shoot can produce dozens of clips and hours of footage. Before this tool, I spent an evening
scrubbing through everything to find the good moments, write down prices, and work out
what the video was even about. Then I spent more time guessing at titles and tags.

Footage Logger does that pre-edit work with Claude:

1. **Transcribes** every clip locally with Whisper (free, offline).
2. **Looks at each clip**: it samples frames and sends them to Claude's vision model together
   with the transcript, then gets back a structured log covering the summary, shot type,
   people, items, prices said aloud, highlights with timestamps, quality problems, and a
   usability score.
3. **Researches YouTube** using Claude's web search tool: comparable videos, search terms
   people actually use, title and thumbnail patterns, ideal length. Every claim comes with a
   source URL.
4. **Writes the pre-edit brief.** It works out the video's style (vlog, event recap, pack
   opening, narrative, etc.) from what was actually filmed, then builds a story structure from
   real clip timestamps. It also picks hook candidates, names the payoff to protect, lists
   gaps to fill, and adds a YouTube package (titles, description, tags, keywords, chapters,
   thumbnail ideas), written in the language spoken in the footage.

The output is a readable `report.md` for me and a machine-readable `brief.json` for my
separate editing project to consume.

```
footage/                     footage/footage_log/
├── C0001.MP4      ──▶       ├── report.md        ← read this first
├── C0002.MP4                ├── brief.json       ← hand-off contract for the editor
└── ...                      ├── clips.json / clips.csv
                             ├── research.md      ← web research with sources
                             ├── transcripts/     ← per-clip Whisper output (cached)
                             ├── clips/           ← per-clip Claude logs (cached)
                             └── frames/          ← sampled stills
```

## How it works

```
 clip ─▶ ffprobe ─▶ metadata ─┐
     ─▶ ffmpeg  ─▶ frames  ───┼─▶ Claude (vision + structured output) ─▶ ClipLog
     ─▶ Whisper ─▶ transcript ┘                                           │
                                                                          ▼
                     all ClipLogs ─▶ Claude + web search ─▶ research notes
                                                                          │
                     all ClipLogs + research ─▶ Claude (structured output) ─▶ ProjectBrief
```

Design choices:

- **Structured outputs everywhere.** Every response is validated against Pydantic models
  (`schemas.py`), so the JSON on disk always has the same shape and the editor project can
  rely on it.
- **Everything is cached.** Each clip's transcript and log are saved as soon as they finish.
  A crash or a re-run only processes new clips, so you never pay twice for the same footage.
- **Grounded, not made up.** The prompts require real timestamps from the transcript or frame
  labels, every story beat must point to clips that exist, and research claims carry URLs.
- **Safe defaults.** Uses `claude-opus-5-5` with server-side refusal fallbacks enabled,
  and stops with a clear error on refusals or truncated output.
- **One bad clip doesn't sink the batch.** Failures are logged and skipped.

## Setup

Requirements: Python 3.10+, [FFmpeg](https://ffmpeg.org/download.html) on your PATH, and an
[Anthropic API key](https://console.anthropic.com/).

```bash
git clone https://github.com/Lex417/footage-logger
cd footage-logger
pip install -e .
cp .env.example .env   # then paste your API key into .env
```

## Usage

```bash
# Cheap test on the first 3 clips
footage-logger "D:/footage/fair-day" --limit 3 -c "Costa Rica geek fair vlog in Spanish, for toy and TCG collectors"

# Full run
footage-logger "D:/footage/fair-day" -c "Costa Rica geek fair vlog in Spanish, for toy and TCG collectors"
```

| Option | What it does |
|---|---|
| `-c, --context` | Who the video is for and what it is. Improves every step. |
| `--limit N` | Only process the first N clips. |
| `--frames N` | Frames sampled per clip (default 6). |
| `-r, --recursive` | Include clips in subfolders. |
| `--no-research` | Skip web research (keywords are marked unverified). |
| `--clips-only` | Log clips only, no research or brief. |
| `--force` | Ignore the cache and redo everything. |
| `--language es` | Force the spoken language instead of auto-detecting. |
| `--whisper-model` | `tiny`, `base`, `small` (default), `medium`, `large-v3`. |
| `--whisper-device` | `cpu` (default) or `cuda`. |
| `--model` | Claude model id (default `claude-opus-5-5`). |

## Cost

Transcription runs locally and costs nothing. Each clip is one Claude request with a few
downscaled frames plus its transcript, which is roughly a few cents per clip on Opus. Research
and the brief are one request each per project. Use `--limit` to check the output and cost on a
few clips first.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

Tests use a fake Claude client and generated test video, so they make no API calls.

## Roadmap

- Use the Message Batches API for clip logging (50% cheaper for big shoots)
- Scene-change frame sampling instead of evenly spaced frames
- Direct export to an editing timeline (in the separate editor project)

## License

MIT
