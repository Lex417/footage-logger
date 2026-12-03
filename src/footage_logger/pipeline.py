"""Runs the full logging pipeline, caching every expensive step on disk.

Re-running on the same folder only processes new clips, so an interrupted run
picks up where it left off and you never pay twice for the same clip.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from . import media
from .claude import ResearchNotes
from .hooks import Hooks
from .report import render_report
from .schemas import ClipAnalysis, ClipLog, ProjectBrief, Transcript


class Analyst(Protocol):
    def analyze_clip(self, info, frames, transcript, context: str = "") -> ClipAnalysis: ...
    def research(self, footage_digest: str, context: str = "", max_searches: int = 8) -> ResearchNotes: ...
    def build_brief(self, clip_log_json: str, research: ResearchNotes | None, context: str = "") -> ProjectBrief: ...


class SpeechToText(Protocol):
    def transcribe(self, audio) -> Transcript: ...


@dataclass
class Options:
    frames: int = 6
    context: str = ""
    research: bool = True
    brief: bool = True
    max_searches: int = 8
    force: bool = False
    limit: int | None = None
    recursive: bool = False
    min_duration_s: float = 1.0


class SkipClip(Exception):
    """A clip that is fine to leave out (an accidental tap, a clip too short to log). Not an error."""


def clip_key(folder: Path, path: Path) -> str:
    """Stable, filesystem-safe id for a clip, unique even across subfolders."""
    rel = path.relative_to(folder).with_suffix("")
    return "__".join(rel.parts)


def footage_digest(logs: list[ClipLog], max_lines: int = 60) -> str:
    total = sum(c.duration_s for c in logs)
    types = Counter(c.clip_type for c in logs)
    langs = Counter(c.language for c in logs if c.language)
    items = Counter(i for c in logs for i in c.items)
    ranked = sorted(logs, key=lambda c: (-c.usability, c.file))[:max_lines]
    lines = [
        f"{len(logs)} clips, {total / 60:.1f} minutes of footage.",
        f"Clip types: {', '.join(f'{k} x{v}' for k, v in types.most_common())}",
        f"Spoken language: {', '.join(k for k, _ in langs.most_common(2)) or 'unknown'}",
        f"Most featured items: {', '.join(k for k, _ in items.most_common(15)) or 'none'}",
        "Best clips:",
        *(f"- {c.file} ({c.duration_s:.0f}s, {c.clip_type}): {c.summary}" for c in ranked),
    ]
    return "\n".join(lines)


class Pipeline:
    def __init__(
        self,
        analyst: Analyst,
        transcriber: SpeechToText,
        out_dir: Path,
        options: Options | None = None,
        log: Callable[[str], None] = print,
        hooks: Hooks | None = None,
    ) -> None:
        self.analyst = analyst
        self.transcriber = transcriber
        self.out = out_dir
        self.opts = options or Options()
        self.log = log
        self.hooks = hooks or Hooks(log=log)

    # --------------------------------------------------------------- steps

    def transcript_for(self, key: str, info: media.ClipInfo) -> Transcript:
        cache = self.out / "transcripts" / f"{key}.json"
        if cache.exists() and not self.opts.force:
            return Transcript.model_validate_json(cache.read_text(encoding="utf-8"))
        transcript = self.transcriber.transcribe(media.load_audio(info.path)) if info.has_audio else Transcript()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(transcript.model_dump_json(indent=2), encoding="utf-8")
        return transcript

    def log_clip(self, folder: Path, path: Path) -> ClipLog:
        key = clip_key(folder, path)
        cache = self.out / "clips" / f"{key}.json"
        if cache.exists() and not self.opts.force:
            return ClipLog.model_validate_json(cache.read_text(encoding="utf-8"))

        info = media.probe(path)
        if info.duration_s < self.opts.min_duration_s:
            raise SkipClip(f"too short ({info.duration_s:.1f}s < {self.opts.min_duration_s:g}s)")
        transcript = self.transcript_for(key, info)
        frames = media.extract_frames(
            path, media.frame_times(info.duration_s, self.opts.frames), self.out / "frames" / key
        )
        analysis = self.analyst.analyze_clip(info, frames, transcript, self.opts.context)
        clip = ClipLog(
            **analysis.model_dump(),
            file=path.relative_to(folder).as_posix(),
            duration_s=info.duration_s,
            width=info.width,
            height=info.height,
            fps=info.fps,
            language=transcript.language,
        )
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(clip.model_dump_json(indent=2), encoding="utf-8")
        return clip

    def research_for(self, logs: list[ClipLog]) -> ResearchNotes:
        cache = self.out / "research.json"
        if cache.exists() and not self.opts.force:
            data = json.loads(cache.read_text(encoding="utf-8"))
            return ResearchNotes(text=data["text"], sources=data["sources"])
        notes = self.analyst.research(footage_digest(logs), self.opts.context, self.opts.max_searches)
        cache.write_text(
            json.dumps({"text": notes.text, "sources": notes.sources}, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (self.out / "research.md").write_text(
            notes.text + "\n\n## Sources\n" + "\n".join(f"- {u}" for u in notes.sources), encoding="utf-8"
        )
        return notes

    # ----------------------------------------------------------------- run

    def run(self, folder: Path) -> ProjectBrief | None:
        media.require_ffmpeg()
        self.out.mkdir(parents=True, exist_ok=True)
        clips = media.find_clips(folder, self.opts.recursive)
        if self.opts.limit:
            clips = clips[: self.opts.limit]
        if not clips:
            raise SystemExit(f"No video files found in {folder}")

        logs: list[ClipLog] = []
        failed: list[str] = []
        skipped: list[str] = []
        self.hooks.emit("run_start", folder=str(folder), clips=len(clips))
        for i, path in enumerate(clips, 1):
            self.log(f"[{i}/{len(clips)}] {path.name}")
            self.hooks.emit("clip_start", file=path.name, index=i, total=len(clips))
            try:
                clip = self.log_clip(folder, path)
            except SkipClip as e:
                skipped.append(path.name)
                self.log(f"    skipped: {e}")
                self.hooks.emit("clip_skipped", file=path.name, reason=str(e))
            except Exception as e:  # noqa: BLE001 - one bad clip shouldn't sink the batch
                failed.append(path.name)
                self.log(f"    failed: {e}")
                self.hooks.emit("clip_failed", file=path.name, error=str(e))
            else:
                logs.append(clip)
                self.hooks.emit("clip_done", file=path.name, usability=clip.usability, clip_type=clip.clip_type)

        self._write_clip_tables(logs)
        if skipped:
            self.log(f"{len(skipped)} clip(s) skipped on purpose: {', '.join(skipped)}")
        if failed:
            self.log(f"{len(failed)} clip(s) failed and were skipped: {', '.join(failed)}")

        ok = False
        try:
            brief = self._write_brief(logs) if logs and self.opts.brief else None
            ok = True
            return brief
        finally:
            cost = self._write_usage()
            self.hooks.emit(
                "run_done",
                out=str(self.out),
                ok=ok,
                logged=len(logs),
                skipped=len(skipped),
                failed=len(failed),
                cost_usd=cost,
            )

    def _write_usage(self) -> float | None:
        """Save what this run spent to usage.json and print a one-line summary. Cached clips cost nothing."""
        usage_report = getattr(self.analyst, "usage_report", None)
        if not callable(usage_report):
            return None
        report = usage_report()
        if not report.get("steps"):
            self.log("Usage: no API calls this run (everything came from the cache).")
            return 0.0
        (self.out / "usage.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        parts = []
        for step, u in report["steps"].items():
            cached = u["cache_read_tokens"] / max(1, u["input_tokens"] + u["cache_read_tokens"])
            parts.append(
                f"{step} {u['requests']}x, {u['input_tokens'] + u['cache_read_tokens']:,} in "
                f"({cached:.0%} cached) / {u['output_tokens']:,} out"
            )
        total = report.get("total_cost_usd")
        self.log("Usage: " + "; ".join(parts) + (f". Estimated cost ${total:.2f}" if total is not None else ""))
        return total

    def _write_brief(self, logs: list[ClipLog]) -> ProjectBrief:
        research = None
        if self.opts.research:
            self.log("Researching YouTube trends with web search...")
            research = self.research_for(logs)

        self.log("Writing the pre-edit brief...")
        clip_json = json.dumps([c.model_dump() for c in logs], ensure_ascii=False)
        brief = self.analyst.build_brief(clip_json, research, self.opts.context)
        (self.out / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
        report = self.out / "report.md"
        report.write_text(render_report(brief, logs, research), encoding="utf-8")
        self.log(f"Done. Open {report}")
        self.hooks.emit("brief_done", report=str(report), brief=str(self.out / "brief.json"))
        return brief

    def _write_clip_tables(self, logs: list[ClipLog]) -> None:
        (self.out / "clips.json").write_text(
            json.dumps([c.model_dump() for c in logs], indent=2, ensure_ascii=False), encoding="utf-8"
        )
        with open(self.out / "clips.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["file", "duration_s", "type", "usability", "energy", "audio", "location", "summary", "tags"])
            for c in logs:
                w.writerow(
                    [
                        c.file,
                        c.duration_s,
                        c.clip_type,
                        c.usability,
                        c.energy,
                        c.audio_quality,
                        c.location_guess,
                        c.summary,
                        "; ".join(c.tags),
                    ]
                )
