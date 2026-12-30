"""Long-form mode: script validation, voice per shot, images and their budget, timeline contract, render, check, package, CLI.

Everything is offline: stub LLM fixtures, stub voice, stub images, a fake GPU transport for the one GPU-voice test. The renders use
tiny videos (a few seconds at a few frames per second) so that ffmpeg stays fast.
"""

import copy
import json
import os
import subprocess

import pytest

from reelforge import __main__ as cli
from reelforge import config, media, providers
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


def test_voice_inserted_shot_is_the_only_one_paid(root, synth_calls):
    reel = tiny_reel(root)
    lf_voice.run(reel)
    new = {"narration": "A brand new opening shot goes here.", "image_prompt": "A blank page"}
    reel.write(edit(SMALL, lambda s: s["sections"][0]["shots"].insert(0, new)), "script.json")
    report = lf_voice.run(reel)
    assert len(synth_calls) == 4 and synth_calls[-1].startswith("A brand new opening")
    assert [s["id"] for s in report["shots"]] == ["shot-001", "shot-002", "shot-003", "shot-004"]


def test_voice_takes_named_after_the_shot_are_still_found(root, synth_calls):
    reel = tiny_reel(root)
    lf_voice.run(reel)
    folder = reel.path("voice", "shots")                        # layout of the reels made before content names
    cache = json.loads((folder / "cache.json").read_text(encoding="utf-8"))
    old = {}
    for n, (name, entry) in enumerate(cache.items(), 1):
        (folder / f"{name}.wav").rename(folder / f"shot-{n:03d}.wav")
        old[f"shot-{n:03d}"] = entry
    (folder / "cache.json").write_text(json.dumps(old), encoding="utf-8")
    new = {"narration": "A brand new opening shot goes here.", "image_prompt": "A blank page"}
    reel.write(edit(SMALL, lambda s: s["sections"][0]["shots"].insert(0, new)), "script.json")
    lf_voice.run(reel)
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
    lf_voice.run(reel, provider="gpu", force=True)
    assert len(fake_voice.jobs) == 2                            # --force pays again
    assert reel.ledger.total("gpu") > 0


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
    assert lf_voice.run(reel)["provider"] == "gpu"              # what `long continue` does without --voice-provider
    assert [len(j["request"]["segments"]) for j in fake_voice.jobs.values()] == [2, 1]      # only the missing shot is paid again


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
        PaidImages.made.append(out_png.stem)
        images.StubImages().generate(prompt, out_png, width=width, height=height, seed=seed)
        return {"model": "paid-test"}


def test_stub_images_have_the_right_size_and_are_cached(root):
    reel = tiny_reel(root)
    manifest = images.run(reel)
    assert list(manifest) == ["shot-001", "shot-002", "shot-003"]
    probe = media.probe(reel.path("images", "shot-001.png"))["streams"][0]
    assert (probe["width"], probe["height"]) == (320, 180)
    before = reel.path("images", "shot-002.png").read_bytes()
    images.run(reel)
    assert reel.path("images", "shot-002.png").read_bytes() == before
    assert reel.state["images"]["generated"] == 0
    assert reel.ledger.total("images") == 0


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
    assert PaidImages.made == [] and not reel.exists("images", "shot-001.png")
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "2")
    images.run(reel, provider=f"{__name__}:PaidImages")
    assert len(PaidImages.made) == 3 and reel.ledger.total("images") == pytest.approx(1.5)
    images.run(reel, provider=f"{__name__}:PaidImages")                 # cached: no new spend
    assert len(PaidImages.made) == 3 and reel.ledger.total("images") == pytest.approx(1.5)


def test_image_budget_counts_what_was_already_spent(root, monkeypatch):
    reel = tiny_reel(root)
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "1.6")
    images.run(reel, provider=f"{__name__}:PaidImages")
    reel.write(edit(SMALL, lambda s: s["sections"][1]["shots"][0].update(image_prompt="A different closing picture")), "script.json")
    with pytest.raises(BudgetExceeded):                                 # 1.5 spent + 0.5 more > 1.6
        images.run(reel, provider=f"{__name__}:PaidImages")


def test_images_follow_their_shot_when_one_is_inserted(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "2")
    reel = tiny_reel(root)
    PaidImages.made.clear()
    provider = f"{__name__}:PaidImages"
    before = images.run(reel, provider=provider)
    pictures = [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (1, 2, 3)]
    new = {"narration": "A brand new opening shot goes here.", "image_prompt": "A blank page"}
    reel.write(edit(SMALL, lambda s: s["sections"][0]["shots"].insert(0, new)), "script.json")
    after = images.run(reel, provider=provider)
    assert len(PaidImages.made) == 4 and PaidImages.made[-1] == "shot-001"
    assert [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (2, 3, 4)] == pictures
    assert after["shot-002"]["key"] == before["shot-001"]["key"] and after["shot-002"]["file"] == "images/shot-002.png"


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
    images.run(reel, provider=provider)
    pictures = [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (1, 2, 3)]
    new = [{"narration": f"A brand new shot goes here, the {n} one.", "image_prompt": f"A blank page, {n}"}
           for n in ("first", "second")[:inserted]]
    reel.write(edit(script, lambda s: s["sections"][0].update(shots=new + s["sections"][0]["shots"])), "script.json")
    images.run(reel, provider=provider)
    assert PaidImages.made[3:] == ["shot-001", "shot-002"][:inserted]                  # only the new shots are paid
    assert [reel.path("images", f"shot-{n + inserted:03d}.png").read_bytes() for n in (1, 2, 3)] == pictures
    reel.write(script, "script.json")                           # the new shots removed again: everything moves back, for free
    images.run(reel, provider=provider)
    assert len(PaidImages.made) == 3 + inserted
    assert [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (1, 2, 3)] == pictures


def test_the_shot_left_of_two_with_the_same_prompt_keeps_its_own_picture(root, monkeypatch):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "3")
    provider = f"{__name__}:PaidImages"

    def same_prompt(s):                                         # the first and the last shot
        s["sections"][1]["shots"][0]["image_prompt"] = s["sections"][0]["shots"][0]["image_prompt"]

    script = edit(SMALL, same_prompt)
    reel = tiny_reel(root, script)
    PaidImages.made.clear()
    images.run(reel, provider=provider)
    pictures = [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (2, 3)]
    reel.write(edit(script, lambda s: s["sections"][0]["shots"].pop(0)), "script.json")
    images.run(reel, provider=provider)
    assert len(PaidImages.made) == 3
    assert [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (1, 2)] == pictures


@pytest.mark.parametrize("failing", range(1, 7))                # 3 pictures set aside, then 3 put in their new place
def test_images_are_not_paid_again_after_a_move_that_failed(root, monkeypatch, failing):
    monkeypatch.setenv("REELFORGE_IMAGES_BUDGET", "3")
    reel = tiny_reel(root)
    PaidImages.made.clear()
    provider = f"{__name__}:PaidImages"
    images.run(reel, provider=provider)
    pictures = [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (1, 2, 3)]
    new = {"narration": "A brand new opening shot goes here.", "image_prompt": "A blank page"}
    reel.write(edit(SMALL, lambda s: s["sections"][0]["shots"].insert(0, new)), "script.json")
    real, moves = os.replace, []

    def held_open(source, target):
        if ".moving" in f"{source}{target}":
            moves.append(source)
            if len(moves) == failing:
                raise PermissionError("held open by another program")
        real(source, target)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", held_open)
        with pytest.raises(ReelError, match="run the step again"):
            images.run(reel, provider=provider)
    images.run(reel, provider=provider)
    assert PaidImages.made[3:] == ["shot-001"]
    assert [reel.path("images", f"shot-{n:03d}.png").read_bytes() for n in (2, 3, 4)] == pictures
    assert not list(reel.path("images").glob("*.moving"))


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
    first = reel.path("images", "shot-001.png").read_bytes()
    manifest = images.run(reel)
    assert {m["provider"] for m in manifest.values()} == {"paid"}
    assert PaidImages.made == ["shot-001", "shot-002", "shot-003"]
    assert reel.path("images", "shot-001.png").read_bytes() == first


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
    reel.path("images", "shot-002.png").unlink()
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
