"""Long-form images: one still per shot, from a pluggable provider.

Providers (``REELFORGE_IMAGES`` or ``--provider``, else the one the reel already used):

- ``stub``: deterministic placeholder gradients, free, offline. For tests and for judging pacing before spending anything.
- ``files``: images you provide, in ``<reel>/images-in/<shot id>.(png|jpg|webp)`` (for example ``shot-001.png``); each one is
  scaled and cropped to the video size.
- ``package.module:Class``: your own backend (an image model on a GPU, an API, a stock library). The class is built with the
  reel (``Class(reel)``) and implements the ``ImageProvider`` protocol below. This repository ships no paid image backend.

Money: a provider declares ``cost_usd`` per image. Before generating, the step refuses to start when the images still missing
would take the reel above ``REELFORGE_IMAGES_BUDGET`` (default 2 USD); every generated image is written to the reel's cost
ledger. Images are cached by provider fingerprint, prompt and size, so a second run only generates what changed.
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
from ..reel import Reel, ReelError, read_json, write_bytes_atomic, write_json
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
        media.run([media.find_binary("ffmpeg"), "-y", "-v", "error", "-i", str(source), "-vf",
                   f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}", "-frames:v", "1",
                   str(out_png)])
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


def _follow_moved_shots(reel: Reel, manifest: dict[str, Any], manifest_path: Path, wanted: dict[str, dict[str, Any]]) -> None:
    """Shot ids are positions: inserting or removing a shot renames the following ones. Their images are renamed with them
    instead of being paid again. ``wanted``: manifest entry expected for each current shot id.

    Two shots may share a prompt, so a key: the old and the new list of keys are aligned as a diff does it, so the pictures
    stay in the order of their shots when others are inserted or removed around them.

    Each picture is first set aside under the name of its key: after a move that stopped halfway (file held open, full
    disk, crash), the next run finds it there."""
    held = [(shot_id, entry["key"]) for shot_id, entry in sorted(manifest.items()) if reel.exists("images", f"{shot_id}.png")]
    order = list(wanted)
    matcher = SequenceMatcher(None, [key for _, key in held], [wanted[s]["key"] for s in order], autojunk=False)
    blocks = matcher.get_matching_blocks()
    source_of = {order[b + n]: held[a + n][0] for a, b, size in blocks for n in range(size)}
    taken = set(source_of.values())
    for shot_id in order:                              # outside the aligned runs, a picture already in place stays there
        if shot_id not in source_of and shot_id not in taken and (shot_id, wanted[shot_id]["key"]) in held:
            source_of[shot_id] = shot_id
            taken.add(shot_id)
    orphans: dict[str, list[Path]] = {}                # key -> pictures free to move
    for parked in sorted(reel.path("images").glob("*.moving")):
        orphans.setdefault(parked.name.split(".")[0], []).append(parked)
    for shot_id, key in held:
        if shot_id not in taken:
            orphans.setdefault(key, []).append(reel.path("images", f"{shot_id}.png"))
    moves = {new: reel.path("images", f"{old}.png") for new, old in source_of.items() if new != old}
    for shot_id in order:
        if shot_id not in source_of and orphans.get(wanted[shot_id]["key"]):
            moves[shot_id] = orphans[wanted[shot_id]["key"]].pop(0)
    if not moves:
        return
    parked_as = {new: source if source.suffix == ".moving"
                 else reel.path("images", f"{wanted[new]['key']}.{os.urandom(4).hex()}.moving")
                 for new, source in moves.items()}
    try:
        for new, source in moves.items():              # all set aside first: a new place may still hold a picture to move
            if source != parked_as[new]:
                os.replace(source, parked_as[new])
        for shot_id in {*moves, *(source.stem for source in moves.values() if source.suffix == ".png")}:
            manifest.pop(shot_id, None)
        write_json(manifest_path, manifest)            # no entry is ever left pointing at another shot's picture
        for new, parked in parked_as.items():
            os.replace(parked, reel.path("images", f"{new}.png"))
            manifest[new] = wanted[new]
            write_json(manifest_path, manifest)
    except OSError as exc:
        raise ReelError(f"images: a picture could not be moved to its new shot ({exc}). It is kept: run the step again") from exc


def run(reel: Reel, force: bool = False, provider: str | None = None) -> dict[str, Any]:
    script = script_mod.load_validated(reel)
    geo = geometry(reel)
    width, height = geo["width"], geo["height"]
    name = config.image_provider(provider, reel.recorded_provider("images"))
    prov = get_provider(name, reel)
    manifest_path = reel.path("images", "manifest.json")
    manifest = read_json(manifest_path, {}) if manifest_path.exists() and not force else {}
    flat = script_mod.shots(script)
    wanted = []
    for shot in flat:
        prompt = prompt_of(script, shot)
        try:
            extra = prov.content_key(shot["id"]) if isinstance(prov, FileImages) else ""
        except ImageError as exc:
            raise ReelError(f"images: {exc}") from exc
        key = hashlib.sha256(f"{prov.fingerprint()}|{width}x{height}|{prompt}|{extra}".encode()).hexdigest()
        wanted.append((shot, prompt, key, reel.path("images", f"{shot['id']}.png")))

    def entry_of(shot_id: str, prompt: str, key: str) -> dict[str, str]:
        return {"key": key, "file": f"images/{shot_id}.png", "provider": prov.name, "prompt": prompt}

    if not force:
        _follow_moved_shots(reel, manifest, manifest_path,
                            {shot["id"]: entry_of(shot["id"], prompt, key) for shot, prompt, key, _ in wanted})
    todo = [w for w in wanted if manifest.get(w[0]["id"], {}).get("key") != w[2] or not w[3].exists()]
    estimate = len(todo) * float(prov.cost_usd)
    budget = config.images_budget()
    spent = reel.ledger.total("images")
    if budget is not None and spent + estimate > budget + 1e-9:
        raise BudgetExceeded(f"images: {len(todo)} image(s) would cost about {estimate:.2f} USD, {spent:.2f} USD already spent, "
                             f"cap {budget:.2f} USD (REELFORGE_IMAGES_BUDGET)")
    if todo:
        log.info("images: %d of %d to generate with %s (about %.2f USD)", len(todo), len(flat), prov.name, estimate)
        reel.record_provider("images", name)
    for shot, prompt, key, file in todo:
        try:
            details = prov.generate(prompt, file, width=width, height=height, seed=seed_of(shot["id"], prompt)) or {}
        except ImageError as exc:
            raise ReelError(f"images: {exc}") from exc
        except media.MediaError as exc:
            raise ReelError(f"images: {shot['id']}: {str(exc)[:300]}") from exc
        if not file.is_file():
            raise ReelError(f"images: the provider wrote nothing for {shot['id']}")
        manifest[shot["id"]] = entry_of(shot["id"], prompt, key)
        write_json(manifest_path, manifest)            # a crash never loses a paid image
        reel.ledger.add(step="images", type_="images", cost_usd=float(prov.cost_usd), shot=shot["id"], provider=prov.name,
                        **{k: v for k, v in details.items() if isinstance(v, (str, int, float, bool))})
    manifest = {s["id"]: manifest[s["id"]] for s in flat}
    write_json(manifest_path, manifest)
    reel.update_state(images={"provider": prov.name, "choice": name, "count": len(flat), "generated": len(todo),
                              "cost_usd": round(estimate, 4)})
    return manifest
