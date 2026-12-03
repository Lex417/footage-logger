"""Human-readable Markdown report built from the brief and clip logs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .schemas import ClipLog, ClipRef, ProjectBrief

if TYPE_CHECKING:
    from .claude import ResearchNotes


def ts(seconds: float) -> str:
    seconds = max(0, round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _when(seconds: float | None) -> str:
    return "-" if seconds is None else ts(seconds)


def _ref(r: ClipRef) -> str:
    return f"`{r.file}` {ts(r.start_s)}-{ts(r.end_s)}: {r.note}"


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in items) or "- (none)"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_report(brief: ProjectBrief, logs: list[ClipLog], research: ResearchNotes | None = None) -> str:
    yt = brief.youtube
    total = sum(c.duration_s for c in logs)
    out: list[str] = [
        "# Pre-edit brief",
        "",
        f"**Style:** {brief.video_style.replace('_', ' ')}. {brief.style_reasoning}",
        "",
        f"**Logline:** {brief.logline}",
        "",
        (
            f"**Footage:** {len(logs)} clips, {total / 60:.1f} min. "
            f"**Target length:** about {yt.recommended_length_min:g} min."
        ),
        "",
        "## Hook candidates",
        _bullets([_ref(r) for r in brief.hook_candidates]),
        "",
        "## Story beats",
    ]
    for i, beat in enumerate(brief.story_beats, 1):
        out += [
            f"### {i}. {beat.name} (~{beat.target_duration_s:.0f}s)",
            beat.purpose,
            "",
            _bullets([_ref(r) for r in beat.clips]),
            "",
        ]
    out += [
        "## Payoff",
        brief.payoff,
        "",
        "## Pacing",
        _bullets(brief.pacing_notes),
        "",
        "## Music mood",
        _bullets(brief.music_mood),
        "",
        "## Drop these",
        _bullets([_ref(r) for r in brief.clips_to_drop]),
        "",
        "## Gaps to fill",
        _bullets(brief.gaps),
        "",
        "## Editor checklist",
        "\n".join(f"- [ ] {i}" for i in brief.editor_checklist),
        "",
        f"## YouTube package ({yt.language})",
        "### Title options",
        _bullets(yt.title_options),
        "",
        "### Description",
        "```",
        yt.description,
        "```",
        "",
        "### Chapters (draft)",
        "```",
        "\n".join(yt.chapters_draft),
        "```",
        "",
        "### Tags",
        ", ".join(yt.tags),
        "",
        "### Hashtags",
        " ".join(yt.hashtags),
        "",
        "### Keywords",
        "| Term | Intent | Evidence |",
        "|---|---|---|",
        *(f"| {_cell(k.term)} | {_cell(k.search_intent)} | {_cell(k.evidence)} |" for k in yt.keywords),
        "",
        "### Thumbnail concepts",
        _bullets(yt.thumbnail_concepts),
        "",
        f"**Audience:** {yt.target_audience}",
        "",
        "### Publishing tips",
        _bullets(yt.publish_tips),
        "",
        "### Research insights",
        _bullets(
            [f"{i.insight}" + (f" ([source]({i.source_url}))" if i.source_url else "") for i in yt.research_insights]
        ),
        "",
    ]
    if research is None:
        out += ["> Research was skipped, so keywords and insights are unverified.", ""]

    out += [
        "## Clip log",
        "| Clip | Length | Type | Use | Energy | Audio | Summary |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in sorted(logs, key=lambda c: c.file):
        out.append(
            f"| `{c.file}` | {ts(c.duration_s)} | {c.clip_type} | {c.usability}/5 | "
            f"{c.energy}/5 | {c.audio_quality} | {_cell(c.summary)} |"
        )

    prices = [(c.file, p) for c in logs for p in c.prices]
    if prices:
        out += ["", "## Prices mentioned", "| Clip | Time | Item | Price |", "|---|---|---|---|"]
        out += [f"| `{f}` | {_when(p.timestamp_s)} | {_cell(p.item)} | {_cell(p.price)} |" for f, p in prices]
    return "\n".join(out) + "\n"
