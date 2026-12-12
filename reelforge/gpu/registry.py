"""Registry of GPU providers, chosen by configuration.

``REELFORGE_GPU_PROVIDER`` names the provider. Built-in providers are imported lazily, so a provider's
dependencies are only needed when it is selected. To add one, see "Adding a provider" in docs/architecture.md.
"""

from __future__ import annotations

import importlib
import os
from typing import Any

from .base import GPUError, GPUProvider

ENV_VAR = "REELFORGE_GPU_PROVIDER"
DEFAULT = "runpod"
# name -> "module:Class" (imported on first use) or the class itself
_PROVIDERS: dict[str, Any] = {"runpod": "reelforge.gpu.providers.runpod:RunPodProvider"}


def register(name: str, provider: Any) -> None:
    """Make `provider` (a class, or a "module:Class" string) selectable with ``REELFORGE_GPU_PROVIDER=<name>``."""
    _PROVIDERS[name.strip().lower()] = provider


def names() -> list[str]:
    return sorted(_PROVIDERS)


def provider_name(name: str | None = None) -> str:
    return (name or os.environ.get(ENV_VAR) or DEFAULT).strip().lower()


def provider_class(name: str | None = None) -> Any:
    """The class of the selected provider; ``GPUError`` (fixable) if the name is unknown."""
    chosen = provider_name(name)
    target = _PROVIDERS.get(chosen)
    if target is None:
        raise GPUError(f"unknown GPU provider {chosen!r} ({ENV_VAR}): available: {', '.join(names())}", fixable=True)
    if isinstance(target, str):
        module, _, attr = target.partition(":")
        target = getattr(importlib.import_module(module), attr)
        _PROVIDERS[chosen] = target
    return target


def create(name: str | None = None, **kwargs: Any) -> GPUProvider:
    """An instance of the selected provider; `kwargs` go to its constructor (``journal=...`` and so on)."""
    return provider_class(name)(**kwargs)


def credentials_problem(name: str | None = None) -> str | None:
    """Why the selected provider cannot be used yet (missing credentials), or None. No network call."""
    return provider_class(name).credentials_problem()


def env_prefixes() -> tuple[str, ...]:
    """Environment variable prefixes owned by the providers (the test fixtures clear them)."""
    prefixes: list[str] = []
    for chosen in names():
        prefixes += list(getattr(provider_class(chosen), "ENV_PREFIXES", ()))
    return tuple(prefixes)
