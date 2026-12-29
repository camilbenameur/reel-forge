"""Reuse of the paid takes and images of a long-form reel.

Shot ids are positional (``shot-001``...): inserting or removing a shot renumbers all the following ones. An entry of a cache or
manifest ({"key", "file", ...}, by shot id) is therefore found again by its content key, whatever the shot it was made for.
``file`` is relative to the folder of the reel.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

Entries = dict[str, dict[str, Any]]


def kept(entries: Entries, wanted: list[tuple[str, str]], folder: Path) -> Entries:
    """Entry of each wanted (shot id, key) that already exists: the shot's own one first, else one left by another shot. Each
    entry serves one shot. Shots that need a new take or image are absent."""
    usable = {i: e for i, e in entries.items() if e.get("file") and (folder / e["file"]).is_file()}
    out = {i: usable[i] for i, key in wanted if usable.get(i, {}).get("key") == key}
    spare: dict[str, list[dict[str, Any]]] = {}
    for i, e in usable.items():
        if i not in out:
            spare.setdefault(e["key"], []).append(e)
    for i, key in wanted:
        if i not in out and spare.get(key):
            out[i] = spare[key].pop(0)
    return out


def new_file(entries: Entries, shot_id: str, key_digest: str, folder: str, suffix: str) -> str:
    """Where to write a new take or image: ``<folder>/<shot id><suffix>``, or in a sub-folder when another shot now uses that
    file. The name is always the shot id: an image provider may read it (``files`` does)."""
    used = {e.get("file") for i, e in entries.items() if i != shot_id}
    name, n = f"{folder}/{shot_id}{suffix}", 1
    while name in used:
        n += 1
        name = f"{folder}/{key_digest[:8]}{'' if n == 2 else f'-{n}'}/{shot_id}{suffix}"
    return name
