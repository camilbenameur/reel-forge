"""Long-form check: objective measurements of render.mp4 against timeline.json, a contact sheet, qa/report.md.

Errors stop ``long continue`` and ``long all`` before ``package`` (not the ``long package`` command): no video or audio track,
wrong dimensions or frame rate, duration off the timeline by more than half a second, an audio track far shorter than the video.
Warnings do not: loudness away from -14 LUFS, shots whose voice take the voice step flagged. The contact sheet (about 60 frames,
one every few seconds) is for the human render review.
"""

from __future__ import annotations

import logging
import math
import subprocess
from pathlib import Path

from .. import check as short_check
from .. import config, media
from ..check import Result
from ..reel import Reel, ReelError, write_json

log = logging.getLogger("reelforge.longform.check")

DURATION_TOLERANCE_S = 0.5
SHEET_FRAMES = 60
LUFS_TARGET, LUFS_TOLERANCE = short_check.LUFS_TARGET, short_check.LUFS_TOLERANCE


def contact_sheet(video: Path, output: Path, duration: float, columns: int = 10) -> int:
    step = max(1.0, math.ceil(duration / SHEET_FRAMES))
    n = max(1, int(duration // step) + 1)
    rows = math.ceil(n / columns)
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [config.ffmpeg(), "-y", "-v", "error", "-i", str(video), "-an", "-vf", f"fps=1/{step:g},scale=320:180,tile={columns}x{rows}",
           "-frames:v", "1", "-q:v", "3", str(output)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not output.exists():
        raise ReelError(f"contact sheet failed: {proc.stderr.strip()[:300]}")
    return n


def check_against_timeline(info: dict, tl: dict, res: Result) -> None:
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    sound = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if video is None:
        res.errors.append("no video track")
        return
    fps = short_check._fps(video.get("avg_frame_rate") or video.get("r_frame_rate", "0/1"))
    duration = float(info["format"].get("duration") or video.get("duration") or 0)
    expected = tl["durationInFrames"] / tl["fps"]
    res.measures.update({"width": video["width"], "height": video["height"], "fps": round(fps, 3), "duration": round(duration, 3),
                         "expected_duration": round(expected, 3), "codec": video.get("codec_name"), "audio": bool(sound)})
    if (video["width"], video["height"]) != (tl["width"], tl["height"]):
        res.errors.append(f"dimensions {video['width']}x{video['height']} instead of {tl['width']}x{tl['height']}")
    if abs(fps - tl["fps"]) > 0.01:
        res.errors.append(f"{fps:.2f} frames/s instead of {tl['fps']}")
    if abs(duration - expected) > DURATION_TOLERANCE_S:
        res.errors.append(f"duration {duration:.1f} s instead of {expected:.1f} s from the timeline")
    if sound is None:
        res.errors.append("no audio track")
    else:
        audio_duration = float(sound.get("duration") or 0)
        if audio_duration and audio_duration < expected - DURATION_TOLERANCE_S:
            res.errors.append(f"audio lasts {audio_duration:.1f} s for a video of {expected:.1f} s")


def run(reel: Reel, force: bool = False) -> Result:
    video, tl_path = reel.path("render.mp4"), reel.path("timeline.json")
    if not video.exists():
        raise ReelError(f"render.mp4 not found in {reel.folder}: run `render` (or `long continue`)")
    report_md = reel.path("qa", "report.md")
    if reel.is_fresh(report_md, video, tl_path) and not force:
        log.info("qa/report.md is up to date: skipped")
        r = reel.read("qa", "result.json")
        return Result(r["errors"], r["warnings"], r["measures"])
    tl = reel.read("timeline.json")
    res = Result()
    check_against_timeline(short_check.probe(video), tl, res)
    try:
        loud = media.measure_loudness(video)
    except media.MediaError:
        loud = None
    if loud is None:
        res.warnings.append("loudness not measurable")
    else:
        res.measures["lufs"] = loud["lufs"]
        res.measures["true_peak_db"] = loud["true_peak_db"]
        if abs(loud["lufs"] - LUFS_TARGET) > LUFS_TOLERANCE:
            res.warnings.append(f"loudness {loud['lufs']:.1f} LUFS (target {LUFS_TARGET:.0f} +/- {LUFS_TOLERANCE:.0f})")
    for shot_id in (reel.state.get("voice") or {}).get("rejected_shots", []):
        res.warnings.append(f"{shot_id}: the voice take was refused by the checks and kept as the best attempt")
    if not res.errors:
        res.measures["sheet_frames"] = contact_sheet(video, reel.path("qa", "contact-sheet.jpg"), res.measures["duration"])
    write_json(reel.path("qa", "result.json"), {"errors": res.errors, "warnings": res.warnings, "measures": res.measures})
    short_check.write_report(reel, res, None)            # last: a first report.md is taken for a finished step
    reel.mark(report_md, video, tl_path)
    reel.update_state(check={"ok": not res.errors, "errors": len(res.errors), "warnings": len(res.warnings)})
    return res
