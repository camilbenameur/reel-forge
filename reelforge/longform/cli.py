"""``python -m reelforge long ...``: the long-form commands and the pipeline that chains the steps.

    new -> script -> [human review] -> voice -> images -> timeline -> render -> check -> package

``all`` stops after ``script``; ``continue`` revalidates the (possibly hand-edited) script in full before spending anything,
refuses to go on with images when a voice take was rejected, and stops before ``package`` when ``check`` finds errors.
"""

from __future__ import annotations

import argparse
import importlib
import os
from typing import Any

from .. import config
from ..reel import Reel, ReelError, find
from . import MAX_MINUTES, MIN_MINUTES, require_longform
from . import script as script_mod

STEPS = [("voice", "voice.wav"), ("images", "images/manifest.json"), ("timeline", "timeline.json"), ("render", "render.mp4"),
         ("check", "qa/report.md"), ("package", "metadata.json")]
STATUS_FILES = [("new", "brief.md"), ("script", "script.json"), *STEPS]


def run_step(name: str, reel: Reel, force: bool = False, **options: Any) -> Any:
    return importlib.import_module(f"reelforge.longform.{name}").run(reel, force, **options)


def status(reel: Reel) -> str:
    lines = [f"Long-form reel: {reel.name}", f"Folder: {reel.folder}", f"Language: {reel.language}",
             f"Target: {reel.state.get('target_minutes')} min"]
    for command, filename in STATUS_FILES:
        done = reel.path(*filename.split("/")).exists()
        lines.append(f"  [{'x' if done else ' '}] {command:<9} {filename}")
    if reel.subscription:
        lines.append(f"  ! written in claude-code test mode ({', '.join(reel.state['llm_subscription'])}): NOT PUBLISHABLE")
    for key in ("script", "voice", "images", "timeline", "render", "check"):
        if key in reel.state:
            lines.append(f"  {key}: {reel.state[key]}")
    return "\n".join(lines)


def estimate(reel: Reel, image_provider: str | None = None) -> str:
    """What the next paid steps will use, computed from the script alone, spending nothing."""
    from .images import get_provider
    script = script_mod.load_validated(reel)
    report = script_mod.validate(script)
    prov = get_provider(config.image_provider(image_provider), reel)
    budget = config.images_budget()
    cost = report.shots * float(prov.cost_usd)
    cap = "no cap" if budget is None else f"cap {budget:.2f} USD"
    voice = config.voice_provider(os.environ.get("REELFORGE_VOICE") or (reel.state.get("voice") or {}).get("provider"))
    return "\n".join([f"{report.shots} shots, {report.word_count} words, about {report.estimated_duration / 60:.1f} min of speech",
                      f"voice: {voice} (GPU voice is billed by compute time: `python -m reelforge gpu costs`)",
                      f"images: {prov.name}, up to {report.shots} x {prov.cost_usd:g} = {cost:.2f} USD ({cap})"])


def continue_(reel: Reel, *, force_voice: bool = False, voice_provider: str | None = None,
              image_provider: str | None = None) -> Reel:
    """From the voice to the package, on a reviewed script. The script is revalidated BEFORE any spending."""
    require_longform(reel)
    script_mod.load_validated(reel)
    for name, _ in STEPS:
        if name == "voice":
            report = run_step(name, reel, force_voice, provider=voice_provider)
            if report["rejected_shots"]:
                again = "long continue --voice-provider gpu" if report.get("provider") == "gpu" else "long continue"
                raise ReelError("voice: take(s) refused by the checks for " + ", ".join(report["rejected_shots"])
                                + f": edit the narration of these shots in script.json, then run `{again}` again")
        elif name == "images":
            run_step(name, reel, False, provider=image_provider)
        else:
            result = run_step(name, reel, False)
            if name == "check" and result.errors:
                shown = "; ".join(result.errors[:5])
                raise ReelError(f"check failed, see qa/report.md: {shown}")
    return reel


def add_parser(sp: argparse._SubParsersAction) -> None:
    lp = sp.add_parser("long", help="long-form mode: a 2 to 30 minute landscape video (see docs/long-form.md)",
                       description="Long-form videos: script, voice per shot, images, ffmpeg render, check, package.")
    ls = lp.add_subparsers(dest="long_command", required=True, metavar="long-command")

    def reel_arg(parser: argparse.ArgumentParser, force: bool = True) -> None:
        parser.add_argument("reel", nargs="?", default="latest", help="reel folder, name or end of the name (default: latest)")
        if force:
            parser.add_argument("--force", action="store_true", help="redo this step even if its output is up to date")

    def creation(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("topic")
        parser.add_argument("--minutes", type=float,
                            help=f"target length, {MIN_MINUTES:g} to {MAX_MINUTES:g} (default: the reel's own, 8 for a new one)")
        parser.add_argument("--slug")
        parser.add_argument("--language", choices=config.LANGUAGES)
        parser.add_argument("--size", help="video size WIDTHxHEIGHT (default 1920x1080)")

    creation(ls.add_parser("new", help="create reels/<date>-<slug>/brief.md"))
    reel_arg(ls.add_parser("script", help="write script.json with the LLM and validate it"))
    reel_arg(ls.add_parser("estimate", help="show what the paid steps will use, spending nothing"), force=False)
    reel_arg(ls.add_parser("status", help="progress of a long-form reel"), force=False)
    ls.choices["estimate"].add_argument("--image-provider")
    a = ls.add_parser("all", help="new -> script, then STOPS for the human review of the script")
    creation(a)
    a.add_argument("--approve-script", action="store_true", help="do not stop: continue to package without a review")
    c = ls.add_parser("continue", help="voice -> package on a reviewed script")
    reel_arg(c, force=False)
    for parser in (a, c):
        parser.add_argument("--force-voice", action="store_true", help="redo the voice (paid on the GPU) even if up to date")
        parser.add_argument("--voice-provider", choices=config.VOICE_PROVIDERS,
                            help="default REELFORGE_VOICE, else stub; a GPU voice is kept or the step refuses, and stub "
                                 "replaces it only with --force-voice")
        parser.add_argument("--image-provider",
                            help="stub | files | package.module:Class (default REELFORGE_IMAGES, else stub; over pictures of "
                                 "another provider: files reads them again, others are kept or the step refuses)")
    v = ls.add_parser("voice", help="voice.wav, one take per shot")
    reel_arg(v)
    v.add_argument("--provider", choices=config.VOICE_PROVIDERS)
    i = ls.add_parser("images", help="one image per shot")
    reel_arg(i)
    i.add_argument("--provider", help="stub | files | package.module:Class")
    for name, text in (("timeline", "timeline.json"), ("render", "render.mp4 and subtitles.srt"),
                       ("check", "technical check and contact sheet"), ("package", "metadata.json and thumbnail.jpg")):
        reel_arg(ls.add_parser(name, help=text))


def dispatch(a: argparse.Namespace) -> int:
    cmd = a.long_command
    if cmd in ("new", "all"):
        reel = script_mod.new(a.topic, a.minutes, a.slug, a.language, a.size)
        if cmd == "new":
            print(reel.folder)
            return 0
        script_mod.run(reel)
        if not a.approve_script:
            print(f"Script written: {reel.path('script.json')}\n{estimate(reel, a.image_provider)}\n"
                  f"Review it, then: python -m reelforge long continue {reel.name}")
            return 0
        continue_(reel, force_voice=a.force_voice, voice_provider=a.voice_provider, image_provider=a.image_provider)
        print(reel.folder)
        return 0
    reel = find(a.reel)
    require_longform(reel)
    if cmd == "status":
        print(status(reel))
    elif cmd == "estimate":
        print(estimate(reel, a.image_provider))
    elif cmd == "script":
        script_mod.run(reel, a.force)
    elif cmd == "continue":
        continue_(reel, force_voice=a.force_voice, voice_provider=a.voice_provider, image_provider=a.image_provider)
    elif cmd in ("voice", "images"):
        script_mod.load_validated(reel)
        run_step(cmd, reel, a.force, provider=a.provider)
    else:
        result = run_step(cmd, reel, a.force)
        if cmd == "check" and result.errors:
            raise ReelError("check failed, see qa/report.md: " + "; ".join(result.errors[:5]))
    return 0
