import json
import subprocess

import pytest

from reelforge import align, check, config, design_voice, media, mouth, package, render, timeline, voice
from reelforge import __main__ as cli
from reelforge.recognition import Word
from reelforge.reel import ReelError


@pytest.fixture
def aligned(made_script):
    voice.run(made_script)
    align.run(made_script)
    return made_script


def test_align_stub_covers_script(aligned):
    w = aligned.read("words.json")
    assert w["mode"] == "stub" and len(w["beats"]) == 6
    starts = [x["start"] for x in w["words"]]
    assert starts == sorted(starts) and all(x["end"] > x["start"] for x in w["words"])
    assert 3 <= sum(x["emphasis"] for x in w["words"]) <= 6
    assert w["words"][0]["text"] == "Nine"


def test_align_with_recognition(aligned, fake_whisper):
    truth = aligned.read("words.json")["words"]
    takes = aligned.read("voice", "takes.json")
    takes["provider"] = "stub-checked"
    aligned.write(takes, "voice", "takes.json")
    fake_whisper.fixed = [Word(x["text"].strip(".,!?"), x["start"], x["end"]) for x in truth]
    out = align.run(aligned, force=True)
    assert out["mode"] == "whisper" and out["wer"] == 0
    assert all(x["source"] == "recognized" for x in out["words"])
    assert fake_whisper.calls == 1
    align.run(aligned, force=True)
    assert fake_whisper.calls == 1          # transcription cached


def test_beat_boundaries():
    rec = [Word("one", 0, .4), Word("two", .5, .9), Word("three", 1.5, 1.9), Word("four", 2.0, 2.4)]
    w, share, mode = align.beat_boundaries(["one two", "three four"], rec, 2.5)
    assert mode == "words" and w[0][1] == pytest.approx(1.2) and w[1][1] == 2.5
    w, share, mode = align.beat_boundaries(["one two", "three four"], [], 2.0)
    assert mode == "proportional" and w[0][1] == pytest.approx(2.0 * 7 / 17) and w[1][1] == 2.0


def test_timeline_contract(aligned, monkeypatch):
    mouth.run(aligned)
    tl = timeline.run(aligned)
    assert timeline.validate(tl, None) == []
    assert tl["version"] == 1 and tl["theme"] == "paper" and tl["language"] == "en" and (tl["width"], tl["height"]) == (1080, 1920)
    assert tl["avatar"]["poses"][0]["t"] == 0 and tl["avatar"]["poses"][-1]["expression"] == "wink"
    assert tl["scenes"][-1]["end"] <= tl["durationInFrames"] / 30 + 1e-3
    assert all(len(p["words"]) >= 1 for p in tl["captions"])
    pub = config.paths().public_reels / aligned.name
    assert (pub / "voice.wav").exists() and json.loads((pub / "timeline.json").read_text()) == tl
    # cues resolve to the word start
    stamp = next(s for s in tl["scenes"] if s["cues"])
    assert all(stamp["start"] - 0.01 <= t for t in stamp["cues"].values())


def test_timeline_step_refuses_an_unknown_scene_even_for_a_stub_script(aligned):
    from reelforge import script as script_mod
    mouth.run(aligned)
    assert aligned.state["script"]["provider"] == "stub"
    s = script_mod.load(aligned)
    s["beats"][0]["scene"]["type"] = "no-such-scene"
    aligned.write(s, "script.json")
    with pytest.raises(ReelError, match="unknown to the catalog"):
        timeline.run(aligned)


def test_timeline_validation_catches_errors(aligned):
    mouth.run(aligned)
    tl = timeline.run(aligned)
    cat = {"stop-stamp": {}}
    assert any("unknown to the catalog" in e for e in timeline.validate(tl, cat))
    bad = json.loads(json.dumps(tl))
    bad["scenes"][0]["end"] = 999
    bad["captions"][0]["words"] = [10 ** 6]
    bad["avatar"]["poses"][0]["t"] = 0.5
    bad["avatar"]["mouth"].reverse()
    errs = " | ".join(timeline.validate(bad, None))
    for needle in ("after the end", "invalid word indices", "first pose", "avatar.mouth is not sorted"):
        assert needle in errs


def test_caption_pages_rules():
    texts = "Why? Because you start by introducing yourself and the of".split()
    pages = timeline.split_pages(texts, "en")
    assert [i for p in pages for i in p] == list(range(len(texts)))
    assert all(not timeline._small(texts[p[-1]], "en") or len(p) <= 2 for p in pages[:-1])


def fake_render(monkeypatch, reel_dir_holder):
    real = subprocess.run

    def run(cmd, *a, **kw):
        if cmd[0].endswith("npx") or cmd[0] == "npx":
            out = [c for c in cmd if c.endswith("render.mp4")][0]
            ff = media.find_binary("ffmpeg")
            real([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=40",
                  "-f", "lavfi", "-i", "sine=frequency=300:duration=40", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "35",
                  "-pix_fmt", "yuv420p", "-c:a", "aac", out], check=True)
            return subprocess.CompletedProcess(cmd, 0, "ok", "")
        return real(cmd, *a, **kw)

    monkeypatch.setattr(render.subprocess, "run", run)


def test_render_command(aligned, monkeypatch):
    monkeypatch.setenv("REELFORGE_RENDER_CONCURRENCY", "3")
    cmd = render.command(aligned)
    assert cmd[1:4] == ["remotion", "render", "src/index.ts"] and "--concurrency=3" in cmd and "Reel" in cmd


def test_render_requires_node_modules(aligned):
    mouth.run(aligned)
    timeline.run(aligned)
    with pytest.raises(ReelError, match="node_modules"):
        render.run(aligned)


def test_render_corrects_the_audio_lag(aligned, root, monkeypatch):
    mouth.run(aligned)
    timeline.run(aligned)
    (root / "studio" / "node_modules").mkdir()
    real, ff, wav, lags = subprocess.run, media.find_binary("ffmpeg"), aligned.path("voice.wav"), []

    def run(cmd, *a, **kw):
        if not cmd[0].endswith("npx"):
            return real(cmd, *a, **kw)
        out = aligned.path("render.mp4")
        real([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=64x64:r=30:d=12", "-i", wav, "-af", "adelay=60:all=1",
              "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out], check=True)
        lags.append(render.measure_lag(out, wav, ff))
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    monkeypatch.setattr(render.subprocess, "run", run)
    render.run(aligned)
    assert lags and lags[0] > 0.04
    assert abs(render.measure_lag(aligned.path("render.mp4"), wav, ff)) < 0.015


def test_render_check_package(aligned, root, monkeypatch):
    mouth.run(aligned)
    timeline.run(aligned)
    (root / "studio" / "node_modules").mkdir()
    fake_render(monkeypatch, None)
    render.run(aligned)
    assert aligned.path("render.mp4").exists() and aligned.state["render"]["size"] > 0
    res = check.run(aligned, review=True)
    assert aligned.path("qa", "report.md").exists() and aligned.path("qa", "contact-sheet.jpg").exists()
    assert any("frozen" in e for e in res.errors) is False
    assert res.measures["width"] == 1080 and res.measures["frames"] >= 1190
    assert "Visual review" in aligned.path("qa", "report.md").read_text()
    out = package.run(aligned)
    txt = aligned.path("caption.txt").read_text()
    assert "Made with the help of AI: generated voice and animation." in txt and "#" in txt
    assert aligned.path("cover.jpg").exists() and out["disclosure"] == "unknown"
    assert aligned.path("qa", "compliance.md").exists()


def test_visual_review_is_advisory(made_script, monkeypatch):
    media.run([media.find_binary("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=2",
               "-f", "lavfi", "-i", "sine=frequency=300:duration=2", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
               "-c:a", "aac", made_script.path("render.mp4")])
    monkeypatch.setattr(check, "visual_review", lambda reel, sheet: {"verdict": "needs_fixes", "problems": [
        {"second": 1, "severity": "blocking", "description": "text cut off"}]})
    res = check.run(made_script, review=True)
    assert "visual review (blocking, ~1 s): text cut off" in res.warnings and res.errors == []
    again = check.run(made_script)                                          # what the next `continue` reads
    assert again.warnings == res.warnings and again.errors == []


def test_check_detects_frozen_and_empty():
    import numpy as np
    frames = np.zeros((60, 96, 54), dtype=np.uint8)
    frames[30:] = (np.arange(30)[:, None, None] * 7 % 255).astype(np.uint8)
    runs = check.frozen_runs(frames)
    assert runs and runs[0][0] == 0
    assert check.empty_runs(frames)


def test_disclosure_follows_reference(root, reference_voice):
    assert package.reference_kind() == "unknown"                      # a bare excerpt: no consent is claimed
    assert package.disclosure("en") == package.DISCLOSURES["en"]["unknown"]
    assert "consent" not in package.disclosure("en")
    (reference_voice / "reference.consent").write_text("Written consent kept by the publisher.\n")
    assert package.disclosure("en") == package.DISCLOSURES["en"]["cloned"]
    (reference_voice / "reference.source").write_text("INVENTED VOICE\n")
    assert "AI-invented" in package.disclosure("en")
    assert "inventée" in package.disclosure("fr")


def test_design_voice(root, fake_voice, tmp_path):
    folder = root / "voice-reference"
    rep = design_voice.run("a calm voice", None, "5,6")
    assert [c["seed"] for c in rep["candidates"]] == [5, 6]
    src = (folder / "reference.source").read_text()
    assert "INVENTED VOICE" in src and "Description: a calm voice" in src and "Seed:" in src
    assert (folder / "reference.wav").exists() and (folder / "reference.txt").read_text().strip()
    assert package.reference_kind() == "invented"
    with pytest.raises(ReelError):
        design_voice.parse_seeds("a,b")


def test_design_voice_never_overwrites_a_reference_without_force(root, fake_voice):
    folder = root / "voice-reference"
    folder.mkdir()
    (folder / "reference.wav").write_bytes(b"RIFFold")
    (folder / "reference.txt").write_text("old transcript\n")
    (folder / "reference.consent").write_text("hand-written consent note\n")
    with pytest.raises(ReelError, match="--force"):
        design_voice.run("a calm voice", None, "5")
    assert not fake_voice.jobs                                             # refused before any GPU job
    assert (folder / "reference.wav").read_bytes() == b"RIFFold"
    rep = design_voice.run("a calm voice", None, "5", force=True)
    archived = rep["archived"]
    assert archived.parent == folder / "previous"
    assert (archived / "reference.wav").read_bytes() == b"RIFFold"
    assert (archived / "reference.consent").read_text() == "hand-written consent note\n"
    assert (archived / "reference.txt").read_text() == "old transcript\n"
    assert not (folder / "reference.consent").exists()                      # the new voice is invented: no stale consent note
    assert "INVENTED VOICE" in (folder / "reference.source").read_text()
    assert (folder / "reference.wav").read_bytes() != b"RIFFold"


def run_cli(capsys, *argv):
    code = cli.main(list(argv))
    o = capsys.readouterr()
    return code, o.out, o.err


def test_cli_all_with_approval_stub(root, capsys, monkeypatch):
    (root / "studio" / "node_modules").mkdir()
    fake_render(monkeypatch, None)
    code, out, err = run_cli(capsys, "all", "Cli topic", "--approve-script", "--provider", "stub")
    assert code == 0, err
    folder = next((root / "reels").iterdir())
    for name in ("voice.wav", "words.json", "mouth.json", "timeline.json", "render.mp4", "qa/report.md", "caption.txt", "cover.jpg"):
        assert (folder / name).exists(), name
    code, out, _ = run_cli(capsys, "status")
    assert "[x] package" in out


def test_continue_stops_on_a_refused_voice_take(made_script, reference_voice, fake_voice, fake_whisper):
    fake_whisper.fixed = [Word("nonsense", 0, 1), Word("words", 1, 2)]
    jobs = []
    for _ in range(2):                                                      # the second run finds voice.wav up to date
        with pytest.raises(ReelError, match=r"voice: .*beats\[0\]") as exc:
            cli.continue_(made_script, provider="gpu")
        assert "--force-voice" not in str(exc.value)                        # same text, same seeds: the same takes paid again
        assert made_script.path("voice.wav").exists() and not made_script.path("words.json").exists()
        jobs.append(len(fake_voice.jobs))
    assert jobs[0] == jobs[1] > 0


def test_provenance_files_without_an_excerpt_claim_nothing(root):
    folder = root / "voice-reference"
    folder.mkdir(exist_ok=True)
    (folder / "reference.source").write_text("INVENTED VOICE\n")
    assert package.reference_kind() == "unknown"
