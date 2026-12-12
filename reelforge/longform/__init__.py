"""Long-form mode: a 2 to 30 minute landscape video (1920x1080) from a brief.

The pipeline reuses the building blocks of the short-reel mode (reel folder, fingerprints, LLM client, voice providers,
costs, media helpers) and keeps the same two human gates: the script is reviewed before any paid step, and nothing is ever
published. Steps, each ``run(reel, force=False)``:

    new -> script -> [human review] -> voice -> images -> timeline -> render -> check -> package

The unit is the *shot*: a few sentences of narration and one image prompt. The voice is synthesised shot by shot, so the
duration of every shot is measured and no speech recognition is needed to time the picture. ``timeline.json`` of a long-form
reel (``"format": "long-form"``) is the contract between the Python steps and the ffmpeg renderer, see
``docs/timeline-contract.md``.
"""

from __future__ import annotations

import re

from .. import config
from ..reel import Reel, ReelError

MODE = "long-form"
SIZE_RE = re.compile(r"^(\d{3,4})x(\d{3,4})$")
MIN_MINUTES, MAX_MINUTES = 2.0, 30.0


def parse_size(text: str) -> tuple[int, int]:
    m = SIZE_RE.match(text.strip())
    if not m:
        raise ReelError(f"size {text!r}: expected WIDTHxHEIGHT, for example 1920x1080")
    w, h = int(m.group(1)), int(m.group(2))
    if w % 2 or h % 2 or w < 160 or h < 90:
        raise ReelError(f"size {text!r}: width and height must be even, at least 160x90")
    return w, h


def geometry(reel: Reel) -> dict[str, int]:
    """Width, height and frame rate of a long-form reel (stored in its state, defaults from ``config``)."""
    state = reel.state
    return {"width": int(state.get("width", config.LONGFORM_WIDTH)), "height": int(state.get("height", config.LONGFORM_HEIGHT)),
            "fps": int(state.get("fps", config.LONGFORM_FPS))}


def require_longform(reel: Reel) -> None:
    if reel.state.get("mode") != MODE:
        raise ReelError(f"{reel.name} is not a long-form reel (create one with `python -m reelforge long new`)")
