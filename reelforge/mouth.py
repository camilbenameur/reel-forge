"""The ``mouth`` step: visemes (Rhubarb mouth shapes A-H, X) from the text of the script and the energy of the audio.

1. Every word of the script is turned into a sequence of shapes by approximate grapheme -> sound rules, one set per language
   (English: ``ENGLISH_PATTERNS``, French: ``FRENCH_PATTERNS``: nasal vowels, digraphs, silent e, silent final letters).
2. The shapes are spread over the duration of the word (words.json) in proportion to weights (a vowel lasts longer than a
   consonant).
3. The RMS envelope of voice.wav modulates: outside words, silence -> X; low energy -> more closed shapes.
4. Smoothing: minimum duration of MIN_FRAMES frames, repetitions merged.
5. Silences: any run of at least 150 ms where the energy of a frame is under -40 dB forces X; a voiced frame (> -40 dB) is
   never at rest (B at least). The lead of the mouth over the sound (1 frame) is added by the studio, not here.

Output mouth.json: {"fps": 30, "keys": [{"t": seconds, "shape": "A".."X"}]} (MouthKey of studio/src/core/types.ts).
"""

from __future__ import annotations

import logging
import re
import unicodedata

import numpy as np

from . import audio, config
from .reel import Reel

log = logging.getLogger("reelforge.mouth")

VOWELS = {"en": "aeiouy", "fr": "aeiouyàâäéèêëîïôöùûüœ"}
SHAPES = "ABCDEFGHX"
MIN_FRAMES = 2                # a shape lasts at least 2 frames (vowels of fast words included)
LEAD_FRAMES = 0               # mouth.json follows the sound exactly; the studio adds no lead either (MOUTH_LEAD_FRAMES = 0)
SILENCE_DB = -40.0            # energy of a frame under which the voice is silent
SILENCE_MIN_FRAMES = 4        # 120 ms: from there, closed mouth (X) whatever the aligner says
SILENCE_RELATIVE = 0.08       # energy < 8 % of the speech reference: silence
LOW_RELATIVE = 0.25           # energy < 25 %: closed shapes
WORD_MARGIN_S = 0.05

# grapheme (pattern on the rest of the word) -> shapes; order matters: longest first
_FR_NASAL_END = r"(?![aeiouyàâéèêëîïôùûnm])"
FRENCH_PATTERNS: list[tuple[str, list[str]]] = [
    (r"eau", ["E"]), (r"oeu|œu|œ", ["E"]), (r"eu", ["E"]), (r"ou", ["F"]), (r"oi", ["F", "D"]), (r"oy", ["F", "B"]),
    (r"au", ["E"]), (r"(?:ai|ei)[nm]" + _FR_NASAL_END, ["C"]), (r"ai|ei|aî", ["C"]),
    (r"(?:y|i|u)[nm]" + _FR_NASAL_END, ["C"]),
    (r"[ae][nm]" + _FR_NASAL_END, ["D"]), (r"o[nm]" + _FR_NASAL_END, ["E"]),
    (r"ch|gn|th|sh|qu|ill", ["B"]), (r"ph", ["G"]), (r"gu(?=[eiéèêy])", ["B"]),
    (r"[àâä]|a", ["D"]), (r"[éèêë]", ["C"]), (r"[ôö]|o", ["E"]), (r"[ùûü]|u", ["F"]), (r"[îï]|[iy]", ["B"]), (r"e", ["C"]),
    (r"[mbp]", ["A"]), (r"[fv]", ["G"]), (r"l", ["H"]), (r"w", ["F"]), (r"h", []), (r"[cdgjknqrstxz]", ["B"]),
]

# English: approximate grapheme -> viseme rules (A closed m b p; B teeth, ee / consonants; C open eh; D wide ah; E rounded oh;
# F pushed forward oo w; G teeth on lip f v; H tongue l). Not a phonetization: the mouth only has to look right.
ENGLISH_PATTERNS: list[tuple[str, list[str]]] = [
    (r"tion|sion|cian", ["B", "C"]), (r"igh", ["D", "B"]), (r"eigh", ["C"]), (r"ough|augh", ["E"]),
    (r"oo", ["F"]), (r"ou|ow", ["D", "F"]), (r"oi|oy", ["E", "B"]), (r"ew|ue|ui", ["F"]),
    (r"(?<=[dltpvfrc])ie(?=s?$)", ["D", "B"]), (r"ee|ea|ie", ["B"]), (r"ai|ay|ei|ey", ["C"]), (r"au|aw", ["E"]), (r"oa|oe", ["E"]),
    (r"ar", ["D"]), (r"or", ["E"]), (r"er|ir|ur|yr", ["E:0.6"]),
    (r"1", ["D", "B"]),  # marker for the "ai" of i + consonant + silent e (twice, swipe, time), set in word_shapes
    (r"ph", ["G"]), (r"qu", ["B", "F:0.5"]), (r"wh", ["F:0.5"]), (r"wr", ["E"]), (r"kn", ["B"]), (r"gh", []),
    (r"th|sh|ch|ng|ck", ["B"]),
    (r"a", ["C"]), (r"e", ["C"]), (r"i", ["B"]), (r"o", ["E"]), (r"u", ["C"]), (r"y", ["B"]),
    (r"[mbp]", ["A"]), (r"[fv]", ["G"]), (r"l", ["H"]), (r"w", ["F:0.5"]),
    (r"r(?=[eiy])", ["B"]), (r"r", ["E"]), (r"h", []),  # r before e/i/y is barely rounded ("three", "reels")
    (r"[cdgjknqstxz]", ["B"]),
]
# Very frequent words whose spelling misleads the rules.
ENGLISH_EXCEPTIONS: dict[str, list[str]] = {
    "the": ["B", "C"], "you": ["F"], "your": ["E"], "to": ["B", "F"], "do": ["B", "F"], "two": ["B", "F"], "who": ["F"],
    "of": ["D", "G"], "one": ["F", "C", "B"], "once": ["F", "C", "B"], "was": ["F:0.5", "C", "B"], "said": ["B", "C", "B"],
    "are": ["D"], "what": ["F:0.5", "C", "B"], "have": ["B", "C", "G"], "give": ["B", "B", "G"], "come": ["B", "C", "A"],
    "some": ["B", "C", "A"], "people": ["A", "B", "A", "H"], "could": ["B", "F", "B"], "would": ["F", "F", "B"],
    "should": ["B", "F", "B"], "my": ["A", "D", "B"], "by": ["A", "D", "B"], "why": ["F:0.5", "D", "B"], "i": ["D", "B"],
    "guide": ["B", "D", "B"],  # "gui" is the open "ai" diphthong, not the rounded "ui" of "fruit"
}


def _compile(patterns):
    return [(re.compile(p), shapes) for p, shapes in patterns]


_PATTERNS = {"en": _compile(ENGLISH_PATTERNS), "fr": _compile(FRENCH_PATTERNS)}
_WEIGHTS = {"A": 1.0, "B": 0.8, "C": 1.5, "D": 1.8, "E": 1.6, "F": 1.5, "G": 1.0, "H": 1.0}


def _letters(word: str) -> str:
    t = unicodedata.normalize("NFC", word.lower().replace("’", "'"))
    return "".join(c for c in t if c.isalpha() or c in "'")


def _merge(shapes: list[str]) -> list[tuple[str, float]]:
    """Shapes may carry a weight factor, "F:0.5" = a short F (the glide of w, not a held oo)."""
    merged: list[tuple[str, float]] = []
    for token in shapes:
        f, _, factor = token.partition(":")
        w = _WEIGHTS[f] * (float(factor) if factor else 1.0)
        if merged and merged[-1][0] == f:
            merged[-1] = (f, merged[-1][1] + w * 0.5)
        else:
            merged.append((f, w))
    return merged


def _scan(s: str, language: str) -> list[str]:
    shapes: list[str] = []
    i = 0
    while i < len(s):
        for pattern, forms in _PATTERNS[language]:
            m = pattern.match(s, i)
            if m and m.end() > i:
                shapes += forms
                i = m.end()
                break
        else:
            i += 1
    return shapes


def _french_ending(s: str) -> tuple[str, list[str]]:
    """er/ez pronounced "é", silent final e, silent final letters."""
    vowels = VOWELS["fr"]
    tail: list[str] = []
    if len(s) > 2 and re.search(r"(er|ez)$", s):
        return s[:-2], ["C"]
    if len(s) > 4 and s.endswith("ent") and not s.endswith(("ment", "vent", "tent", "dent")):
        s = s[:-2]                                  # third person plural: silent "ent"
    while len(s) > 2 and s[-1] in "sxdtzp" and any(c in vowels for c in s[:-1]):
        s = s[:-1]
    if len(s) > 1 and s.endswith("e") and any(c in vowels for c in s[:-1]):
        s = s[:-1]                                  # silent final e
    return s, tail


def _english_ending(s: str) -> str:
    """Silent final e, "-ed" and "-es" endings that add no syllable, final y of one-syllable words."""
    vowels = VOWELS["en"]
    if len(s) > 4 and s.endswith("ed") and s[-3] not in "td" and s[-3] not in vowels:
        s = s[:-2] + "d"
    elif len(s) > 3 and s.endswith("es") and s[-3] not in "sxzcgh" and s[-3] not in vowels:
        s = s[:-2] + "s"
    elif len(s) > 3 and s.endswith("e") and not s.endswith(("ee", "ie", "ye", "oe")) and any(c in vowels for c in s[:-1]):
        s = s[:-1]
    return s


def word_shapes(word: str, language: str = "en") -> list[tuple[str, float]]:
    """Sequence (shape, weight) of a word; at least one shape for any word that contains a letter."""
    if language not in _PATTERNS:
        raise ValueError(f"unknown language: {language!r}")
    s = _letters(word).replace("'", "")
    if not s:
        return []
    if language == "en" and s in ENGLISH_EXCEPTIONS:
        return _merge(ENGLISH_EXCEPTIONS[s])
    tail: list[str] = []
    if language == "fr":
        s, tail = _french_ending(s)
    else:
        magic = re.search(r"i(?=[^aeiouy]e$)", s)  # i + consonant + silent e reads "ai" (twice, swipe, time)
        s = _english_ending(s)
        if magic and magic.start() < len(s):
            s = s[: magic.start()] + "1" + s[magic.start() + 1 :]
        if s.endswith("y") and not any(c in "aeiou" for c in s[:-1]):
            return _merge(_scan(s[:-1], "en") + ["D", "B"])
    shapes = _scan(s, language) + tail
    if not shapes:
        shapes = ["B"]
    return _merge(shapes)


def word_segments(word: str, start: float, end: float, language: str = "en") -> list[tuple[float, float, str]]:
    shapes = word_shapes(word, language)
    if not shapes:
        return []
    total = sum(p for _, p in shapes)
    t, out = start, []
    for f, p in shapes:
        d = (end - start) * p / total
        out.append((t, t + d, f))
        t += d
    return out


_VOWEL_SHAPES = "CDEF"
_CLOSURES = "AGH"             # visible consonants: brief by nature
MAX_CLOSURE_FRAMES = 3        # a closed lip (A), teeth on lip (G) or tongue (H) never lasts longer, unless the audio is silent
MAX_HOLD_FRAMES = 6           # no shape is held longer than this while the voice is loud
LOUD_RELATIVE = 0.4           # energy / speech reference over which a syllable is "loud"
WIDE_RELATIVE = 1.0           # energy / speech reference over which an open syllable becomes wide (D)


def _runs(frames: list[str]) -> list[list]:
    runs: list[list] = []
    for f in frames:
        if runs and runs[-1][0] == f:
            runs[-1][1] += 1
        else:
            runs.append([f, 1])
    return runs


def _flatten(runs: list[list]) -> list[str]:
    return [f for f, n in runs for _ in range(n)]


def _merge_repeats(runs: list[list]) -> None:
    j = 1
    while j < len(runs):
        if runs[j][0] == runs[j - 1][0]:
            runs[j - 1][1] += runs[j][1]
            del runs[j]
        else:
            j += 1


def smooth(frames: list[str]) -> list[str]:
    """Every run lasts at least MIN_FRAMES frames and closures (A, G, H) at most MAX_CLOSURE_FRAMES.

    A run that is too short first steals frames from the longest neighbour that can spare them (consonants and B give frames
    before vowels do), so that a vowel of a fast word survives; it is removed in favour of its longest neighbour only when no
    neighbour can give. Closures longer than MAX_CLOSURE_FRAMES hand their surplus to the neighbouring vowel (or B)."""
    runs = _runs(frames)
    guard = 4 * len(runs) + 16
    while len(runs) > 1 and guard > 0:
        guard -= 1
        short = [k for k, (_, n) in enumerate(runs) if n < MIN_FRAMES]
        if not short:
            break
        # vowels first (they carry the syllables), then the others; shortest first
        k = min(short, key=lambda j: (0 if runs[j][0] in _VOWEL_SHAPES else 1, runs[j][1], j))
        neighbours = [v for v in (k - 1, k + 1) if 0 <= v < len(runs)]
        donors = [v for v in neighbours if runs[v][1] > MIN_FRAMES and (runs[k][0] in _VOWEL_SHAPES or runs[v][0] not in _VOWEL_SHAPES or runs[v][1] > MIN_FRAMES + 1)]
        if donors:
            # prefer a consonant / B / X donor, then the longest one
            d = max(donors, key=lambda v: (runs[v][0] not in _VOWEL_SHAPES, runs[v][1]))
            runs[d][1] -= 1
            runs[k][1] += 1
            continue
        target = max(neighbours, key=lambda v: (runs[v][0] in _VOWEL_SHAPES, runs[v][1]))
        runs[target][1] += runs[k][1]
        del runs[k]
        _merge_repeats(runs)
    _merge_repeats(runs)
    # cap the closures
    k = 0
    while k < len(runs):
        f, n = runs[k]
        if f in _CLOSURES and n > MAX_CLOSURE_FRAMES:
            extra = n - MAX_CLOSURE_FRAMES
            runs[k][1] = MAX_CLOSURE_FRAMES
            nxt = runs[k + 1] if k + 1 < len(runs) else None
            prv = runs[k - 1] if k > 0 else None
            if nxt is not None and nxt[0] not in _CLOSURES + "X":
                nxt[1] += extra
            elif prv is not None and prv[0] not in _CLOSURES + "X":
                prv[1] += extra
            else:
                runs.insert(k + 1, ["B", extra])
        k += 1
    _merge_repeats(runs)
    return _flatten(runs)


def frame_energy_db(x: np.ndarray, sr: int, n: int, fps: int = config.FPS) -> np.ndarray:
    """RMS energy (dB) of each video frame i over [i/fps, (i+1)/fps]."""
    cs = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    out = np.full(n, -180.0)
    for i in range(n):
        a = int(min(x.size, max(0, i / fps * sr)))
        b = int(min(x.size, max(0, (i + 1) / fps * sr)))
        if b > a:
            out[i] = 10 * np.log10(max((cs[b] - cs[a]) / (b - a), 1e-18))
    return out


def force_silences(frames: list[str], energy_db: np.ndarray) -> list[str]:
    """Real silence (energy < SILENCE_DB over at least SILENCE_MIN_FRAMES frames) -> X; real speech -> never X."""
    n = len(frames)
    quiet = energy_db[:n] < SILENCE_DB
    quiet = np.concatenate([quiet, np.zeros(n - len(quiet), dtype=bool)])
    out = list(frames)
    f = 0
    while f < n:
        g = f
        while g < n and quiet[g]:
            g += 1
        if g - f >= SILENCE_MIN_FRAMES:
            for k in range(f, g):
                out[k] = "X"
        f = max(g, f + 1)
    for k in range(n):
        if not quiet[k] and out[k] == "X":
            out[k] = "B"                      # voiced frame: mouth slightly open at least
    return out


def _break_up(count: int, base: str, open_len: int, gap_len: int) -> list[str]:
    """`count` frames cut into pieces of open_len frames of `base` then gap_len frames of B, none shorter than 2 frames."""
    pieces: list[list] = []
    pos, is_open = 0, True
    while pos < count:
        n = min(open_len if is_open else gap_len, count - pos)
        pieces.append([base if is_open else "B", n])
        pos += n
        is_open = not is_open
    if len(pieces) > 1 and pieces[-1][1] < MIN_FRAMES:
        pieces[-2][1] += pieces[-1][1]
        pieces.pop()
    return [f for f, n in pieces for _ in range(n)]


def energy_pass(frames: list[str], rel: np.ndarray) -> list[str]:
    """Let the energy of the voice drive the opening inside the words (rel = RMS / speech reference, per frame).

    - loud neutral run (B, or X of a voiced frame) of 3 frames or more -> open vowel (C, D when very loud) at its centre;
    - any run held longer than MAX_HOLD_FRAMES while loud -> broken up (open 3 frames, B 2 frames, ...);
    - open C over a very loud peak -> D; D / C over a weak signal -> C / B."""
    n = len(frames)
    rel = np.concatenate([rel[:n], np.zeros(max(0, n - len(rel)))])
    out: list[str] = []
    for shape, count in _runs(frames):
        a = len(out)
        r = rel[a:a + count]
        mean, peak = float(r.mean()), float(r.max())
        seg = [shape] * count
        if shape in "BCDEF" and mean >= LOUD_RELATIVE:
            wide = mean >= WIDE_RELATIVE
            if shape == "B":
                base = "D" if wide else "C"
                if count > MAX_HOLD_FRAMES:      # B, open x3, B, B, open x3, ...: a syllable every ~5 frames
                    seg = _break_up(count, base, 2, 3)
                elif count >= 3:
                    seg = ["B"] + [base] * (count - 2) + ["B"]
            else:
                base = "D" if (shape == "C" and wide) else shape
                if count > MAX_HOLD_FRAMES:      # open x3-4, B x2, ...
                    seg = _break_up(count, base, 4, 2)
                else:
                    seg = [base] * count
        elif shape in "CDE" and mean < 0.1:
            seg = ["B"] * count
        elif shape == "D" and mean < LOW_RELATIVE:
            seg = ["C"] * count
        for i in range(count):                       # weak frames inside a word: the mouth closes down a notch
            if seg[i] in "CDE" and r[i] < 0.12 and 0 < i:
                seg[i] = "B" if seg[i] != "D" else "C"
        out += seg
    return out


def rms_envelope(x: np.ndarray, sr: int, fps: int = config.FPS) -> np.ndarray:
    """RMS energy per video frame (window of 1/fps centred on the frame), values >= 0."""
    n = int(np.ceil(x.size / sr * fps)) + 1
    out = np.zeros(n, dtype=np.float32)
    window = sr / fps
    for i in range(n):
        a = int(max(0, (i - 0.5) * window))
        b = int(min(x.size, (i + 0.5) * window))
        if b > a:
            seg = x[a:b]
            out[i] = float(np.sqrt(np.mean(seg * seg)))
    return out


ONSET_CLOSURE_FRAMES = 2      # a word that starts on m, b or p shows a closed lip (A) on its first frames


def onset_closures(frames: list[str], words: list[dict], fps: int = config.FPS) -> list[str]:
    """Make sure every word starting with m, b or p closes the lips on its first frames.

    The smoothing can give the closure of a short word ("me", "more") to the vowel that follows: the mouth then opens on a
    bilabial, which lip readers notice. A closure already present just before or at the onset is kept as is."""
    out = list(frames)
    for w in words:
        letters = _letters(w["text"])
        if not letters or letters[0] not in "mbp":
            continue
        f0 = int(round(w["start"] * fps))
        if f0 >= len(out):
            continue
        if "A" in out[max(0, f0 - 1): f0 + ONSET_CLOSURE_FRAMES + 1]:
            continue
        for f in range(f0, min(len(out), f0 + ONSET_CLOSURE_FRAMES)):
            out[f] = "A"
    return out


def calculate(words: list[dict], x: np.ndarray, sr: int, language: str = "en", fps: int = config.FPS) -> list[dict]:
    """Mouth keys [{t, shape}] for a list of words {text, start, end} and the matching audio."""
    rms = rms_envelope(x, sr, fps)
    n = len(rms)
    active = rms[rms > 0]
    ref = float(np.percentile(active, 80)) if active.size else 0.0
    segments: list[tuple[float, float, str]] = []
    zones: list[tuple[float, float]] = []
    for w in words:
        segments += word_segments(w["text"], w["start"], w["end"], language)
        zones.append((w["start"] - WORD_MARGIN_S, w["end"] + WORD_MARGIN_S))
    starts = np.array([s[0] for s in segments]) if segments else np.array([])
    frames: list[str] = []
    for f in range(n):
        tc = (f + 0.5) / fps
        shape = "X"
        if segments:
            k = int(np.searchsorted(starts, tc, side="right")) - 1
            if k >= 0 and tc < segments[k][1]:
                shape = segments[k][2]
        in_word = any(a <= tc <= b for a, b in zones) if zones else False
        if shape == "X" and in_word:
            shape = "B"                      # small gap between two shapes of a word: slightly open mouth
        e = rms[f] / ref if ref > 0 else 0.0
        if not in_word and e < SILENCE_RELATIVE * 2:
            shape = "X"
        elif in_word and e < LOW_RELATIVE:
            shape = {"D": "C", "C": "B", "E": "B"}.get(shape, shape)
        if not in_word:
            shape = "X"
        frames.append(shape)
    frames = smooth(frames)
    frames = force_silences(frames, frame_energy_db(x, sr, len(frames), fps))
    frames = energy_pass(frames, rms / ref if ref > 0 else np.zeros(len(frames)))
    frames = smooth(frames)
    frames = onset_closures(frames, words, fps)
    keys: list[dict] = []
    f = 0
    while f < len(frames):
        g = f
        while g < len(frames) and frames[g] == frames[f]:
            g += 1
        t = max(0.0, (f - LEAD_FRAMES) / fps) if f > 0 else 0.0
        if not keys or keys[-1]["shape"] != frames[f]:
            keys.append({"t": round(t, 4), "shape": frames[f]})
        f = g
    if not keys or keys[0]["t"] > 0:
        keys.insert(0, {"t": 0.0, "shape": "X"})
    return keys


def run(reel: Reel, force: bool = False) -> dict:
    output = reel.path("mouth.json")
    if reel.is_fresh(output, reel.path("words.json"), reel.path("voice.wav")) and not force:
        log.info("mouth.json is up to date: skipped")
        return reel.read("mouth.json")
    words = reel.read("words.json")
    x, sr = audio.read(reel.path("voice.wav"))
    keys = calculate(words["words"], x, sr, reel.language)
    duration = audio.duration(x, sr)
    report = {"version": 1, "fps": config.FPS, "duration": round(duration, 4), "language": reel.language,
              "shapes_per_second": round(len(keys) / max(duration, 1e-6), 2), "keys": keys}
    reel.write(report, "mouth.json")
    reel.mark(output, reel.path("words.json"), reel.path("voice.wav"))
    reel.update_state(mouth={"keys": len(keys), "shapes_per_second": report["shapes_per_second"]})
    return report
