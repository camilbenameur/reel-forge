"""Long-form timeline: the contract between the Python steps and the ffmpeg renderer (``docs/timeline-contract.md``).

Built from the script, the measured voice takes and the image manifest. Times are seconds from the start; the shots tile
the video without gap (a shot lasts until the next one starts), the last one ends with the audio.
"""

from __future__ import annotations

from typing import Any

from ..reel import Reel, ReelError
from . import geometry
from . import script as script_mod

VERSION = 1
FORMAT = "long-form"
ZOOM = 0.06                 # slow push-in (or pull-out) over the shot: 6 % of the frame


def build(reel: Reel) -> dict[str, Any]:
    script = script_mod.load(reel)
    takes = reel.read("voice", "takes.json")
    manifest = reel.read("images", "manifest.json")
    geo = geometry(reel)
    fps = geo["fps"]
    flat = script_mod.shots(script)
    by_id = {t["id"]: t for t in takes["shots"]}
    shots, sections, order = [], {}, []
    for n, shot in enumerate(flat):
        take, image = by_id.get(shot["id"]), manifest.get(shot["id"])
        if take is None or image is None:
            raise ReelError(f"timeline: {shot['id']} has no voice take or no image (run `voice` and `images` again)")
        start = take["start"]
        end = round(start + take["duration"], 4)
        zoom = [1.0, 1.0 + ZOOM] if n % 2 == 0 else [1.0 + ZOOM, 1.0]
        shots.append({"id": shot["id"], "section": shot["section"], "start": start, "end": end,
                      "speechEnd": round(start + take["speech"], 4), "text": shot["narration"], "image": image["file"],
                      "zoom": zoom})
        if shot["section"] not in sections:
            sections[shot["section"]] = {"id": shot["section"], "start": start, "end": end}
            order.append(shot["section"])
        sections[shot["section"]]["end"] = end
    titles = {s["id"]: s["title"] for s in script["sections"]}
    total = shots[-1]["end"]
    return {"version": VERSION, "format": FORMAT, "fps": fps, "width": geo["width"], "height": geo["height"],
            "durationInFrames": round(total * fps), "language": script.get("language", reel.language), "audio": "voice.wav",
            "title": script["title"], "sections": [{**sections[i], "title": titles[i]} for i in order], "shots": shots}


def validate(tl: Any) -> list[str]:
    """Contract errors of a long-form timeline (empty when valid)."""
    if not isinstance(tl, dict):
        return ["timeline is not an object"]
    errors = []
    if tl.get("version") != VERSION or tl.get("format") != FORMAT:
        errors.append(f"version must be {VERSION} and format {FORMAT!r}")
    for key in ("fps", "width", "height", "durationInFrames"):
        if not isinstance(tl.get(key), int) or tl[key] <= 0:
            errors.append(f"{key} must be a positive integer")
    shots = tl.get("shots")
    if not isinstance(shots, list) or not shots:
        return errors + ["shots must be a non-empty list"]
    previous = 0.0
    for shot in shots:
        sid = shot.get("id", "?")
        if abs(shot.get("start", -1) - previous) > 1e-3:
            errors.append(f"{sid}: starts at {shot.get('start')} but the previous shot ended at {previous}")
        if not shot.get("end", 0) > shot.get("start", 0):
            errors.append(f"{sid}: ends before it starts")
        if not shot.get("start", 0) <= shot.get("speechEnd", -1) <= shot.get("end", 0):
            errors.append(f"{sid}: speechEnd outside the shot")
        if not shot.get("image") or not shot.get("text"):
            errors.append(f"{sid}: image and text are required")
        previous = shot.get("end", previous)
    if isinstance(tl.get("fps"), int) and tl["fps"] > 0 and abs(previous * tl["fps"] - tl.get("durationInFrames", 0)) > 1:
        errors.append("durationInFrames does not match the end of the last shot")
    return errors


def run(reel: Reel, force: bool = False) -> dict[str, Any]:
    out = reel.path("timeline.json")
    inputs: tuple = (reel.path("script.json"), reel.path("voice", "takes.json"), reel.path("images", "manifest.json"),
                     str(sorted(geometry(reel).items())))
    if reel.is_fresh(out, *inputs) and not force:
        return reel.read("timeline.json")
    tl = build(reel)
    errors = validate(tl)
    if errors:
        raise ReelError("timeline contract broken: " + " ; ".join(errors[:5]))
    reel.invalidate(out)
    reel.write(tl, "timeline.json")
    reel.mark(out, *inputs)
    reel.update_state(timeline={"duration": round(tl["durationInFrames"] / tl["fps"], 2), "shots": len(tl["shots"])})
    return tl
