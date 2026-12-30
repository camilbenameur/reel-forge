"""Long-form package: ``metadata.json`` (title, description with chapters, tags), ``thumbnail.jpg``, ``qa/compliance.md``.

Nothing is published. The description ends with the AI disclosure computed from the reference voice provenance (same rule as
the short mode), and lists the chapters (one per section, the first at 0:00) and the sources of the script. The compliance
checklist is for the person who publishes; an existing one is never overwritten.
"""

from __future__ import annotations

from typing import Any

from .. import media, package as short_package
from ..reel import Reel, ReelError, write_text_atomic
from . import script as script_mod

THUMBNAIL_AT_S = 3.0
CHAPTER_MIN_S = 10.0         # platforms need chapters of at least 10 seconds
COMPLIANCE = """# Before publishing

Nothing is published by the tool. Tick each box by hand.

- [ ] Watched `render.mp4` end to end with sound; `qa/report.md` read
- [ ] Every claim of the narration checked against the sources listed in `metadata.json`
- [ ] AI disclosure ticked on the platform (synthetic voice, generated images) and kept in the description
- [ ] Voice: invented reference, or a cloned voice whose owner gave written consent (`voice-reference/reference.consent`)
- [ ] Licences of images, music and fonts noted; no real person depicted
- [ ] Title, description and thumbnail proofread
"""


def chapters(tl: dict[str, Any]) -> list[dict[str, Any]]:
    """Chapters from the sections; a section shorter than ``CHAPTER_MIN_S`` is merged into the previous chapter, and
    a section that starts before the previous chapter has lasted that long (short opening) is merged too."""
    out: list[dict[str, Any]] = []
    for section in tl["sections"]:
        if out and (section["end"] - section["start"] < CHAPTER_MIN_S or section["start"] - out[-1]["start"] < CHAPTER_MIN_S):
            continue
        out.append({"start": 0.0 if not out else section["start"], "title": section["title"]})
    return out


def timestamp(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def description(script: dict[str, Any], tl: dict[str, Any], language: str) -> str:
    parts = [script["description"].strip(), "\n".join(f"{timestamp(c['start'])} {c['title']}" for c in chapters(tl))]
    if script.get("sources"):
        parts.append("\n".join(f"- {s['title']}" + (f" {s['url']}" if s.get("url") else "") for s in script["sources"]))
    parts.append(short_package.disclosure(language))
    return "\n\n".join(parts) + "\n"


def run(reel: Reel, force: bool = False) -> dict[str, Any]:
    script = script_mod.load(reel)
    tl = reel.read("timeline.json")
    language = reel.language
    out = reel.path("metadata.json")
    current_disclosure = short_package.disclosure(language)
    stale = out.is_file() and current_disclosure not in reel.read("metadata.json").get("description", "")
    if not reel.is_fresh(out, reel.path("script.json"), reel.path("timeline.json")) or stale or force:
        reel.write({"title": script["title"], "description": description(script, tl, language), "tags": script["tags"],
                    "language": language, "chapters": [{"start": c["start"], "title": c["title"]} for c in chapters(tl)],
                    "sources": script.get("sources", []), "disclosure": short_package.reference_kind(),
                    "duration": round(tl["durationInFrames"] / tl["fps"], 2)}, "metadata.json")
        reel.mark(out, reel.path("script.json"), reel.path("timeline.json"))
    compliance = reel.path("qa", "compliance.md")
    if not compliance.exists():
        write_text_atomic(compliance, COMPLIANCE)
    video, thumb = reel.path("render.mp4"), reel.path("thumbnail.jpg")
    warnings = []
    if video.exists():
        if not reel.is_fresh(thumb, video) or force:
            reel.invalidate(thumb)
            try:
                media.run([media.find_binary("ffmpeg"), "-y", "-v", "error", "-ss", f"{min(THUMBNAIL_AT_S, tl['durationInFrames'] / tl['fps'] / 2):.2f}",
                           "-i", str(video), "-frames:v", "1", "-q:v", "2", str(thumb)])
            except media.MediaError as exc:
                raise ReelError(f"thumbnail extraction failed: {str(exc)[:300]}") from exc
            reel.mark(thumb, video)
    else:
        warnings.append("render.mp4 missing: no thumbnail")
    result = {"metadata": "metadata.json", "thumbnail": "thumbnail.jpg" if thumb.exists() else None, "warnings": warnings}
    reel.update_state(package=result)
    return result
