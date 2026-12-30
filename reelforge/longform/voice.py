"""Long-form voice: one checked take per shot, assembled into voice.wav.

The voice is synthesised shot by shot with the provider of the short mode (``gpu`` or ``stub``), through the same take
checks (silence, truncation, run-on, word error rate for a cloned voice). Because every shot is its own take, its duration is
measured and the picture needs no speech recognition to follow the voice.

Takes are cached in ``voice/shots/`` under a key made of the provider fingerprint and the spoken text, never under the position of
the shot: running the step again never pays twice for a text, even when shots are inserted, removed or moved, and the takes of
one provider do not replace those of another. All the missing takes of a run leave to the provider together
(``prefetch``, in groups of ``PREFETCH_GROUP``); the GPU generates them one by one unless ``REELFORGE_VOICE_BATCH`` is set.
"""

from __future__ import annotations

import hashlib
import logging

import numpy as np

from .. import audio, config, media, recognition
from .. import voice as short_voice
from ..costs import BudgetExceeded
from ..providers import ProviderError, choose
from ..reel import Reel, ReelError, read_json, write_json
from ..text import base
from . import script as script_mod

log = logging.getLogger("reelforge.longform.voice")

SAMPLE_RATE = short_voice.SAMPLE_RATE
PAUSE_SHOT_S = 0.30            # silence after a shot
PAUSE_SECTION_S = 0.80         # silence after the last shot of a section
TAIL_S = 0.50                  # silence after the last word
PREFETCH_GROUP = 12
LUFS = short_voice.LUFS


def spoken(text: str, language: str) -> str:
    """The text exactly as it is sent to the voice (and used as cache key)."""
    return short_voice.punctuate(base.spoken_text(text, language))


def _take_name(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:20]


def _load_cache(path) -> dict:
    """The cached takes by key. An entry written before the takes were named by content sits under a shot id, in ``<id>.wav``."""
    entries = read_json(path, {}) if path.exists() else {}
    return {e["key"]: {"file": f"{name}.wav", **e} for name, e in entries.items()}


def run(reel: Reel, force: bool = False, provider: str | None = None) -> dict:
    if kept := short_voice.paid_voice(reel, provider, redo=force, force=force):
        return kept
    output, takes_path = reel.path("voice.wav"), reel.path("voice", "takes.json")
    language = reel.language
    try:
        prov = choose(provider, language=language, reel_dir=reel.folder)
    except ProviderError as exc:
        raise ReelError(f"voice: {exc}") from exc
    settings = prov.settings()
    fingerprint = prov.fingerprint() + (f"|{settings}" if settings else "")
    if not force and reel.is_fresh(output, reel.path("script.json")) and takes_path.exists():
        previous = reel.read("voice", "takes.json")
        if previous.get("fingerprint") == fingerprint:
            log.info("voice.wav is up to date: skipped")
            return previous
    script = script_mod.load_validated(reel)
    flat = script_mod.shots(script)
    try:
        cache_path = reel.path("voice", "shots", "cache.json")
        cache = _load_cache(cache_path)

        def save() -> None:
            write_json(cache_path, {e["file"].removesuffix(".wav"): e for e in cache.values()})

        plan = []
        for shot in flat:
            text = spoken(shot["narration"], language)
            plan.append({"shot": shot, "text": text, "key": f"{fingerprint}|{text}"})
        missing = list({p["key"]: p for p in plan if force or p["key"] not in cache
                        or not reel.path("voice", "shots", cache[p["key"]]["file"]).exists()}.values())
        if missing:
            log.info("voice: %d of %d shots to synthesise with %s", len(missing), len(plan), prov.name)
            if prov.probe_before_take:
                log.info("voice: %s", prov.probe())
            if prov.whisper_check:
                recognition.prepare()                   # before any GPU spending
            short_voice.remember_gpu(reel, prov)
        for i in range(0, len(missing), PREFETCH_GROUP):
            prov.prefetch([(p["text"], 0) for p in missing[i:i + PREFETCH_GROUP]])
            reel.invalidate(output)          # not before: a run that wrote and paid nothing leaves the voice as it was
            if force and prov.keeps_takes:   # paid and on disk: they replace the old takes even if this run stops here
                for p in missing[i:i + PREFETCH_GROUP]:
                    cache.pop(p["key"], None)
                save()
            for p in missing[i:i + PREFETCH_GROUP]:
                x, sr, info, _ = short_voice._take(prov, p["text"], language)
                name = _take_name(p["key"])
                audio.write(reel.path("voice", "shots", f"{name}.wav"), x, sr)
                cache[p["key"]] = {"key": p["key"], "file": f"{name}.wav", "info": info}
                save()                       # a crash never loses a paid take
        pieces, entries, t = [], [], 0.0
        for n, p in enumerate(plan):
            x, sr = audio.read(reel.path("voice", "shots", cache[p["key"]]["file"]))
            x48 = audio.fade(audio.resample(x, sr, SAMPLE_RATE), SAMPLE_RATE)
            last_of_section = n + 1 == len(plan) or plan[n + 1]["shot"]["section"] != p["shot"]["section"]
            pause = TAIL_S if n + 1 == len(plan) else PAUSE_SECTION_S if last_of_section else PAUSE_SHOT_S
            speech = audio.duration(x48, SAMPLE_RATE)
            pieces += [x48, audio.silence(pause, SAMPLE_RATE)]
            entries.append({"id": p["shot"]["id"], "section": p["shot"]["section"], "start": round(t, 4),
                            "speech": round(speech, 4), "duration": round(speech + pause, 4),
                            **cache[p["key"]]["info"]})
            t += speech + pause
        raw = reel.path("voice", "voice-raw.wav")
        audio.write(raw, np.concatenate(pieces), SAMPLE_RATE)
        reel.invalidate(output)
        media.normalize_loudness(raw, output, lufs=LUFS)
        final = audio.duration(*audio.read(output))
    except (ProviderError, audio.AudioError, media.MediaError, config.ConfigError, BudgetExceeded,
            recognition.RecognitionError) as exc:
        raise ReelError(f"voice: {exc}") from exc
    report = {"provider": prov.name, "model": prov.model, "fingerprint": fingerprint, "language": language,
              "duration": round(final, 4), "raw_duration": round(t, 4), "lufs_target": LUFS, "sample_rate": SAMPLE_RATE,
              "rejected_shots": [e["id"] for e in entries if not e["ok"]], "shots": entries}
    reel.write(report, "voice", "takes.json")
    reel.mark(output, reel.path("script.json"))
    # every shot is recorded: its raw copies are no longer needed to resume
    prov.release([(p["text"], a) for p in plan for a in range(cache[p["key"]]["info"].get("attempts", 1))])
    reel.update_state(voice={"provider": prov.name, "duration": report["duration"], "rejected_shots": report["rejected_shots"]})
    return report


