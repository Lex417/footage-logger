"""Local speech-to-text with faster-whisper (free, runs offline)."""

from __future__ import annotations

import numpy as np

from .schemas import Segment, Transcript


class Transcriber:
    def __init__(
        self,
        model_size: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        language: str | None = None,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel  # heavy import, load on first use

            self._model = WhisperModel(self.model_size, device=self.device, compute_type=self.compute_type)
        return self._model

    def transcribe(self, audio: np.ndarray) -> Transcript:
        if audio.size == 0:
            return Transcript()
        segments, info = self._load().transcribe(
            audio,
            language=self.language,
            vad_filter=True,  # skips silence, cuts down on hallucinated text
            condition_on_previous_text=False,
        )
        return Transcript(
            language=info.language,
            segments=[Segment(start=round(s.start, 2), end=round(s.end, 2), text=s.text) for s in segments],
        )
