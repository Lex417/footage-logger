"""All calls to the Claude API live here."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from .media import ClipInfo
from .prompts import BRIEF_SYSTEM, CLIP_SYSTEM, RESEARCH_SYSTEM
from .schemas import ClipAnalysis, ProjectBrief, Transcript

DEFAULT_MODEL = "claude-opus-5-5"
# On a safety-classifier decline, the API re-runs the request on a fallback model.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Output budgets per step. Adaptive thinking spends from the same budget, so the brief (big schema,
# high effort) needs far more room than one clip. Opus 5.5 allows up to 128K output tokens.
CLIP_MAX_TOKENS = 16_000
RESEARCH_MAX_TOKENS = 32_000
BRIEF_MAX_TOKENS = 64_000

T = TypeVar("T", bound=BaseModel)


class ClaudeError(RuntimeError):
    pass


@dataclass
class ResearchNotes:
    text: str
    sources: list[str] = field(default_factory=list)


def _system(text: str) -> list[dict]:
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


def _image_block(path: Path) -> dict:
    data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


def _check(response) -> None:
    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        raise ClaudeError(f"Request was declined: {getattr(details, 'explanation', '') or 'no details'}")
    if response.stop_reason == "max_tokens":
        raise ClaudeError("Response hit max_tokens before finishing; try fewer clips or frames.")


def _json_format(schema: type[BaseModel]) -> dict:
    return {"type": "json_schema", "schema": anthropic.transform_schema(schema.model_json_schema())}


class ClaudeAnalyst:
    def __init__(self, client: anthropic.Anthropic | None = None, model: str = DEFAULT_MODEL) -> None:
        self.client = client or anthropic.Anthropic()
        self.model = model

    def _parse(self, schema: type[T], system: str, content: list[dict] | str, effort: str, max_tokens: int) -> T:
        # Streamed so large budgets don't hit HTTP timeouts. The schema goes in output_config rather than
        # output_format so we can check stop_reason *before* parsing: a truncated reply is half a JSON
        # document, and parsing it first would hide the real cause behind a JSON error.
        with self.client.beta.messages.stream(
            model=self.model,
            max_tokens=max_tokens,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            system=_system(system),
            messages=[{"role": "user", "content": content}],
            output_config={"effort": effort, "format": _json_format(schema)},
        ) as stream:
            response = stream.get_final_message()
        _check(response)
        text = "".join(b.text for b in response.content if b.type == "text")
        if not text:
            raise ClaudeError("Claude returned no structured output.")
        try:
            return schema.model_validate_json(text)
        except ValidationError as e:
            raise ClaudeError(f"Claude's output did not match {schema.__name__}: {e}") from e

    # ------------------------------------------------------------ per clip

    def analyze_clip(
        self,
        info: ClipInfo,
        frames: list[tuple[float, Path]],
        transcript: Transcript,
        context: str = "",
    ) -> ClipAnalysis:
        content: list[dict] = [
            {
                "type": "text",
                "text": (
                    f"Clip: {info.path.name}\n"
                    f"Duration: {info.duration_s:.1f}s, {info.width}x{info.height} "
                    f"({info.orientation}), {info.fps} fps, audio: {'yes' if info.has_audio else 'no'}\n"
                    f"Creator context: {context or 'none given'}\n\n"
                    f"Frames sampled from the clip follow."
                ),
            }
        ]
        for t, path in frames:
            content.append({"type": "text", "text": f"Frame at {t:.1f}s"})
            content.append(_image_block(path))
        content.append(
            {
                "type": "text",
                "text": f"Transcript (detected language: {transcript.language or 'unknown'}):\n"
                f"{transcript.as_prompt_text()}\n\nLog this clip.",
            }
        )
        return self._parse(ClipAnalysis, CLIP_SYSTEM, content, effort="medium", max_tokens=CLIP_MAX_TOKENS)

    # ------------------------------------------------------------ research

    def research(self, footage_digest: str, context: str = "", max_searches: int = 8) -> ResearchNotes:
        messages: list[dict] = [
            {
                "role": "user",
                "content": (
                    f"Creator context: {context or 'none given'}\n\n"
                    f"Summary of the raw footage for the upcoming video:\n{footage_digest}\n\n"
                    "Research what will help this video perform on YouTube."
                ),
            }
        ]
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches}]

        for _ in range(5):  # server-side search loops can pause; resume a few times at most
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=RESEARCH_MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                system=_system(RESEARCH_SYSTEM),
                messages=messages,
                tools=tools,
                output_config={"effort": "high"},
            )
            if response.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": response.content})
        _check(response)

        text_parts, sources = [], []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
                for c in getattr(block, "citations", None) or []:
                    url = getattr(c, "url", None)
                    if url and url not in sources:
                        sources.append(url)
            elif block.type == "web_search_tool_result" and isinstance(block.content, list):
                for r in block.content:
                    url = getattr(r, "url", None)
                    if url and url not in sources:
                        sources.append(url)
        return ResearchNotes(text="".join(text_parts).strip(), sources=sources)

    # --------------------------------------------------------------- brief

    def build_brief(self, clip_log_json: str, research: ResearchNotes | None, context: str = "") -> ProjectBrief:
        research_text = (
            f"{research.text}\n\nSources:\n" + "\n".join(research.sources)
            if research and research.text
            else "(no research was run; mark keywords as unverified)"
        )
        content = (
            f"Creator context: {context or 'none given'}\n\n"
            f"<clip_log>\n{clip_log_json}\n</clip_log>\n\n"
            f"<research_notes>\n{research_text}\n</research_notes>\n\n"
            "Write the pre-edit brief."
        )
        return self._parse(ProjectBrief, BRIEF_SYSTEM, content, effort="high", max_tokens=BRIEF_MAX_TOKENS)
