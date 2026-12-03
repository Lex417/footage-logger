"""Lifecycle hooks: run your own code before, during and after a pipeline run.

Two ways to hook in:

* Python: ``hooks.on("clip_done", lambda e: print(e.data["file"]))``
* Shell, from the CLI: ``--on run_done="start report.md"``. The command gets the event as
  environment variables: ``FL_EVENT``, ``FL_DATA`` (all fields as JSON) and one ``FL_<FIELD>``
  per simple field, e.g. ``FL_FILE`` or ``FL_REPORT``.

A hook that raises or exits non-zero is reported and ignored: hooks never sink a run.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

EVENTS = (
    "run_start",  # folder, clips
    "clip_start",  # file, index, total
    "clip_done",  # file, usability, clip_type
    "clip_skipped",  # file, reason
    "clip_failed",  # file, error
    "brief_done",  # report, brief
    "run_done",  # out, ok, logged, skipped, failed (fires even when the run errors)
)


@dataclass
class HookEvent:
    name: str
    data: dict = field(default_factory=dict)


Handler = Callable[[HookEvent], None]


class Hooks:
    def __init__(self, log: Callable[[str], None] = print) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self.log = log

    def on(self, event: str, handler: Handler) -> Handler:
        if event not in EVENTS:
            raise ValueError(f"Unknown hook event {event!r}. Choose from: {', '.join(EVENTS)}")
        self._handlers[event].append(handler)
        return handler

    def emit(self, event: str, **data) -> None:
        payload = HookEvent(event, data)
        for handler in self._handlers.get(event, []):
            try:
                handler(payload)
            except Exception as e:  # noqa: BLE001 - a broken hook must not stop the pipeline
                self.log(f"    hook for {event} failed: {e}")


def _env_for(event: HookEvent) -> dict[str, str]:
    env = dict(os.environ, FL_EVENT=event.name, FL_DATA=json.dumps(event.data, ensure_ascii=False, default=str))
    for key, value in event.data.items():
        if isinstance(value, (str, int, float, bool)):
            env[f"FL_{key.upper()}"] = str(value)
    return env


def shell_hook(command: str, timeout_s: float = 120) -> Handler:
    """A handler that runs ``command`` in the system shell with the event in its environment."""

    def run(event: HookEvent) -> None:
        result = subprocess.run(command, shell=True, env=_env_for(event), timeout=timeout_s, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"`{command}` exited with code {result.returncode}")

    return run


def parse_hook_spec(spec: str) -> tuple[str, str]:
    """Split ``"event=command"`` from the CLI into its parts."""
    event, sep, command = spec.partition("=")
    event, command = event.strip(), command.strip()
    if not sep or not command:
        raise ValueError(f"Hook must look like EVENT=COMMAND, got {spec!r}")
    if event not in EVENTS:
        raise ValueError(f"Unknown hook event {event!r}. Choose from: {', '.join(EVENTS)}")
    return event, command
