"""Local media work with FFmpeg: probing, frame sampling, audio decoding."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts", ".webm"}


class MediaError(RuntimeError):
    pass


def require_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise MediaError(f"{tool} was not found on PATH. Install FFmpeg first.")


@dataclass(frozen=True)
class ClipInfo:
    path: Path
    duration_s: float
    width: int
    height: int
    fps: float
    has_audio: bool

    @property
    def orientation(self) -> str:
        if self.width == self.height:
            return "square"
        return "vertical" if self.height > self.width else "horizontal"


def find_clips(folder: Path, recursive: bool = False) -> list[Path]:
    pattern = "**/*" if recursive else "*"
    return sorted(p for p in folder.glob(pattern) if p.is_file() and p.suffix.lower() in VIDEO_EXTS)


def _run(cmd: list[str]) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(cmd, check=False, capture_output=True)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise MediaError(f"{cmd[0]} failed: {' | '.join(err)}")
    return proc


def _parse_fps(rate: str | None) -> float:
    if not rate or rate == "0/0":
        return 0.0
    num, _, den = rate.partition("/")
    return round(float(num) / float(den or 1), 3)


def parse_probe(path: Path, data: dict) -> ClipInfo:
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise MediaError(f"No video stream in {path.name}")
    width, height = int(video.get("width", 0)), int(video.get("height", 0))

    rotation = 0
    for side in video.get("side_data_list", []) or []:
        if "rotation" in side:
            rotation = int(side["rotation"])
    rotation = rotation or int(video.get("tags", {}).get("rotate", 0) or 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width

    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    return ClipInfo(
        path=path,
        duration_s=round(duration, 3),
        width=width,
        height=height,
        fps=_parse_fps(video.get("avg_frame_rate")),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def probe(path: Path) -> ClipInfo:
    proc = _run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    return parse_probe(path, json.loads(proc.stdout))


def frame_times(duration_s: float, count: int) -> list[float]:
    """Evenly spaced sample times that skip the very first and last moments."""
    if count < 1 or duration_s <= 0:
        return [0.0]
    margin = min(1.0, duration_s * 0.05)
    if count == 1:
        return [round(duration_s / 2, 2)]
    span = duration_s - 2 * margin
    return [round(margin + i * span / (count - 1), 2) for i in range(count)]


def extract_frames(path: Path, times: list[float], out_dir: Path, max_side: int = 768) -> list[tuple[float, Path]]:
    """Grab one JPEG per timestamp, scaled so the longest side is `max_side`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    scale = f"scale={max_side}:{max_side}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    frames = []
    for t in times:
        target = out_dir / f"{t:08.2f}.jpg"
        if not target.exists():
            _run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    f"{t}",
                    "-i",
                    str(path),
                    "-frames:v",
                    "1",
                    "-vf",
                    scale,
                    "-q:v",
                    "4",
                    str(target),
                ]
            )
        if target.exists():
            frames.append((t, target))
    return frames


def load_audio(path: Path, sample_rate: int = 16000) -> np.ndarray:
    """Decode the audio track to mono float32 for Whisper."""
    proc = _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-f",
            "f32le",
            "-",
        ]
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()
