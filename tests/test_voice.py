
import pytest

from reelforge import audio, config, media, providers, voice
from reelforge import script as script_mod
from reelforge.reel import ReelError
from reelforge.text import base


def spoken_blocks(reel):
    s = script_mod.load(reel)
    beats = [base.spoken_text(b["text"], "en") for b in s["beats"]]
    return [voice.block_text([beats[i] for i in g]) for g in voice.group_beats(beats, config.voice_block_max())]


def test_seed_deterministic():
    assert providers.seed("a", 0) == providers.seed("a", 0) != providers.seed("a", 1)
    assert 0 <= providers.seed("a") < 2 ** 31


def test_stub_voice_pipeline(made_script):
    rep = voice.run(made_script)
    assert rep["provider"] == "stub" and rep["split"] == "beat" and len(rep["beats"]) == 6
    starts = [b["start"] for b in rep["beats"]]
    assert starts == sorted(starts) and rep["beats"][-1]["start"] + rep["beats"][-1]["duration"] <= rep["duration"]
    assert made_script.path("voice.wav").exists()
    assert abs(media.measure_loudness(made_script.path("voice.wav"))["lufs"] + 14) < 1.5
    # second run: skipped
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    assert voice.run(made_script)["fingerprint"] == rep["fingerprint"]
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp


def test_a_change_of_split_redoes_the_voice(made_script, monkeypatch):
    assert voice.run(made_script)["split"] == "beat"
    assert voice.run(made_script, split="continuous")["split"] == "continuous"
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    assert voice.run(made_script)["split"] == "continuous"                  # no split asked for (`continue`): kept as it is
    assert voice.run(made_script, split="continuous")["split"] == "continuous"
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp
    monkeypatch.setenv("REELFORGE_VOICE_SPLIT", "beat")
    assert voice.run(made_script)["split"] == "beat"


def test_a_standing_split_variable_does_not_undo_a_split_option(made_script, monkeypatch):
    monkeypatch.setenv("REELFORGE_VOICE_SPLIT", "continuous")
    assert voice.run(made_script)["split"] == "continuous"
    assert voice.run(made_script, split="beat")["split"] == "beat"
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    assert voice.run(made_script)["split"] == "beat"                        # `continue` has no --split option
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp


def test_a_split_option_that_changes_nothing_is_still_remembered(made_script, monkeypatch):
    voice.run(made_script)
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    monkeypatch.setenv("REELFORGE_VOICE_SPLIT", "continuous")
    voice.run(made_script, split="beat")
    assert voice.run(made_script)["split"] == "beat"
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp


def test_a_voice_made_before_the_split_variable_was_recorded_is_kept(made_script, monkeypatch):
    report = voice.run(made_script, split="continuous")
    report.pop("split_variable", None)
    made_script.write(report, "voice", "takes.json")
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    monkeypatch.setenv("REELFORGE_VOICE_SPLIT", "beat")
    assert voice.run(made_script)["split"] == "continuous"
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp


def test_a_change_of_block_size_redoes_the_voice(made_script, monkeypatch):
    large = voice.run(made_script, split="continuous")
    monkeypatch.setenv("REELFORGE_VOICE_BLOCK_MAX", "50")
    small = voice.run(made_script, split="continuous")
    assert len(small["blocks"]) > len(large["blocks"])
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    voice.run(made_script, split="continuous")
    monkeypatch.delenv("REELFORGE_VOICE_BLOCK_MAX")
    assert len(voice.run(made_script)["blocks"]) == len(small["blocks"])     # no size asked for: kept as it is
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp


def test_the_block_size_does_not_concern_a_voice_made_beat_by_beat(made_script, monkeypatch):
    assert voice.run(made_script)["block_max"] is None
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    monkeypatch.setenv("REELFORGE_VOICE_BLOCK_MAX", "50")
    voice.run(made_script)
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp


def test_a_voice_made_before_the_block_size_was_recorded_is_kept(made_script):
    report = voice.run(made_script, split="continuous")
    assert report.pop("block_max") == config.DEFAULT_VOICE_BLOCK_MAX
    made_script.write(report, "voice", "takes.json")
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    assert "block_max" not in voice.run(made_script)
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp


def test_take_defect_rules():
    assert voice.take_defect(0, 0, [], 5) == "silent or empty audio"
    assert "too short" in voice.take_defect(0.5, 0.5, [], 20)
    assert "too long" in voice.take_defect(30, 0.5, [], 5)
    assert "silence of" in voice.take_defect(2, 0.5, [1.5], 5)
    assert voice.take_defect(1.9, 0.5, [], 5) is None
    assert voice.take_defect(0.1, 0.5, [], 20, stub=True) is None


def test_group_beats_balanced():
    texts = ["x" * 200] * 5
    groups = voice.group_beats(texts, 450)
    assert sum(len(g) for g in groups) == 5 and len(groups) == 3
    assert voice.group_beats([], 600) == []


def test_gpu_voice_one_call_for_all_takes(made_script, reference_voice, fake_voice, fake_whisper):
    fake_whisper.texts = spoken_blocks(made_script)
    rep = voice.run(made_script, provider="gpu", takes=2)
    assert rep["provider"] == "gpu" and rep["split"] == "continuous"
    assert "warning" not in rep
    jobs = [j for j in fake_voice.jobs.values() if j["function"] == "voice"]
    n_blocks = len(rep["blocks"])
    assert len(jobs) >= 1 and sum(len(j["request"]["segments"]) for j in jobs) == 2 * n_blocks
    assert all(b["ok"] and len(b["takes"]) == 2 for b in rep["blocks"])
    assert made_script.ledger.total("gpu") > 0
    before = len(fake_voice.jobs)
    # cached: a forced redo of the step uses the take cache, no new job
    voice.run(made_script, force=False, provider="gpu", takes=2)
    voice.run(made_script, provider="gpu", takes=2, rechoose=True)
    assert len(fake_voice.jobs) == before


def test_a_gpu_voice_is_kept_when_no_provider_is_named(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu")
    paid = made_script.path("voice.wav").read_bytes()
    assert voice.run(made_script)["provider"] == "gpu"                # what `continue` does: skipped, no beeps
    assert len(fake_voice.jobs) == 1 and made_script.path("voice.wav").read_bytes() == paid
    monkeypatch.setenv("REELFORGE_VOICE", "stub")
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script)
    assert made_script.path("voice.wav").read_bytes() == paid
    assert voice.run(made_script, force=True)["provider"] == "stub"


@pytest.mark.parametrize("env, redone", [(None, None), ("gpu", "gpu"), ("stub", "stub")])
def test_a_forced_gpu_voice_follows_reelforge_voice(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch, env,
                                                    redone):
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu")
    if env:
        monkeypatch.setenv("REELFORGE_VOICE", env)
    if redone is None:                                                 # `voice --force`, no provider named at all
        with pytest.raises(ReelError, match="made with gpu"):
            voice.run(made_script, force=True)
    else:
        assert voice.run(made_script, force=True)["provider"] == redone    # `voice --force`, no --provider
    assert len(fake_voice.jobs) == (2 if redone == "gpu" else 1)


@pytest.mark.parametrize("split, takes", [(None, 1), ("continuous", 1), (None, 2)])
def test_paid_blocks_survive_a_gpu_run_that_failed_halfway(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch,
                                                           split, takes):
    monkeypatch.setenv("REELFORGE_VOICE_BLOCK_MAX", "200")
    if split:
        monkeypatch.setenv("REELFORGE_VOICE_SPLIT", split)            # the stub then writes the same block files as the GPU
    fake_whisper.texts = spoken_blocks(made_script)
    second = fake_whisper.texts[1]
    attempt = voice._attempt

    def failing_second(prov, text, *rest):
        if text == second:
            raise audio.AudioError("job failed")
        return attempt(prov, text, *rest)

    with monkeypatch.context() as patch:
        patch.setattr(voice, "_attempt", failing_second)
        with pytest.raises(ReelError, match="job failed"):
            voice.run(made_script, provider="gpu", takes=takes)
    paid = made_script.path("voice", "block-00.wav")
    bought = paid.read_bytes()
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script, takes=takes)                            # no provider named: no beeps over the paid block
    assert voice.run(made_script, provider="gpu", takes=takes)["provider"] == "gpu"    # reused
    assert paid.read_bytes() == bought
    assert len(fake_voice.jobs) == 1                                   # every take of the failed run was kept: none bought again


@pytest.mark.parametrize("takes, failing_call", [(1, 1), (2, 2)])       # nothing written yet / one take of the first block
def test_a_gpu_run_that_paid_then_failed_is_not_followed_by_beeps(made_script, reference_voice, fake_voice, fake_whisper,
                                                                  monkeypatch, takes, failing_call):
    fake_whisper.texts = spoken_blocks(made_script)
    attempt, calls = voice._attempt, []

    def failing(*args):
        calls.append(args)
        if len(calls) == failing_call:
            raise audio.AudioError("job failed")
        return attempt(*args)

    with monkeypatch.context() as patch:
        patch.setattr(voice, "_attempt", failing)
        with pytest.raises(ReelError, match="job failed"):
            voice.run(made_script, provider="gpu", takes=takes)
    assert made_script.ledger.total("gpu") > 0
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script, takes=takes)                            # what `continue` does: neither beeps nor a payment
    assert voice.run(made_script, provider="gpu", takes=takes)["provider"] == "gpu"


def test_no_provider_never_replaces_a_paid_voice_with_the_stub(made_script, reference_voice, fake_voice, fake_whisper):
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu")
    paid, jobs = made_script.path("voice.wav").read_bytes(), len(fake_voice.jobs)
    assert voice.run(made_script)["provider"] == "gpu"
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script, force=True)
    script = script_mod.load(made_script)
    script["beats"][0]["text"] += " Really."
    made_script.write(script, "script.json")
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script)
    assert made_script.path("voice.wav").read_bytes() == paid and len(fake_voice.jobs) == jobs
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script, provider="stub")
    assert voice.run(made_script, provider="stub", force=True)["provider"] == "stub"


def test_split_change_redoes_the_voice(made_script, monkeypatch):
    assert voice.run(made_script, split="continuous")["split"] == "continuous"
    assert voice.run(made_script, split="beat")["split"] == "beat"
    wide = voice.run(made_script, split="continuous")
    monkeypatch.setenv("REELFORGE_VOICE_BLOCK_MAX", "50")
    assert len(voice.run(made_script, split="continuous")["blocks"]) > len(wide["blocks"])


def test_split_and_block_size_are_kept_when_none_is_asked(made_script, monkeypatch):
    with monkeypatch.context() as m:
        m.setenv("REELFORGE_VOICE_BLOCK_MAX", "50")
        voice.run(made_script, split="continuous")
    stamp = made_script.path("voice.wav").stat().st_mtime_ns
    kept = voice.run(made_script)
    assert (kept["split"], kept["block_max"]) == ("continuous", 50)
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp
    monkeypatch.setenv("REELFORGE_VOICE_SPLIT", "beat")
    assert voice.run(made_script)["split"] == "beat"


def test_voice_made_per_beat_is_not_paid_again(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    beats = [base.spoken_text(b["text"], "en") for b in script_mod.load(made_script)["beats"]]
    fake_whisper.texts = beats + spoken_blocks(made_script)
    monkeypatch.setenv("REELFORGE_VOICE", "gpu")
    voice.run(made_script, split="beat")
    jobs = len(fake_voice.jobs)
    assert voice.run(made_script)["split"] == "beat" and len(fake_voice.jobs) == jobs


def test_more_takes_keep_the_block_size_of_the_voice(made_script, reference_voice, fake_voice, monkeypatch):
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    with monkeypatch.context() as m:
        m.setenv("REELFORGE_VOICE_BLOCK_MAX", "150")
        first = voice.run(made_script, provider="gpu")
    rep = voice.run(made_script, provider="gpu", takes=2)
    assert rep["block_max"] == 150 and len(rep["blocks"]) == len(first["blocks"]) > 1
    segments = sum(len(j["request"]["segments"]) for j in fake_voice.jobs.values())
    assert segments == 2 * len(rep["blocks"])                   # one more take per block, none redone


def test_rechoose_after_a_voice_per_beat_goes_back_to_the_takes(made_script, reference_voice, fake_voice, monkeypatch):
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    voice.run(made_script, provider="gpu", takes=2)
    voice.run(made_script, provider="gpu", split="beat")
    jobs = len(fake_voice.jobs)
    assert voice.run(made_script, provider="gpu", rechoose=True)["split"] == "continuous" and len(fake_voice.jobs) == jobs


def test_forced_rechoose_keeps_the_paid_takes(made_script, reference_voice, fake_voice, fake_whisper):
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu", takes=2)
    cached, jobs = made_script.read("voice", "cache.json"), len(fake_voice.jobs)
    assert all(b["ok"] for b in voice.run(made_script, provider="gpu", force=True, rechoose=True)["blocks"])
    assert list(made_script.read("voice", "cache.json")) == list(cached) and len(fake_voice.jobs) == jobs


def fail_on(monkeypatch, call):
    """Make the ``call``-th checked synthesis fail, after the takes have been asked for."""
    seen, original = [], voice._attempt

    def failing(*args):
        seen.append(args)
        if len(seen) == call:
            raise providers.ProviderError("network down")
        return original(*args)

    monkeypatch.setattr(voice, "_attempt", failing)


def test_run_that_wrote_nothing_keeps_the_paid_voice(made_script, reference_voice, fake_voice, monkeypatch):
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    voice.run(made_script, provider="gpu", split="beat")
    stamp, jobs = made_script.path("voice.wav").stat().st_mtime_ns, len(fake_voice.jobs)
    with pytest.raises(ReelError, match="rechoose"):
        voice.run(made_script, provider="gpu", rechoose=True)

    def no_key(self):
        raise providers.ProviderError("no key")

    with monkeypatch.context() as m:
        m.setattr(providers.GPUVoice, "probe", no_key)
        with pytest.raises(ReelError, match="no key"):
            voice.run(made_script, provider="gpu", split="continuous", takes=2)
    assert voice.run(made_script)["split"] == "beat"
    assert voice.run(made_script, provider="gpu")["split"] == "beat"
    assert made_script.path("voice.wav").stat().st_mtime_ns == stamp and len(fake_voice.jobs) == jobs


def test_stopped_run_is_resumed_with_its_split(made_script, reference_voice, fake_voice, monkeypatch):
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    with monkeypatch.context() as m:
        fail_on(m, 2)
        with pytest.raises(ReelError, match="network down"):
            voice.run(made_script, provider="gpu", split="beat")
    assert voice.run(made_script, provider="gpu")["split"] == "beat"
    assert len(fake_voice.jobs) == 1                            # the takes paid by the stopped run


def test_failed_force_keeps_the_takes_not_redone_yet(made_script, monkeypatch):
    voice.run(made_script)
    calls, original = [], providers.Stub.synthesize

    def failing(self, text, attempt=0):
        calls.append(text)
        if len(calls) == 2:
            raise providers.ProviderError("network down")
        return original(self, text, attempt)

    monkeypatch.setattr(providers.Stub, "synthesize", failing)
    with pytest.raises(ReelError, match="network down"):
        voice.run(made_script, force=True)
    assert not made_script.is_fresh(made_script.path("voice.wav"), made_script.path("script.json"))
    assert sorted(made_script.read("voice", "cache.json")) == ["0", "2", "3", "4", "5"]
    voice.run(made_script)
    assert len(calls) == 3                                      # only the beat that failed


def other_sound(function, request):
    """The same durations as ``voice_output``, another sound: tells the takes of a second generation from the first ones."""
    import base64
    import io

    import numpy as np
    import soundfile as sf

    from reelforge.testing import voice_output
    out = voice_output(function, request)
    for s in out["segments"]:
        buf = io.BytesIO()
        t = np.arange(int(s["duration_s"] * 24000))
        sf.write(buf, 0.1 * np.sin(t / 5.0), 24000, format="FLAC", subtype="PCM_16")
        s["audio_b64"] = base64.b64encode(buf.getvalue()).decode()
    return out


@pytest.mark.parametrize("forced_again", [False, True])
def test_takes_paid_by_a_stopped_force_are_the_ones_used_next(made_script, reference_voice, fake_voice, monkeypatch,
                                                              forced_again):
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    monkeypatch.setenv("REELFORGE_VOICE_BLOCK_MAX", "150")
    blocks = len(voice.run(made_script, provider="gpu")["blocks"])
    files = [made_script.path("voice", f"block-{j:02d}.wav") for j in range(blocks)]
    old = [f.read_bytes() for f in files]
    fake_voice.output = other_sound
    with monkeypatch.context() as m:
        fail_on(m, 2)
        with pytest.raises(ReelError, match="network down"):
            voice.run(made_script, provider="gpu", force=True)
    jobs = len(fake_voice.jobs)
    voice.run(made_script, provider="gpu", force=forced_again)
    assert len(fake_voice.jobs) == jobs                         # nothing paid twice
    assert blocks > 1 and all(f.read_bytes() != before for f, before in zip(files, old))
    assert not made_script.exists("voice", "raw")


def test_forced_voice_asks_for_every_take_in_one_call(made_script, reference_voice, fake_voice, monkeypatch):
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    monkeypatch.setenv("REELFORGE_VOICE_BLOCK_MAX", "150")
    assert len(voice.run(made_script, provider="gpu")["blocks"]) > 1
    voice.run(made_script, provider="gpu", force=True)
    assert len(fake_voice.jobs) == 2


def test_gpu_voice_is_kept_when_no_provider_is_given(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    monkeypatch.delenv("REELFORGE_VOICE", raising=False)
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu")
    before, jobs = made_script.path("voice.wav").read_bytes(), len(fake_voice.jobs)
    assert voice.run(made_script)["provider"] == "gpu"          # what `continue` does without --provider
    assert made_script.path("voice.wav").read_bytes() == before and len(fake_voice.jobs) == jobs
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script, provider="stub")
    assert voice.run(made_script, provider="stub", force=True)["provider"] == "stub"


def test_gpu_voice_that_stopped_halfway_is_resumed_on_the_gpu(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    fake_whisper.texts = spoken_blocks(made_script)

    def failing(*args, **options):
        raise media.MediaError("no space left")

    with monkeypatch.context() as m:
        m.setattr(media, "normalize_loudness", failing)
        with pytest.raises(ReelError, match="no space left"):
            voice.run(made_script, provider="gpu")
    jobs = len(fake_voice.jobs)
    with pytest.raises(ReelError, match="made with gpu"):
        voice.run(made_script)                                  # no provider named: no beeps in its place
    assert jobs and voice.run(made_script, provider="gpu")["provider"] == "gpu"
    assert len(fake_voice.jobs) == jobs                         # the takes already paid are reused


def test_reference_change_invalidates_cache(made_script, reference_voice, fake_voice, fake_whisper):
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu")
    n = len(fake_voice.jobs)
    (reference_voice / "reference.txt").write_text("Another transcript entirely.\n")
    voice.run(made_script, provider="gpu")
    assert len(fake_voice.jobs) > n


def test_invented_reference_warns(made_script, reference_voice, fake_voice, fake_whisper):
    (reference_voice / "reference.source").write_text("INVENTED\nDescription: x\n")
    fake_whisper.texts = spoken_blocks(made_script)
    assert "INVENTED" in voice.run(made_script, provider="gpu")["warning"]


def test_cap_reached_take_refused(made_script, reference_voice, fake_voice, fake_whisper):
    from reelforge.testing import voice_output
    fake_whisper.texts = spoken_blocks(made_script)
    state = {"first": True}

    def output(function, request):
        out = voice_output(function, request)
        if state["first"]:
            state["first"] = False
            for s in out["segments"]:
                s["cap_reached"] = True
        return out

    fake_voice.output = output
    rep = voice.run(made_script, provider="gpu")
    assert all(b["ok"] for b in rep["blocks"])
    assert all(b["attempts"] == 2 for b in rep["blocks"])      # the run-on take was refused, redone with another seed


def test_run_on_take_of_a_failed_run_is_still_refused(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    from reelforge import costs
    from reelforge.testing import voice_output
    fake_whisper.texts = spoken_blocks(made_script)

    def run_on(function, request):
        out = voice_output(function, request)
        for s in out["segments"]:
            s["cap_reached"] = True
        return out

    def cap(*args, **kwargs):
        if fake_voice.jobs:
            raise costs.BudgetExceeded("daily GPU cap reached")

    fake_voice.output = run_on
    with monkeypatch.context() as m:
        m.setattr(costs, "check_gpu_budget", cap)
        with pytest.raises(ReelError, match="daily GPU cap"):
            voice.run(made_script, provider="gpu")
    assert len(fake_voice.jobs) == 1
    fake_voice.output = voice_output
    rep = voice.run(made_script, provider="gpu")
    assert all(b["ok"] and b["attempts"] == 2 for b in rep["blocks"])
    assert len(fake_voice.jobs) == 1 + len(rep["blocks"])       # the retries only: the first takes are not paid again


def test_block_of_the_previous_text_is_not_reused_after_a_cut_off_choice(made_script, reference_voice, fake_voice, fake_whisper):
    fake_whisper.texts = spoken_blocks(made_script)
    before = voice.run(made_script, provider="gpu")["blocks"][0]["duration"]
    script = script_mod.load(made_script)
    script["beats"][0]["text"] += " And this is some more text."
    made_script.write(script, "script.json")
    fake_whisper.texts = spoken_blocks(made_script)

    def cut_off(path, text):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        voice.run(made_script, provider="gpu", takes=2, score=cut_off)
    assert voice.run(made_script, provider="gpu")["blocks"][0]["duration"] > before + 1


def lengthen_first_beat(reel):
    before, script = script_mod.load(reel), script_mod.load(reel)
    script["beats"][0]["text"] += " And this is some more text."
    reel.write(script, "script.json")
    return before


def test_takes_of_a_stopped_run_are_not_taken_for_those_of_the_previous_text(made_script, reference_voice, fake_voice, monkeypatch):
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    before = voice.run(made_script, provider="gpu", takes=2)["blocks"][0]["duration"]
    original = lengthen_first_beat(made_script)
    with monkeypatch.context() as m:
        fail_on(m, 2)
        with pytest.raises(ReelError, match="network down"):
            voice.run(made_script, provider="gpu", takes=2)
    made_script.write(original, "script.json")
    jobs = len(fake_voice.jobs)
    assert voice.run(made_script, provider="gpu", takes=2)["blocks"][0]["duration"] == before
    assert len(fake_voice.jobs) == jobs                         # the takes of the previous text were kept


def test_take_written_before_a_stop_is_not_taken_for_the_previous_text(made_script, monkeypatch):
    before = voice.run(made_script)["beats"][0]["duration"]
    original = lengthen_first_beat(made_script)

    write_json = voice.write_json

    def killed_before_recording_it(path, obj):
        if path.name == "cache.json" and "0" in obj:            # the entry of the take that has just been written
            raise KeyboardInterrupt
        write_json(path, obj)

    with monkeypatch.context() as m:
        m.setattr(voice, "write_json", killed_before_recording_it)
        with pytest.raises(KeyboardInterrupt):
            voice.run(made_script)
    made_script.write(original, "script.json")
    assert voice.run(made_script)["beats"][0]["duration"] == before


def test_wer_refuses_bad_take(made_script, reference_voice, fake_voice, fake_whisper):
    from reelforge.recognition import Word
    fake_whisper.fixed = [Word("nonsense", 0, 1), Word("words", 1, 2)]
    rep = voice.run(made_script, provider="gpu")
    assert not any(b["ok"] for b in rep["blocks"]) and rep["rejected_beats"]
    assert "WER" in rep["blocks"][0]["defect"]


def test_refused_takes_are_redrawn_only_when_more_takes_are_asked(made_script, reference_voice, fake_voice, fake_whisper):
    from reelforge.recognition import Word
    fake_whisper.fixed = [Word("nonsense", 0, 1), Word("words", 1, 2)]

    def drawn():
        return {(s["text"], s["seed"]) for j in fake_voice.jobs.values() for s in j["request"]["segments"]}

    for takes in (1, 2, 3):                                        # each run asks for more than the one before
        before, jobs = drawn(), len(fake_voice.jobs)
        assert voice.run(made_script, provider="gpu", takes=takes)["rejected_beats"]
        assert drawn() - before
        jobs = len(fake_voice.jobs)
        for same_or_fewer in (takes, takes - 1 or 1):
            voice.run(made_script, provider="gpu", takes=same_or_fewer)
        assert len(fake_voice.jobs) == jobs


def test_missing_recognition_model_stops_before_any_gpu_job(made_script, reference_voice, fake_voice, monkeypatch):
    from reelforge import recognition

    def missing(name):
        raise recognition.RecognitionError("faster-whisper is not installed")

    monkeypatch.setattr(recognition, "_load_model", missing)
    with pytest.raises(ReelError, match="faster-whisper is not installed"):
        voice.run(made_script, provider="gpu")
    assert not fake_voice.jobs


def test_recognition_model_that_cannot_be_downloaded_stops_before_any_gpu_job(made_script, reference_voice, fake_voice, monkeypatch):
    import sys
    from types import SimpleNamespace

    from reelforge import recognition

    def offline(*args, **options):
        raise OSError("no network")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=offline))
    monkeypatch.setattr(recognition, "_MODELS", {})
    with pytest.raises(ReelError, match="could not be loaded: no network"):
        voice.run(made_script, provider="gpu")
    assert not fake_voice.jobs


def test_missing_credentials_show_before_the_recognition_model_is_loaded(made_script, reference_voice, monkeypatch):
    from reelforge import recognition
    from reelforge.gpu import registry
    loaded = []
    monkeypatch.setattr(recognition, "_load_model", loaded.append)
    with pytest.raises(ReelError) as exc:
        voice.run(made_script, provider="gpu")
    assert str(exc.value) == f"voice: {registry.credentials_problem()}"
    assert loaded == []                                         # a large download on a new machine


def test_missing_reference_and_key(made_script, root, monkeypatch):
    with pytest.raises(ReelError, match="reference"):
        voice.run(made_script, provider="gpu")


def test_rechoose_requires_gpu_split(made_script):
    with pytest.raises(ReelError, match="rechoose"):
        voice.run(made_script, rechoose=True)


def test_config_values(monkeypatch):
    monkeypatch.setenv("REELFORGE_VOICE_TAKES", "99")
    with pytest.raises(config.ConfigError):
        config.voice_takes()
    assert config.render_concurrency() == 2


def _stopped_at_check(monkeypatch, fake_whisper, reel, checks_done=0, **kw):
    """voice.run stopped by Ctrl-C during the checks: the takes of the call are bought, `checks_done` of them are checked."""
    from reelforge import recognition
    left = [checks_done]

    def engine(*args):
        if not left[0]:
            raise KeyboardInterrupt
        left[0] -= 1
        return fake_whisper(*args)
    with monkeypatch.context() as m:
        m.setattr(recognition, "local_engine", engine)
        with pytest.raises(KeyboardInterrupt):
            voice.run(reel, provider="gpu", **kw)


def _bought(fake):
    return sum(len(j["request"]["segments"]) for j in fake.jobs.values())


def test_rechoose_keeps_the_paid_takes_it_did_not_use(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu")
    _stopped_at_check(monkeypatch, fake_whisper, made_script, takes=4)
    paid = _bought(fake_voice)
    voice.run(made_script, provider="gpu", rechoose=True)
    voice.run(made_script, provider="gpu", takes=4)
    assert _bought(fake_voice) == paid
    assert not made_script.path("voice", "raw").exists()               # all of them used: the raw copies are gone


def test_a_run_with_fewer_takes_keeps_the_others_for_later(made_script, reference_voice, fake_voice, fake_whisper,
                                                           monkeypatch):
    fake_whisper.texts = spoken_blocks(made_script)
    _stopped_at_check(monkeypatch, fake_whisper, made_script, takes=4)
    paid = _bought(fake_voice)
    voice.run(made_script, provider="gpu")
    voice.run(made_script, provider="gpu", takes=4)
    assert _bought(fake_voice) == paid
    assert not made_script.path("voice", "raw").exists()


def test_a_run_resumed_half_way_leaves_no_raw_copy(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    fake_whisper.texts = spoken_blocks(made_script)
    _stopped_at_check(monkeypatch, fake_whisper, made_script, checks_done=1)       # the first block is recorded
    voice.run(made_script, provider="gpu")
    assert len(fake_voice.jobs) == 1
    assert not made_script.path("voice", "raw").exists()


def test_changing_the_batch_setting_does_not_buy_the_takes_again(made_script, reference_voice, fake_voice, fake_whisper,
                                                                 monkeypatch):
    fake_whisper.texts = spoken_blocks(made_script)
    voice.run(made_script, provider="gpu")
    monkeypatch.setenv("REELFORGE_VOICE_BATCH", "4")
    voice.run(made_script, provider="gpu")
    assert len(fake_voice.jobs) == 1


def test_force_uses_the_raw_takes_of_a_stopped_run(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch):
    fake_whisper.texts = spoken_blocks(made_script)
    _stopped_at_check(monkeypatch, fake_whisper, made_script)
    paid = _bought(fake_voice)
    voice.run(made_script, provider="gpu", force=True)
    assert _bought(fake_voice) == paid and not made_script.exists("voice", "raw")


@pytest.mark.parametrize("variable, value", [("REELFORGE_VOICE_SPLIT", "beat"), ("REELFORGE_VOICE_BLOCK_MAX", "120")])
def test_a_layout_variable_waits_for_the_gpu_to_be_asked(made_script, reference_voice, fake_voice, fake_whisper, monkeypatch,
                                                         caplog, variable, value):
    monkeypatch.delenv("REELFORGE_VOICE", raising=False)
    fake_whisper.texts = spoken_blocks(made_script)
    before = voice.run(made_script, provider="gpu")
    paid, jobs = made_script.path("voice.wav").read_bytes(), len(fake_voice.jobs)
    assert voice.run(made_script) == before and "not applied" not in caplog.text
    monkeypatch.setenv(variable, value)
    assert voice.run(made_script) == before                       # what `continue` does: nothing paid, and it is said
    assert len(fake_voice.jobs) == jobs and made_script.path("voice.wav").read_bytes() == paid
    assert f"{variable} not applied" in caplog.text
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    redone = voice.run(made_script, provider="gpu")
    assert (redone["split"], redone["block_max"]) != (before["split"], before["block_max"])


def test_rechoose_without_takes_advises_a_command_that_a_gpu_reel_accepts(made_script, reference_voice, fake_voice, monkeypatch):
    monkeypatch.delenv("REELFORGE_VOICE", raising=False)
    monkeypatch.setattr(providers.GPUVoice, "whisper_check", False)
    voice.run(made_script, provider="gpu")
    lengthen_first_beat(made_script)                            # no take of this text yet
    with pytest.raises(ReelError, match="run `voice --provider gpu --takes N` first"):
        voice.run(made_script, provider="gpu", rechoose=True)
    voice.run(made_script, provider="gpu", takes=2)
    assert voice.run(made_script, provider="gpu", rechoose=True)["provider"] == "gpu"
