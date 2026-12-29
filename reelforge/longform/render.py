"""Long-form render: one ffmpeg segment per shot, concatenated, with the voice and an SRT file.

Each shot is its still image with a slow, jitter-free push-in or pull-out (ffmpeg's ``perspective`` filter with floating
point corners and cubic interpolation: a ``zoompan`` on the same image trembles visibly). Shot boundaries are the shot starts
of ``timeline.json`` rounded once to a frame, so the picture never drifts from the voice however long the video is.
Segments are cached by content (image, size, frame count, zoom): re-rendering after an edit redoes only the shots that changed.

Outputs: ``render.mp4`` (h264 crf 20, aac 192 kb/s, faststart) and ``subtitles.srt`` (cues cut from the narration and timed in
proportion to the characters over the spoken part of each shot).
"""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

from .. import config, media
from ..reel import Reel, ReelError, write_text_atomic
from . import timeline as timeline_mod

log = logging.getLogger("reelforge.longform.render")

CRF = "20"
RENDER_VERSION = 1             # bump when the look of a segment changes (invalidates the segment cache)
SRT_LINE_CHARS = 42
SRT_CUE_CHARS = 2 * SRT_LINE_CHARS
COLOR_ARGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
SET_BT709 = "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"


def frame_counts(shots: list[dict[str, Any]], fps: int) -> list[int]:
    """Frames per shot: boundaries are the shot starts rounded once (no cumulative drift)."""
    bounds = [0] + [round(s["start"] * fps) for s in shots[1:]] + [round(shots[-1]["end"] * fps)]
    return [max(1, bounds[i + 1] - bounds[i]) for i in range(len(shots))]


def zoom_filter(frames: int, zoom: list[float], width: int, height: int) -> str:
    """Centred zoom from ``zoom[0]`` to ``zoom[1]`` over ``frames`` frames with floating corners (no per-frame rounding)."""
    den = max(frames - 1, 1)
    z = f"({zoom[0]:.6f}+({zoom[1] - zoom[0]:.6f})*on/{den})"
    x0, y0 = f"(W*(1-1/{z})/2)", f"(H*(1-1/{z})/2)"
    return (f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,"
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
            f"perspective=x0='{x0}':y0='{y0}':x1='W-{x0}':y1='{y0}':x2='{x0}':y2='H-{y0}':x3='W-{x0}':y3='H-{y0}':"
            f"interpolation=cubic:eval=frame,format=yuv420p,{SET_BT709}")


def _ffmpeg(*args: str) -> None:
    media.run([config.ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *args])


def segment_digest(image: Path, frames: int, zoom: list[float], width: int, height: int, fps: int) -> str:
    h = hashlib.sha256()
    h.update(f"{RENDER_VERSION}|{frames}|{zoom}|{width}x{height}|{fps}|".encode())
    h.update(image.read_bytes())
    return h.hexdigest()[:20]


def render_segment(image: Path, out: Path, frames: int, zoom: list[float], width: int, height: int, fps: int) -> None:
    tmp = out.with_name(out.stem + ".part.mp4")
    _ffmpeg("-loop", "1", "-framerate", str(fps), "-i", str(image), "-vf", zoom_filter(frames, zoom, width, height),
            "-frames:v", str(frames), "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", CRF, "-pix_fmt", "yuv420p",
            *COLOR_ARGS, str(tmp))
    tmp.replace(out)


# --- subtitles -------------------------------------------------------------------------------------------------------------------

def split_cues(text: str, limit: int = SRT_CUE_CHARS) -> list[str]:
    """Cut a narration into cues of at most ``limit`` characters, on sentence ends first, then on words."""
    cues: list[str] = []
    for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):
        current = ""
        for word in sentence.split():
            if current and len(current) + 1 + len(word) > limit:
                cues.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        if current:
            cues.append(current)
    merged: list[str] = []
    for cue in cues:                    # a short cue joins the previous one when they fit together
        if merged and len(merged[-1]) + 1 + len(cue) <= limit:
            merged[-1] = f"{merged[-1]} {cue}"
        else:
            merged.append(cue)
    return merged


def wrap(cue: str, width: int = SRT_LINE_CHARS) -> str:
    if len(cue) <= width:
        return cue
    middle = cue.rfind(" ", 0, min(len(cue) - 1, width + 1))
    return cue if middle <= 0 else f"{cue[:middle]}\n{cue[middle + 1:]}"


def stamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def srt(tl: dict[str, Any]) -> str:
    out, n = [], 0
    for shot in tl["shots"]:
        cues = split_cues(shot["text"])
        total = sum(len(c) for c in cues) or 1
        t = shot["start"]
        span = max(shot["speechEnd"] - shot["start"], 0.1)
        for cue in cues:
            d = span * len(cue) / total
            n += 1
            out.append(f"{n}\n{stamp(t)} --> {stamp(t + d)}\n{wrap(cue)}\n")
            t += d
    return "\n".join(out)


# --- the step --------------------------------------------------------------------------------------------------------------------

def run(reel: Reel, force: bool = False) -> str:
    out = reel.path("render.mp4")
    tl_path, voice = reel.path("timeline.json"), reel.path("voice.wav")
    manifest = reel.path("images", "manifest.json")             # a new picture under the same name must redo the render
    if not tl_path.exists():
        raise ReelError(f"timeline.json not found in {reel.folder}: run `timeline` first")
    if reel.is_fresh(out, tl_path, voice, manifest) and not force:
        log.info("render.mp4 is up to date: skipped")
        return str(out)
    tl = reel.read("timeline.json")
    errors = timeline_mod.validate(tl)
    if errors:
        raise ReelError("timeline contract broken: " + " ; ".join(errors[:5]))
    fps, width, height = tl["fps"], tl["width"], tl["height"]
    counts = frame_counts(tl["shots"], fps)
    segments = []
    for shot, frames in zip(tl["shots"], counts):
        image = reel.path(*shot["image"].split("/"))
        if not image.is_file():
            raise ReelError(f"render: image missing for {shot['id']}: {image}")
        seg = reel.path("segments", f"{shot['id']}-{segment_digest(image, frames, shot['zoom'], width, height, fps)}.mp4")
        if not seg.exists():
            seg.parent.mkdir(parents=True, exist_ok=True)
            log.info("render: %s (%d frames)", shot["id"], frames)
            try:
                render_segment(image, seg, frames, shot["zoom"], width, height, fps)
            except media.MediaError as exc:
                raise ReelError(f"render: {shot['id']}: {str(exc)[:400]}") from exc
        segments.append(seg)
    keep = {s.name for s in segments}
    for old in reel.path("segments").glob("*.mp4"):
        if old.name not in keep:
            old.unlink(missing_ok=True)             # segments of shots that changed or disappeared
    listing = reel.path("segments", "list.txt")
    listing.write_text("".join(f"file '{s.resolve().as_posix()}'\n" for s in segments), encoding="utf-8")
    silent = reel.path("segments", "video.mp4")
    seconds = sum(counts) / fps
    try:
        _ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(silent))
        tmp = out.with_name("render.part.mp4")
        _ffmpeg("-i", str(silent), "-i", str(voice), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(tmp))
    except media.MediaError as exc:
        raise ReelError(f"render: assembly failed: {str(exc)[:400]}") from exc
    write_text_atomic(reel.path("subtitles.srt"), srt(tl))
    tmp.replace(out)                            # last: a first render.mp4 is taken for a finished step
    reel.mark(out, tl_path, voice, manifest)
    reel.update_state(render={"duration": round(seconds, 2), "segments": len(segments)})
    return str(out)
