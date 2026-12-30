"""The ``align`` step: words.json = every word of the SCRIPT (spelling and keywords kept) with its start and end.

Method: faster-whisper (word_timestamps) transcribes voice.wav; the recognized words are matched with difflib to the script
words, beat by beat (the time window of each beat comes from voice/takes.json, so a mistake cannot cross from one beat to
another). "Replaced" blocks (numbers, split or merged words) share the recognized interval in proportion to their letters;
unrecognized words are interpolated between their neighbours. Global WER = script words against recognized words.

``stub`` voice (beeps): no recognition, proportional spread over the letters inside the window of each beat.
"""

from __future__ import annotations

import logging
import os

import numpy as np
from difflib import SequenceMatcher

from . import audio, recognition
from .recognition import MATCH_THRESHOLD, MIN_WORD_S, Word, match, spread, transcribe, wer, word_key
from .reel import Reel, ReelError
from .script import load
from .text import base

log = logging.getLogger("reelforge.align")

WER_WARNING = 0.15
BOUNDARY_THRESHOLD = 0.5       # minimum share of a block's words found to place the beat boundaries from the voice


SNAP_HOP_S = 0.01              # step of the voiced-audio envelope
SNAP_WINDOW_S = 0.02           # RMS window
SNAP_GATE_BELOW_MEDIAN_DB = 25.0   # speech gate: this far under the median level of the voiced frames...
SNAP_GATE_RANGE_DB = (-48.0, -35.0)    # ...clamped to this range (dBFS)
SNAP_BRIDGE_S = 0.12           # a silence shorter than this does not split a voiced run (stops, fricatives)
SNAP_MIN_RUN_S = 0.03          # a voiced run shorter than this is a click, not speech
SNAP_MARGIN_S = 0.08           # how far outside its recognized interval a word may look for its voiced audio
SNAP_MIN_WORD_S = 0.06
SNAP_TAIL_S = 0.15             # a voiced tail this short after a word's end, ending the run, still belongs to the word


def voiced_runs(x: np.ndarray, sr: int) -> list[tuple[float, float]]:
    """Voiced intervals (start, end) in seconds: RMS frames above a gate relative to the speech level of this audio,
    silences shorter than SNAP_BRIDGE_S bridged, runs shorter than SNAP_MIN_RUN_S dropped."""
    hop, win = max(1, int(sr * SNAP_HOP_S)), max(1, int(sr * SNAP_WINDOW_S))
    if x.size < win:
        return []
    cs = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    starts = np.arange(0, x.size - win + 1, hop)
    db = 10 * np.log10(np.maximum((cs[starts + win] - cs[starts]) / win, 1e-18))
    loud = db[db > -50.0]
    if loud.size == 0:
        return []
    gate = float(np.clip(np.median(loud) - SNAP_GATE_BELOW_MEDIAN_DB, *SNAP_GATE_RANGE_DB))
    voiced = db > gate
    runs: list[list[int]] = []
    i = 0
    while i < voiced.size:
        if voiced[i]:
            j = i
            while j < voiced.size and voiced[j]:
                j += 1
            runs.append([i, j])
            i = j
        else:
            i += 1
    bridge = int(round(SNAP_BRIDGE_S / SNAP_HOP_S))
    merged: list[list[int]] = []
    for r in runs:
        if merged and r[0] - merged[-1][1] < bridge:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    half = SNAP_WINDOW_S / 2        # frame k covers [k*hop, k*hop + win]: its speech is centred half a window later
    return [(a * SNAP_HOP_S + half - SNAP_HOP_S / 2, b * SNAP_HOP_S + half - SNAP_HOP_S / 2) for a, b in merged
            if (b - a) * SNAP_HOP_S >= SNAP_MIN_RUN_S]


def snap_words(words: list[dict], runs: list[tuple[float, float]]) -> int:
    """Snap in place the start and end of each word (dicts with start/end, in order) to the voiced audio ``runs``.

    Whisper stretches words next to a pause (a word that follows a silence "starts" inside it): the start moves to the first
    voiced frame inside the word's window (its recognized interval widened by SNAP_MARGIN_S), the end to the last one. If the
    window holds several voiced chunks (a silence of SNAP_BRIDGE_S or more inside), the word keeps the longest chunk that the
    previous word has not already used. A word whose window holds no voiced audio is left alone. Order is kept, start < end,
    a start never moves later than the start of the next word. Returns the number of words moved by more than 20 ms."""
    moved = 0
    previous_end = 0.0
    for k, w in enumerate(words):
        s, e = float(w["start"]), float(w["end"])
        next_start = float(words[k + 1]["start"]) if k + 1 < len(words) else float("inf")
        lo, hi = max(s - SNAP_MARGIN_S, previous_end), min(e + SNAP_MARGIN_S, max(next_start, e))
        chunks = []
        for a, b in runs:
            a2, b2 = max(a, lo), min(b, hi)
            if b2 - a2 >= SNAP_MIN_RUN_S / 2:
                chunks.append((a2, b2, a, b))
        if not chunks:
            previous_end = max(previous_end, e)
            continue
        a2, b2, a, b = max(chunks, key=lambda c: c[1] - c[0])
        new_s, new_e = a2, b2
        # the voiced run began before the widened window (word recognized late): follow it back if nobody owns that part
        if a < new_s and new_s <= s + 1e-9 + SNAP_MARGIN_S and a >= previous_end - 0.02:
            new_s = max(a, previous_end)
        if b > new_e and new_e >= e - SNAP_MARGIN_S and (b <= next_start + 0.02 or b <= e + SNAP_TAIL_S):
            new_e = b
        new_s = min(new_s, max(next_start - SNAP_MIN_WORD_S, previous_end)) if next_start != float("inf") else new_s
        new_e = max(new_e, new_s + SNAP_MIN_WORD_S)
        moved += abs(new_s - s) > 0.02 or abs(new_e - e) > 0.02
        w["start"], w["end"] = round(new_s, 3), round(new_e, 3)
        previous_end = new_e
    return moved


def beat_boundaries(texts: list[str], recognized: list[Word], duration: float,
                    language: str = "en") -> tuple[list[tuple[float, float]], float, str]:
    """Interval [start, end] of each beat INSIDE a voice block of ``duration`` seconds (continuous synthesis of several beats).

    The words of each beat (``texts``, spoken texts) are matched with difflib to the ``recognized`` words of the whole block.
    The boundary between beats k and k+1 is the middle of the interval between the end of the last word found up to beat k and
    the start of the first word found from beat k+1. If fewer than BOUNDARY_THRESHOLD of the words are found (or there is no
    transcription), fallback: spread in proportion to the characters. Returns (contiguous intervals from 0 to ``duration``,
    share found, mode) with mode "words" or "proportional"."""
    n = len(texts)
    weights = [len(t) for t in texts]
    if n <= 1:
        return [(0.0, duration)] * n, 1.0, "words" if recognized else "proportional"
    keys, owner = [], []
    for k, t in enumerate(texts):
        for word in t.split():
            c = word_key(word, language)
            if c:
                keys.append(c)
                owner.append(k)
    heard = [word_key(r.text, language) for r in recognized]
    matched: dict[int, int] = {}
    if keys and heard:
        for tag, i1, i2, j1, _ in SequenceMatcher(None, keys, heard, autojunk=False).get_opcodes():
            if tag == "equal":
                for d in range(i2 - i1):
                    matched[i1 + d] = j1 + d
    share = len(matched) / len(keys) if keys else 0.0
    if share < BOUNDARY_THRESHOLD:
        return spread(weights, 0.0, duration), share, "proportional"
    bounds = [0.0]
    for k in range(n - 1):
        left = [j for i, j in matched.items() if owner[i] <= k]
        right = [j for i, j in matched.items() if owner[i] > k]
        t_left = recognized[max(left)].end if left else 0.0
        t_right = recognized[min(right)].start if right else duration
        bounds.append(min(max((t_left + t_right) / 2, bounds[-1]), duration))
    bounds.append(duration)
    return list(zip(bounds[:-1], bounds[1:])), share, "words"


def beat_windows(takes: dict, total_duration: float) -> list[tuple[float, float]]:
    """Interval of each beat: from the middle of the previous pause to the middle of the next one (contiguous)."""
    beats = takes["beats"]
    bounds = [0.0]
    for previous, following in zip(beats, beats[1:]):
        end_previous = previous["start"] + previous["duration"]
        bounds.append(round((end_previous + following["start"]) / 2, 4))
    bounds.append(round(total_duration, 4))
    return list(zip(bounds[:-1], bounds[1:]))


def _transcription(reel: Reel, language: str) -> list[Word]:
    """Recognized words of voice.wav, cached on disk (key: audio content, model, language)."""
    return transcribe(reel.path("voice.wav"), language, None, cache=reel.path("align", "transcription.json"))


def run(reel: Reel, force: bool = False) -> dict:
    output = reel.path("words.json")
    if reel.is_fresh(output, reel.path("voice.wav"), reel.path("script.json")) and not force:
        log.info("words.json is up to date: skipped")
        return reel.read("words.json")
    script = load(reel)
    takes = reel.read("voice", "takes.json")
    language = reel.language
    try:
        x, sr = audio.read(reel.path("voice.wav"))
    except audio.AudioError as exc:
        raise ReelError(f"voice.wav is unreadable: {exc}") from exc
    total = audio.duration(x, sr)
    windows = beat_windows(takes, total)
    if len(takes["beats"]) != len(script["beats"]):
        made = (reel.state.get("voice") or {}).get("provider") or takes.get("provider", "stub")
        raise ReelError("voice/takes.json does not match script.json (different number of beats): run "
                        f"`voice --provider {made}` again")
    stub = takes.get("provider") == "stub" or os.environ.get("REELFORGE_ALIGN") == "stub"
    recognized = [] if stub else _transcription(reel, language)
    words_out, script_tokens = [], []
    for i, beat in enumerate(script["beats"]):
        words = base.beat_words(beat["text"])
        w0, w1 = windows[i]
        take = takes["beats"][i]
        if stub:
            spans = [(s, e, "proportional") for s, e in spread([len(w.text) for w in words], take["start"],
                                                               take["start"] + take["duration"])]
            share = 1.0
        else:
            inside = [r for r in recognized if w0 <= (r.start + r.end) / 2 < w1]      # middle of the word inside the window
            spans, share = match([w.text for w in words], inside, take["start"], take["start"] + take["duration"], language)
            if share < MATCH_THRESHOLD:
                log.warning("beat %d: only %.0f %% of the words found, proportional spread", i, share * 100)
        for w, (s, e, source) in zip(words, spans):
            words_out.append({"text": w.text, "start": round(s, 3), "end": round(e, 3), "emphasis": w.emphasis, "beat": i,
                              "source": source})
        script_tokens += base.tokens(base.spoken_text(beat["text"], language), language)
    if not stub:
        n_moved = snap_words(words_out, voiced_runs(x, sr))
        log.info("%d words snapped to the voiced audio", n_moved)
    previous = 0.0                        # growth guaranteed globally
    for w in words_out:
        w["start"] = round(max(w["start"], previous), 3)
        w["end"] = round(min(max(w["end"], w["start"] + MIN_WORD_S), max(total, w["start"] + MIN_WORD_S)), 3)
        previous = w["end"]
    global_wer = None
    if not stub:
        heard = recognition.recognized_tokens([r.text for r in recognized], language)
        global_wer = round(wer(script_tokens, heard), 4)
        if global_wer > WER_WARNING:
            log.warning("global WER %.0f %%: the voice departs from the script (see voice/takes.json)", global_wer * 100)
    report = {"version": 1, "duration": round(total, 4), "mode": "stub" if stub else "whisper", "language": language,
              "wer": global_wer, "beats": [{"index": i, "start": s, "end": e} for i, (s, e) in enumerate(windows)],
              "words": words_out}
    reel.write(report, "words.json")
    reel.mark(output, reel.path("voice.wav"), reel.path("script.json"))
    reel.update_state(align={"mode": report["mode"], "wer": global_wer, "words": len(words_out)})
    return report
