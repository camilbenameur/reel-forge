"""Shared test helpers (fake voice outputs, fake speech recognition) and pytest fixtures.

In a conftest.py:    pytest_plugins = ["reelforge.testing"]

Fixtures: isolated_env (autouse), fake_whisper. The fake GPU provider lives next to its adapter in reelforge/gpu/providers/. None of
them touches the network. This module imports pytest, so the package itself never imports it.
"""

from __future__ import annotations

import base64
import io
from typing import Callable

import numpy as np
import pytest
import soundfile as sf

SECONDS_PER_WORD = 0.35


def flac(duration=0.5, rate=24000):
    buf = io.BytesIO()
    sf.write(buf, 0.1 * np.sin(np.arange(int(duration * rate)) / 9.0), rate, format="FLAC", subtype="PCM_16")
    return buf.getvalue()


def _segment(request_segment: dict, duration: float) -> dict:
    return {"audio_b64": base64.b64encode(flac(duration)).decode(), "sample_rate": 24000, "duration_s": duration,
            "compute_s": 1.0, "seed": request_segment.get("seed"), "cap_reached": False, "audio_dropped": False}


def duration_for_text(text: str) -> float:
    """Simulated duration of a text: SECONDS_PER_WORD per word, at least 0.2 s."""
    return max(0.2, len(text.split()) * SECONDS_PER_WORD)


def fixed_voice_output(duration: float = 0.5) -> Callable[[str, dict], dict]:
    def output(function, request):
        return {"ok": True, "segments": [_segment(s, duration) for s in request["segments"]], "gpu": "NVIDIA RTX A4500"}
    return output


def voice_output(function, request):
    """Output of the voice functions: one 24 kHz FLAC per segment, duration proportional to the number of words."""
    if function == "voice_design":
        cands = [_segment({"seed": g}, duration_for_text(request["text"])) for g in request.get("seeds") or [0]]
        return {"ok": True, "candidates": cands, "gpu": "NVIDIA RTX A4500"}
    segs = [_segment(s, duration_for_text(s["text"])) for s in request["segments"]]
    return {"ok": True, "segments": segs, "gpu": "NVIDIA RTX A4500"}


# --- pytest fixtures ---------------------------------------------------------------------------------------------------

def _to_clear(name: str) -> bool:
    from .gpu import registry
    return name.startswith(("REELFORGE_", "ANTHROPIC") + registry.env_prefixes())


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path_factory):
    """No REELFORGE_*, ANTHROPIC* or GPU-provider variable of the machine leaks into a test; the home directory is a fake one
    (the real ~/.config/reelforge is never read, the real GPU ledger never written)."""
    import os
    for name in [n for n in os.environ if _to_clear(n)]:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    return home


# --- fake speech recognition -----------------------------------------------------------------------------------------------

class FakeWhisper:
    """Stands for the recognition engine (no model, no download). Given the texts the audio can contain, it answers with the
    words of the text whose simulated duration (SECONDS_PER_WORD per word, as in ``voice_output``) is the closest to the
    duration of the audio file, or of all the texts together, spread evenly over the file. ``fixed``: words returned as they
    are (a list of ``recognition.Word``), whatever the audio. ``calls`` counts the transcriptions."""

    def __init__(self, texts: list[str] | None = None, fixed: list | None = None):
        self.texts = list(texts or [])
        self.fixed = fixed
        self.calls = 0

    def __call__(self, path, language, model):
        from .recognition import Word
        self.calls += 1
        if self.fixed is not None:
            return list(self.fixed)
        info = sf.info(str(path))
        duration = info.frames / info.samplerate
        candidates = [t.split() for t in self.texts]
        if len(candidates) > 1:
            candidates.append([w for c in candidates for w in c])
        if not candidates:
            return []
        words = min(candidates, key=lambda c: abs(len(c) * SECONDS_PER_WORD - duration))
        step = duration / max(len(words), 1)
        return [Word(w, i * step, (i + 1) * step) for i, w in enumerate(words)]


@pytest.fixture
def fake_whisper(monkeypatch):
    """Replace the local recognition engine by a ``FakeWhisper`` (set ``.texts`` or ``.fixed`` in the test)."""
    from . import recognition
    fake = FakeWhisper()
    monkeypatch.setattr(recognition, "local_engine", fake)
    return fake
