"""The ``timeline`` step: assembles timeline.json (contract of studio/src/core/types.ts, documented in
docs/timeline-contract.md) and copies voice.wav and timeline.json into studio/public/reels/<reel>/.

Mapping with types.ts (all times in absolute seconds, except durationInFrames):

    Timeline {version: 1, fps, width, height, durationInFrames, theme, language, audio, words, captions, sections, scenes, avatar}
    Word {text, start, end, emphasis} ; CaptionPage {start, end, words: indices} ; Section {start, label, counter?}
    SceneSpec {id, type, start, end, props, cues: {name: time of the trigger word}, theme?}
    AvatarTrack {visible, poses: [{t, pose, expression}], mouth: [{t, shape}], seed}

When types.ts changes, this module and docs/timeline-contract.md change in the same commit.
"""

from __future__ import annotations

import hashlib
import logging
import math
import shutil
from typing import Any

import numpy as np

from . import catalog as catalog_mod
from . import config
from .reel import Reel, ReelError
from .script import find_cue, load
from .text import base

log = logging.getLogger("reelforge.timeline")

VERSION = 1
TAIL_S = 0.5                   # tail after the last word: the mascot winks, no black screen (not longer: static frames)
LINE_MAX = 25                  # characters per caption line at ~70 px in 900 px (the studio breaks lines itself)
MAX_LINES = 3
PAGE_CHARACTERS = 66           # budget of a page (about 3 lines)
PAGE_WORDS = 10
MIN_PAGE_WORDS = 3             # no orphan page of one or two words
ENTER_HOLD_S = 0.25            # an 'enter' cue later than this after the beat start moves the scene start onto it
ENTER_LEAD_S = 2 / 30          # the scene appears 2 frames before its cue word (perceptual anticipation)
PAGE_SPLIT_PAUSE_S = 0.2       # a sentence end followed by a pause of at least this ends its caption page (a new beat too)
PAGE_MAX_S = 2.8               # a page stays up this long at most when it can be cut cleanly, so the next words never wait grey
PAGE_HARD_S = 3.3              # ... and up to this long when every cut would split a clause or leave a short tail
MIN_TAIL_WORDS = 4             # a cut inside a sentence leaves at least this many words on each side
CUT_SNAP_S = 8 / 30            # a page boundary within 8 frames of a scene cut moves onto the cut
THEMES = ("paper", "night")
POSES = ("neutral", "point-up", "point-scene", "wave", "thumbs-up", "thinking", "facepalm", "arms-open", "celebrate",
         "point-down", "point-self")
EXPRESSIONS = ("neutral", "smile", "surprised", "skeptical", "laugh", "wink")
SHAPES = tuple("ABCDEFGHX")
SMALL_WORDS = {
    "en": {"the", "a", "an", "of", "to", "and", "or", "but", "nor", "so", "yet", "in", "on", "at", "by", "for", "with", "from",
           "as", "into", "onto", "over", "off", "up", "than", "if", "is", "it", "its", "i", "my", "your", "our", "his", "her",
           "their", "this", "that", "these", "those", "we", "you", "he", "she", "they", "be", "do", "no", "not"},
    "fr": {"le", "la", "les", "un", "une", "des", "de", "du", "d", "l", "à", "a", "au", "aux", "en", "et", "ou", "ni", "mais",
           "donc", "or", "car", "que", "qu", "ce", "cet", "cette", "ces", "mon", "ton", "son", "ma", "ta", "sa", "mes", "tes",
           "ses", "je", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles", "me", "te", "se", "ne", "n", "y", "si",
           "sur", "dans", "par", "pour", "avec", "sans", "sous", "avant", "après", "vers", "chez", "entre", "c", "j", "m", "s",
           "t"},
}


def _small(text: str, language: str) -> bool:
    """Small word (article, preposition, pronoun) that must not end a page. Elided French words ("l'idée") are one word in
    the script, so the elision stays glued to its word."""
    if base.sentence_end(text) or text.rstrip().endswith((",", ";", ":")):
        return False
    toks = base.tokens(text, language)
    return len(toks) == 1 and toks[0] in SMALL_WORDS[language]


DEPENDENT_WORDS = {
    "en": {"whether", "that", "which", "who", "whom", "whose", "when", "while", "where", "because", "since", "although",
           "though", "unless", "until", "before", "after", "once", "if", "than", "nothing", "everything", "something",
           "anything", "nobody", "everyone", "someone", "anyone", "is", "are", "was", "were", "has", "have", "had", "will",
           "would", "can", "could", "should", "must", "does", "did", "not", "every", "each", "both", "all", "more", "most",
           "very", "just", "only", "also", "even", "then", "how", "what", "why", "about", "without", "through", "between"},
    "fr": {"si", "que", "qui", "quand", "parce", "comme", "lorsque", "puisque", "quoique", "pourquoi", "comment", "dont",
           "où", "rien", "tout", "tous", "toute", "toutes", "chaque", "est", "sont", "était", "a", "ont", "sera", "peut",
           "doit", "pas", "plus", "très", "aussi", "même", "alors", "avant", "après", "pendant", "depuis", "sans", "entre"},
}


CLAUSE_OPENERS = {
    "en": {"whether", "that", "which", "who", "when", "while", "where", "because", "since", "although", "though", "unless",
           "and", "but", "or", "so", "then", "if", "until", "before", "after", "with", "without", "in", "on", "at", "for",
           "from", "to", "into", "about", "through", "between", "by"},
    "fr": {"que", "qui", "quand", "parce", "lorsque", "puisque", "mais", "et", "ou", "donc", "car", "si", "dont", "où",
           "avec", "sans", "avant", "après", "pendant"},
}


def _dangling(text: str, language: str) -> bool:
    """A word that must not end a page: a small word, or one that starts a dependent clause or a complement ("whether",
    "that", "nothing", conjunctions, auxiliaries...). Punctuation at its end makes it a legitimate end."""
    if _small(text, language):
        return True
    if base.sentence_end(text) or text.rstrip().endswith((",", ";", ":")):
        return False
    toks = base.tokens(text, language)
    return len(toks) == 1 and toks[0] in DEPENDENT_WORDS[language]


def _last_line_words(texts: list[str], page: list[int], width: int = LINE_MAX) -> int:
    """Number of words on the last estimated line of a page (and how many lines there are)."""
    lines, current = 1, 0
    count = 0
    for i in page:
        length = len(texts[i])
        if current and current + 1 + length > width:
            lines += 1
            current, count = length, 1
        else:
            current += (1 if current else 0) + length
            count += 1
    return count if lines > 1 else 99


def break_penalty(texts: list[str], pages: list[list[int]], language: str = "en",
                  emphasis: frozenset[int] | set[int] = frozenset()) -> float:
    """Cost of the page breaks: a break inside a phrase (no punctuation), a page ending on a word that opens a clause or a
    complement, an orphan word alone on the last line of a page, a break right before an emphasised word (it would be cut off
    from the verb it completes), a short tail (3 words or fewer) ending a sentence that was cut. Breaks at punctuation are free."""
    total = 0.0
    for k, p in enumerate(pages):
        if _last_line_words(texts, p) == 1:
            total += 100.0
        if k > 0 and len(p) <= 3 and base.sentence_end(texts[p[-1]]) and not base.sentence_end(texts[pages[k - 1][-1]]):
            total += 120.0          # "you my checklist." alone: the sentence was cut to leave a fragment
        if k == len(pages) - 1:
            continue
        if pages[k + 1][0] in emphasis and not (base.sentence_end(texts[p[-1]]) or texts[p[-1]].rstrip().endswith((",", ";", ":"))):
            total += 150.0
        t = texts[p[-1]]
        if base.sentence_end(t) or t.rstrip().endswith((",", ";", ":")):
            continue
        following = base.tokens(texts[pages[k + 1][0]], language)
        opener = len(following) == 1 and following[0] in CLAUSE_OPENERS[language]      # a break BEFORE a clause is natural
        total += (25.0 if opener else 80.0) + (250.0 if _dangling(t, language) else 0.0)
    return total


def estimated_lines(texts: list[str], page: list[int], width: int = LINE_MAX) -> int:
    n, current = 1, 0
    for i in page:
        length = len(texts[i])
        if current and current + 1 + length > width:
            n += 1
            current = length
        else:
            current += (1 if current else 0) + length
    return n


def _size(texts: list[str], idx: list[int]) -> int:
    return sum(len(texts[i]) for i in idx) + max(0, len(idx) - 1)


def split_pages(texts: list[str], language: str = "en", characters: int = PAGE_CHARACTERS,
                max_words: int = PAGE_WORDS) -> list[list[int]]:
    """Group the words (indices) into caption pages.

    Rules: cuts at sentence ends; never a page ending on a small word (of, the, that, I, and...): it moves to the next page;
    soft cut at a comma; at most 3 lines (estimated); at least MIN_PAGE_WORDS words per page: an orphan page (1-2 words) is
    attached to the previous (or next) page if the whole fits in 3 lines, else it borrows words from the previous page. The only
    exception is a page no grouping can fill out."""
    pages: list[list[int]] = []
    current: list[int] = []

    def close() -> None:
        nonlocal current
        if not current:
            return
        rest: list[int] = []
        while len(current) > 2 and _dangling(texts[current[-1]], language):
            rest.insert(0, current.pop())
        pages.append(current)
        current = rest

    for i, t in enumerate(texts):
        if current and (_size(texts, current + [i]) > characters or len(current) >= max_words
                        or estimated_lines(texts, current + [i]) > MAX_LINES):
            close()
        current.append(i)
        if base.sentence_end(t):
            close()
        elif t.rstrip().endswith((",", ";", ":")) and (len(current) >= 5 or _size(texts, current) >= 28):
            close()
    if current:
        pages.append(current)

    def fits(idx: list[int]) -> bool:
        return (estimated_lines(texts, idx) <= MAX_LINES and len(idx) <= max_words + 3
                and _size(texts, idx) <= characters + LINE_MAX)

    k = 0
    while k < len(pages):
        p = pages[k]
        if len(p) >= MIN_PAGE_WORDS:
            k += 1
            continue
        if k > 0 and fits(pages[k - 1] + p) and (k == len(pages) - 1 or not _small(texts[p[-1]], language)):
            pages[k - 1] = pages[k - 1] + p
            del pages[k]
            k = max(0, k - 1)
            continue
        if k + 1 < len(pages) and fits(p + pages[k + 1]):
            pages[k + 1] = p + pages[k + 1]
            del pages[k]
            continue
        if k > 0:
            previous = pages[k - 1]
            for n in range(1, len(previous)):
                if len(previous) - n < MIN_PAGE_WORDS:
                    break
                new_end = previous[-n - 1]
                if len(p) + n >= MIN_PAGE_WORDS and not _small(texts[new_end], language) and fits(previous[-n:] + p):
                    pages[k - 1], pages[k] = previous[:-n], previous[-n:] + p
                    break
        k += 1
    return pages


TARGET_CPS = 16.5              # target reading speed (characters/s); a 95th percentile of 17 is the limit
PAGE_LEAD_S = 0.12             # a page appears at most this long before its first (voiced) word
PAGE_HOLD_S = 0.15             # a page stays this long after its last word is voiced out (the studio adds 0.25 s of its own)
PAGE_GLUE_GAP_S = 0.45         # gap between two pages below which the boundary is shared (no flicker of an empty screen)


def page_windows(texts: list[str], pages: list[list[int]], words: list[dict], reel_end: float) -> list[tuple[float, float]]:
    """Display window (start, end) of each page, from the voiced time of its words (align snaps them to the audio).

    A page appears PAGE_LEAD_S before its first word, never earlier than the end of the previous page's last word (that word
    is still voiced). It stays PAGE_HOLD_S after its last word. If the gap to the next page is below PAGE_GLUE_GAP_S the two
    share one boundary (the next page's start, PAGE_LEAD_S before its first word, at least the previous last word's end), so a
    new page is never grey for long; above, the screen may be empty between the two pages."""
    n = len(pages)
    a = [words[p[0]]["start"] for p in pages]
    b = [words[p[-1]]["end"] for p in pages]
    s = [0.0] * n
    e = [0.0] * n
    for k in range(n):
        lead = a[k] - PAGE_LEAD_S
        s[k] = max(lead, b[k - 1]) if k else (0.0 if a[0] < 0.5 else max(lead, 0.0))
        s[k] = min(s[k], a[k])
    for k in range(n - 1):
        e[k] = s[k + 1] if a[k + 1] - b[k] < PAGE_GLUE_GAP_S else min(b[k] + PAGE_HOLD_S, s[k + 1])
    e[-1] = max(reel_end, b[-1] + 0.3)
    return list(zip(s, e))


def _page_cost(texts: list[str], pages: list[list[int]], words: list[dict], reel_end: float, language: str = "en",
               emphasis: frozenset[int] | set[int] = frozenset()) -> float:
    windows = page_windows(texts, pages, words, reel_end)
    cps = np.array([_size(texts, p) / max(e - s, 1e-3) for p, (s, e) in zip(pages, windows)])
    return (float(np.percentile(cps, 95)) * 100 + float((np.maximum(cps - TARGET_CPS, 0) ** 2).sum())
            + break_penalty(texts, pages, language, emphasis))


def optimize_pages(texts: list[str], pages: list[list[int]], words: list[dict], reel_end: float,
                   language: str = "en") -> list[list[int]]:
    emphasis = {i for i, w in enumerate(words) if w.get("emphasis")}
    """Move words (1 to 3) from a page to its neighbour as long as the cost goes down: reading speed (characters per second of
    real display, windows of ``page_windows``) plus the break penalty (mid-phrase breaks, dependent words, orphans). Keeps the splitting rules: 3 lines, 3 words at least, no page ending on a small word, no new
    sentence end in the middle of a page."""
    def valid(p: list[int]) -> bool:
        return (len(p) >= MIN_PAGE_WORDS and estimated_lines(texts, p) <= MAX_LINES and not _dangling(texts[p[-1]], language)
                and _size(texts, p) <= PAGE_CHARACTERS + LINE_MAX and len(p) <= PAGE_WORDS + 3)

    def inner_sentences(p: list[int]) -> int:
        return sum(base.sentence_end(texts[i]) for i in p[:-1])

    if len(pages) < 2:
        return pages
    best = _page_cost(texts, pages, words, reel_end, language, emphasis)
    improved = True
    for _ in range(200):
        if not improved:
            break
        improved = False
        for k in range(len(pages) - 1):
            for direction, count in ((1, 1), (-1, 1), (1, 2), (-1, 2), (1, 3), (-1, 3)):
                trial = [list(p) for p in pages]
                if len(trial[k if direction == 1 else k + 1]) <= count:
                    continue
                if direction == 1:
                    moved = trial[k][-count:]
                    del trial[k][-count:]
                    trial[k + 1] = moved + trial[k + 1]
                else:
                    trial[k] = trial[k] + trial[k + 1][:count]
                    del trial[k + 1][:count]
                if not (valid(trial[k]) and valid(trial[k + 1])):
                    continue
                if inner_sentences(trial[k]) > inner_sentences(pages[k]) or inner_sentences(trial[k + 1]) > inner_sentences(pages[k + 1]):
                    continue
                cost = _page_cost(texts, trial, words, reel_end, language, emphasis)
                if cost < best - 1e-6:
                    best, pages, improved = cost, trial, True
    return pages


def _clean_cut(texts: list[str], p: list[int], j: int, language: str) -> bool:
    """A cut before p[j] that respects the grammar: after punctuation, or before a word that opens a clause or a prepositional
    phrase (and, where, until, because, in...), and not after a word that must stay with what follows."""
    prev = texts[p[j - 1]]
    if _dangling(prev, language):
        return False
    if prev.rstrip().endswith((",", ";", ":")) or base.sentence_end(prev):
        return True
    return base.tokens(texts[p[j]], language)[:1] != [] and base.tokens(texts[p[j]], language)[0] in CLAUSE_OPENERS[language]


def split_pages_on_timing(texts: list[str], pages: list[list[int]], words: list[dict], reel_end: float,
                          language: str = "en") -> list[list[int]]:
    """Timing-aware page splits, after ``optimize_pages``. (1) A sentence end ends its page when the next word starts a new
    beat (a new scene) or follows a pause of PAGE_SPLIT_PAUSE_S or more: otherwise the next sentence sits grey on screen, unread
    ("Why?" 1.4 s before it is said, a page straddling a scene cut). (2) A page displayed longer than PAGE_MAX_S is cut near the
    middle of its time at a clean clause boundary (punctuation, or before and/where/until/because/a preposition), both halves
    keeping MIN_TAIL_WORDS words (no fragment of 3 words closing a sentence) and not splitting a verb from its keyword
    (emphasised word). A whole sentence (also up to PAGE_HARD_S) is kept in one piece. When no clean cut exists the page may stay up to PAGE_HARD_S; beyond, the best non-dangling cut is used."""
    emphasis = {i for i, w in enumerate(words) if w.get("emphasis")}
    out: list[list[int]] = []
    for p in pages:
        cur: list[int] = []
        for j, i in enumerate(p):
            cur.append(i)
            if j < len(p) - 1 and base.sentence_end(texts[i]):
                nxt = words[p[j + 1]]
                if (nxt.get("beat") != words[i].get("beat") and "beat" in nxt) or nxt["start"] - words[i]["end"] >= PAGE_SPLIT_PAUSE_S:
                    out.append(cur)
                    cur = []
        if cur:
            out.append(cur)
    pages = out
    for _ in range(50):
        windows = page_windows(texts, pages, words, reel_end)
        done = True
        for k, (p, (s0, e0)) in enumerate(zip(pages, windows)):
            if e0 - s0 <= PAGE_MAX_S or len(p) < 2 * MIN_PAGE_WORDS:
                continue
            whole = base.sentence_end(texts[p[-1]]) and not any(base.sentence_end(texts[i]) for i in p[:-1]) and (
                p[0] == 0 or base.sentence_end(texts[p[0] - 1]))
            if whole and e0 - s0 <= PAGE_HARD_S:
                continue            # one whole sentence, a bit long: better than two fragments
            mid = (words[p[0]]["start"] + words[p[-1]]["end"]) / 2
            best, best_cost = None, 1e9
            for strict in (True, False):
                if not strict and e0 - s0 <= PAGE_HARD_S:
                    break
                lo = MIN_TAIL_WORDS if strict else MIN_PAGE_WORDS
                for j in range(lo, len(p) - lo + 1):
                    if _dangling(texts[p[j - 1]], language):
                        continue
                    punct = texts[p[j - 1]].rstrip().endswith((",", ";", ":")) or base.sentence_end(texts[p[j - 1]])
                    if strict and not _clean_cut(texts, p, j, language):
                        continue
                    if p[j] in emphasis and not punct:
                        continue
                    cost = abs(words[p[j]]["start"] - mid) - (0.6 if punct else 0.0)
                    if cost < best_cost:
                        best, best_cost = j, cost
                if best is not None:
                    break
            if best is not None:
                pages = pages[:k] + [p[:best], p[best:]] + pages[k + 1:]
                done = False
                break
        if done:
            break
    return pages


# --- mascot gestures inside a beat -------------------------------------------------------------------------------------
# The script gives one pose per beat; held for a whole 8-10 s beat the mascot looks frozen, and a pose that covers the face
# (facepalm, thinking) hides the mouth while it talks. Inside a beat the pose therefore changes on clause boundaries.
FACE_POSES = {"facepalm", "thinking"}
FACE_POSE_MAX_S = 1.8          # a pose over the face is a short reaction, then the mascot talks again
GESTURE_MIN_S = 2.4            # no gesture change sooner than this after the previous one
GESTURE_MAX_S = 4.0            # nor later than this (a hold longer than ~4 s reads as a frozen mascot)
CTA_LEAD_MIN_S = 1.0           # a call-to-action gesture needs this much talk before the CTA word to be a separate key
REVEAL_SETUP_POSE = "thinking"  # the mascot wonders while a teaser ("?") is on screen, before the reveal
TALK_POSES = ("arms-open", "neutral", "point-scene", "thumbs-up")


def _payoff_cue(scene: dict, cues: dict[str, float]) -> tuple[str, float] | None:
    """The moment a payoff scene lands, as (kind, time): the CTA word of a comment-cta, or the reveal cue of a big-number
    (its ``props.cue``, default 'enter'), a little before the word as for every pose lead."""
    if scene["type"] == "comment-cta" and "word" in cues:
        return "cta", cues["word"]
    if scene["type"] == "big-number":
        name = (scene.get("props") or {}).get("cue") or "enter"
        if name in cues:
            return "reveal", round(cues[name] - ENTER_LEAD_S, 3)
    return None


def gesture_keys(pose: str, expression: str, words: list[dict], start: float, end: float, beat: int) -> list[dict]:
    """Extra pose keys inside one beat, after its own key at ``start``: on the first word after a clause boundary (a word
    ending in , . ! ? : ;) or on an emphasised word, at least GESTURE_MIN_S after the previous change, at most
    GESTURE_MAX_S (then on the nearest word start). Deterministic: the talk poses rotate with the beat index."""
    if not words:
        return []
    starts = [w["start"] for w in words]
    boundary = {k for k in range(1, len(words)) if words[k - 1]["text"][-1:] in ",.!?:;" or words[k].get("emphasis")}
    out: list[dict] = []
    last_t, last_pose = start, pose
    rot = beat
    max_hold = FACE_POSE_MAX_S if pose in FACE_POSES else GESTURE_MAX_S
    while True:
        lo, hi = last_t + (FACE_POSE_MAX_S * 0.6 if last_pose in FACE_POSES else GESTURE_MIN_S), last_t + max_hold
        if hi > end - 1.0:          # keep the last second of the beat: the next beat brings its own pose
            break
        cands = [k for k in boundary if lo <= starts[k] <= hi]
        if cands:
            k = min(cands)
        else:
            inside = [k for k in range(len(words)) if lo <= starts[k] <= hi]
            if not inside:
                break
            k = min(inside, key=lambda j: abs(starts[j] - hi))
        nxt = next(p for j in range(len(TALK_POSES)) if (p := TALK_POSES[(rot + j) % len(TALK_POSES)]) != last_pose)
        rot += 1
        out.append({"t": round(starts[k], 3), "pose": nxt, "expression": "smile" if expression == "wink" else expression})
        last_t, last_pose, max_hold = starts[k], nxt, GESTURE_MAX_S
    return out


def _seed(name: str) -> int:
    return int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:4], "big") & 0x7FFFFFFF


def _cue_time(trigger: str, words: list[dict], indices: list[int], name: str, beat: int, language: str) -> float:
    """Start of the word (or of the first word of a phrase) that triggers a cue, among the words of the beat. Same search as the
    script validation (``script.find_cue``): flattened tokens, hyphenated words and numbers included."""
    k = find_cue(trigger, [words[i]["text"] for i in indices], language)
    if k is None:
        raise ReelError(f"beat {beat}: trigger word \"{trigger}\" of cue \"{name}\" not found in the aligned text")
    return words[indices[k]]["start"]


def _snap_pages_to_cuts(captions: list[dict], cuts: list[float], words: list[dict]) -> None:
    """A page boundary within CUT_SNAP_S of a scene cut moves onto the cut (a change of picture and of caption a few frames
    apart reads as a stutter). Only if the page still starts before its first word and the previous page's last word is over."""
    for k in range(1, len(captions)):
        c, prev = captions[k], captions[k - 1]
        near = [t for t in cuts if 1e-6 < abs(t - c["start"]) <= CUT_SNAP_S]
        if not near:
            continue
        t = min(near, key=lambda x: abs(x - c["start"]))
        if t > words[c["words"][0]]["start"] or t < words[prev["words"][-1]]["end"] or t <= prev["start"]:
            continue
        glued = abs(prev["end"] - c["start"]) < 1e-6
        c["start"] = round(t, 3)
        if glued or prev["end"] > t:
            prev["end"] = round(t, 3)


def build(name: str, script: dict, words_json: dict, mouth_json: dict, audio_rel: str | None,
          language: str = "en") -> dict[str, Any]:
    words_in = words_json["words"]
    fps, duration = config.FPS, words_json["duration"]
    windows = [(b["start"], b["end"]) for b in words_json["beats"]]
    if len(windows) != len(script["beats"]):
        raise ReelError("words.json does not match script.json (different number of beats): run `align --force`")
    words = [{"text": m["text"], "start": m["start"], "end": m["end"], "emphasis": bool(m["emphasis"])} for m in words_in]
    texts = [m["text"] for m in words_in]
    # The reel ends TAIL_S after the last word; the voice file may carry more silence, which the composition simply cuts.
    last_end = max((m["end"] for m in words_in), default=duration)
    total_frames = int(math.ceil((last_end + TAIL_S) * fps))
    reel_end = round(total_frames / fps, 3)
    limit = reel_end
    pages = optimize_pages(texts, split_pages(texts, language), words_in, limit, language)
    pages = split_pages_on_timing(texts, pages, words_in, limit, language)
    windows_p = page_windows(texts, pages, words_in, limit)
    captions = [{"start": round(d, 3), "end": round(f, 3), "words": p} for p, (d, f) in zip(pages, windows_p)]
    sections, scenes, poses = [], [], []
    counter = None
    label = None
    prev_theme = "paper"
    for i, beat in enumerate(script["beats"]):
        d, f = windows[i]
        new_counter = beat.get("counter")
        indices = [k for k, m in enumerate(words_in) if m["beat"] == i]
        sc = beat["scene"]
        cues = {n: round(_cue_time(w, words_in, indices, n, i, language), 3) for n, w in (sc.get("cues") or {}).items()}
        # A scene whose entrance is cued on a later word of its beat starts on that word: the previous scene holds until
        # then instead of leaving the centre empty ("Here is the method." with nothing on screen).
        start = d
        if "enter" in cues and cues["enter"] - d > ENTER_HOLD_S:
            # The first cue counts, not always "enter": a cue spoken before the scene starts would fall outside it.
            start = max(d, min(cues.values()) - ENTER_LEAD_S)
        theme = beat.get("theme") or "paper"
        if theme != prev_theme and start == d and indices:
            # A hard theme cut lands on the first word of the beat (minus the lead), not in the pause before it.
            start = max(d, words_in[indices[0]]["start"] - ENTER_LEAD_S)
        prev_theme = theme
        if i == 0:
            start = 0.0
        # Section label, theme (scene start) and the beat's first pose key change together, on the scene start: no label or
        # pose over the previous scene while this one is still held back.
        if beat["section"] != label or new_counter:
            # A counter belongs to the section that declares it ("STEPS 3" during the method): a new section without
            # its own counter drops it instead of carrying a stale value to the end of the reel.
            counter = new_counter
            label = beat["section"]
            section = {"start": round(start, 3), "label": label}
            if counter:
                section["counter"] = {"label": counter["label"], "value": counter["value"]}
            sections.append(section)
        spec = {"id": f"s{i + 1:02d}-{sc['type']}", "type": sc["type"], "start": round(start, 3), "end": round(f, 3),
                "props": sc.get("props") or {}, "cues": cues}
        if beat.get("theme"):
            spec["theme"] = beat["theme"]
        scenes.append(spec)
        key = {"t": round(start, 3) if i else 0.0, "pose": beat["pose"], "expression": beat["expression"]}
        beat_words = [words_in[k] for k in indices]
        gesture_end = f
        cta_key = None
        payoff = _payoff_cue(sc, cues)
        if payoff is not None and payoff[1] - start >= CTA_LEAD_MIN_S:
            # A payoff scene (the call to action, a number reveal): the mascot talks first, then makes the beat's gesture
            # exactly on the payoff word instead of holding it through the whole beat ("The result?" is not a celebration yet).
            previous = poses[-1]["pose"] if poses else None
            if payoff[0] == "reveal" and previous != REVEAL_SETUP_POSE and beat["pose"] != REVEAL_SETUP_POSE:
                talk = REVEAL_SETUP_POSE
            else:
                talk = next(p for j in range(len(TALK_POSES)) if (p := TALK_POSES[(i + j) % len(TALK_POSES)]) not in (previous, beat["pose"]))
            cta_key = {"t": payoff[1], "pose": beat["pose"], "expression": beat["expression"]}
            key = {"t": key["t"], "pose": talk, "expression": "smile" if beat["expression"] in ("wink", "laugh") else beat["expression"]}
            gesture_end = payoff[1]
        if not poses or (poses[-1]["pose"], poses[-1]["expression"]) != (key["pose"], key["expression"]):
            poses.append(key)
        for extra in gesture_keys(key["pose"], key["expression"], beat_words, start, gesture_end, i):
            if (poses[-1]["pose"], poses[-1]["expression"]) != (extra["pose"], extra["expression"]):
                poses.append(extra)
        if cta_key and (poses[-1]["pose"], poses[-1]["expression"]) != (cta_key["pose"], cta_key["expression"]):
            poses.append(cta_key)
    # A scene stays on screen until the start of the next one (no hole), the last one until the end of the reel (tail included).
    for a, b in zip(scenes, scenes[1:]):
        a["end"] = b["start"]
    scenes[0]["start"] = 0.0
    scenes[-1]["end"] = reel_end
    _snap_pages_to_cuts(captions, [s["start"] for s in scenes[1:]], words_in)
    # Tail: the mascot keeps its pose and winks right after the last word.
    if poses and poses[-1]["expression"] != "wink":
        poses.append({"t": round(min(duration + 0.05, reel_end - 0.3), 3), "pose": poses[-1]["pose"], "expression": "wink"})
    return {
        "version": VERSION, "fps": fps, "width": config.WIDTH, "height": config.HEIGHT, "durationInFrames": total_frames,
        "theme": "paper", "language": language, "audio": audio_rel, "words": words, "captions": captions,
        "sections": sections, "scenes": scenes,
        "avatar": {"visible": True, "poses": poses,
                   "mouth": [{"t": k["t"], "shape": k["shape"]} for k in mouth_json["keys"] if k["t"] <= reel_end],
                   "seed": _seed(name)},
    }


# --- validation of the contract (docs/timeline-contract.md, "Validation") ----------------------------------------------------

def _sorted(values: list[float]) -> bool:
    return all(a <= b + 1e-9 for a, b in zip(values, values[1:]))


def validate(tl: dict[str, Any], catalog: dict[str, dict[str, Any]] | None = None, *,
             unknown_scenes_are_errors: bool = True) -> list[str]:
    """Errors of a timeline against the contract: unsorted lists, times outside the audio, invalid caption indices, scene type
    unknown to the catalog, scene overflowing the duration, first pose not at t = 0, values outside the enumerations."""
    errors: list[str] = []
    for key in ("version", "fps", "width", "height", "durationInFrames", "theme", "audio", "words", "captions", "sections",
                "scenes", "avatar"):
        if key not in tl:
            errors.append(f"missing field '{key}'")
    if errors:
        return errors
    if tl["version"] != VERSION:
        errors.append(f"version {tl['version']} (expected {VERSION})")
    if tl["fps"] <= 0 or tl["durationInFrames"] <= 0:
        errors.append("fps and durationInFrames must be positive")
        return errors
    end = tl["durationInFrames"] / tl["fps"]
    eps = 1e-3                           # times are rounded to the millisecond
    if tl["theme"] not in THEMES:
        errors.append(f"unknown theme {tl['theme']!r}")
    if tl.get("language", "en") not in base.LANGUAGES:
        errors.append(f"unknown language {tl.get('language')!r}")
    words = tl["words"]
    if not _sorted([w["start"] for w in words]):
        errors.append("words are not sorted by start")
    for i, w in enumerate(words):
        if w["end"] < w["start"] or w["start"] < -eps or w["end"] > end + eps:
            errors.append(f"words/{i}: times {w['start']}-{w['end']} outside the reel (0-{end:.3f} s)")
            break
    caps = tl["captions"]
    if not _sorted([c["start"] for c in caps]):
        errors.append("captions are not sorted by start")
    for i, c in enumerate(caps):
        if c["end"] < c["start"] or c["end"] > end + eps:
            errors.append(f"captions/{i}: times {c['start']}-{c['end']} outside the reel")
        if not c["words"] or any(not isinstance(k, int) or not 0 <= k < len(words) for k in c["words"]):
            errors.append(f"captions/{i}: invalid word indices")
    if not _sorted([s["start"] for s in tl["sections"]]):
        errors.append("sections are not sorted by start")
    for i, s in enumerate(tl["sections"]):
        if not 0 <= s["start"] <= end + eps:
            errors.append(f"sections/{i}: start {s['start']} outside the reel")
    scenes = tl["scenes"]
    if not _sorted([s["start"] for s in scenes]):
        errors.append("scenes are not sorted by start")
    seen: set[str] = set()
    for i, s in enumerate(scenes):
        if s["id"] in seen:
            errors.append(f"scenes/{i}: duplicate id {s['id']}")
        seen.add(s["id"])
        if s["end"] < s["start"] or s["start"] < -eps:
            errors.append(f"scenes/{i}: invalid interval {s['start']}-{s['end']}")
        if s["end"] > end + eps:
            errors.append(f"scenes/{i}: ends at {s['end']} s, after the end of the reel ({end:.3f} s)")
        if s.get("theme") is not None and s["theme"] not in THEMES:
            errors.append(f"scenes/{i}: unknown theme {s['theme']!r}")
        for cue, t in (s.get("cues") or {}).items():
            if not s["start"] - eps <= t <= end + eps:
                errors.append(f"scenes/{i}: cue '{cue}' at {t} s is outside the reel")
        if catalog is not None and s["type"] not in catalog:
            msg = f"scenes/{i}: scene type '{s['type']}' is unknown to the catalog"
            if unknown_scenes_are_errors:
                errors.append(msg)
            else:
                log.warning("timeline: %s", msg)
    avatar = tl["avatar"]
    poses, mouth = avatar["poses"], avatar["mouth"]
    if not poses or poses[0]["t"] != 0:
        errors.append("the first pose must be at t = 0")
    if not _sorted([p["t"] for p in poses]):
        errors.append("avatar.poses are not sorted by t")
    for i, p in enumerate(poses):
        if p["pose"] not in POSES or p["expression"] not in EXPRESSIONS:
            errors.append(f"avatar.poses/{i}: unknown pose or expression ({p['pose']}, {p['expression']})")
        if p["t"] > end + eps:
            errors.append(f"avatar.poses/{i}: t {p['t']} outside the reel")
    if not _sorted([m["t"] for m in mouth]):
        errors.append("avatar.mouth is not sorted by t")
    for i, m in enumerate(mouth):
        if m["shape"] not in SHAPES:
            errors.append(f"avatar.mouth/{i}: unknown shape {m['shape']!r}")
            break
        if m["t"] > end + eps:
            errors.append(f"avatar.mouth/{i}: t {m['t']} outside the reel")
            break
    return errors


def run(reel: Reel, force: bool = False) -> dict:
    output = reel.path("timeline.json")
    inputs = [reel.path(n) for n in ("script.json", "words.json", "mouth.json", "voice.wav")]
    public = config.paths().public_reels / reel.name
    if reel.is_fresh(output, *inputs) and (public / "timeline.json").exists() and not force:
        log.info("timeline.json is up to date: skipped")
        return reel.read("timeline.json")
    script = load(reel)
    language = reel.language
    tl = build(reel.name, script, reel.read("words.json"), reel.read("mouth.json"), f"reels/{reel.name}/voice.wav", language)
    errors = validate(tl, catalog_mod.load())          # an unknown scene type would render as a red error card: refused
    if errors:
        raise ReelError("timeline refused: " + " ; ".join(errors[:6]))
    reel.write(tl, "timeline.json")
    public.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(reel.path("voice.wav"), public / "voice.wav")
    shutil.copyfile(output, public / "timeline.json")
    reel.mark(output, *inputs)
    reel.update_state(timeline={"durationInFrames": tl["durationInFrames"], "pages": len(tl["captions"]),
                                "scenes": len(tl["scenes"]), "public": str(public)})
    return tl
