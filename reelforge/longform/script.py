"""Long-form script: ``new`` writes brief.md, ``script`` asks the LLM for script.json and validates it.

A script is a list of sections, each a list of shots (narration + image prompt). Validation is the JSON-schema check of
``schemas/longform-script.schema.json`` (same small validator as the short mode) followed by domain rules: the narration
is speakable (no markup, no stage direction), every shot fits one voice block, sources are declared, and the estimated
duration is close to the one that was asked for. ``load_validated`` replays ALL of it and is called before any spending.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from .. import config
from ..llm import LLM, LLMError
from ..reel import Reel, ReelError, create, read_json, write_text_atomic
from ..script import _check
from ..text import base
from . import MAX_MINUTES, MIN_MINUTES, MODE, parse_size

log = logging.getLogger("reelforge.longform.script")

PROMPT = config.PACKAGE / "prompts" / "longform_script.md"
SCHEMA_PATH = config.PACKAGE / "schemas" / "longform-script.schema.json"
WORDS_PER_MINUTE = 150
DURATION_ERROR = (0.5, 1.6)        # estimated / asked duration outside: error
DURATION_WARNING = (0.8, 1.25)     # outside: warning
SHOT_WORDS = (3, 140)
SHOT_CHARS_MAX = 600               # one voice block
UNSPEAKABLE = re.compile(r"[\[\]{}<>*_#`|\\]|https?://|www\.", re.IGNORECASE)
LANGUAGE_NAMES = {"en": "English", "fr": "French"}


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    word_count: int = 0
    shots: int = 0
    estimated_duration: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.errors


def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def schema_errors(script: Any) -> list[str]:
    out: list[str] = []
    _check(script, schema(), "(root)", out)
    return [e[:220] for e in out]


def shots(script: dict[str, Any]) -> list[dict[str, Any]]:
    """The shots in order, flattened, each with its section and a stable id (``shot-001``...)."""
    flat = []
    for section in script["sections"]:
        for shot in section["shots"]:
            flat.append({**shot, "id": f"shot-{len(flat) + 1:03d}", "section": section["id"]})
    return flat


def estimated_duration(words: int) -> float:
    return words * 60.0 / WORDS_PER_MINUTE


def validate(script: Any, *, minutes: float | None = None) -> Report:
    r = Report()
    r.errors = schema_errors(script)
    if r.errors:
        return r
    if script["format"] != MODE:
        r.errors.append(f"format must be {MODE!r}")
    ids = [s["id"] for s in script["sections"]]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        r.errors.append(f"section id {dup!r} is used twice")
    declared = {s["id"] for s in script.get("sources", [])}
    if len(declared) != len(script.get("sources", [])):
        r.errors.append("source ids must be unique")
    used: set[str] = set()
    for flat in shots(script):
        label = flat["id"]
        text = flat["narration"]
        n = len(text.split())
        r.word_count += n
        r.shots += 1
        if not SHOT_WORDS[0] <= n <= SHOT_WORDS[1]:
            r.errors.append(f"{label}: narration of {n} words (expected {SHOT_WORDS[0]} to {SHOT_WORDS[1]})")
        if len(text) > SHOT_CHARS_MAX:
            r.errors.append(f"{label}: narration of {len(text)} characters, more than one voice block ({SHOT_CHARS_MAX})")
        if UNSPEAKABLE.search(text):
            r.errors.append(f"{label}: narration contains markup, a URL or a stage direction (it is read aloud as written)")
        if re.search(r"\d", text):
            r.warnings.append(f"{label}: digits in the narration: write numbers as they are spoken")
        for ref in flat.get("sources", []):
            used.add(ref)
            if ref not in declared:
                r.errors.append(f"{label}: unknown source {ref!r}")
    if not declared:
        r.warnings.append("no source listed: the claims of the script are not traceable")
    elif declared - used:
        r.warnings.append(f"sources never cited by a shot: {', '.join(sorted(declared - used))}")
    r.estimated_duration = estimated_duration(r.word_count)
    if minutes:
        ratio = r.estimated_duration / (minutes * 60.0)
        msg = f"estimated duration {r.estimated_duration / 60:.1f} min for {minutes:g} min asked"
        if not DURATION_ERROR[0] <= ratio <= DURATION_ERROR[1]:
            r.errors.append(msg)
        elif not DURATION_WARNING[0] <= ratio <= DURATION_WARNING[1]:
            r.warnings.append(msg)
    return r


# --- the steps -----------------------------------------------------------------------------------------------------------------

def new(topic: str, minutes: float | None = None, slug: str | None = None, language: str | None = None,
        size: str | None = None) -> Reel:
    """Create the folder and brief.md of a long-form reel (an existing brief is never overwritten). Asked again without
    ``minutes`` (default 8) or ``language``, an existing reel keeps its own."""
    if not topic.strip():
        raise ReelError("the topic is empty")
    reel = create(topic, slug)
    state = reel.state
    if minutes is None:
        minutes = float(state.get("target_minutes", 8))
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise ReelError(f"minutes must be between {MIN_MINUTES:g} and {MAX_MINUTES:g}")
    lang = config.language(language or state.get("language"))
    extra: dict[str, Any] = {}
    if size:
        extra["width"], extra["height"] = parse_size(size)
    written = state.get("script")
    if written and "target_minutes" not in written:     # older reel: script.json was written for the length it asked for then
        extra["script"] = {**written, "target_minutes": float(state.get("target_minutes", 8))}
    brief = reel.path("brief.md")
    if not brief.exists():
        write_text_atomic(brief, f"# {topic.strip()}\n\nTarget length: {minutes:g} minutes. Language: {lang}.\n\n"
                                 "Add here the facts, figures and sources the script may use (one per line).\n")
    reel.update_state(mode=MODE, language=lang, target_minutes=minutes, **extra)
    return reel


def build_prompts(brief: str, language: str, minutes: float, feedback: str = "") -> tuple[str, str]:
    template = PROMPT.read_text(encoding="utf-8")
    system, _, user = template.partition("---USER---")
    rules = (config.PACKAGE / "prompts" / f"script_rules.{base.check_language(language)}.md").read_text(encoding="utf-8").strip()
    values = {"{{language_name}}": LANGUAGE_NAMES[language], "{{language_rules}}": rules, "{{minutes}}": f"{minutes:g}",
              "{{words}}": str(round(minutes * WORDS_PER_MINUTE)), "{{schema}}": json.dumps(schema(), indent=1),
              "{{brief}}": brief, "{{feedback}}": feedback}
    for key, val in values.items():
        system, user = system.replace(key, val), user.replace(key, val)
    return system.strip(), user.strip()


def _other_request(reel: Reel) -> bool:
    """True if script.json was written for another language or target length than the ones the reel now asks for."""
    made_for = (reel.state.get("script") or {}).get("target_minutes")         # absent from older reels: not compared
    wanted = float(reel.state.get("target_minutes", 8))
    written = read_json(reel.path("script.json"), {})
    language = written.get("language") if isinstance(written, dict) else None
    return language not in (None, reel.language) or made_for not in (None, wanted)


def run(reel: Reel, force: bool = False) -> dict[str, Any]:
    """Write script.json (skipped when it is fresh for brief.md, the language and the length, unless ``force``)."""
    out, brief = reel.path("script.json"), reel.path("brief.md")
    other = out.exists() and _other_request(reel)
    if reel.is_fresh(out, brief) and not force and not other:
        log.info("script.json is up to date: skipped")
        return reel.read("script.json")
    if not brief.exists():
        raise ReelError(f"brief.md missing in {reel.folder} (command `long new`)")
    lang = reel.language
    minutes = float(reel.state.get("target_minutes", 8))
    if other:
        log.warning("another language or length is asked (%s, %g min): script.json is rewritten", lang, minutes)
    system, prompt = build_prompts(brief.read_text(encoding="utf-8"), lang, minutes)

    def check(obj: Any) -> list[str]:
        if isinstance(obj, dict):
            obj = {**obj, "language": lang}
        report = validate(obj, minutes=None if config.llm_provider() == "stub" else minutes)
        for w in report.warnings:
            log.warning("script: %s", w)
        return report.errors

    try:
        obj = LLM(reel, "script").json(system=system, prompt=prompt, validate=check, stub=f"longform_script_stub.{lang}.json",
                                       max_tokens=32000)
    except LLMError as exc:
        raise ReelError(str(exc)) from exc
    obj = {**obj, "language": lang}
    reel.write(obj, "script.json")
    reel.mark(out, brief)
    report = validate(obj)
    reel.update_state(script={"provider": config.llm_provider(), "words": report.word_count, "shots": report.shots,
                              "estimated_duration": round(report.estimated_duration, 1), "warnings": report.warnings,
                              "target_minutes": minutes,
                              "duration_checked": config.llm_provider() != "stub"})
    return obj


def load(reel: Reel) -> dict[str, Any]:
    obj = reel.read("script.json")
    errors = schema_errors(obj)
    if errors:
        raise ReelError("script.json is invalid: " + " ; ".join(errors[:6]))
    return obj


def load_validated(reel: Reel) -> dict[str, Any]:
    """Read script.json and replay all the rules: call before any spending, the script may have been edited by hand."""
    obj = load(reel)
    if obj.get("language", reel.language) != reel.language:
        raise ReelError(f"script.json is written in {obj['language']!r} but the reel asks for {reel.language!r}: run "
                        f"`python -m reelforge long script {reel.name}`")
    checked = (reel.state.get("script") or {}).get("duration_checked", True)       # a stub fixture has its own length
    report = validate(obj, minutes=(float(reel.state.get("target_minutes") or 0) or None) if checked else None)
    if report.errors:
        raise ReelError("script.json refused before any spending: " + " ; ".join(report.errors[:6]))
    return obj


