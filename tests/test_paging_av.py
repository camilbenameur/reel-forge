"""Caption paging (clause-aware splits) and the audio/colour post-processing of a render."""
import shutil
import subprocess

import numpy as np
import pytest

from reelforge import render, timeline


def _timed(sentences, gaps=None, word_s=0.3):
    """sentences: list of (beat, text); words laid out one after the other, ``gaps[i]`` seconds before sentence i."""
    words, t = [], 0.0
    for n, (beat, text) in enumerate(sentences):
        t += (gaps or {}).get(n, 0.0)
        for tok in text.split():
            emph = tok.startswith("*")
            tok = tok.strip("*")
            words.append({"text": tok, "start": round(t, 3), "end": round(t + word_s, 3), "emphasis": emph, "beat": beat})
            t += word_s
    return words


def _pages(words, language="en"):
    texts = [w["text"] for w in words]
    end = words[-1]["end"] + 0.5
    pages = timeline.optimize_pages(texts, timeline.split_pages(texts, language), words, end, language)
    pages = timeline.split_pages_on_timing(texts, pages, words, end, language)
    return [" ".join(texts[i] for i in p) for p in pages]


def test_sentence_end_before_a_new_beat_ends_the_page():
    words = _timed([(0, "Nine reels out of ten die in the first second!"), (1, "Why? Because you start by introducing yourself.")])
    pages = _pages(words)
    assert pages[0] == "Nine reels out of ten die in the first second!"
    assert pages[1].startswith("Why?")


def test_sentence_end_before_a_pause_ends_the_page():
    words = _timed([(0, "We cut every silence today."), (0, "The result? Twice as many people stay with us.")], gaps={1: 0.3})
    assert _pages(words)[0] == "We cut every silence today."


def test_cut_sentence_breaks_on_a_clause_not_before_the_keyword():
    words = _timed([(0, "A lively reel is one where nothing stays *still* for more than half a second.")], word_s=0.27)
    pages = _pages(words)
    assert len(pages) >= 2
    assert not pages[0].endswith("stays")                      # never between the verb and its emphasised complement
    assert not any(len(p.split()) <= 3 for p in pages)


def test_no_three_word_fragment_closes_a_sentence_and_clause_stays_whole():
    words = _timed([(0, "Try this on your next reel and tell me what changes."), (0, "Comment GUIDE and I send you my checklist.")],
                   word_s=0.34)
    pages = _pages(words)
    assert pages[-1] == "Comment GUIDE and I send you my checklist."     # ~2.7-3.2 s page kept whole instead of a 3-word tail


def test_break_penalty_punishes_break_before_emphasis_and_short_tails():
    texts = "a lively reel nothing stays still for more than half a second.".split()
    emph = {5}
    good = [[0, 1, 2], [3, 4, 5, 6, 7, 8, 9, 10, 11]]
    bad = [[0, 1, 2, 3, 4], [5, 6, 7, 8, 9, 10, 11]]
    assert timeline.break_penalty(texts, bad, "en", emph) > timeline.break_penalty(texts, good, "en", emph)
    tail = [[0, 1, 2, 3, 4, 5, 6, 7, 8], [9, 10, 11]]
    assert timeline.break_penalty(texts, tail) > timeline.break_penalty(texts, [[0, 1, 2, 3, 4, 5], [6, 7, 8, 9, 10, 11]])


def test_cta_word_switches_the_mascot_to_the_pointing_gesture():
    script = {"beats": [
        {"section": "a", "scene": {"type": "stop-stamp", "props": {}, "cues": {}}, "pose": "neutral", "expression": "smile"},
        {"section": "b", "scene": {"type": "comment-cta", "props": {}, "cues": {"word": "Comment"}}, "pose": "point-down",
         "expression": "wink"}]}
    sentences = [(0, "Hello there."), (1, "Try this on your next reel and tell me what changes."), (1, "Comment GUIDE and I send it.")]
    words = _timed(sentences)
    keys = timeline.build("t", script, {"duration": words[-1]["end"] + 0.3, "beats": [
        {"start": 0.0, "end": words[1]["end"]}, {"start": words[2]["start"], "end": words[-1]["end"] + 0.3}],
        "words": words}, {"keys": [{"t": 0.0, "shape": "X"}]}, None)["avatar"]["poses"]
    cta_t = next(w["start"] for w in words if w["text"] == "Comment")
    point = [k for k in keys if k["pose"] == "point-down"]
    assert [k["t"] for k in point] == [cta_t]
    before = [k for k in keys if k["t"] < cta_t][-1]
    assert before["pose"] != "point-down"


def test_number_reveal_celebrates_on_the_reveal_cue_not_on_the_teaser():
    script = {"beats": [
        {"section": "a", "scene": {"type": "stop-stamp", "props": {}, "cues": {}}, "pose": "neutral", "expression": "smile"},
        {"section": "b", "scene": {"type": "big-number", "props": {"value": 2, "cue": "number"}, "cues": {"number": "twice"}},
         "pose": "celebrate", "expression": "smile"}]}
    sentences = [(0, "Hello there."), (1, "The result? It performs twice as well as before.")]
    words = _timed(sentences)
    keys = timeline.build("t", script, {"duration": words[-1]["end"] + 0.3, "beats": [
        {"start": 0.0, "end": words[1]["end"]}, {"start": words[2]["start"], "end": words[-1]["end"] + 0.3}],
        "words": words}, {"keys": [{"t": 0.0, "shape": "X"}]}, None)["avatar"]["poses"]
    twice = next(w["start"] for w in words if w["text"] == "twice")
    cel = [k for k in keys if k["pose"] == "celebrate" and k["expression"] == "smile"]
    assert len(cel) == 1 and abs(cel[0]["t"] - (twice - timeline.ENTER_LEAD_S)) < 1e-3
    opening = [k for k in keys if k["t"] < cel[0]["t"]][-1]
    assert opening["pose"] == "thinking" and opening["t"] >= words[2]["start"] - 0.1


@pytest.mark.parametrize("text", ["Open the folder, then drop your files in it.",
                                  "Now you can open the folder, then drop your files in it."])
def test_scene_starts_no_later_than_a_cue_spoken_before_enter(text):
    script = {"beats": [
        {"section": "a", "scene": {"type": "stop-stamp", "props": {}, "cues": {}}, "pose": "neutral", "expression": "smile"},
        {"section": "b", "scene": {"type": "folder", "props": {}, "cues": {"open": "open", "enter": "drop"}},
         "pose": "point-scene", "expression": "smile"}]}
    words = _timed([(0, "Hello there."), (1, text)])
    tl = timeline.build("t", script, {"duration": words[-1]["end"] + 0.3, "beats": [
        {"start": 0.0, "end": words[1]["end"]}, {"start": words[2]["start"], "end": words[-1]["end"] + 0.3}],
        "words": words}, {"keys": [{"t": 0.0, "shape": "X"}]}, None)
    assert timeline.validate(tl) == []
    scene = tl["scenes"][1]
    assert scene["cues"]["open"] < scene["cues"]["enter"]
    # 2 frames before the first cue, but never before the beat
    assert scene["start"] == pytest.approx(max(words[2]["start"], scene["cues"]["open"] - timeline.ENTER_LEAD_S), abs=1e-3)


def test_reel_ends_half_a_second_after_the_last_word():
    script = {"beats": [{"section": "a", "scene": {"type": "stop-stamp", "props": {}, "cues": {}}, "pose": "neutral",
                         "expression": "smile"}]}
    words = _timed([(0, "One two three four.")])
    tl = timeline.build("t", script, {"duration": words[-1]["end"] + 0.9, "beats": [{"start": 0.0, "end": words[-1]["end"] + 0.9}],
                                      "words": words},
                        {"keys": [{"t": 0.0, "shape": "X"}, {"t": words[-1]["end"] + 0.7, "shape": "B"}]}, None)
    assert abs(tl["durationInFrames"] / 30 - (words[-1]["end"] + timeline.TAIL_S)) < 1 / 30 + 1e-6
    # the voice file is longer than the reel: what goes past the end is cut, the timeline is not refused
    assert timeline.validate(tl) == []


# --- fix_av ------------------------------------------------------------------------------------------------------------------

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is missing")


def _voice(path, seconds=6.0, rate=16000):
    rng = np.random.default_rng(3)
    x = rng.standard_normal(int(seconds * rate)) * 0.2 * (np.sin(np.arange(int(seconds * rate)) / rate * 3) > 0)
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def _late_render(tmp_path):
    wav, bad = tmp_path / "voice.wav", tmp_path / "late.mp4"
    _voice(wav)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=white:s=64x64:r=30:d=6", "-i", str(wav),
                    "-af", "adelay=60:all=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(bad)],
                   check=True)
    return wav, bad


@needs_ffmpeg
def test_fix_av_uses_the_binaries_of_the_environment_variables(tmp_path, monkeypatch):
    wav, bad = _late_render(tmp_path)
    monkeypatch.setenv("REELFORGE_FFMPEG", shutil.which("ffmpeg"))
    monkeypatch.setenv("REELFORGE_FFPROBE", shutil.which("ffprobe"))
    monkeypatch.setenv("PATH", str(tmp_path))                                 # no ffmpeg there
    info = render.fix_av(bad, wav)
    assert info["fixed"] and abs(info["lag_after"]) < 0.015
    assert render.video_color_tags(bad)["color_primaries"] == "bt709"


@needs_ffmpeg
def test_fix_av_removes_a_delay_and_tags_bt709(tmp_path):
    wav, bad = _late_render(tmp_path)
    assert 0.04 < render.measure_lag(bad, wav) < 0.08
    info = render.fix_av(bad, wav)
    assert info["fixed"] and abs(info["lag_after"]) < 0.015
    assert abs(render.measure_lag(bad, wav)) < 0.015
    assert render.video_color_tags(bad) == {"color_range": "tv", "color_space": "bt709", "color_transfer": "bt709",
                                            "color_primaries": "bt709"} or render.video_color_tags(bad)["color_primaries"] == "bt709"
    assert render.fix_av(bad, wav)["fixed"] is False                  # already right: left alone


def test_fix_av_without_ffmpeg_keeps_the_file(tmp_path, monkeypatch):
    f = tmp_path / "a.mp4"
    f.write_bytes(b"x")
    monkeypatch.setattr(render.shutil, "which", lambda name: None)
    assert render.fix_av(f, tmp_path / "v.wav") == {"fixed": False, "lag_before": None, "lag_after": None}
    assert f.read_bytes() == b"x"
