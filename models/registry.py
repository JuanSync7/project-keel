"""
title: Model registry
layer: backend
public_api: yes
summary: Maps a model name to the backend that runs it, and holds the default. Add a provider here.

`choose_model` says whether the default was used, so a caller can tell its user
which model runs and why. `get_model` applies config/project.json `models.options`;
a caller's own argument wins. Given a root, it takes the model's time limit and
reply cap from that root.
"""

from __future__ import annotations

import hashlib
import inspect
import os
import urllib.parse
from collections.abc import Mapping
from typing import NamedTuple

from scripts.child_env import canonical_host_entry

from .claude_code_headless import ClaudeCodeHeadless
from .contracts import ModelBackend
from .fake import FakeModel
from .limits import using_root
from .openai_compatible import OpenAICompatible
from .options import configured_options

__all__ = [
    "get_model",
    "list_models",
    "choose_model",
    "model_identity",
    "ModelChoice",
    "DEFAULT_MODEL",
]

DEFAULT_MODEL = "claude-code-headless"

# name -> factory. To add a provider, write an adapter implementing
# ModelBackend and register it here; callers select it by name via get_model,
# never by importing a concrete class.
_REGISTRY = {
    "claude-code-headless": ClaudeCodeHeadless,  # shells out to the Claude Code CLI
    "openai-compatible": OpenAICompatible,  # any OpenAI-style HTTP endpoint
    "fake": FakeModel,  # deterministic, offline (tests/dev)
}

_IDENTIFYING = ("model", "base_url")
_DEFAULT_PORT = {"http": ":80", "https": ":443"}


def list_models() -> list[str]:
    """Return the registered model names, sorted."""
    return sorted(_REGISTRY)


class ModelChoice(NamedTuple):
    """The model name a run resolves to, and whether no name was given so the
    registry default was taken."""

    name: str
    defaulted: bool


def choose_model(name: str | None = None) -> ModelChoice:
    """The model *name* resolves to: an absent or empty name is DEFAULT_MODEL
    and defaulted, any other name is itself. It does not check the name is
    registered; get_model does."""
    if name:
        return ModelChoice(name, defaulted=False)
    return ModelChoice(DEFAULT_MODEL, defaulted=True)


def _accepted() -> dict[str, Mapping[str, inspect.Parameter]]:
    """Every registered adapter's arguments, by adapter name."""
    return {n: inspect.signature(f).parameters for n, f in _REGISTRY.items()}


def _address(url: str) -> dict[str, str]:
    """*url*'s scheme, host and port, and a digest of the whole of it: the path a
    gateway issues can be a key, so no snapshot or message holds it."""
    whole, shown = url.rstrip("/"), "an address with no readable host"
    try:
        parts = urllib.parse.urlsplit(whole)
        host = canonical_host_entry(parts.netloc.rpartition("@")[2])
        host = host.removesuffix(_DEFAULT_PORT.get(parts.scheme, ""))
        whole = parts._replace(netloc=host).geturl()
        shown = "%s://%s" % (parts.scheme, host)
    except ValueError:  # noqa: DROP001 -- the adapter refuses the address itself
        pass
    digest = hashlib.sha256(whole.encode("utf-8", "backslashreplace")).hexdigest()
    return {"base_url": shown, "base_url_sha256": digest}


def model_identity(name: str | None = None) -> dict[str, str]:
    """Which model and endpoint a run on *name* calls now: the adapter's name, and
    the `model` and address get_model would build it with, where it takes them.
    Two runs on one adapter with another of either call another model."""
    key = choose_model(name).name
    accepted = _accepted()
    said = configured_options(key, accepted)
    taken = accepted.get(key, {})
    options = {o: said.get(o, taken[o].default) for o in _IDENTIFYING if o in taken}
    if "base_url" in options:
        options.update(_address(options["base_url"]))
    return {"adapter": key, **options}


class _RootedModel(ModelBackend):
    """A backend whose construction and calls share one checkout's limits."""

    def __init__(self, inner: ModelBackend, root: str) -> None:
        self.inner = inner
        self.name = inner.name
        self.root = root

    def run(self, prompt: str, **opts: object) -> str:
        with using_root(self.root):
            return self.inner.run(prompt, **opts)


def get_model(
    name: str | None = None, *, root: str | None = None, **kwargs
) -> ModelBackend:
    """Return a model backend by name (defaults to DEFAULT_MODEL), built with
    the config's `models.options` for it and then *kwargs*, which win one by
    one. A refused option is a config_loader.ConfigError.

    *root* binds its request timeout and reply cap during construction and
    every call; `models.options` is read from this checkout either way.
    """
    key = choose_model(name).name
    if key not in _REGISTRY:
        raise KeyError(f"unknown model {key!r}; have {list_models()}")
    chosen = {**configured_options(key, _accepted()), **kwargs}
    if root is None:
        return _REGISTRY[key](**chosen)
    # Keep a relative root tied to the caller, even if a backend changes cwd.
    root = os.path.abspath(root)
    with using_root(root):
        backend = _REGISTRY[key](**chosen)
    return _RootedModel(backend, root)
