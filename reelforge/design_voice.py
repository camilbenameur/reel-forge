"""The ``design-voice`` command: invents the reference voice (Qwen3-TTS VoiceDesign, GPU function ``voice_design``).

No person is cloned: the model creates a voice from a description. Several seeds give several candidates (written to
voice-reference/candidates/), the best one is copied to voice-reference/reference.wav; reference.txt keeps the spoken text and
reference.source keeps the description, the language, the seed, the date, the model and the SHA-256 of every candidate (hence
the fact that the voice is invented, as long as reference.wav is one of them; the caption's AI disclosure is computed from that).

Default description and text: those of voice-reference/reference.source (line "Description: ...") and reference.txt, else the
built-in ones. The text of reference.txt keeps the language noted in reference.source (line "Language: ..."), and is not reused
for another one. Choice of the best candidate: the heuristic take score (no model needed); WER is not used (no reference to read).
A candidate cut at the token cap, or whose audio the worker dropped, is never retained: it would not match its transcript.
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import audio, config, costs
from .gpu.base import GPUError
from .reel import ReelError

log = logging.getLogger("reelforge.design_voice")

DEFAULT_SEEDS = [11, 23, 37, 41]
MAX_SEEDS = 8
RATE = 48000
DEFAULT_DESCRIPTION = ("A warm, clear voice of an adult speaker, mid-range pitch, calm and friendly, natural conversational "
                       "pace, like a teacher explaining something simple to a friend.")
DEFAULT_TEXT = ("Most people think making a short video is about the editing. It is not. It is about the first second, the "
                "promise you make, and whether you keep it before the end.")
DEFAULT_TEXT_FR = ("On croit souvent qu'une vidéo courte se joue au montage. C'est faux. Tout se joue dans la première seconde, dans la "
                   "promesse que vous faites, et dans votre façon de la tenir jusqu'à la fin.")
_DESCRIPTION = re.compile(r"^\s*Description\s*:\s*(.+?)\s*$", re.I | re.M)
_SEED = re.compile(r"^\s*Seed\s*:\s*(\d+)", re.I | re.M)
# a note is signed by hand too: a whole hash counts wherever it is (bare sha256sum output, mistyped label), and a line that
# opens with the label shows that the note was meant to be signed
_SHA256_LINE = re.compile(r"^\s*SHA-?256\b", re.I | re.M)
_HASH = re.compile(r"\b[0-9a-f]{64}\b", re.I)
_LANGUAGE = re.compile(rf"^\s*Language\s*:\s*({'|'.join(config.LANGUAGES)})\s*$", re.I | re.M)
Scorer = Callable[[Path, str], "float | None"]


def read_source(folder: Path) -> dict[str, str]:
    """Description, seed and language of reference.source (free format: lines "Description: ...", "Seed: N", "Language: en")."""
    path = folder / "reference.source"
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    out: dict[str, str] = {}
    if m := _DESCRIPTION.search(text):
        out["description"] = m.group(1)
    if m := _SEED.search(text):
        out["seed"] = m.group(1)
    if m := _LANGUAGE.search(text):
        out["language"] = m.group(1).lower()
    return out


def describes_reference(folder: Path) -> str:
    """Whether reference.source describes the current reference.wav. The SHA-256 hashes written by ``design-voice`` decide (one
    per candidate, as another one may be chosen by ear): a recording put in place of the invented voice is not invented.
    "yes" or "no" (also without a note); "unsigned" for a note without a hash or SHA-256 line: nothing ties it to the excerpt;
    "unreadable" for a SHA-256 line but no whole hash: the note was signed, but it cannot be checked."""
    path = folder / "reference.source"
    if not path.is_file():
        return "no"
    # NUL bytes: a line appended by a shell that writes UTF-16 must still be found
    text = path.read_text(encoding="utf-8", errors="replace").replace("\0", "")
    noted = [h.lower() for h in _HASH.findall(text)]
    if not noted:
        return "unreadable" if _SHA256_LINE.search(text) else "unsigned"
    wav = folder / "reference.wav"
    return "yes" if wav.is_file() and hashlib.sha256(wav.read_bytes()).hexdigest() in noted else "no"


def parse_seeds(raw: str | None) -> list[int]:
    if not raw:
        return list(DEFAULT_SEEDS)
    try:
        seeds = [int(x) for x in raw.replace(";", ",").split(",") if x.strip()]
    except ValueError:
        raise ReelError(f"design-voice: --seeds expects integers separated by commas, not {raw!r}") from None
    if not 1 <= len(seeds) <= MAX_SEEDS:
        raise ReelError(f"design-voice: from 1 to {MAX_SEEDS} seeds (got {len(seeds)})")
    return seeds


def score_candidate(path: Path, text: str) -> float | None:
    """Heuristic score of a candidate (pace, pauses, clipping), see ``voice.heuristic_score``."""
    from .voice import heuristic_score
    x, sr = audio.read(path)
    return heuristic_score(x, sr, text)


PROVENANCE_FILES = ("reference.wav", "reference.txt", "reference.source", "reference.consent")


def _archive_previous(folder: Path, now: Callable[[], datetime] | None = None) -> Path | None:
    """Move the current reference files to voice-reference/previous/<timestamp>/ (nothing to move: None)."""
    present = [folder / n for n in PROVENANCE_FILES if (folder / n).exists()]
    if not (folder / "reference.wav").exists():
        return None
    stamp = (now or (lambda: datetime.now(timezone.utc)))().strftime("%Y%m%dT%H%M%S")
    target = folder / "previous" / stamp
    n = 1
    while target.exists():
        target = folder / "previous" / f"{stamp}-{n}"
        n += 1
    target.mkdir(parents=True)
    for p in present:
        p.replace(target / p.name)
    return target


def design(description: str | None = None, text: str | None = None, seeds: list[int] | None = None, *, client=None,
           folder: Path | None = None, score: Scorer | None = score_candidate,
           now: Callable[[], datetime] | None = None, force: bool = False, language: str | None = None) -> dict:
    """Write the candidates, choose the best and write reference.wav / .txt / .source. Returns a report (dict).
    ``client``: a VoiceClient (tests: over a fake transport); ``score=None``: take the first usable candidate.
    An existing reference voice is never replaced without ``force``: every reel's take cache is keyed on it (a new reference
    invalidates the paid takes) and its reference.source / reference.consent may be a hand-written provenance note. With
    ``force`` the previous files are archived in voice-reference/previous/<timestamp>/ first."""
    folder = folder or config.paths().voice_reference
    if (folder / "reference.wav").exists() and not force:
        raise ReelError("design-voice: voice-reference/reference.wav already exists; pass --force to replace it "
                        "(the previous files are archived in voice-reference/previous/)")
    source = read_source(folder)
    description = (description or source.get("description") or DEFAULT_DESCRIPTION).strip()
    text_path = folder / "reference.txt"
    reusable = text is None and text_path.is_file()
    reused = text_path.read_text(encoding="utf-8").strip() if reusable else None
    noted = source.get("language") if reusable else None
    if noted is None and reused == DEFAULT_TEXT:            # a note older than its Language line: the built-in text is known
        noted = "en"
    language = config.language(language or noted)
    if reusable and noted in (None, language):
        text = reused
    text = (text or (DEFAULT_TEXT_FR if language == "fr" else DEFAULT_TEXT)).strip()
    seeds = seeds or list(DEFAULT_SEEDS)
    if client is None:
        from .gpu.voice import VoiceClient
        try:
            client = VoiceClient(reel_dir=folder, step="design-voice")
        except (GPUError, costs.BudgetExceeded) as exc:
            raise ReelError(f"design-voice: {exc}") from exc
    try:
        candidates = client.design(description, text, language=language, seeds=seeds)
    except (GPUError, costs.BudgetExceeded) as exc:
        raise ReelError(f"design-voice: {exc}") from exc
    if not candidates:
        raise ReelError("design-voice: the GPU function returned no candidate")
    folder_candidates = folder / "candidates"
    folder_candidates.mkdir(parents=True, exist_ok=True)
    results, usable = [], []
    for i, c in enumerate(candidates):
        seed = c.seed if c.seed is not None else seeds[min(i, len(seeds) - 1)]
        if c.audio_dropped:
            log.warning("candidate seed %s: audio dropped by the worker (%.1f s generated), ignored", seed, c.duration_s)
            continue
        path = folder_candidates / f"candidate-{seed}.wav"
        path.write_bytes(c.wav(RATE))
        value = score(path, text) if score and not c.cap_reached else None
        results.append({"seed": seed, "file": path, "score": value, "duration_s": round(c.duration_s, 2)})
        if c.cap_reached:
            log.warning("candidate seed %s: cut at the token cap (%.1f s), cannot be retained", seed, c.duration_s)
            continue
        usable.append(results[-1])
        log.info("candidate seed %s: %.1f s, score %s", seed, c.duration_s, "?" if value is None else f"{value:.1f}")
    if not usable:
        raise ReelError("design-voice: no usable candidate (all were cut at the token cap or dropped by the worker): "
                        "try other --seeds or a shorter --text")
    scored = [r for r in usable if r["score"] is not None]
    best = max(scored, key=lambda r: r["score"]) if scored else usable[0]
    archived = _archive_previous(folder, now)
    if archived:
        log.info("previous reference archived in %s", archived)
    (folder / "reference.wav").write_bytes(best["file"].read_bytes())
    text_path.write_text(text + "\n", encoding="utf-8")
    from .gpu.voice import VoiceClient
    day = (now or (lambda: datetime.now(timezone.utc)))().date().isoformat()
    # every candidate, not only the retained one: another may be chosen by ear and copied over reference.wav
    hashes = "".join(f"SHA-256: {hashlib.sha256(r['file'].read_bytes()).hexdigest()}\n" for r in results)
    (folder / "reference.source").write_text(
        "INVENTED VOICE (Qwen3-TTS VoiceDesign): no person is cloned.\n"
        f"Description: {description}\n"
        f"Language: {language}\n"
        f"Seed: {best['seed']}\n"
        f"Date: {day}\n"
        f"{hashes}"
        f"Model: {getattr(client, 'DESIGN_MODEL', 'Qwen3-TTS-12Hz-1.7B-VoiceDesign')} "
        f"(reference then cloned by {VoiceClient.MODEL})\n"
        + (f"Score: {best['score']:.1f}/100\n" if best["score"] is not None else ""), encoding="utf-8")
    return {"candidates": results, "retained": best, "description": description, "archived": archived}


def run(description: str | None = None, text: str | None = None, seeds: str | None = None, force: bool = False,
        language: str | None = None) -> dict:
    """Entry point of the CLI command."""
    return design(description, text, parse_seeds(seeds), force=force, language=language)
