"""Long-form images: one still per shot, from a pluggable provider.

Providers (``REELFORGE_IMAGES`` or ``--provider``):

- ``stub``: deterministic placeholder gradients, free, offline. For tests and for judging pacing before spending anything.
- ``files``: images you provide, in ``<reel>/images-in/<shot id>.(png|jpg|webp)`` (for example ``shot-001.png``); each one is
  scaled and cropped to the video size.
- ``package.module:Class``: your own backend (an image model on a GPU, an API, a stock library). The class is built with the
  reel (``Class(reel)``) and implements the ``ImageProvider`` protocol below. This repository ships no paid image backend.

Money: a provider declares ``cost_usd`` per image. Before generating, the step refuses to start when the images still missing
would take the reel above ``REELFORGE_IMAGES_BUDGET`` (default 2 USD); every generated image is written to the reel's cost
ledger. Images are cached by provider fingerprint, prompt and size, and named after that key, so a second run only generates what
changed, even when shots are inserted, removed or moved. The ``files`` pictures keep the id of their shot.
"""

from __future__ import annotations

import hashlib
import importlib
import logging
import os
import re
import struct
import zlib
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from .. import config, media
from ..costs import BudgetExceeded
from ..reel import Reel, ReelError, partial_path, read_json, write_bytes_atomic, write_json
from . import geometry
from . import script as script_mod

log = logging.getLogger("reelforge.longform.images")

PLUGIN_RE = re.compile(r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")
EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


class ImageError(RuntimeError):
    pass


class ImageProvider(Protocol):
    name: str
    cost_usd: float            # per image, 0 for a free provider

    def fingerprint(self) -> str:
        """Everything that changes the pictures (model, settings): part of the cache key."""
        ...

    def generate(self, prompt: str, out_png: Path, *, width: int, height: int, seed: int) -> dict[str, Any]:
        """Write a PNG of exactly width x height to ``out_png``; return details for the ledger (may be empty)."""
        ...


def png_bytes(rgb: np.ndarray) -> bytes:
    """Minimal PNG encoder for an (h, w, 3) uint8 array: the stub needs no imaging library."""
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


class StubImages:
    """Soft two-colour gradient whose hue follows the prompt, with a pattern of bars that depends on the seed."""

    name = "stub"
    cost_usd = 0.0

    def fingerprint(self) -> str:
        return "stub-1"

    def generate(self, prompt: str, out_png: Path, *, width: int, height: int, seed: int) -> dict[str, Any]:
        digest = hashlib.sha256(f"{seed}\0{prompt}".encode()).digest()
        top = np.array([90 + digest[0] % 120, 90 + digest[1] % 120, 110 + digest[2] % 120], dtype=np.float32)
        bottom = np.array([60 + digest[3] % 100, 60 + digest[4] % 100, 80 + digest[5] % 100], dtype=np.float32)
        ramp = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
        img = top * (1 - ramp) + bottom * ramp
        img = np.broadcast_to(img, (height, width, 3)).copy()
        bars = 3 + digest[6] % 4
        for k in range(bars):               # a few light bars: the picture changes visibly from one shot to the next
            x0 = (digest[7 + k] * width) // 256
            img[:, x0:x0 + max(2, width // 40), :] += 28
        write_bytes_atomic(out_png, png_bytes(np.clip(img, 0, 255).astype(np.uint8)))
        return {}


class FileImages:
    """Pictures supplied by the user in ``images-in/``."""

    name = "files"
    cost_usd = 0.0

    def __init__(self, reel: Reel):
        self.folder = reel.path("images-in")

    def fingerprint(self) -> str:
        return "files-1"

    def find(self, shot_id: str) -> Path:
        for ext in EXTENSIONS:
            candidate = self.folder / f"{shot_id}{ext}"
            if candidate.is_file():
                return candidate
        raise ImageError(f"no image for {shot_id}: put {shot_id}.png (or .jpg, .webp) in {self.folder}")

    def generate(self, prompt: str, out_png: Path, *, width: int, height: int, seed: int) -> dict[str, Any]:
        source = self.find(out_png.stem)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        partial = partial_path(out_png)           # cut off midway, it never stands for the picture
        try:
            media.run([media.find_binary("ffmpeg"), "-y", "-v", "error", "-i", str(source), "-vf",
                       f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}", "-frames:v", "1",
                       str(partial)])
            partial.replace(out_png)
        finally:
            partial.unlink(missing_ok=True)
        return {"source": source.name}

    def content_key(self, shot_id: str) -> str:
        """Content of the supplied file: replacing a picture regenerates the shot."""
        return hashlib.sha256(self.find(shot_id).read_bytes()).hexdigest()


def get_provider(name: str, reel: Reel) -> ImageProvider:
    if name == "stub":
        return StubImages()
    if name == "files":
        return FileImages(reel)
    if not PLUGIN_RE.match(name):
        raise ReelError(f"image provider {name!r}: expected stub, files or package.module:Class")
    module, _, cls = name.partition(":")
    try:
        factory = getattr(importlib.import_module(module), cls)
    except (ImportError, AttributeError) as exc:
        raise ReelError(f"image provider {name!r} cannot be loaded: {exc}") from exc
    return factory(reel)


def prompt_of(script: dict[str, Any], shot: dict[str, Any]) -> str:
    return f"{shot['image_prompt'].strip().rstrip('.')}. {script['visual_style'].strip()}"


def seed_of(shot_id: str, prompt: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{shot_id}\0{prompt}".encode()).digest()[:4], "big") & 0x7FFFFFFF


def paid_images(reel: Reel, script: dict[str, Any], previous: dict, redo: bool) -> dict[str, Any] | None:
    """Without the provider option nor REELFORGE_IMAGES, the stub is only a fallback: it never replaces the pictures of another
    provider. Returns the manifest while it still covers every shot with them (and no ``redo`` is asked), else refuses; None
    when the step can go on."""
    made = sorted({e["provider"] for e in previous.values() if e.get("provider", "stub") != "stub"})
    if os.environ.get("REELFORGE_IMAGES", "").strip() or not made:
        return None
    kept = {}
    for shot in script_mod.shots(script):
        entry = previous.get(shot["id"], {})
        if (entry.get("provider") in made and entry.get("prompt") == prompt_of(script, shot)
                and reel.path(entry["file"]).exists()):
            kept[shot["id"]] = entry
    if not redo and len(kept) == len(script_mod.shots(script)):
        log.info("images were made with %s and no provider is asked: kept", ", ".join(made))
        return kept
    raise ReelError(f"images: this reel's pictures were made with {', '.join(made)} and no provider is asked: ask for that "
                    "provider again (provider option or REELFORGE_IMAGES), or for stub to replace them with placeholders")


def _own_keys(previous: dict, key_of) -> dict:
    """Manifests written before shots sharing a prompt had keys of their own hold one key for several pictures: the next
    pictures of a key are given the keys of the second, third... picture of the prompt, so that each one is found again."""
    first: dict[str, str] = {}                          # key -> file of the first shot that has it
    taken = {entry["key"] for entry in previous.values()}
    owned = {}
    for shot_id, entry in sorted(previous.items()):
        prompt, key = entry.get("prompt"), entry["key"]
        if first.setdefault(key, entry["file"]) != entry["file"] and key == key_of(prompt, 1):
            n = 2
            while key_of(prompt, n) in taken:
                n += 1
            entry = {**entry, "key": key_of(prompt, n)}
            taken.add(entry["key"])
        owned[shot_id] = entry
    return owned


def _keys_by_shot(previous: dict, prompts: dict[str, str], key_of) -> dict[str, str]:
    """Cache key of each shot, when shots share a prompt: the first of a prompt has the key of that prompt, the next ones have
    the keys of its second, third... picture. The old and the new list of prompts are aligned as a diff does it, so the pictures
    stay in the order of their shots when others are inserted or removed around them. ``prompts``: prompt of each shot id."""
    held = []                                          # (shot id, prompt, key) of the pictures of this provider and size
    for shot_id, entry in sorted(previous.items()):
        prompt, key = entry.get("prompt"), entry["key"]
        if any(key == key_of(prompt, n) for n in range(1, len(previous) + 1)):
            held.append((shot_id, prompt, key))
    order = list(prompts)
    matcher = SequenceMatcher(None, [prompt for _, prompt, _ in held], [prompts[s] for s in order], autojunk=False)
    keys: dict[str, str] = {}
    for a, b, size in matcher.get_matching_blocks():
        for n in range(size):
            if held[a + n][2] not in keys.values():
                keys[order[b + n]] = held[a + n][2]
    for shot_id, prompt, key in held:                  # outside the aligned runs, a picture already in place stays there
        if shot_id not in keys and prompts.get(shot_id) == prompt and key not in keys.values():
            keys[shot_id] = key
    for shot_id in order:                              # then the pictures left over, else a new one
        if shot_id not in keys:
            prompt = prompts[shot_id]
            free = [key for _, p, key in held if p == prompt and key not in keys.values()]
            n = 1
            while not free and key_of(prompt, n) in keys.values():
                n += 1
            keys[shot_id] = free[0] if free else key_of(prompt, n)
    return keys


def run(reel: Reel, force: bool = False, provider: str | None = None) -> dict[str, Any]:
    script = script_mod.load_validated(reel)
    geo = geometry(reel)
    width, height = geo["width"], geo["height"]
    manifest_path = reel.path("images", "manifest.json")
    previous = read_json(manifest_path, {}) if manifest_path.exists() else {}
    asked = provider or os.environ.get("REELFORGE_IMAGES", "").strip()
    if not asked and previous and all(e.get("provider") == "files" for e in previous.values()):
        provider = "files"                             # free, and it sees the pictures replaced in images-in/
    name = config.image_provider(provider)
    prov = get_provider(name, reel)
    if not provider and (kept := paid_images(reel, script, previous, redo=force)):
        if kept != previous:
            write_json(manifest_path, kept)
        return kept
    manifest = {}
    flat = script_mod.shots(script)
    todo, wanted = [], []
    for shot in flat:
        prompt = prompt_of(script, shot)
        try:
            extra = prov.content_key(shot["id"]) if isinstance(prov, FileImages) else ""
        except ImageError as exc:
            raise ReelError(f"images: {exc}") from exc
        wanted.append((shot, prompt, extra))

    def key_for(prompt: str, extra: str) -> str:
        return hashlib.sha256(f"{prov.fingerprint()}|{width}x{height}|{prompt}|{extra}".encode()).hexdigest()

    def key_of(prompt: str, n: int) -> str:                 # the n-th picture of one prompt
        return key_for(prompt, f"#{n}" if n > 1 else "")

    keys = {}
    if not isinstance(prov, FileImages):                    # ``files`` pictures belong to their shot
        previous = _own_keys(previous, key_of)
        keys = _keys_by_shot(previous, {shot["id"]: prompt for shot, prompt, _ in wanted}, key_of)
    by_key = {entry["key"]: entry for entry in previous.values()}
    for shot, prompt, extra in wanted:
        key = keys.get(shot["id"]) or key_for(prompt, extra)
        entry = previous.get(shot["id"], {}) if isinstance(prov, FileImages) else by_key.get(key, {})
        if not force and entry.get("key") == key and reel.path(entry["file"]).exists():
            manifest[shot["id"]] = entry
            continue
        file = reel.path("images", f"{shot['id'] if isinstance(prov, FileImages) else key[:20]}.png")
        if not force and not isinstance(prov, FileImages) and file.exists():        # made earlier, for a script or provider now back
            manifest[shot["id"]] = {"key": key, "file": f"images/{file.name}", "provider": prov.name, "prompt": prompt,
                                    "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}
            continue
        todo.append((shot, prompt, key, file))
    estimate = len(todo) * float(prov.cost_usd)
    budget = config.images_budget()
    spent = reel.ledger.total("images")
    if budget is not None and spent + estimate > budget + 1e-9:
        raise BudgetExceeded(f"images: {len(todo)} image(s) would cost about {estimate:.2f} USD, {spent:.2f} USD already spent, "
                             f"cap {budget:.2f} USD (REELFORGE_IMAGES_BUDGET)")
    if todo:
        log.info("images: %d of %d to generate with %s (about %.2f USD)", len(todo), len(flat), prov.name, estimate)
    for shot, prompt, key, file in todo:
        partial = file if isinstance(prov, FileImages) else partial_path(file)          # ``files`` does it itself
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            details = prov.generate(prompt, partial, width=width, height=height, seed=seed_of(shot["id"], prompt)) or {}
            if not partial.is_file():
                raise ReelError(f"images: the provider wrote nothing for {shot['id']}")
            partial.replace(file)                      # under its final name, a picture is always complete
        except ImageError as exc:
            raise ReelError(f"images: {exc}") from exc
        except media.MediaError as exc:
            raise ReelError(f"images: {shot['id']}: {str(exc)[:300]}") from exc
        finally:
            if partial != file:
                partial.unlink(missing_ok=True)
        manifest[shot["id"]] = {"key": key, "file": f"images/{file.name}", "provider": prov.name, "prompt": prompt,
                                "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}      # a new picture changes the manifest
        write_json(manifest_path, {**previous, **manifest})            # a crash never loses a paid image
        reel.ledger.add(step="images", type_="images", cost_usd=float(prov.cost_usd), shot=shot["id"], provider=prov.name,
                        **{k: v for k, v in details.items() if isinstance(v, (str, int, float, bool))})
    manifest = {s["id"]: manifest[s["id"]] for s in flat}
    write_json(manifest_path, manifest)
    reel.update_state(images={"provider": prov.name, "count": len(flat), "generated": len(todo),
                              "cost_usd": round(estimate, 4)})
    return manifest
