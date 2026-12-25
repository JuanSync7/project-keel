"""
title: Model registry
layer: backend
public_api: yes
summary: name -> backend, plus the default. choose_model is the one rule a name resolves by (absent or empty is DEFAULT_MODEL, and the choice says it defaulted, so a caller can tell its user which model runs and why); get_model builds the chosen backend with config/project.json `models.options` for it (options.py), a caller's own argument winning, and binds its timeout and reply cap to an optional root during construction and each call. Add a provider here.
"""

from __future__ import annotations

import inspect
import os
from typing import NamedTuple

from .claude_code_headless import ClaudeCodeHeadless
from .contracts import ModelBackend
from .fake import FakeModel
from .limits import using_root
from .openai_compatible import OpenAICompatible
from .options import configured_options

__all__ = ["get_model", "list_models", "choose_model", "ModelChoice", "DEFAULT_MODEL"]

DEFAULT_MODEL = "claude-code-headless"

# name -> factory. To add a provider, write an adapter implementing
# ModelBackend and register it here; callers select it by name via get_model,
# never by importing a concrete class.
_REGISTRY = {
    "claude-code-headless": ClaudeCodeHeadless,  # shells out to the Claude Code CLI
    "openai-compatible": OpenAICompatible,  # any OpenAI-style HTTP endpoint
    "fake": FakeModel,  # deterministic, offline (tests/dev)
}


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
    accepted = {n: inspect.signature(f).parameters for n, f in _REGISTRY.items()}
    chosen = {**configured_options(key, accepted), **kwargs}
    if root is None:
        return _REGISTRY[key](**chosen)
    # Keep a relative root tied to the caller, even if a backend changes cwd.
    root = os.path.abspath(root)
    with using_root(root):
        backend = _REGISTRY[key](**chosen)
    return _RootedModel(backend, root)
