"""Command-line entry point: `footage-logger <folder>`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .hooks import EVENTS, Hooks, parse_hook_spec, shell_hook


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="footage-logger",
        description="Log raw video footage with Claude and get a pre-edit brief plus a YouTube package.",
    )
    p.add_argument("folder", type=Path, help="Folder with the raw clips")
    p.add_argument("-o", "--out", type=Path, help="Output folder (default: <folder>/footage_log)")
    p.add_argument(
        "-c",
        "--context",
        default="",
        help="What the video is and who it's for, e.g. 'Costa Rica geek fair vlog, Spanish, toy collectors'",
    )
    p.add_argument("--frames", type=int, default=6, help="Frames sampled per clip (default 6)")
    p.add_argument("--limit", type=int, help="Only process the first N clips (good for a cheap test run)")
    p.add_argument("-r", "--recursive", action="store_true", help="Include clips in subfolders")
    p.add_argument(
        "--min-duration",
        type=float,
        default=1.0,
        help="Skip clips shorter than this many seconds, e.g. accidental taps (default 1.0)",
    )
    p.add_argument("--no-research", action="store_true", help="Skip the web research step")
    p.add_argument("--max-searches", type=int, default=8, help="Web searches allowed for research (default 8)")
    p.add_argument("--clips-only", action="store_true", help="Log clips but skip research and the brief")
    p.add_argument("--force", action="store_true", help="Ignore cached results and redo everything")
    p.add_argument("--model", default=None, help="Claude model id (default claude-opus-5-5)")
    p.add_argument("--whisper-model", default="small", help="faster-whisper model size (default small)")
    p.add_argument("--whisper-device", default="cpu", help="cpu or cuda (default cpu)")
    p.add_argument("--language", default=None, help="Spoken language code, e.g. es (default: auto-detect)")
    p.add_argument(
        "--on",
        metavar="EVENT=COMMAND",
        action="append",
        default=[],
        help=f"Run a shell command on a pipeline event (repeatable). Events: {', '.join(EVENTS)}",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.folder.is_dir():
        print(f"Not a folder: {args.folder}", file=sys.stderr)
        return 2

    hooks = Hooks()
    for spec in args.on:
        try:
            event, command = parse_hook_spec(spec)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        hooks.on(event, shell_hook(command))

    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles choke on accents otherwise

    from .claude import DEFAULT_MODEL, ClaudeAnalyst
    from .pipeline import Options, Pipeline
    from .transcribe import Transcriber

    options = Options(
        frames=args.frames,
        context=args.context,
        research=not (args.no_research or args.clips_only),
        brief=not args.clips_only,
        max_searches=args.max_searches,
        force=args.force,
        limit=args.limit,
        recursive=args.recursive,
        min_duration_s=args.min_duration,
    )
    pipeline = Pipeline(
        analyst=ClaudeAnalyst(model=args.model or DEFAULT_MODEL),
        transcriber=Transcriber(
            args.whisper_model,
            device=args.whisper_device,
            compute_type="int8" if args.whisper_device == "cpu" else "float16",
            language=args.language,
        ),
        out_dir=args.out or args.folder / "footage_log",
        options=options,
        hooks=hooks,
    )
    pipeline.run(args.folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
