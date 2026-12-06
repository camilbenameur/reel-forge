import numpy as np

from reelforge import mouth


def shapes(word, lang="en"):
    return [s for s, _ in mouth.word_shapes(word, lang)]


def test_english_rules():
    assert shapes("map") == ["A", "C", "A"]
    assert shapes("fun")[0] == "G"
    assert shapes("hello") == ["C", "H", "E"]
    assert shapes("boot")[1] == "F"
    assert shapes("the") == ["B", "C"]
    assert shapes("123") == []


def test_french_rules():
    assert shapes("bonjour", "fr")[:2] == ["A", "E"]
    assert shapes("pourquoi", "fr")[1] == "F"
    assert mouth.word_shapes("mangent", "fr")


def test_smooth_min_frames():
    out = mouth.smooth(list("XXXXXXBXXXXXX"))
    runs = [len(list(g)) for _, g in __import__("itertools").groupby(out)]
    assert min(runs) >= mouth.MIN_FRAMES or len(runs) == 1


def test_calculate_follows_words_and_silence():
    sr = 16000
    x = np.zeros(sr * 3, dtype=np.float32)
    x[sr // 2: sr * 2] = 0.3 * np.sin(np.arange(sr * 3 // 2) / 5.0)
    keys = mouth.calculate([{"text": "hello", "start": 0.5, "end": 2.0}], x, sr, "en")
    assert keys[0] == {"t": 0.0, "shape": "X"} and keys[-1]["shape"] == "X"
    assert any(k["shape"] not in "X" for k in keys)
    assert all(a["t"] < b["t"] for a, b in zip(keys, keys[1:]))


def _runs(frames):
    import itertools
    return [(s, len(list(g))) for s, g in itertools.groupby(frames)]


def test_smooth_keeps_vowel_of_fast_word():
    out = mouth.smooth(list("BBBBBBDBBBBBB"))
    assert "D" in out and min(n for _, n in _runs(out)) >= mouth.MIN_FRAMES


def test_smooth_caps_closures():
    out = mouth.smooth(list("CCCCAAAAAAAACCCC"))
    assert max(n for s, n in _runs(out) if s == "A") <= mouth.MAX_CLOSURE_FRAMES


def test_diphthong_ie_is_open_then_closing():
    for w in ("die", "lie", "tie"):
        assert shapes(w)[:2] == ["B", "D"] or shapes(w)[1:3] == ["D", "B"]
    assert shapes("field") == ["G", "B", "H", "B"]


def test_energy_pass_opens_loud_hold_and_breaks_long_runs():
    frames = list("BBBBBBBBBBBB")
    out = mouth.energy_pass(frames, np.full(12, 1.2))
    assert max(n for _, n in _runs(out)) <= mouth.MAX_HOLD_FRAMES
    assert any(s in "CD" for s in out)
    quiet = mouth.energy_pass(list("BBBB"), np.full(4, 0.05))
    assert quiet == list("BBBB")


def test_fast_loud_speech_has_no_long_hold():
    sr = 16000
    t = np.arange(sr * 2) / sr
    x = (0.3 * np.sin(2 * np.pi * 150 * t)).astype(np.float32)
    words = [{"text": w, "start": 0.1 + 0.2 * i, "end": 0.3 + 0.2 * i} for i, w in enumerate(["ten", "die", "in", "the", "first", "second"])]
    keys = mouth.calculate(words, x, sr, "en")
    ts = [k["t"] for k in keys] + [1.3]
    voiced = [(a, b) for (a, b), k in zip(zip(ts, ts[1:]), keys) if a >= 0.1 and b <= 1.3]
    assert max(b - a for a, b in voiced) <= 7 / 30 + 1e-6


def test_onset_closures_close_the_lips_on_m_b_p():
    frames = ["X", "X", "C", "C", "E", "E", "B", "B", "X", "X"]
    words = [{"text": "More", "start": 2 / 30, "end": 8 / 30}]
    out = mouth.onset_closures(frames, words, fps=30)
    assert out[2:4] == ["A", "A"] and out[4:] == frames[4:]
    # an existing closure at the onset is kept, other initials are untouched
    assert mouth.onset_closures(["A", "A", "C", "C"], [{"text": "me", "start": 0.0, "end": 0.1}], fps=30) == ["A", "A", "C", "C"]
    assert mouth.onset_closures(frames, [{"text": "so", "start": 2 / 30, "end": 0.2}], fps=30) == frames


def test_guide_is_not_puckered():
    shapes = [sh for sh, _ in mouth.word_shapes("GUIDE", "en")]
    assert "F" not in shapes and "D" in shapes


def test_r_before_ee_is_not_rounded():
    assert "E" not in shapes("three")
    assert shapes("reels")[0] == "B"


def test_w_is_a_short_glide():
    (f, w), *_ = mouth.word_shapes("swipe")[1:]
    assert f == "F" and w < 1.0


def test_i_consonant_silent_e_opens_wide():
    assert "D" in shapes("twice")
    assert "D" in shapes("swipe")
    assert shapes("time") == ["B", "D", "B", "A"]
