"""Data contracts.

Everything Claude returns is validated against these Pydantic models through
structured outputs, so the files on disk always have the same shape. `brief.json`
is the hand-off contract for a separate editing tool.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- transcripts


class Segment(BaseModel):
    start: float
    end: float
    text: str


class Transcript(BaseModel):
    language: str | None = None
    segments: list[Segment] = Field(default_factory=list)

    def as_prompt_text(self) -> str:
        if not self.segments:
            return "(no speech detected)"
        return "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.text.strip()}" for s in self.segments)


# ------------------------------------------------------------------ clip log

ClipType = Literal[
    "talking_head",
    "vendor_interaction",
    "interview",
    "pack_opening",
    "product_showcase",
    "establishing",
    "walking_pov",
    "crowd",
    "b_roll",
    "other",
]

MomentKind = Literal["hook", "reaction", "reveal", "info", "funny", "emotional", "b_roll", "outro"]


class Moment(BaseModel):
    start_s: float = Field(description="Start time in seconds within the clip")
    end_s: float = Field(description="End time in seconds within the clip")
    kind: MomentKind
    description: str
    why_it_works: str


class PriceMention(BaseModel):
    item: str
    price: str = Field(description="Price as said or shown, with currency symbol if known")
    timestamp_s: float | None = None


class ClipAnalysis(BaseModel):
    """What Claude returns for a single clip."""

    summary: str = Field(description="Two or three sentences on what happens in the clip")
    clip_type: ClipType
    location_guess: str = Field(description="Venue, booth, or place, or 'unknown'")
    people: list[str] = Field(description="People by name if spoken, otherwise by role")
    items: list[str] = Field(description="Products, cards, toys, or objects featured")
    prices: list[PriceMention]
    highlights: list[Moment] = Field(description="Best usable moments, most valuable first")
    quality_issues: list[str] = Field(description="Shake, blur, wind noise, bad exposure, etc.")
    audio_quality: Literal["good", "ok", "poor", "none"]
    energy: int = Field(description="1 (calm) to 5 (very high energy)")
    usability: int = Field(description="1 (unusable) to 5 (must use)")
    suggested_use: str = Field(description="Where this clip fits in an edit and how to cut it")
    tags: list[str]


class ClipLog(ClipAnalysis):
    """ClipAnalysis plus the facts measured locally."""

    file: str
    duration_s: float
    width: int
    height: int
    fps: float
    language: str | None = None


# --------------------------------------------------------------------- brief

VideoStyle = Literal[
    "vlog",
    "event_recap",
    "pack_opening",
    "unboxing",
    "narrative_story",
    "review",
    "tutorial",
    "interview",
    "mixed",
]


class ClipRef(BaseModel):
    file: str
    start_s: float
    end_s: float
    note: str


class StoryBeat(BaseModel):
    name: str
    purpose: str
    clips: list[ClipRef]
    target_duration_s: float


class Keyword(BaseModel):
    term: str
    search_intent: str
    evidence: str = Field(description="What in the research supports this term")


class Insight(BaseModel):
    insight: str
    source_url: str = Field(description="URL from the research notes, or '' if none")


class YouTubePackage(BaseModel):
    language: str = Field(description="Language the metadata is written in")
    title_options: list[str]
    description: str
    tags: list[str]
    keywords: list[Keyword]
    hashtags: list[str]
    chapters_draft: list[str] = Field(description="Lines like '0:00 Intro', based on story beats")
    thumbnail_concepts: list[str]
    target_audience: str
    recommended_length_min: float
    publish_tips: list[str]
    research_insights: list[Insight]


class ProjectBrief(BaseModel):
    video_style: VideoStyle
    style_reasoning: str
    logline: str = Field(description="One sentence: what this video is about and why watch it")
    hook_candidates: list[ClipRef]
    story_beats: list[StoryBeat]
    payoff: str = Field(description="The climax or reveal to build toward, and what not to spoil early")
    pacing_notes: list[str]
    music_mood: list[str]
    clips_to_drop: list[ClipRef]
    gaps: list[str] = Field(description="Missing shots, pickups, or graphics the edit will need")
    editor_checklist: list[str]
    youtube: YouTubePackage
