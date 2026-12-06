"""Snapping of words to the voiced audio (align) and caption page windows / breaks (timeline)."""

import numpy as np

from reelforge import align, timeline

SR = 16000


def _voice(bursts: list[tuple[float, float]], total: float) -> np.ndarray:
    rng = np.random.default_rng(1)
    x = rng.normal(0, 1e-5, int(total * SR)).astype(np.float32)
    for a, b in bursts:
        n = int((b - a) * SR)
        x[int(a * SR):int(a * SR) + n] += (0.2 * np.sin(2 * np.pi * 180 * np.arange(n) / SR)).astype(np.float32)
    return x


def test_voiced_runs_bridge_short_silences():
    runs = align.voiced_runs(_voice([(1.0, 1.5), (1.55, 2.0), (3.0, 3.4)], 4.0), SR)
    assert len(runs) == 2
    assert abs(runs[0][0] - 1.0) < 0.03 and abs(runs[0][1] - 2.0) < 0.03
    assert abs(runs[1][0] - 3.0) < 0.03 and abs(runs[1][1] - 3.4) < 0.03


def test_snap_word_stretched_over_a_pause():
    # "One:" recognized over the silence that precedes it (as whisper does); only 12.28-12.64 is voiced
    x = _voice([(11.0, 11.86), (12.28, 12.64), (12.9, 13.3)], 14.0)
    words = [{"text": "detail", "start": 10.9, "end": 11.76}, {"text": "One:", "start": 11.76, "end": 12.86},
             {"text": "open", "start": 12.86, "end": 13.3}]
    align.snap_words(words, align.voiced_runs(x, SR))
    assert abs(words[1]["start"] - 12.28) < 0.03 and abs(words[1]["end"] - 12.64) < 0.03
    assert words[0]["end"] > 11.8                                   # the voiced tail stays with the previous word
    assert abs(words[2]["start"] - 12.9) < 0.03
    for a, b in zip(words, words[1:]):
        assert a["start"] < a["end"] <= b["start"] + 1e-9


def test_snap_keeps_connected_speech_and_unvoiced_words():
    x = _voice([(1.0, 2.0)], 3.0)
    words = [{"text": "a", "start": 1.0, "end": 1.4}, {"text": "b", "start": 1.4, "end": 2.0},
             {"text": "ghost", "start": 2.4, "end": 2.8}]
    before = [dict(w) for w in words]
    align.snap_words(words, align.voiced_runs(x, SR))
    assert abs(words[0]["start"] - 1.0) < 0.03 and abs(words[1]["start"] - 1.4) < 0.03
    assert words[2] == before[2]


def _words(spec):
    return [{"text": t, "start": s, "end": e, "emphasis": False} for t, s, e in spec]


def test_page_windows_no_grey_wait_and_no_early_swap():
    words = _words([("Nine", 0.0, 0.4), ("reels", 0.4, 0.8), ("die", 0.8, 1.2), ("Why?", 3.28, 3.71),
                    ("Because", 4.04, 4.3), ("you", 4.3, 4.5), ("start.", 4.5, 4.9)])
    texts = [w["text"] for w in words]
    pages = [[0, 1, 2, 3], [4, 5, 6]]
    (s0, e0), (s1, e1) = timeline.page_windows(texts, pages, words, 6.0)
    assert s1 >= 3.71 - 1e-9                                        # the old page's last word is still voiced until then
    assert words[4]["start"] - s1 <= timeline.PAGE_LEAD_S + 1e-9    # never a grey page waiting
    assert e0 <= s1 + 1e-9 and e0 >= 3.71


def test_page_windows_long_gap_leaves_empty_screen():
    words = _words([("a", 0.0, 0.5), ("b", 0.5, 1.0), ("c.", 1.0, 1.5), ("d", 3.0, 3.5), ("e", 3.5, 4.0), ("f.", 4.0, 4.5)])
    texts = [w["text"] for w in words]
    (s0, e0), (s1, e1) = timeline.page_windows(texts, [[0, 1, 2], [3, 4, 5]], words, 5.0)
    assert abs(e0 - (1.5 + timeline.PAGE_HOLD_S)) < 1e-9 and abs(s1 - (3.0 - timeline.PAGE_LEAD_S)) < 1e-9


def test_pages_do_not_end_on_dependent_words():
    texts = "Your viewer's brain decides within one second whether to stay or to swipe away.".split()
    pages = timeline.split_pages(texts, "en")
    assert [i for p in pages for i in p] == list(range(len(texts)))
    assert not any(timeline._dangling(texts[p[-1]], "en") for p in pages[:-1])
    texts = "A lively reel is one where nothing stays still for more than half a second.".split()
    pages = timeline.split_pages(texts, "en")
    assert not any(timeline._dangling(texts[p[-1]], "en") for p in pages[:-1])


def test_break_penalty_orders_breaks():
    texts = "one two three four, five six seven eight".split()
    at_comma = [[0, 1, 2, 3], [4, 5, 6, 7]]
    mid = [[0, 1, 2], [3, 4, 5, 6, 7]]
    assert timeline.break_penalty(texts, at_comma) < timeline.break_penalty(texts, mid)
    dependent = "we know whether you stay".split()
    assert (timeline.break_penalty(dependent, [[0, 1, 2], [3, 4]])
            > timeline.break_penalty(dependent, [[0, 1], [2, 3, 4]]))
