"""Checks the request shape sent to the SDK, using a stub client."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from test_pipeline import make_analysis

from footage_logger.claude import ClaudeAnalyst, ClaudeError
from footage_logger.media import ClipInfo
from footage_logger.schemas import Segment, Transcript


class StubMessages:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def parse(self, **kw):
        self.calls.append(kw)
        return self.response

    def create(self, **kw):
        self.calls.append(kw)
        return self.response


def stub_client(response):
    messages = StubMessages(response)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def test_analyze_clip_sends_frames_and_transcript(tmp_path):
    frame = tmp_path / "f.jpg"
    frame.write_bytes(b"\xff\xd8fakejpeg")
    client, messages = stub_client(SimpleNamespace(stop_reason="end_turn", parsed_output=make_analysis()))

    info = ClipInfo(Path("a.mp4"), 10.0, 1920, 1080, 30.0, True)
    transcript = Transcript(language="es", segments=[Segment(start=1, end=2, text="hola")])
    ClaudeAnalyst(client=client).analyze_clip(info, [(1.0, frame)], transcript, "fair vlog")

    call = messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default"
    content = call["messages"][0]["content"]
    assert any(b["type"] == "image" for b in content)
    assert "[1.0-2.0] hola" in content[-1]["text"]


def test_refusal_raises():
    client, _ = stub_client(SimpleNamespace(stop_reason="refusal", stop_details=None, parsed_output=None))
    with pytest.raises(ClaudeError):
        ClaudeAnalyst(client=client).build_brief("[]", None)


def test_research_collects_sources():
    response = SimpleNamespace(
        stop_reason="end_turn",
        content=[
            SimpleNamespace(type="web_search_tool_result", content=[SimpleNamespace(url="https://a.com")]),
            SimpleNamespace(type="text", text="Use Spanish titles.", citations=[SimpleNamespace(url="https://b.com")]),
        ],
    )
    client, messages = stub_client(response)
    notes = ClaudeAnalyst(client=client).research("digest")
    assert notes.text == "Use Spanish titles."
    assert notes.sources == ["https://a.com", "https://b.com"]
    assert messages.calls[0]["tools"][0]["type"] == "web_search_20260209"
