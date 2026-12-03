"""Pipeline tests with a fake analyst, so no API calls and no cost."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from footage_logger import media
from footage_logger.claude import ResearchNotes
from footage_logger.pipeline import Options, Pipeline, clip_key, footage_digest
from footage_logger.schemas import (
    ClipAnalysis,
    ClipLog,
    ClipRef,
    Keyword,
    ProjectBrief,
    StoryBeat,
    Transcript,
    YouTubePackage,
)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not installed")


def make_analysis(**kw) -> ClipAnalysis:
    base = {
        "summary": "Host greets a toy vendor.",
        "clip_type": "vendor_interaction",
        "location_guess": "Booth 3",
        "people": ["host", "vendor"],
        "items": ["vintage robot"],
        "prices": [],
        "highlights": [],
        "quality_issues": [],
        "audio_quality": "good",
        "energy": 4,
        "usability": 5,
        "suggested_use": "Main segment.",
        "tags": ["toys"],
    }
    base.update(kw)
    return ClipAnalysis(**base)


def make_brief() -> ProjectBrief:
    ref = ClipRef(file="a.mp4", start_s=0, end_s=3, note="wave")
    return ProjectBrief(
        video_style="event_recap",
        style_reasoning="Many booth visits.",
        logline="A day at the fair.",
        hook_candidates=[ref],
        story_beats=[StoryBeat(name="Intro", purpose="Set up", clips=[ref], target_duration_s=20)],
        payoff="The rare find.",
        pacing_notes=["fast"],
        music_mood=["upbeat"],
        clips_to_drop=[],
        gaps=["establishing shot"],
        editor_checklist=["sync audio"],
        youtube=YouTubePackage(
            language="es",
            title_options=["Feria geek"],
            description="Desc",
            tags=["feria"],
            keywords=[Keyword(term="feria geek", search_intent="find events", evidence="research")],
            hashtags=["#geek"],
            chapters_draft=["0:00 Intro"],
            thumbnail_concepts=["face + toy"],
            target_audience="collectors",
            recommended_length_min=15,
            publish_tips=["weekend"],
            research_insights=[],
        ),
    )


class FakeAnalyst:
    def __init__(self):
        self.clip_calls = 0
        self.research_calls = 0

    def analyze_clip(self, info, frames, transcript, context=""):
        self.clip_calls += 1
        assert frames, "frames should be extracted before analysis"
        return make_analysis()

    def research(self, footage_digest, context="", max_searches=8):
        self.research_calls += 1
        return ResearchNotes(text="Notes", sources=["https://example.com"])

    def build_brief(self, clip_log_json, research, context=""):
        assert json.loads(clip_log_json)
        return make_brief()


class FakeTranscriber:
    def transcribe(self, audio):
        assert isinstance(audio, np.ndarray)
        return Transcript(language="es", segments=[])


def test_frame_times_skip_edges():
    times = media.frame_times(100, 5)
    assert times[0] == 1.0 and times[-1] == 99.0 and len(times) == 5
    assert media.frame_times(10, 1) == [5.0]
    assert media.frame_times(0, 4) == [0.0]


def test_parse_probe_handles_rotated_phone_video():
    data = {
        "format": {"duration": "12.5"},
        "streams": [
            {
                "codec_type": "video",
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "30000/1001",
                "side_data_list": [{"rotation": -90}],
            },
            {"codec_type": "audio"},
        ],
    }
    info = media.parse_probe(Path("x.mp4"), data)
    assert (info.width, info.height, info.orientation) == (1080, 1920, "vertical")
    assert info.fps == 29.97 and info.has_audio


def test_clip_key_is_unique_across_subfolders(tmp_path):
    assert clip_key(tmp_path, tmp_path / "day1" / "a.mp4") == "day1__a"


def test_digest_lists_best_clips_first():
    logs = [
        ClipLog(
            **make_analysis(usability=2, summary="meh").model_dump(),
            file="b.mp4",
            duration_s=10,
            width=1,
            height=1,
            fps=30,
        ),
        ClipLog(
            **make_analysis(usability=5, summary="great").model_dump(),
            file="a.mp4",
            duration_s=20,
            width=1,
            height=1,
            fps=30,
        ),
    ]
    digest = footage_digest(logs)
    assert digest.index("great") < digest.index("meh")
    assert "2 clips" in digest


def make_clip(path: Path, duration: float = 3) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=320x240:rate=25:duration={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration}",
            "-shortest",
            str(path),
        ],
        check=True,
    )


@needs_ffmpeg
def test_too_short_clip_is_skipped_without_api_call(tmp_path):
    footage = tmp_path / "footage"
    footage.mkdir()
    make_clip(footage / "tap.mp4", duration=0.3)
    make_clip(footage / "real.mp4", duration=3)

    analyst, lines = FakeAnalyst(), []
    Pipeline(analyst, FakeTranscriber(), tmp_path / "log", Options(frames=2, brief=False), log=lines.append).run(
        footage
    )

    assert analyst.clip_calls == 1
    assert any("tap.mp4" in line and "skipped on purpose" in line for line in lines)
    assert not any("failed" in line for line in lines)


@needs_ffmpeg
def test_end_to_end_with_cache(tmp_path):
    footage = tmp_path / "footage"
    footage.mkdir()
    make_clip(footage / "a.mp4")

    analyst = FakeAnalyst()
    out = tmp_path / "log"
    pipe = Pipeline(analyst, FakeTranscriber(), out, Options(frames=3), log=lambda _: None)
    brief = pipe.run(footage)

    assert brief.video_style == "event_recap"
    for name in ("clips.json", "clips.csv", "brief.json", "report.md", "research.md"):
        assert (out / name).exists(), name
    assert len(list((out / "frames" / "a").glob("*.jpg"))) == 3
    assert "Pre-edit brief" in (out / "report.md").read_text(encoding="utf-8")

    pipe.run(footage)  # second run should reuse cached clip logs and research
    assert analyst.clip_calls == 1 and analyst.research_calls == 1
