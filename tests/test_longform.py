"""Long-form mode: script validation, voice per shot, images and their budget, timeline contract, render, check, package, CLI.

Everything is offline: stub LLM fixtures, stub voice, stub images, a fake GPU transport for the one GPU-voice test. The renders use
tiny videos (a few seconds at a few frames per second) so that ffmpeg stays fast.
"""

import copy
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from reelforge import __main__ as cli
from reelforge import audio, config, media, providers, voice
from reelforge.costs import BudgetExceeded
from reelforge.longform import cli as lf_cli
from reelforge.longform import images, render, timeline
from reelforge.longform import script as lf_script
from reelforge.longform import voice as lf_voice
from reelforge.reel import ReelError, find

SMALL = {
    "format": "long-form", "language": "en", "title": "A tiny explainer", "description": "Two sections, three shots, for tests.",
    "tags": ["test"], "visual_style": "Flat pastel illustration, soft light.",
    "sources": [{"id": "S1", "title": "A book", "url": "https://example.org/book"}],
    "sections": [
        {"id": "start", "title": "The start", "shots": [
            {"narration": "Hello there, this is the first shot of a tiny video.", "image_prompt": "A small desk lamp on a wooden table",
             "sources": ["S1"]},
            {"narration": "And this second shot has a few more words so that it lasts a little longer than the first.",
             "image_prompt": "A stack of books next to a window"}]},
        {"id": "end", "title": "The end", "shots": [
            {"narration": "Goodbye for now.", "image_prompt": "A door closing softly at sunset"}]},
    ]}


def tiny_reel(root, script=None, minutes=2.0):
    """A long-form reel with a hand-written script, a 320x180 canvas at 10 frames per second."""
    reel = lf_script.new("A tiny topic", minutes, "tiny", size="320x180")
    reel.update_state(fps=10, script={"duration_checked": False})
    reel.write(script or SMALL, "script.json")
    return reel


def cut_off_ffmpeg(cmd, *args, **kwargs):
    """Stands for ``media.run``: the process is killed when ffmpeg has written the start of its output."""
    Path(cmd[-1]).write_bytes(b"half")
    raise KeyboardInterrupt


def killed(*args, **kwargs):
    raise KeyboardInterrupt


# --- script ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("language", ["en", "fr"])
def test_stub_fixtures_are_valid(language):
    fixture = config.PACKAGE / "fixtures" / f"longform_script_stub.{language}.json"
    report = lf_script.validate(json.loads(fixture.read_text(encoding="utf-8")))
    assert report.errors == [] and report.shots == 12


def test_validate_accepts_small_script():
    r = lf_script.validate(SMALL)
    assert r.ok and r.shots == 3 and r.warnings == []


def edit(script, fn):
    s = copy.deepcopy(script)
    fn(s)
    return s


@pytest.mark.parametrize("change, fragment", [
    (lambda s: s.update(format="reel"), "format"),
    (lambda s: s["sections"][1].update(id="start"), "used twice"),
    (lambda s: s["sections"][0]["shots"][0].update(narration="See [pause] this."), "markup"),
    (lambda s: s["sections"][0]["shots"][0].update(narration="Read https://example.org now please."), "markup"),
    (lambda s: s["sections"][0]["shots"][0].update(narration="Hi you"), "words"),
    (lambda s: s["sections"][0]["shots"][0].update(narration="word " * 130), "voice block"),
    (lambda s: s["sections"][0]["shots"][0].update(sources=["S9"]), "unknown source"),
    (lambda s: s["sections"][0].update(shots=[]), "at least 1"),
    (lambda s: s["sections"].pop(), "at least 2"),
    (lambda s: s["sections"][0].update(id="Bad Id"), "does not match"),
])
def test_validate_rejects(change, fragment):
    r = lf_script.validate(edit(SMALL, change))
    assert any(fragment in e for e in r.errors), r.errors


def test_validate_warnings():
    r = lf_script.validate(edit(SMALL, lambda s: (s.pop("sources"), s["sections"][0]["shots"][0].pop("sources"))))
    assert r.ok and any("no source" in w for w in r.warnings)
    r = lf_script.validate(edit(SMALL, lambda s: s["sections"][1]["shots"][0].update(narration="Goodbye for the year 2026.")))
    assert any("digits" in w for w in r.warnings)


def test_validate_duration_against_target():
    words = lf_script.validate(SMALL).word_count
    minutes = lf_script.estimated_duration(words) / 60
    assert lf_script.validate(SMALL, minutes=minutes).warnings == []
    near = lf_script.validate(SMALL, minutes=minutes / 1.4)           # written 1.4x the asked length: warning band
    assert near.ok and any("estimated duration" in w for w in near.warnings)
    assert any("estimated duration" in e for e in lf_script.validate(SMALL, minutes=minutes / 2).errors)
    assert any("estimated duration" in e for e in lf_script.validate(SMALL, minutes=minutes * 3).errors)


def test_new_writes_brief_and_state(root):
    reel = lf_script.new("How kettles work", 5, language="fr", size="640x360")
    assert reel.path("brief.md").read_text(encoding="utf-8").startswith("# How kettles work")
    assert reel.state["mode"] == "long-form" and reel.state["language"] == "fr" and reel.state["width"] == 640
    reel.path("brief.md").write_text("custom brief", encoding="utf-8")
    assert lf_script.new("How kettles work", 5).path("brief.md").read_text() == "custom brief"       # never overwritten


@pytest.mark.parametrize("kwargs", [{"minutes": 1}, {"minutes": 45}, {"topic": " "}, {"size": "100x50"}, {"size": "1921x1081"},
                                    {"size": "big"}])
def test_new_refuses_bad_input(root, kwargs):
    args = {"topic": "x", "minutes": 8.0, **kwargs}
    with pytest.raises(ReelError):
        lf_script.new(**args)


def test_script_step_with_stub_llm(root):
    reel = lf_script.new("Noise cancelling", 8)
    obj = lf_script.run(reel)
    assert obj["language"] == "en" and len(lf_script.shots(obj)) == 12
    assert reel.state["script"]["duration_checked"] is False
    lf_script.load_validated(reel)                              # a stub fixture is not held to the 8 minutes asked
    assert lf_script.run(reel) == obj                           # fresh: skipped


def test_script_is_redone_for_another_language_or_length(root):
    def ask(language, minutes):
        return lf_script.new("Same topic", minutes, "same", language=language)

    assert lf_script.run(ask("en", 8))["language"] == "en"
    reel = ask("fr", 8)
    with pytest.raises(ReelError, match="written in 'en'"):
        lf_script.load_validated(reel)
    assert lf_script.run(reel)["language"] == "fr"
    before = reel.path("script.json").stat().st_mtime_ns
    lf_script.run(ask("fr", 8))
    assert reel.path("script.json").stat().st_mtime_ns == before
    lf_script.run(ask("fr", 15))
    assert reel.path("script.json").stat().st_mtime_ns > before


def test_asking_again_without_options_keeps_the_script(root, caplog):
    reel = lf_script.new("Same topic", 15, "same", language="fr")
    lf_script.run(reel)
    reel.write({**reel.read("script.json"), "title": "Edited by hand"}, "script.json")
    reel = lf_script.new("Same topic", slug="same")
    assert lf_script.run(reel)["title"] == "Edited by hand"
    assert reel.state["target_minutes"] == 15 and reel.language == "fr" and "rewritten" not in caplog.text
    assert lf_script.run(lf_script.new("Same topic", 8, "same"))["title"] != "Edited by hand"
    assert "script.json is rewritten" in caplog.text and reel.language == "fr"


def test_another_length_rewrites_the_script_of_a_reel_that_did_not_record_it(root):
    reel = lf_script.new("Same topic", 8.0, "same")
    title = lf_script.run(reel)["title"]
    older = reel.state["script"]
    del older["target_minutes"]
    reel.update_state(script=older)
    reel.write({**reel.read("script.json"), "title": "Edited by hand"}, "script.json")
    lf_script.run(lf_script.new("Same topic", slug="same"))
    assert reel.read("script.json")["title"] == "Edited by hand"            # same length: kept
    lf_script.run(lf_script.new("Same topic", 15.0, "same"))
    assert reel.read("script.json")["title"] == title


def test_cli_without_minutes_keeps_the_length_of_the_reel(root):
    for argv, minutes in ((["--minutes", "15"], 15), ([], 15), (["--minutes", "5"], 5)):
        assert cli.main(["long", "new", "Same topic", *argv]) == 0
        assert find("latest").state["target_minutes"] == minutes
    assert cli.main(["long", "new", "Another topic"]) == 0
    assert find("another-topic").state["target_minutes"] == 8


def test_script_without_a_language_is_in_the_language_of_the_reel(root):
    reel = tiny_reel(root, edit(SMALL, lambda s: s.pop("language")))
    assert "language" not in lf_script.load_validated(reel)


def test_prompt_mentions_target_and_rules():
    system, user = lf_script.build_prompts("Brief text", "fr", 10)
    assert "about 10 minutes" in system and "1500 spoken words" in system and "French" in system
    assert "Brief text" in user and "{{" not in system + user


def test_hand_edit_is_revalidated_before_spending(root):
    reel = tiny_reel(root)
    bad = edit(SMALL, lambda s: s["sections"][0]["shots"][0].update(narration="This has *markup* inside."))
    reel.write(bad, "script.json")
    with pytest.raises(ReelError, match="refused before any spending"):
        lf_cli.continue_(reel)
    assert not reel.exists("voice.wav") and not reel.exists("costs.jsonl")


# --- voice ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def synth_calls(monkeypatch):
    calls = []
    original = providers.Stub.synthesize

    def counting(self, text, attempt=0):
        calls.append(text)
        return original(self, text, attempt)

    monkeypatch.setattr(providers.Stub, "synthesize", counting)
    return calls


def test_voice_one_take_per_shot_and_cache(root, synth_calls):
    reel = tiny_reel(root)
    report = lf_voice.run(reel)
    assert len(synth_calls) == 3 and report["rejected_shots"] == []
    shots = report["shots"]
    assert shots[0]["start"] == 0 and all(a["start"] + a["duration"] == pytest.approx(b["start"], abs=1e-3)
                                          for a, b in zip(shots, shots[1:]))
    assert shots[0]["duration"] - shots[0]["speech"] == pytest.approx(lf_voice.PAUSE_SHOT_S)
    assert shots[-1]["duration"] - shots[-1]["speech"] == pytest.approx(lf_voice.TAIL_S)
    assert abs(media.duration(reel.path("voice.wav")) - report["duration"]) < 0.05
    lf_voice.run(reel)
    assert len(synth_calls) == 3                                # up to date: nothing synthesised
    # one narration edited: only that shot is paid again
    changed = edit(SMALL, lambda s: s["sections"][1]["shots"][0].update(narration="Goodbye and thanks for watching."))
    reel.write(changed, "script.json")
    lf_voice.run(reel)
    assert len(synth_calls) == 4 and synth_calls[-1].startswith("Goodbye and thanks")
    lf_voice.run(reel, force=True)
    assert len(synth_calls) == 7                                # --force redoes every take


INSERTED = edit(SMALL, lambda s: s["sections"][0]["shots"].insert(
    1, {"narration": "A brand new shot slips in here.", "image_prompt": "A paper plane over a desk"}))


def test_voice_inserted_shot_is_the_only_one_paid(root, synth_calls):
    reel = tiny_reel(root)
    lf_voice.run(reel)
    reel.write(INSERTED, "script.json")
    report = lf_voice.run(reel)
    assert len(synth_calls) == 4 and synth_calls[-1].startswith("A brand new shot")
    assert [s["id"] for s in report["shots"]] == ["shot-001", "shot-002", "shot-003", "shot-004"]


def test_voice_reads_a_cache_named_by_shot_id(root, synth_calls):
    reel = tiny_reel(root)
    lf_voice.run(reel)
    shots, old = reel.path("voice", "shots"), {}
    for n, entry in enumerate(reel.read("voice", "shots", "cache.json").values(), 1):
        (shots / entry["file"]).rename(shots / f"shot-{n:03d}.wav")
        old[f"shot-{n:03d}"] = {"key": entry["key"], "info": entry["info"]}
    reel.write(old, "voice", "shots", "cache.json")
    reel.write(INSERTED, "script.json")
    lf_voice.run(reel)
    assert len(synth_calls) == 4


def test_voice_takes_survive_a_run_with_another_provider(root, synth_calls, monkeypatch):
    reel = tiny_reel(root)
    lf_voice.run(reel)
    with monkeypatch.context() as m:
        m.setattr(providers.Stub, "fingerprint", lambda self: "other")
        lf_voice.run(reel)
    assert len(synth_calls) == 6
    lf_voice.run(reel)
    assert len(synth_calls) == 6


def test_voice_failed_force_keeps_the_other_takes_and_is_resumed(root, synth_calls, monkeypatch):
    reel = tiny_reel(root)
    lf_voice.run(reel)
    counting = providers.Stub.synthesize

    def failing(self, text, attempt=0):
        if len(synth_calls) == 4:
            raise providers.ProviderError("network down")
        return counting(self, text, attempt)

    with monkeypatch.context() as m:
        m.setattr(providers.Stub, "synthesize", failing)
        with pytest.raises(ReelError, match="network down"):
            lf_voice.run(reel, force=True)
    assert not reel.is_fresh(reel.path("voice.wav"), reel.path("script.json"))
    lf_voice.run(reel)
    assert len(synth_calls) == 4 and reel.is_fresh(reel.path("voice.wav"), reel.path("script.json"))


@pytest.mark.parametrize("forced_again", [False, True])
def test_long_takes_paid_by_a_stopped_force_are_the_ones_used_next(root, reference_voice, fake_voice, monkeypatch, forced_again):
    from reelforge.testing import voice_output
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    reel = tiny_reel(root)
    lf_voice.run(reel, provider="gpu")
    old = {f.name: f.read_bytes() for f in reel.path("voice", "shots").glob("*.wav")}

    def longer(function, request):
        return voice_output(function, {**request, "segments": [{**s, "text": s["text"] + " more"}
                                                              for s in request["segments"]]})

    def stopped(*args):
        raise providers.ProviderError("network down")

    fake_voice.output = longer
    with monkeypatch.context() as m:
        m.setattr(lf_voice.short_voice, "_take", stopped)
        with pytest.raises(ReelError, match="network down"):
            lf_voice.run(reel, provider="gpu", force=True)
    lf_voice.run(reel, provider="gpu", force=forced_again)
    assert len(fake_voice.jobs) == 2                            # nothing paid twice
    assert len(old) == 3 and all(reel.path("voice", "shots", name).read_bytes() != data for name, data in old.items())
    assert not reel.exists("voice", "raw")


def test_long_voice_without_provider_keeps_the_gpu_voice(root, reference_voice, fake_voice, fake_whisper):
    reel = tiny_reel(root)
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(SMALL)]
    lf_voice.run(reel, provider="gpu")
    paid = reel.path("voice.wav").read_bytes()
    assert lf_voice.run(reel)["provider"] == "gpu"
    with pytest.raises(ReelError, match="made with gpu"):
        lf_voice.run(reel, force=True)
    assert reel.path("voice.wav").read_bytes() == paid


def test_long_voice_run_that_wrote_nothing_keeps_the_paid_voice(root, reference_voice, fake_voice, fake_whisper, monkeypatch):
    reel = tiny_reel(root)
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(SMALL)]
    lf_voice.run(reel, provider="gpu")

    def no_key(self):
        raise providers.ProviderError("no key")

    with monkeypatch.context() as m:
        m.setattr(providers.GPUVoice, "probe", no_key)
        with pytest.raises(ReelError, match="no key"):
            lf_voice.run(reel, provider="gpu", force=True)
    assert lf_voice.run(reel)["provider"] == "gpu" and len(fake_voice.jobs) == 1


def test_forced_take_cut_off_while_written_is_not_reused(root, monkeypatch):
    reel = tiny_reel(root)
    whole = lf_voice.run(reel)["shots"][0]["speech"]
    original = audio.sf.write

    def cut_off(file, x, *args, **kwargs):
        if isinstance(file, str):                               # a take on disk, not the encoding of the stub in memory
            original(file, x[:len(x) // 4], *args, **kwargs)
            raise KeyboardInterrupt
        original(file, x, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(audio.sf, "write", cut_off)
        with pytest.raises(KeyboardInterrupt):
            lf_voice.run(reel, force=True)
    assert lf_voice.run(reel)["shots"][0]["speech"] == whole


def insert_first(script):
    return edit(script, lambda s: s["sections"][0]["shots"].insert(0, {
        "narration": "A brand new opening shot for this video.", "image_prompt": "A curtain opening on an empty stage"}))


def test_inserting_or_removing_a_shot_pays_for_no_other_take(root, synth_calls):
    reel = tiny_reel(root)
    before = lf_voice.run(reel)["shots"]
    cache = reel.read("voice", "shots", "cache.json")
    reel.write({i: {k: v for k, v in e.items() if k != "file"} for i, e in cache.items()}, "voice", "shots", "cache.json")
    reel.write(insert_first(SMALL), "script.json")                     # and the cache has the former format, without "file"
    after = lf_voice.run(reel)["shots"]
    assert len(synth_calls) == 4 and synth_calls[-1].startswith("A brand new opening")
    assert [s["speech"] for s in after[1:]] == [s["speech"] for s in before]
    reel.write(SMALL, "script.json")
    assert [s["speech"] for s in lf_voice.run(reel)["shots"]] == [s["speech"] for s in before]
    assert len(synth_calls) == 4


def test_voice_section_pause(root):
    reel = tiny_reel(root)
    shots = lf_voice.run(reel)["shots"]
    gap = [s["duration"] - s["speech"] for s in shots]
    assert gap == pytest.approx([lf_voice.PAUSE_SHOT_S, lf_voice.PAUSE_SECTION_S, lf_voice.TAIL_S], abs=1e-3)


def test_voice_with_the_gpu_provider_on_a_fake_transport(root, reference_voice, fake_voice, fake_whisper):
    script = edit(SMALL, lambda s: s["sections"][0].update(shots=s["sections"][0]["shots"][:1]))
    reel = tiny_reel(root, script)
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(script)]
    report = lf_voice.run(reel, provider="gpu")
    assert report["provider"] == "gpu" and report["rejected_shots"] == []
    assert len(fake_voice.jobs) == 1                            # both shots left in ONE call
    lf_voice.run(reel, provider="gpu")
    assert len(fake_voice.jobs) == 1                            # up to date: no second GPU job
    paid = [p.read_bytes() for p in sorted(reel.path("voice", "shots").glob("*.wav"))]
    assert lf_voice.run(reel)["provider"] == "gpu"              # no provider named: the GPU voice is kept
    with pytest.raises(ReelError, match="made with gpu"):
        lf_voice.run(reel, provider="stub")
    assert [p.read_bytes() for p in sorted(reel.path("voice", "shots").glob("*.wav"))] == paid
    lf_voice.run(reel, provider="gpu", force=True)
    assert len(fake_voice.jobs) == 2                            # --force pays again
    assert reel.ledger.total("gpu") > 0


def test_paid_takes_survive_a_run_stopped_during_the_checks(root, reference_voice, fake_voice, fake_whisper, monkeypatch):
    from reelforge import recognition
    reel = tiny_reel(root)
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(SMALL)]

    def interrupted(*args, **kw):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(recognition, "local_engine", interrupted)
        with pytest.raises(KeyboardInterrupt):
            lf_voice.run(reel, provider="gpu")
    assert len(fake_voice.jobs) == 1                            # the three takes are paid for, none is checked yet
    report = lf_voice.run(reel, provider="gpu")
    assert report["rejected_shots"] == [] and len(fake_voice.jobs) == 1          # resumed without buying them again
    assert not reel.path("voice", "raw").exists()               # step complete: the raw copies are gone


def test_paid_takes_survive_a_gpu_run_that_failed_halfway(root, reference_voice, fake_voice, fake_whisper, monkeypatch):
    script = edit(SMALL, lambda s: s["sections"][0].update(shots=s["sections"][0]["shots"][:1]))
    reel = tiny_reel(root, script)
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(script)]
    take, calls = voice._take, []

    def failing_second(prov, text, language):
        calls.append(text)
        if len(calls) == 2:
            raise audio.AudioError("job failed")
        return take(prov, text, language)

    with monkeypatch.context() as patch:
        patch.setattr(voice, "_take", failing_second)
        with pytest.raises(ReelError, match="job failed"):
            lf_voice.run(reel, provider="gpu")
    (paid,) = reel.path("voice", "shots").glob("*.wav")
    bought = paid.read_bytes()
    with pytest.raises(ReelError, match="made with gpu"):
        lf_voice.run(reel)                                      # no provider named: no beeps over the paid take
    assert lf_voice.run(reel, provider="gpu")["provider"] == "gpu"
    assert paid.read_bytes() == bought                          # reused


def test_a_long_gpu_run_that_paid_then_failed_is_not_followed_by_beeps(root, reference_voice, fake_voice, fake_whisper,
                                                                       monkeypatch):
    reel = tiny_reel(root, SMALL)

    def failing(*args):
        raise audio.AudioError("job failed")                    # the batch is paid, no take is on disk yet

    with monkeypatch.context() as patch:
        patch.setattr(voice, "_take", failing)
        with pytest.raises(ReelError, match="job failed"):
            lf_voice.run(reel, provider="gpu")
    assert reel.ledger.total("gpu") > 0
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(SMALL)]
    with pytest.raises(ReelError, match="made with gpu"):
        lf_voice.run(reel)                                      # no provider named: neither beeps nor another payment
    assert lf_voice.run(reel, provider="gpu")["provider"] == "gpu"


def test_estimate_spends_nothing_and_never_refuses_the_stub(root, monkeypatch):
    reel = tiny_reel(root)
    reel.update_state(voice={"provider": "gpu"})
    assert "voice: gpu" in lf_cli.estimate(reel)
    monkeypatch.setenv("REELFORGE_VOICE", "stub")
    assert "voice: stub" in lf_cli.estimate(reel)


def test_paid_takes_survive_a_failing_check(root, reference_voice, fake_voice, fake_whisper, monkeypatch):
    from reelforge import recognition
    reel = tiny_reel(root)
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(SMALL)]

    def missing(*args, **kwargs):
        raise recognition.RecognitionError("no recognizer")

    with monkeypatch.context() as m:
        m.setattr(recognition, "transcribe", missing)
        with pytest.raises((ReelError, recognition.RecognitionError), match="no recognizer"):
            lf_voice.run(reel, provider="gpu")
    assert len(fake_voice.jobs) == 1
    assert lf_voice.run(reel, provider="gpu")["rejected_shots"] == []
    assert len(fake_voice.jobs) == 1                            # the takes of the failed run were kept
    assert not reel.exists("voice", "raw")


def test_voice_that_stopped_halfway_is_resumed_with_its_provider(root, reference_voice, fake_voice, fake_whisper, monkeypatch):
    script = edit(SMALL, lambda s: s["sections"][0].update(shots=s["sections"][0]["shots"][:1]))
    reel = tiny_reel(root, script)
    fake_whisper.texts = [lf_voice.spoken(sh["narration"], "en") for sh in lf_script.shots(script)]
    real, done = lf_voice.short_voice._take, []

    def failing(prov, text, language):
        if done:
            raise providers.ProviderError("endpoint down")
        done.append(text)
        return real(prov, text, language)

    with monkeypatch.context() as m:
        m.setattr(lf_voice.short_voice, "_take", failing)
        with pytest.raises(ReelError, match="endpoint down"):
            lf_voice.run(reel, provider="gpu")
    with pytest.raises(ReelError, match="made with gpu"):
        lf_voice.run(reel)                                      # what `long continue` does without --voice-provider
    assert lf_voice.run(reel, provider="gpu")["provider"] == "gpu"
    assert [len(j["request"]["segments"]) for j in fake_voice.jobs.values()] == [2]     # both takes were kept: nothing paid again


def test_missing_recognition_model_stops_before_any_gpu_job(root, reference_voice, fake_voice, monkeypatch):
    from reelforge import recognition

    def missing(name):
        raise recognition.RecognitionError("faster-whisper is not installed")

    monkeypatch.setattr(recognition, "_load_model", missing)
    with pytest.raises(ReelError, match="faster-whisper is not installed"):
        lf_voice.run(tiny_reel(root), provider="gpu")
    assert not fake_voice.jobs


def test_missing_credentials_show_before_the_recognition_model_is_loaded(root, reference_voice, monkeypatch):
    from reelforge import recognition
    from reelforge.gpu import registry
    loaded = []
    monkeypatch.setattr(recognition, "_load_model", loaded.append)
    with pytest.raises(ReelError) as exc:
        lf_voice.run(tiny_reel(root), provider="gpu")
    assert str(exc.value) == f"voice: {registry.credentials_problem()}"
    assert loaded == []                                         # a large download on a new machine


# --- images ---------------------------------------------------------------------------------------------------------------------

class PaidImages:
    name = "paid"
    cost_usd = 0.5
    made = []

    def __init__(self, reel):
        self.reel = reel

    def fingerprint(self):
        return "paid-1"

    def generate(self, prompt, out_png, *, width, height, seed):
        assert out_png.parent.is_dir()                          # a plug-in need not create it
        PaidImages.made.append(out_png.stem)
        images.StubImages().generate(prompt, out_png, width=width, height=height, seed=seed)
        return {"model": "paid-test"}


def test_stub_images_have_the_right_size_and_are_cached(root):
    reel = tiny_reel(root)
    manifest = images.run(reel)
    assert list(manifest) == ["shot-001", "shot-002", "shot-003"]
    probe = media.probe(reel.path(manifest["shot-001"]["file"]))["streams"][0]
    assert (probe["width"], probe["height"]) == (320, 180)
    before = reel.path(manifest["shot-002"]["file"]).read_bytes()
    images.run(reel)
    assert reel.path(manifest["shot-002"]["file"]).read_bytes() == before
    assert reel.state["images"]["generated"] == 0
    assert reel.ledger.total("images") == 0


def test_inserted_shot_is_the_only_image_paid(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "2")
    reel = tiny_reel(root)
    PaidImages.made.clear()
    name = f"{__name__}:PaidImages"
    before = images.run(reel, provider=name)
    reel.write(INSERTED, "script.json")
    after = images.run(reel, provider=name)
    assert len(PaidImages.made) == 4
    assert after["shot-003"]["file"] == before["shot-002"]["file"] and after["shot-004"]["file"] == before["shot-003"]["file"]
    images.run(reel)                                                    # placeholders do not replace the paid pictures
    images.run(reel, provider=name)
    assert len(PaidImages.made) == 4


class ChangingImages(PaidImages):
    """A backend that is not deterministic: every call gives another picture."""

    cost_usd = 0.0
    calls = 0

    def generate(self, prompt, out_png, *, width, height, seed):
        ChangingImages.calls += 1
        return super().generate(f"{prompt} {ChangingImages.calls}", out_png, width=width, height=height, seed=seed)


def test_forced_images_make_the_render_stale(root):
    reel = tiny_reel(root)
    name = f"{__name__}:ChangingImages"
    images.run(reel, provider=name)
    manifest, out = reel.path("images", "manifest.json"), reel.path("render.mp4")
    out.write_bytes(b"video")
    reel.mark(out, manifest)
    images.run(reel, provider=name)
    assert reel.is_fresh(out, manifest)
    images.run(reel, provider=name, force=True)
    assert not reel.is_fresh(out, manifest)


class StoppedImages(PaidImages):
    """Fails while it draws the picture number ``stop_at``, after having written the start of it."""

    cost_usd = 0.0
    stop_at = 0

    def generate(self, prompt, out_png, *, width, height, seed):
        StoppedImages.stop_at -= 1
        if StoppedImages.stop_at == 0:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            out_png.write_bytes(b"half")
            raise KeyboardInterrupt
        return super().generate(prompt, out_png, width=width, height=height, seed=seed)


def test_picture_of_a_stopped_backend_is_not_reused(root):
    reel = tiny_reel(root)
    name = f"{__name__}:StoppedImages"
    StoppedImages.stop_at = 2
    with pytest.raises(KeyboardInterrupt):
        images.run(reel, provider=name)
    manifest = images.run(reel, provider=name)
    assert all(reel.path(e["file"]).read_bytes().startswith(b"\x89PNG") for e in manifest.values())


def test_stopped_forced_images_keep_every_paid_picture_in_the_manifest(root):
    reel = tiny_reel(root)
    name = f"{__name__}:StoppedImages"
    StoppedImages.stop_at = 0
    paid = images.run(reel, provider=name)
    StoppedImages.stop_at = 2
    with pytest.raises(KeyboardInterrupt):
        images.run(reel, provider=name, force=True)
    assert sorted(reel.read("images", "manifest.json")) == sorted(paid)


def test_shots_sharing_a_prompt_get_a_picture_each(root):
    reel = tiny_reel(root, edit(SMALL, lambda s: s["sections"][0]["shots"][1].update(
        image_prompt=s["sections"][0]["shots"][0]["image_prompt"])))
    manifest = images.run(reel)
    assert len({e["file"] for e in manifest.values()}) == 3


def test_kept_pictures_of_a_removed_shot_leave_the_manifest(root):
    reel = tiny_reel(root, edit(SMALL, lambda s: s["sections"][1]["shots"].append(
        {"narration": "One last shot, removed afterwards.", "image_prompt": "An empty chair"})))
    images.run(reel, provider=f"{__name__}:PaidImages")
    reel.write(SMALL, "script.json")
    images.run(reel)
    assert sorted(reel.read("images", "manifest.json")) == ["shot-001", "shot-002", "shot-003"]


def test_images_style_is_appended_and_prompts_differ_per_shot(root):
    reel = tiny_reel(root)
    manifest = images.run(reel)
    assert manifest["shot-001"]["prompt"] == "A small desk lamp on a wooden table. Flat pastel illustration, soft light."
    assert len({m["key"] for m in manifest.values()}) == 3


def test_image_budget_blocks_before_any_spend(root, monkeypatch):
    reel = tiny_reel(root)
    PaidImages.made.clear()
    with pytest.raises(BudgetExceeded, match="cap 1.00 USD") as exc:
        monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "1")
        images.run(reel, provider=f"{__name__}:PaidImages")             # 3 x 0.5 = 1.5 > 1
    assert "1.50 USD" in str(exc.value)
    assert PaidImages.made == [] and not list(reel.path("images").glob("*.png"))
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "2")
    images.run(reel, provider=f"{__name__}:PaidImages")
    assert len(PaidImages.made) == 3 and reel.ledger.total("images") == pytest.approx(1.5)
    images.run(reel, provider=f"{__name__}:PaidImages")                 # cached: no new spend
    assert len(PaidImages.made) == 3 and reel.ledger.total("images") == pytest.approx(1.5)


def test_inserting_a_shot_pays_for_one_image(root):
    reel = tiny_reel(root)
    PaidImages.made.clear()
    first = images.run(reel, provider=f"{__name__}:PaidImages")
    content = {m["key"]: reel.path(m["file"]).read_bytes() for m in first.values()}
    reel.write(insert_first(SMALL), "script.json")
    second = images.run(reel, provider=f"{__name__}:PaidImages")
    assert len(PaidImages.made) == 4 and reel.ledger.total("images") == pytest.approx(2.0)
    assert len({m["file"] for m in second.values()}) == 4
    assert [second[f"shot-00{n + 1}"]["key"] for n in (1, 2, 3)] == [first[f"shot-00{n}"]["key"] for n in (1, 2, 3)]
    assert all(reel.path(m["file"]).read_bytes() == content[m["key"]] for m in second.values() if m["key"] in content)


def test_image_budget_counts_what_was_already_spent(root, monkeypatch):
    reel = tiny_reel(root)
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "1.6")
    images.run(reel, provider=f"{__name__}:PaidImages")
    reel.write(edit(SMALL, lambda s: s["sections"][1]["shots"][0].update(image_prompt="A different closing picture")), "script.json")
    with pytest.raises(BudgetExceeded):                                 # 1.5 spent + 0.5 more > 1.6
        images.run(reel, provider=f"{__name__}:PaidImages")


def pictures(reel, manifest):
    return [reel.path(manifest[shot]["file"]).read_bytes() for shot in sorted(manifest)]


@pytest.mark.parametrize("inserted", [1, 2])                   # with one, the old and new places of the two shots overlap
def test_images_with_the_same_prompt_all_follow_their_shot(root, monkeypatch, inserted):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "3")
    provider = f"{__name__}:PaidImages"

    def same_prompt(s):
        first, second = s["sections"][0]["shots"]
        second["image_prompt"] = first["image_prompt"]

    script = edit(SMALL, same_prompt)
    reel = tiny_reel(root, script)
    PaidImages.made.clear()
    before = pictures(reel, images.run(reel, provider=provider))
    new = [{"narration": f"A brand new shot goes here, the {n} one.", "image_prompt": f"A blank page, {n}"}
           for n in ("first", "second")[:inserted]]
    reel.write(edit(script, lambda s: s["sections"][0].update(shots=new + s["sections"][0]["shots"])), "script.json")
    after = pictures(reel, images.run(reel, provider=provider))
    assert len(PaidImages.made) == 3 + inserted                 # only the new shots are paid
    assert after[inserted:] == before
    reel.write(script, "script.json")                           # the new shots removed again: everything moves back, for free
    assert pictures(reel, images.run(reel, provider=provider)) == before
    assert len(PaidImages.made) == 3 + inserted


def test_the_shot_left_of_two_with_the_same_prompt_keeps_its_own_picture(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "3")
    provider = f"{__name__}:PaidImages"

    def same_prompt(s):                                         # the first and the last shot
        s["sections"][1]["shots"][0]["image_prompt"] = s["sections"][0]["shots"][0]["image_prompt"]

    script = edit(SMALL, same_prompt)
    reel = tiny_reel(root, script)
    PaidImages.made.clear()
    before = pictures(reel, images.run(reel, provider=provider))
    reel.write(edit(script, lambda s: s["sections"][0]["shots"].pop(0)), "script.json")
    assert pictures(reel, images.run(reel, provider=provider)) == before[1:]
    assert len(PaidImages.made) == 3


def as_an_earlier_version_left_them(reel, manifest):
    """Pictures named after their shot, and one key per prompt: shots sharing a prompt hold the same key."""
    old = {}
    for shot_id, entry in manifest.items():
        reel.path(entry["file"]).rename(reel.path("images", f"{shot_id}.png"))
        key = hashlib.sha256(f"paid-1|320x180|{entry['prompt']}|".encode()).hexdigest()
        old[shot_id] = {"key": key, "file": f"images/{shot_id}.png", "provider": "paid", "prompt": entry["prompt"]}
    reel.write(old, "images", "manifest.json")


@pytest.mark.parametrize("inserted", [False, True])
def test_pictures_of_an_older_reel_with_a_repeated_prompt_are_not_bought_again(root, monkeypatch, inserted):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "3")
    provider = f"{__name__}:PaidImages"

    def same_prompt(s):
        first, second = s["sections"][0]["shots"]
        second["image_prompt"] = first["image_prompt"]

    script = edit(SMALL, same_prompt)
    reel = tiny_reel(root, script)
    PaidImages.made.clear()
    manifest = images.run(reel, provider=provider)
    before = pictures(reel, manifest)
    assert len(set(before)) == 3
    as_an_earlier_version_left_them(reel, manifest)
    if inserted:
        new = {"narration": "A brand new shot goes here, at the start.", "image_prompt": "A blank page"}
        reel.write(edit(script, lambda s: s["sections"][0]["shots"].insert(0, new)), "script.json")
    for _ in range(2):                                          # the upgrade, then a later run
        assert pictures(reel, images.run(reel, provider=provider))[inserted:] == before
        assert len(PaidImages.made) == 3 + inserted
    assert reel.ledger.total("images") == pytest.approx(1.5 + 0.5 * inserted)


def test_images_keep_their_provider_when_none_is_given(root, monkeypatch):
    monkeypatch.delenv("REELFORGE_IMAGES", raising=False)
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "2")
    reel = tiny_reel(root)
    PaidImages.made.clear()
    images.run(reel, provider=f"{__name__}:PaidImages")
    manifest = images.run(reel)                                 # what `long continue` does without --image-provider
    assert {m["provider"] for m in manifest.values()} == {"paid"} and len(PaidImages.made) == 3


def test_images_that_stopped_halfway_are_resumed_with_their_provider(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "2")
    reel = tiny_reel(root)
    PaidImages.made.clear()
    real = PaidImages.generate

    def failing(self, prompt, out_png, **options):
        if PaidImages.made:
            raise images.ImageError("service down")
        return real(self, prompt, out_png, **options)

    with monkeypatch.context() as m:
        m.setattr(PaidImages, "generate", failing)
        with pytest.raises(ReelError, match="service down"):
            images.run(reel, provider=f"{__name__}:PaidImages")
    (first,) = reel.path("images").glob("*.png")
    bought = first.read_bytes()
    with pytest.raises(ReelError, match="made with paid"):
        images.run(reel)                                        # no provider named: no placeholders over the paid picture
    manifest = images.run(reel, provider=f"{__name__}:PaidImages")
    assert {m["provider"] for m in manifest.values()} == {"paid"}
    assert len(PaidImages.made) == 3                            # the picture already paid for is not bought again
    assert first.read_bytes() == bought


def test_zero_budget_forbids_paid_providers_but_not_free_ones(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "0")
    reel = tiny_reel(root)
    with pytest.raises(BudgetExceeded):
        images.run(reel, provider=f"{__name__}:PaidImages")
    assert len(images.run(reel)) == 3


@pytest.mark.parametrize("name", ["nonsense name", "os.path:join;rm", "missing_module_xyz:Thing", f"{__name__}:Nope"])
def test_bad_image_provider_is_refused(root, name):
    with pytest.raises(ReelError):
        images.run(tiny_reel(root), provider=name)


def test_files_provider_uses_supplied_pictures(root):
    reel = tiny_reel(root)
    with pytest.raises(ReelError, match="no image for shot-001"):
        images.run(reel, provider="files")
    folder = reel.path("images-in")
    folder.mkdir()
    for n in (1, 2, 3):
        images.StubImages().generate(f"x{n}", folder / f"shot-00{n}.png", width=400, height=400, seed=n)
    manifest = images.run(reel, provider="files")
    probe = media.probe(reel.path(manifest["shot-001"]["file"]))["streams"][0]
    assert (probe["width"], probe["height"]) == (320, 180)               # scaled and cropped to the video size
    images.StubImages().generate("replaced", folder / "shot-002.png", width=400, height=400, seed=99)
    images.run(reel, provider="files")
    assert reel.state["images"]["generated"] == 1                          # only the replaced picture is redone


def supplied_pictures(reel):
    folder = reel.path("images-in")
    folder.mkdir()
    for n in (1, 2, 3):
        images.StubImages().generate(f"x{n}", folder / f"shot-00{n}.png", width=400, height=400, seed=n)
    return folder


def test_replaced_picture_is_seen_without_naming_the_files_provider(root):
    reel = tiny_reel(root)
    folder = supplied_pictures(reel)
    before = images.run(reel, provider="files")
    assert images.run(reel) == before
    images.StubImages().generate("replaced", folder / "shot-002.png", width=400, height=400, seed=99)
    after = images.run(reel)
    assert [i for i in after if after[i]["sha256"] != before[i]["sha256"]] == ["shot-002"]
    assert {e["provider"] for e in after.values()} == {"files"}
    images.run(reel, provider="stub")                                      # named: replaces them, and stays afterwards
    assert {e["provider"] for e in images.run(reel).values()} == {"stub"}


def test_supplied_picture_cut_off_while_written_is_not_reused(root, monkeypatch):
    reel = tiny_reel(root)
    supplied_pictures(reel)
    images.run(reel, provider="files")
    whole = reel.path("images", "shot-001.png").read_bytes()
    with monkeypatch.context() as m:
        m.setattr(media, "run", cut_off_ffmpeg)
        with pytest.raises(KeyboardInterrupt):
            images.run(reel, provider="files", force=True)
    images.run(reel, provider="files")
    assert reel.path("images", "shot-001.png").read_bytes() == whole


def test_two_writes_of_the_same_supplied_picture_do_not_collide(root, monkeypatch):
    reel = tiny_reel(root)
    supplied_pictures(reel)
    provider, out = images.FileImages(reel), reel.path("images", "shot-001.png")
    original = media.run

    def overtaken(cmd, *args, **kwargs):
        original(cmd, *args, **kwargs)
        monkeypatch.setattr(media, "run", original)
        provider.generate("", out, width=320, height=180, seed=0)

    monkeypatch.setattr(media, "run", overtaken)
    provider.generate("", out, width=320, height=180, seed=0)
    assert [f.name for f in out.parent.iterdir()] == ["shot-001.png"]


def test_paid_pictures_survive_a_run_with_the_stub(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "9")
    reel = tiny_reel(root)
    PaidImages.made.clear()
    name = f"{__name__}:PaidImages"
    paid = images.run(reel, provider=name)
    images.run(reel, provider="stub")
    assert images.run(reel, provider=name) == paid
    assert len(PaidImages.made) == 3 and reel.ledger.total("images") == pytest.approx(1.5)


def test_images_without_provider_are_never_replaced_by_placeholders(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "3")
    reel = tiny_reel(root)
    name = f"{__name__}:PaidImages"
    paid = images.run(reel, provider=name)
    assert images.run(reel) == paid
    with pytest.raises(ReelError, match="made with paid"):
        images.run(reel, force=True)
    reel.write(INSERTED, "script.json")
    with pytest.raises(ReelError, match="made with paid"):
        images.run(reel)
    assert reel.read("images", "manifest.json") == paid
    assert {e["provider"] for e in images.run(reel, provider="stub").values()} == {"stub"}


def test_files_provider_follows_an_inserted_shot(root):
    reel = tiny_reel(root)
    folder = supplied_pictures(reel)
    first = images.run(reel, provider="files")
    content = [reel.path(m["file"]).read_bytes() for m in first.values()]
    reel.write(insert_first(SMALL), "script.json")
    for n in (3, 2, 1):                                                    # the user renames the pictures after their shots
        (folder / f"shot-00{n}.png").rename(folder / f"shot-00{n + 1}.png")
    images.StubImages().generate("new", folder / "shot-001.png", width=400, height=400, seed=9)
    second = images.run(reel, provider="files")
    assert len({m["file"] for m in second.values()}) == 4
    after = [reel.path(second[f"shot-00{n}"]["file"]).read_bytes() for n in (1, 2, 3, 4)]
    assert after[1:] == content and after[0] not in content


def test_png_encoder_round_trip(tmp_path):
    import numpy as np
    out = tmp_path / "x.png"
    out.write_bytes(images.png_bytes(np.full((4, 6, 3), 200, dtype=np.uint8)))
    s = media.probe(out)["streams"][0]
    assert (s["width"], s["height"], s["codec_name"]) == (6, 4, "png")


# --- timeline, subtitles, render ----------------------------------------------------------------------------------------------

def fake_timeline():
    shots = [{"id": f"shot-00{i + 1}", "section": "a", "start": round(i * 2.5, 4), "end": round(i * 2.5 + 2.5, 4),
              "speechEnd": round(i * 2.5 + 2.0, 4), "text": "Some words here.", "image": f"images/shot-00{i + 1}.png",
              "zoom": [1.0, 1.06]} for i in range(3)]
    return {"version": 1, "format": "long-form", "fps": 10, "width": 320, "height": 180, "durationInFrames": 75, "shots": shots}


def test_timeline_validate_accepts_and_rejects():
    assert timeline.validate(fake_timeline()) == []
    for change, fragment in [(lambda t: t["shots"][1].update(start=2.7), "previous shot ended"),
                             (lambda t: t["shots"][2].update(end=7.0), "durationInFrames"),
                             (lambda t: t["shots"][0].update(speechEnd=9.0), "speechEnd"),
                             (lambda t: t["shots"][0].update(image=""), "required"),
                             (lambda t: t.update(format="reel"), "format"),
                             (lambda t: t.update(shots=[]), "non-empty"),
                             (lambda t: t.update(fps=0), "fps")]:
        assert any(fragment in e for e in timeline.validate(edit(fake_timeline(), change)))
    assert timeline.validate([]) == ["timeline is not an object"]


def test_frame_counts_do_not_drift():
    shots = [{"start": i * 0.4, "end": i * 0.4 + 0.4} for i in range(1000)]
    counts = render.frame_counts(shots, 30)
    assert sum(counts) == round(400 * 30) and min(counts) >= 1


def test_zoom_filter_is_a_pure_function_of_its_inputs():
    f = render.zoom_filter(60, [1.0, 1.06], 1920, 1080)
    assert f == render.zoom_filter(60, [1.0, 1.06], 1920, 1080)
    assert "1920:1080" in f and "perspective" in f and "interpolation=cubic" in f
    assert "(1.060000+(-0.060000)*on/59)" in render.zoom_filter(60, [1.06, 1.0], 1920, 1080)


def test_srt_cues_and_stamps():
    assert render.stamp(3723.456) == "01:02:03,456"
    text = "First sentence is short. " + "Second sentence goes on for quite a long time so that it must be cut " * 2 + "Done."
    cues = render.split_cues(text)
    assert all(len(c) <= render.SRT_CUE_CHARS for c in cues) and " ".join(cues).split() == text.split()
    assert all(len(line) <= render.SRT_LINE_CHARS + 8 for c in cues for line in render.wrap(c).split("\n"))
    out = render.srt(fake_timeline())
    blocks = out.strip().split("\n\n")
    assert len(blocks) == 3 and blocks[0].startswith("1\n00:00:00,000 --> 00:00:02,000")


def test_chapters_merge_short_sections():
    from reelforge.longform import package
    tl = {"sections": [{"title": "A", "start": 0, "end": 30}, {"title": "B", "start": 30, "end": 35},
                       {"title": "C", "start": 35, "end": 90}]}
    assert [c["title"] for c in package.chapters(tl)] == ["A", "C"]
    assert package.timestamp(65) == "1:05" and package.timestamp(3700) == "1:01:40"


def test_chapters_after_a_short_opening_last_ten_seconds():
    from reelforge.longform import package
    tl = {"sections": [{"title": "A", "start": 0, "end": 8}, {"title": "B", "start": 8, "end": 60},
                       {"title": "C", "start": 60, "end": 120}]}
    assert package.chapters(tl) == [{"start": 0.0, "title": "A"}, {"start": 60, "title": "C"}]


def run_pipeline(reel):
    for step in ("voice", "images", "timeline", "render", "check", "package"):
        lf_cli.run_step(step, reel)


def test_full_pipeline_offline(root):
    reel = tiny_reel(root)
    run_pipeline(reel)
    tl = reel.read("timeline.json")
    assert timeline.validate(tl) == [] and tl["format"] == "long-form" and (tl["width"], tl["height"]) == (320, 180)
    assert [s["id"] for s in tl["sections"]] == ["start", "end"] and tl["sections"][0]["end"] == tl["shots"][1]["end"]
    assert tl["shots"][0]["zoom"] == [1.0, 1.06] and tl["shots"][1]["zoom"] == [1.06, 1.0]
    info = media.probe(reel.path("render.mp4"))
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (320, 180) and any(s["codec_type"] == "audio" for s in info["streams"])
    assert float(info["format"]["duration"]) == pytest.approx(tl["durationInFrames"] / 10, abs=0.2)
    assert reel.read("qa", "result.json")["errors"] == [] and reel.exists("qa", "contact-sheet.jpg")
    meta = reel.read("metadata.json")
    assert meta["title"] == "A tiny explainer" and meta["chapters"][0] == {"start": 0.0, "title": "The start"}
    assert "0:00 The start" in meta["description"] and "A book https://example.org/book" in meta["description"]
    from reelforge import package as short_package
    assert short_package.disclosure("en") in meta["description"]
    assert reel.exists("thumbnail.jpg") and reel.exists("subtitles.srt") and reel.exists("qa", "compliance.md")
    assert reel.read("qa", "result.json")["measures"]["audio"] is True
    # everything is up to date: a second pass changes nothing
    stamp_before = reel.path("render.mp4").stat().st_mtime_ns
    run_pipeline(reel)
    assert reel.path("render.mp4").stat().st_mtime_ns == stamp_before


def test_timeline_stopped_before_it_is_marked_is_built_again(root, monkeypatch):
    reel = tiny_reel(root)
    lf_voice.run(reel)
    images.run(reel)
    first = timeline.run(reel)
    manifest = reel.read("images", "manifest.json")
    other = {shot: {**entry, "file": f"images/other-{shot}.png"} for shot, entry in manifest.items()}
    reel.write(other, "images", "manifest.json")

    def stopped(*args):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(type(reel), "mark", stopped)
        with pytest.raises(KeyboardInterrupt):
            timeline.run(reel)
    reel.write(manifest, "images", "manifest.json")
    assert timeline.run(reel) == first


def test_render_only_redoes_changed_shots(root):
    reel = tiny_reel(root)
    run_pipeline(reel)
    segments = {p.name: p.stat().st_mtime_ns for p in reel.path("segments").glob("shot-*.mp4")}
    assert len(segments) == 3
    reel.write(edit(SMALL, lambda s: s["sections"][1]["shots"][0].update(image_prompt="A lighthouse at night")), "script.json")
    for step in ("voice", "images", "timeline", "render"):
        lf_cli.run_step(step, reel)
    after = {p.name: p.stat().st_mtime_ns for p in reel.path("segments").glob("shot-*.mp4")}
    assert len(after) == 3
    assert sorted(n for n in after if n in segments and after[n] == segments[n]) == sorted(n for n in segments if n.startswith(("shot-001", "shot-002")))


def test_first_render_cut_off_before_the_subtitles_is_completed(root, monkeypatch):
    reel = tiny_reel(root)
    for step in ("voice", "images", "timeline"):
        lf_cli.run_step(step, reel)
    with monkeypatch.context() as m:
        m.setattr(render, "write_text_atomic", killed)
        with pytest.raises(KeyboardInterrupt):
            render.run(reel)
    render.run(reel)
    assert reel.exists("render.mp4") and reel.exists("subtitles.srt")


def test_first_check_cut_off_before_its_result_is_redone(root, monkeypatch):
    from reelforge.longform import check
    reel = tiny_reel(root)
    for step in ("voice", "images", "timeline", "render"):
        lf_cli.run_step(step, reel)
    with monkeypatch.context() as m:
        m.setattr(check, "write_json", killed)
        with pytest.raises(KeyboardInterrupt):
            check.run(reel)
    assert check.run(reel).errors == []


def test_thumbnail_cut_off_while_written_is_redone(root, monkeypatch):
    from reelforge.longform import package
    reel = tiny_reel(root)
    reel.write({**fake_timeline(), "sections": [{"id": "a", "title": "A", "start": 0, "end": 7.5}]}, "timeline.json")
    reel.path("render.mp4").write_bytes(b"video")
    with monkeypatch.context() as m:
        m.setattr(media, "run", cut_off_ffmpeg)
        with pytest.raises(KeyboardInterrupt):
            package.run(reel)
    monkeypatch.setattr(media, "run", lambda cmd, *args, **kwargs: Path(cmd[-1]).write_bytes(b"whole"))
    package.run(reel)
    assert reel.path("thumbnail.jpg").read_bytes() == b"whole"


def test_check_catches_a_wrong_render(root):
    reel = tiny_reel(root)
    run_pipeline(reel)
    wrong = reel.path("wrong.mp4")                                          # a render of another size replaces the real one
    subprocess.run([config.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=640x360:d=1", "-f", "lavfi", "-i",
                    "anullsrc", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(wrong)], check=True)
    wrong.replace(reel.path("render.mp4"))
    res = lf_cli.run_step("check", reel)
    assert any("dimensions 640x360 instead of 320x180" in e for e in res.errors)
    assert any("duration" in e for e in res.errors)
    with pytest.raises(ReelError, match="check failed"):
        lf_cli.continue_(reel)


def test_render_refuses_a_broken_timeline_and_missing_image(root):
    reel = tiny_reel(root)
    for step in ("voice", "images", "timeline"):
        lf_cli.run_step(step, reel)
    reel.path(reel.read("images", "manifest.json")["shot-002"]["file"]).unlink()
    with pytest.raises(ReelError, match="image missing for shot-002"):
        render.run(reel)
    tl = reel.read("timeline.json")
    tl["shots"][1]["start"] += 1
    reel.write(tl, "timeline.json")
    with pytest.raises(ReelError, match="contract broken"):
        render.run(reel, force=True)


def test_package_never_overwrites_the_compliance_checklist(root):
    reel = tiny_reel(root)
    run_pipeline(reel)
    reel.path("qa", "compliance.md").write_text("- [x] ticked by a person\n", encoding="utf-8")
    lf_cli.run_step("package", reel, True)
    assert reel.path("qa", "compliance.md").read_text() == "- [x] ticked by a person\n"


# --- cli ------------------------------------------------------------------------------------------------------------------------

def test_cli_all_stops_for_review_then_continue(root, capsys):
    assert cli.main(["long", "all", "Noise cancelling", "--minutes", "2", "--size", "320x180"]) == 0
    out = capsys.readouterr().out
    assert "Script written" in out and "12 shots" in out and "images: stub, up to 12 x 0 = 0.00 USD" in out
    reel = find("latest")
    reel.update_state(fps=6)
    assert not reel.exists("voice.wav")                                       # gate 1: nothing spent before the review
    assert cli.main(["long", "status"]) == 0
    assert "[x] script" in capsys.readouterr().out
    assert cli.main(["long", "continue"]) == 0
    assert reel.exists("render.mp4") and reel.exists("metadata.json")
    assert cli.main(["long", "estimate"]) == 0


def test_cli_refuses_a_short_reel_and_bad_arguments(root, capsys):
    assert cli.main(["new", "A short topic"]) == 0
    assert cli.main(["long", "status"]) == 2
    assert "not a long-form reel" in capsys.readouterr().err
    assert cli.main(["long", "new", "x", "--minutes", "1"]) == 2
    assert cli.main(["long", "new", "ok", "--size", "big"]) == 2


def test_cli_stops_on_rejected_voice_take(root, monkeypatch):
    reel = tiny_reel(root)
    original = lf_voice.run

    def rejecting(reel_, force=False, provider=None):
        report = original(reel_, force, provider)
        return {**report, "rejected_shots": ["shot-002"]}

    monkeypatch.setattr(lf_voice, "run", rejecting)
    with pytest.raises(ReelError, match="shot-002"):
        lf_cli.continue_(reel)
    assert not reel.exists("images", "manifest.json")                         # nothing spent on images


def test_not_a_longform_reel_is_refused(root):
    from reelforge import script as short
    reel = short.new("A short topic", "short-topic")
    with pytest.raises(ReelError, match="not a long-form reel"):
        lf_cli.continue_(reel)


def test_config_settings(monkeypatch):
    assert config.image_provider() == "stub" and config.images_budget() == 2.0
    monkeypatch.setenv("REELFORGE_IMAGES", " files ")
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "off")
    assert config.image_provider() == "files" and config.images_budget() is None
    for bad in ("-1", "abc", "nan"):
        monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", bad)
        with pytest.raises(config.ConfigError):
            config.images_budget()


def test_ffmpeg_is_available():
    out = subprocess.run([config.ffmpeg(), "-filters"], capture_output=True, text=True).stdout
    assert " perspective " in out
