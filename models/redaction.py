"""
title: Credential redaction at the adapter boundary
layer: backend
public_api: yes
summary: The one step that keeps a credential out of text an adapter returns or raises. `declared_secrets(adapter)` is the value of each environment variable config/project.json `models.credential_env` declares for the adapter, read through scripts/config_loader.py `env` and left out when unset or empty; `redact(text, secrets)` replaces every occurrence of each secret with `HIDDEN` (`<hidden>`), longest value first so one inside another leaves no remainder, and ignores an empty secret. An adapter applies it to every reply and every piece of far-side text before either leaves it (models/openai_compatible.py, models/claude_code_headless.py), because an endpoint or a CLI may echo the credential it was sent, and evals/_run.py applies the same step to the reply it scores and records. It cuts the values the adapter holds and no others, so a text that carries a credential in a form it was not given in (re-encoded, split across writes) is not caught; an error names far-side members by type and count, never by name. It reads the environment and writes nothing.
"""

from __future__ import annotations

from collections.abc import Iterable

from scripts import config_loader
from scripts.child_env import load_policy

__all__ = ["HIDDEN", "declared_secrets", "redact"]

# What stands where a credential's value was.
HIDDEN = "<hidden>"


def declared_secrets(adapter: str) -> tuple[str, ...]:
    """The values this process holds for the credential variables
    config/project.json `models.credential_env` declares for *adapter*: each
    read through scripts/config_loader.py `env`, none for an adapter that
    declares no variable, and no entry for one that is unset or empty."""
    names = load_policy().credentials.get(adapter, ())
    return tuple(v for v in (config_loader.env(n) for n in names) if v)


def redact(text: str, secrets: Iterable[str]) -> str:
    """*text* with every occurrence of each of *secrets* replaced by HIDDEN.
    Longest first, so a value that contains another leaves no remainder of
    itself; an empty secret is skipped, since it would match between every
    pair of characters."""
    for secret in sorted(secrets, key=len, reverse=True):
        if secret:
            text = text.replace(secret, HIDDEN)
    return text
