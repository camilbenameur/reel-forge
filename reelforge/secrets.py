"""Secret and setting loading, without ever showing a value.

Order (the first source that defines a variable wins; the process environment always comes first):

1. the process environment;
2. the repository ``.env`` file (git-ignored), passed explicitly by the caller;
3. the shared user file ``~/.config/reelforge/secrets.env`` (mode 600), or the file named by ``REELFORGE_SECRETS``.

Nothing is loaded at import time: the CLI calls ``load(".env")`` once at startup.

Files written on Windows (CRLF line ends, BOM) are read correctly: a stray carriage return left in a key used to end up
in the HTTP header and made the HTTP library print the key in its error message.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
_SENSITIVE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD)", re.I)


def config_dir() -> Path:
    """``$XDG_CONFIG_HOME/reelforge`` (default ``~/.config/reelforge``), evaluated at call time."""
    base = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(base).expanduser() / "reelforge"


def shared_file() -> Path:
    """The shared secrets file: ``REELFORGE_SECRETS`` if set, else ``<config dir>/secrets.env``."""
    override = os.environ.get("REELFORGE_SECRETS")
    return Path(override).expanduser() if override else config_dir() / "secrets.env"


def read_env_file(path: Path | str) -> dict[str, str]:
    """NAME=value pairs of a .env file: comments and blank lines ignored, quotes removed, CR and BOM stripped."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return {}
    text = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    out: dict[str, str] = {}
    for line in text.split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            continue
        name, value = m.group(1), m.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:                          # trailing comment outside quotes
            value = value.split(" #", 1)[0].rstrip()
        out[name] = value
    return out


def load(*files: Path | str, shared: bool = True, environ: dict[str, str] | None = None) -> list[str]:
    """Complete the environment from the given files, then the shared file.

    Returns the NAMES that were added (never the values). An empty value never overrides anything."""
    env = os.environ if environ is None else environ
    sources = [Path(f) for f in files]
    if shared:
        sources.append(shared_file())
    added: list[str] = []
    for path in sources:
        for name, value in read_env_file(path).items():
            if value and not env.get(name):
                env[name] = value
                added.append(name)
    return added


def mask(value: str | None) -> str:
    """'rpa_...(66)': enough to recognise a key in a diagnostic, never enough to reuse it."""
    if not value:
        return "(absent)"
    return f"{value[:4]}...({len(value)})"


def is_sensitive(name: str) -> bool:
    return bool(_SENSITIVE.search(name))


def child_env() -> dict[str, str]:
    """Process environment without the sensitive variables, for a child process that needs no secret (node, npm packages)."""
    return {name: value for name, value in os.environ.items() if not is_sensitive(name)}


def redact(text: str, environ: dict[str, str] | None = None) -> str:
    """Replace, in a text (error message, log line), every value of a sensitive variable by its masked form.

    The value without its surrounding whitespace is replaced too: an error message shows a trailing carriage return escaped,
    so the raw value is not found in it. The same goes for a line break inside the value, hence its escaped forms: as text and, as
    the HTTP library shows a header, as latin-1 bytes (they differ for an accented character)."""
    env = os.environ if environ is None else environ
    for name, value in env.items():
        if not is_sensitive(name):
            continue
        stripped = value.strip()
        for secret in (value, stripped, repr(stripped)[1:-1], repr(stripped.encode("latin-1", "replace"))[2:-1]):
            if len(secret) >= 8:
                text = text.replace(secret, mask(secret))
    return text
