"""Checks the request shape sent to the SDK, using a stub client."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from test_pipeline import make_analysis

from footage_logger.claude import BRIEF_MAX_TOKENS, CLIP_MAX_TOKENS, ClaudeAnalyst, ClaudeError
from footage_logger.media import ClipInfo
from footage_logger.schemas import Segment, Transcript


class StubStream:
    def __init__(self, response):
        self.response = response

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.response


class StubMessages:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def stream(self, **kw):
        self.calls.append(kw)
        return StubStream(self.response)

    def create(self, **kw):
        # Large max_tokens budgets require streaming in the real SDK, so nothing should call this.
        raise AssertionError("use messages.stream(); the SDK rejects non-streaming calls with big budgets")


def stub_client(response):
    messages = StubMessages(response)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def text_response(text, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


def test_analyze_clip_sends_frames_and_transcript(tmp_path):
    frame = tmp_path / "f.jpg"
    frame.write_bytes(b"\xff\xd8fakejpeg")
    client, messages = stub_client(text_response(make_analysis().model_dump_json()))

    info = ClipInfo(Path("a.mp4"), 10.0, 1920, 1080, 30.0, True)
    transcript = Transcript(language="es", segments=[Segment(start=1, end=2, text="hola")])
    ClaudeAnalyst(client=client).analyze_clip(info, [(1.0, frame)], transcript, "fair vlog")

    call = messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default"
    content = call["messages"][0]["content"]
    assert any(b["type"] == "image" for b in content)
    assert "[1.0-2.0] hola" in content[-1]["text"]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["max_tokens"] == CLIP_MAX_TOKENS


def test_refusal_raises():
    client, _ = stub_client(SimpleNamespace(stop_reason="refusal", stop_details=None, content=[]))
    with pytest.raises(ClaudeError, match="declined"):
        ClaudeAnalyst(client=client).build_brief("[]", None)


def test_truncated_brief_reports_max_tokens_not_json_error():
    # Regression: a brief cut off mid-string used to surface as a pydantic "EOF while parsing" error.
    client, messages = stub_client(text_response('{"video_style":"event_re', stop_reason="max_tokens"))
    with pytest.raises(ClaudeError, match="max_tokens"):
        ClaudeAnalyst(client=client).build_brief("[]", None)
    assert messages.calls[0]["max_tokens"] == BRIEF_MAX_TOKENS


def test_schema_mismatch_raises_claude_error():
    client, _ = stub_client(text_response('{"summary": "only one field"}'))
    with pytest.raises(ClaudeError, match="ClipAnalysis"):
        ClaudeAnalyst(client=client).analyze_clip(ClipInfo(Path("a.mp4"), 1.0, 640, 360, 30.0, False), [], Transcript())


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


def test_usage_is_tracked_per_step_with_cost():
    response = text_response(make_analysis().model_dump_json())
    response.usage = SimpleNamespace(
        input_tokens=1_000_000,
        output_tokens=100_000,
        cache_read_input_tokens=500_000,
        cache_creation_input_tokens=0,
        server_tool_use=None,
    )
    client, _ = stub_client(response)
    analyst = ClaudeAnalyst(client=client)
    info = ClipInfo(Path("a.mp4"), 1.0, 640, 360, 30.0, False)
    analyst.analyze_clip(info, [], Transcript())
    analyst.analyze_clip(info, [], Transcript())

    report = analyst.usage_report()
    clips = report["steps"]["clips"]
    assert clips["requests"] == 2 and clips["output_tokens"] == 200_000
    # 2 x (1M in * $4 + 0.1M out * $20 + 0.5M cache read * $0.20) = 2 x $6.10
    assert clips["cost_usd"] == pytest.approx(12.20)
    assert report["total_cost_usd"] == pytest.approx(12.20)


def test_unknown_model_reports_tokens_without_cost():
    response = text_response(make_analysis().model_dump_json())
    response.usage = SimpleNamespace(input_tokens=10, output_tokens=5)
    client, _ = stub_client(response)
    analyst = ClaudeAnalyst(client=client, model="some-future-model")
    analyst.analyze_clip(ClipInfo(Path("a.mp4"), 1.0, 640, 360, 30.0, False), [], Transcript())
    report = analyst.usage_report()
    assert report["steps"]["clips"]["input_tokens"] == 10
    assert "total_cost_usd" not in report
