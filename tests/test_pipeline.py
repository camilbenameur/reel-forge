import hashlib
import json
import subprocess

import pytest

from reelforge import align, check, config, design_voice, media, mouth, package, providers, render, timeline, voice
from reelforge import __main__ as cli
from reelforge.recognition import Word
from reelforge.reel import ReelError
from reelforge.testing import _segment, voice_output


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


def test_render_gives_no_secret_to_npm(aligned, root, monkeypatch):
    mouth.run(aligned)
    timeline.run(aligned)
    (root / "studio" / "node_modules").mkdir()
    seen = {}

    def run(cmd, **kw):
        seen.update(kw["env"])
        return subprocess.CompletedProcess(cmd, 1, "", "stopped by the test")
    monkeypatch.setattr(render.subprocess, "run", run)
    monkeypatch.setenv("EXAMPLE_SERVICE_API_KEY", "not-a-real-key")
    with pytest.raises(ReelError, match="stopped by the test"):
        render.run(aligned)
    assert "EXAMPLE_SERVICE_API_KEY" not in seen and "PATH" in seen and "ipv4first" in seen["NODE_OPTIONS"]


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
    assert "visual review (~1 s, blocking): text cut off" in res.warnings and res.errors == []
    again = check.run(made_script)                                          # what the next `continue` reads
    assert again.warnings == res.warnings and again.errors == []


def test_render_cut_off_is_redone(aligned, root, monkeypatch):
    mouth.run(aligned)
    timeline.run(aligned)
    (root / "studio" / "node_modules").mkdir()
    real, calls = subprocess.run, []

    def run(cmd, *args, **kwargs):
        if "remotion" not in cmd:
            return real(cmd, *args, **kwargs)
        calls.append(cmd)
        aligned.path("render.mp4").write_bytes(b"half a video")
        if len(calls) == 1:
            raise KeyboardInterrupt
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(render.subprocess, "run", run)
    with pytest.raises(KeyboardInterrupt):
        render.run(aligned)
    render.run(aligned)
    render.run(aligned)
    assert len(calls) == 2                                                  # redone once, then up to date


def test_cover_cut_off_is_redone(made_script, monkeypatch):
    made_script.path("render.mp4").write_bytes(b"video")

    def cut_off(cmd, *args, **kwargs):
        made_script.path("cover.jpg").write_bytes(b"half")
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(media, "run", cut_off)
        with pytest.raises(KeyboardInterrupt):
            package.run(made_script)
    monkeypatch.setattr(media, "run", lambda cmd, *args, **kwargs: made_script.path("cover.jpg").write_bytes(b"whole"))
    package.run(made_script)
    assert made_script.path("cover.jpg").read_bytes() == b"whole"


def test_first_check_cut_off_before_its_result_is_redone(made_script, monkeypatch):
    import numpy as np
    made_script.path("render.mp4").write_bytes(b"video")
    monkeypatch.setattr(check, "probe", lambda video: {})
    monkeypatch.setattr(check, "check_technical", lambda info, res: None)
    monkeypatch.setattr(check, "analysis_frames", lambda video: np.zeros((1, 96, 54), dtype=np.uint8))
    monkeypatch.setattr(check, "contact_sheet", lambda video, sheet: 0)

    def killed(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(check, "write_json", killed)
        with pytest.raises(KeyboardInterrupt):
            check.run(made_script)
    assert check.run(made_script).errors == []


def test_check_reports_a_refused_voice_take(aligned, root, monkeypatch):
    mouth.run(aligned)
    timeline.run(aligned)
    (root / "studio" / "node_modules").mkdir()
    fake_render(monkeypatch, None)
    render.run(aligned)
    aligned.write({**aligned.read("voice", "takes.json"), "rejected_beats": [1]}, "voice", "takes.json")
    res = check.run(aligned)
    assert any("no take passed the checks (beats/1)" in w for w in res.warnings)
    assert "no take passed" in aligned.path("qa", "report.md").read_text()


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
    (reference_voice / "reference.source").write_text("INVENTED VOICE\n")
    assert "AI-invented" in package.disclosure("en")
    assert "inventée" in package.disclosure("fr")
    (reference_voice / "reference.source").unlink()
    (reference_voice / "reference.consent").write_text("Written consent kept by the publisher.\n")
    assert package.disclosure("en") == package.DISCLOSURES["en"]["cloned"]


def test_a_note_without_a_hash_next_to_a_consent_note_claims_nothing(reference_voice):
    note = reference_voice / "reference.source"
    note.write_text("INVENTED VOICE\n")
    (reference_voice / "reference.consent").write_text("Written consent kept by the publisher.\n")
    assert package.reference_kind() == "unknown" and voice.reference_warning() is None
    excerpt = reference_voice / "reference.wav"
    note.write_text(f"INVENTED VOICE\nSHA-256: {hashlib.sha256(excerpt.read_bytes()).hexdigest()}\n")      # completed by hand
    assert package.reference_kind() == "invented" and voice.reference_warning()
    excerpt.write_bytes(b"RIFFrecording of a person")
    assert package.reference_kind() == "cloned" and voice.reference_warning() is None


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


@pytest.mark.parametrize("option, env, sent", [(None, None, "en"), (None, "fr", "fr"), ("fr", None, "fr"), ("en", "fr", "en")])
def test_design_voice_announces_the_language(root, fake_voice, monkeypatch, option, env, sent):
    if env:
        monkeypatch.setenv("REELFORGE_LANGUAGE", env)
    design_voice.run("a calm voice", None, "5", language=option)
    (job,) = fake_voice.jobs.values()
    assert job["request"]["language"] == sent
    assert job["request"]["text"] == (design_voice.DEFAULT_TEXT_FR if sent == "fr" else design_voice.DEFAULT_TEXT)


def test_design_voice_again_keeps_text_and_language_together(root, fake_voice, monkeypatch):
    def last_request():
        request = list(fake_voice.jobs.values())[-1]["request"]
        return request["language"], request["text"]

    french = "Bonjour, ceci est une voix de test."
    design_voice.run("a calm voice", french, "5", language="fr")
    design_voice.run(None, None, "6", force=True)                       # text of the reference, in its own language
    assert last_request() == ("fr", french)
    design_voice.run(None, None, "7", force=True, language="en")        # another language: not the French text
    assert last_request() == ("en", design_voice.DEFAULT_TEXT)
    monkeypatch.setenv("REELFORGE_LANGUAGE", "fr")
    design_voice.run(None, french, "8", force=True)                     # a new text does not take the language of the old one
    assert last_request() == ("fr", french)


def test_design_voice_trusts_a_reference_text_of_unknown_language(root, fake_voice, reference_voice):
    (reference_voice / "reference.source").write_text("INVENTED\nLanguage: Klingon\n")
    design_voice.run(None, None, "5", force=True, language="fr")
    (job,) = fake_voice.jobs.values()
    assert (job["request"]["language"], job["request"]["text"]) == ("fr", "This is the reference sentence.")


def test_the_built_in_english_text_of_an_old_note_is_not_announced_as_french(root, fake_voice, monkeypatch):
    design_voice.run("a calm voice", None, "5")
    note = root / "voice-reference" / "reference.source"
    note.write_text(note.read_text().replace("Language: en\n", ""))     # as written by an older version
    monkeypatch.setenv("REELFORGE_LANGUAGE", "fr")
    for _ in range(2):                                                  # the second run reads the note the first one wrote
        design_voice.run(None, None, "6", force=True)
        request = list(fake_voice.jobs.values())[-1]["request"]
        assert (request["language"], request["text"]) == ("en", design_voice.DEFAULT_TEXT)


def test_a_recording_put_in_place_of_an_invented_voice_is_not_invented(root, fake_voice):
    folder = root / "voice-reference"
    design_voice.run("a calm voice", None, "5")
    assert package.reference_kind() == "invented" and voice.reference_warning()
    (folder / "reference.wav").write_bytes(b"RIFFrecording of a person")      # reference.source is left behind
    assert package.reference_kind() == "unknown" and voice.reference_warning() is None
    (folder / "reference.consent").write_text("Written consent kept by the publisher.\n")
    assert package.reference_kind() == "cloned"


def test_another_candidate_chosen_by_ear_is_still_invented(root, fake_voice):
    fake_voice.output = lambda function, request: {
        "ok": True, "candidates": [_segment({"seed": g}, 1.0 + g) for g in request["seeds"]]}      # one audio per seed
    report = design_voice.run("a calm voice", None, "1,2")
    reference = root / "voice-reference" / "reference.wav"
    (root / "voice-reference" / "reference.consent").write_text("Written consent kept by the publisher.\n")
    contents = [candidate["file"].read_bytes() for candidate in report["candidates"]]
    assert contents[0] != contents[1]
    for content in contents:
        reference.write_bytes(content)
        assert package.reference_kind() == "invented" and voice.reference_warning()


@pytest.mark.parametrize(("line", "kept"), [
    ("SHA-256: {hash}  reference.wav", "invented"),     # the whole sha256sum output
    ("SHA256: {hash}", "invented"),
    ("{hash}  reference.wav", "invented"),              # the same, pasted without the label
    ("SHA-265: {hash}", "invented"),                    # a mistyped label
    ("SHA-256: {short}", "unknown"),                    # a paste that lost a character: nothing is claimed
])
def test_a_hand_written_hash_line_is_never_silently_ignored(reference_voice, line, kept):
    excerpt = reference_voice / "reference.wav"
    digest = hashlib.sha256(excerpt.read_bytes()).hexdigest()
    (reference_voice / "reference.source").write_text(f"INVENTED VOICE\n{line.format(hash=digest, short=digest[:-1])}\n")
    assert package.reference_kind() == kept
    excerpt.write_bytes(b"RIFFrecording of a person")
    assert package.reference_kind() == "unknown" and voice.reference_warning() is None
    (reference_voice / "reference.consent").write_text("Written consent kept by the publisher.\n")
    assert package.reference_kind() == ("unknown" if "short" in line else "cloned")


def test_a_hash_line_appended_in_utf16_is_read(reference_voice):
    excerpt = reference_voice / "reference.wav"
    line = f"SHA-256: {hashlib.sha256(excerpt.read_bytes()).hexdigest()}\r\n"
    (reference_voice / "reference.source").write_bytes(b"INVENTED VOICE\n" + line.encode("utf-16-le"))     # PowerShell >>
    excerpt.write_bytes(b"RIFFrecording of a person")
    assert package.reference_kind() == "unknown" and voice.reference_warning() is None


def test_a_provenance_note_that_is_not_utf8_is_read(reference_voice):
    (reference_voice / "reference.source").write_bytes("Voix inventée par une IA\n".encode("cp1252"))
    assert package.reference_kind() == "invented" and voice.reference_warning()


def test_design_voice_replaces_a_voice_whose_note_is_not_utf8(reference_voice, fake_voice):
    (reference_voice / "reference.source").write_bytes("Description: a calm voice, posée\n".encode("cp1252"))
    report = design_voice.run(None, None, "5", force=True)
    assert report["description"].startswith("a calm voice, pos")


def test_a_replaced_excerpt_is_not_called_invented(root, fake_voice, reference_voice):
    recording = (reference_voice / "reference.wav").read_bytes()
    design_voice.run("a calm voice", None, "5", force=True)
    assert package.reference_kind() == "invented" and voice.reference_warning()
    (reference_voice / "reference.wav").write_bytes(recording)         # someone's recording, the old reference.source stays
    assert package.reference_kind() == "unknown" and voice.reference_warning() is None
    (reference_voice / "reference.consent").write_text("Written consent kept by the publisher.\n")
    assert package.reference_kind() == "cloned"


@pytest.mark.parametrize("line", ["Audio-SHA256: {upper}", "audio-sha256: {lower}  reference.wav", "Audio-SHA256: <{lower}>"])
def test_a_hash_written_by_hand_is_not_ignored(root, reference_voice, line):
    reference = reference_voice / "reference.wav"
    digest = hashlib.sha256(reference.read_bytes()).hexdigest()
    note = "INVENTED\n" + line.format(upper=digest.upper(), lower=digest) + "\n"
    (reference_voice / "reference.source").write_text(note, encoding="utf-8-sig")
    assert package.reference_kind() == "invented"                    # a whole hash counts, even between brackets
    reference.write_bytes(b"someone's recording")
    assert package.reference_kind() == "unknown"


def test_design_voice_never_retains_a_run_on_or_dropped_candidate(root, fake_voice):
    def out(function, request):
        rep = voice_output(function, request)
        rep["candidates"][0].update(audio_b64=None, audio_dropped=True)
        rep["candidates"][1]["cap_reached"] = True
        return rep
    fake_voice.output = out
    report = design_voice.design("a calm voice", None, [5, 6, 7], score=None)
    assert report["retained"]["seed"] == 7
    folder = root / "voice-reference"
    kept = (folder / "reference.wav").read_bytes()
    fake_voice.output = lambda f, r: {**out(f, r), "candidates": out(f, r)["candidates"][:2]}
    with pytest.raises(ReelError, match="no usable candidate"):
        design_voice.design("a calm voice", None, [5, 6], score=None, force=True)
    assert (folder / "reference.wav").read_bytes() == kept and not (folder / "previous").exists()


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
        with pytest.raises(ReelError, match=r"voice: .*beat\(s\) 0") as exc:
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


@pytest.mark.parametrize("provider", ["stub", "gpu"])
def test_align_advises_a_voice_command_that_keeps_the_provider(made_script, reference_voice, fake_voice, monkeypatch, provider):
    monkeypatch.delenv("REELFORGE_VOICE", raising=False)
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    monkeypatch.setenv("REELFORGE_ALIGN", "stub")
    voice.run(made_script, provider=provider)
    jobs = len(fake_voice.jobs)
    script = made_script.read("script.json")
    merged = script["beats"].pop(-2)                            # two beats made into one: same words, one beat less
    script["beats"][-2]["text"] += " " + merged["text"]
    made_script.write(script, "script.json")                    # edited after the voice was made
    with pytest.raises(ReelError, match=f"run `voice --provider {provider}` again"):
        align.run(made_script)
    assert len(fake_voice.jobs) == jobs
    voice.run(made_script, provider=provider)                   # the advised command is accepted
    assert len(align.run(made_script)["beats"]) == len(script["beats"])
