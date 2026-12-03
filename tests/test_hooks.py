"""Lifecycle hooks: order of events, isolation of broken hooks, and shell hooks."""

import json
import sys

import pytest
from test_pipeline import FakeAnalyst, FakeTranscriber, make_clip, needs_ffmpeg

from footage_logger.hooks import Hooks, parse_hook_spec, shell_hook
from footage_logger.pipeline import Options, Pipeline


def test_unknown_event_is_rejected():
    with pytest.raises(ValueError, match="Unknown hook event"):
        Hooks().on("clip_finished", lambda e: None)


def test_parse_hook_spec():
    assert parse_hook_spec("run_done = echo hi") == ("run_done", "echo hi")
    with pytest.raises(ValueError):
        parse_hook_spec("run_done")
    with pytest.raises(ValueError):
        parse_hook_spec("nope=echo hi")


def test_broken_hook_is_reported_not_raised():
    lines = []
    hooks = Hooks(log=lines.append)
    seen = []
    hooks.on("clip_done", lambda e: 1 / 0)
    hooks.on("clip_done", lambda e: seen.append(e.data["file"]))
    hooks.emit("clip_done", file="a.mp4")
    assert seen == ["a.mp4"], "later hooks still run after one fails"
    assert any("hook for clip_done failed" in line for line in lines)


def test_shell_hook_gets_event_in_environment(tmp_path):
    out = tmp_path / "env.json"
    script = (
        "import json, os, sys; "
        "json.dump({k: os.environ[k] for k in ('FL_EVENT', 'FL_FILE', 'FL_DATA')}, open(sys.argv[1], 'w'))"
    )
    shell_hook(f'"{sys.executable}" -c "{script}" "{out}"')(
        type("E", (), {"name": "clip_done", "data": {"file": "a.mp4", "usability": 5}})()
    )
    env = json.loads(out.read_text())
    assert env["FL_EVENT"] == "clip_done"
    assert env["FL_FILE"] == "a.mp4"
    assert json.loads(env["FL_DATA"])["usability"] == 5


def test_failing_shell_command_raises_for_hooks_to_report():
    with pytest.raises(RuntimeError, match="exited with code 3"):
        shell_hook(f'"{sys.executable}" -c "raise SystemExit(3)"')(type("E", (), {"name": "x", "data": {}})())


@needs_ffmpeg
def test_pipeline_emits_events_in_order(tmp_path):
    footage = tmp_path / "footage"
    footage.mkdir()
    make_clip(footage / "a.mp4")
    make_clip(footage / "tap.mp4", duration=0.3)

    events = []
    hooks = Hooks(log=lambda _: None)
    for name in ("run_start", "clip_start", "clip_done", "clip_skipped", "brief_done", "run_done"):
        hooks.on(name, lambda e: events.append((e.name, e.data)))

    Pipeline(
        FakeAnalyst(), FakeTranscriber(), tmp_path / "log", Options(frames=2), log=lambda _: None, hooks=hooks
    ).run(footage)

    names = [n for n, _ in events]
    assert names == [
        "run_start",
        "clip_start",
        "clip_done",
        "clip_start",
        "clip_skipped",
        "brief_done",
        "run_done",
    ]
    done = dict(events)["run_done"]
    assert done["ok"] is True and done["logged"] == 1 and done["skipped"] == 1


@needs_ffmpeg
def test_run_done_fires_even_when_brief_fails(tmp_path):
    footage = tmp_path / "footage"
    footage.mkdir()
    make_clip(footage / "a.mp4")

    class BrokenBrief(FakeAnalyst):
        def build_brief(self, *a, **kw):
            raise RuntimeError("boom")

    done = []
    hooks = Hooks(log=lambda _: None)
    hooks.on("run_done", lambda e: done.append(e.data))
    pipe = Pipeline(
        BrokenBrief(), FakeTranscriber(), tmp_path / "log", Options(frames=2), log=lambda _: None, hooks=hooks
    )
    with pytest.raises(RuntimeError, match="boom"):
        pipe.run(footage)
    assert done and done[0]["ok"] is False
