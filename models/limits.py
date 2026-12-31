"""
title: Model call limits
layer: backend
public_api: no
summary: Reads how long one model call may take and how large its reply may be, from config/project.json `models.timeout_seconds` and `models.max_reply_bytes`. The adapters enforce both.

The time counts from the start of the call, name lookup included. An adapter that
calls out and has no entry is refused, naming the entry to add, so a call is never
left unbounded by an omission.

Both are read from the config/project.json of the root a caller names or sets with
`using_root`, else of this project.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from scripts import config_loader

__all__ = ["max_reply_bytes", "timeout_seconds", "using_root"]

_TIMEOUTS = ("models", "timeout_seconds")
_REPLY_CAP = ("models", "max_reply_bytes")
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT: ContextVar[str | None] = ContextVar("model_limits_root", default=None)


@contextmanager
def using_root(root: str) -> Iterator[None]:
    """Use *root* for implicit model limits until this scope ends.

    Explicit roots still win. The scope restores its caller's root even when
    construction or a model call fails, and stays local to the current context.
    """
    token = _ROOT.set(root)
    try:
        yield
    finally:
        _ROOT.reset(token)


def _resolved(path: tuple, root: str | None) -> object:
    if root is None:
        root = _ROOT.get()
    loaded = config_loader.read(_REPO if root is None else root)
    values = config_loader.resolve(
        loaded, config_loader.rows(path), config_loader.CONFIG_FILE
    )
    return values[path]


def timeout_seconds(adapter: str, root: str | None = None) -> float:
    """The seconds one call of *adapter* may take, counted from its start,
    from *root*'s config (the active scope or this checkout when None)."""
    table = _resolved(_TIMEOUTS, root)
    assert isinstance(table, dict)  # the KEYS row's type is object
    if adapter not in table:
        line = (
            "%s: models.timeout_seconds has no entry for %r, so its calls would "
            'have no time limit; add "%s": <seconds>'
            % (config_loader.CONFIG_FILE, adapter, adapter)
        )
        # The loader's contract for a ConfigError: its lines are on stderr.
        sys.stderr.write(line + "\n")
        raise config_loader.NotSet(
            config_loader.CONFIG_FILE, [line], [_TIMEOUTS + (adapter,)]
        )
    return float(table[adapter])


def max_reply_bytes(root: str | None = None) -> int:
    """The bytes one model reply may hold, from *root*'s config (the active
    scope or this checkout when None)."""
    cap = _resolved(_REPLY_CAP, root)
    assert isinstance(cap, int)  # the KEYS row's type is int
    return cap
