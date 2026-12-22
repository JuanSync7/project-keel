"""
title: Checkpointer implementations
layer: backend
public_api: no
summary: In-memory and JSON-file Checkpointer backends for durable/ resumable runs; FileCheckpointer.where names the snapshot file a user removes to start a run afresh, and a key outside a-z0-9._- or over 128 characters is a ValueError saying what to pass, so two keys never share a file.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_runtime_durability.py
"""

from __future__ import annotations

import copy
import json
import os
import string
import uuid
from typing import Optional

from .contracts import MODEL_CALL, WRITES, Checkpointer, ResumeRefused

__all__ = ["MemoryCheckpointer", "FileCheckpointer"]

# A key is its file name, so it must be one a second key cannot also produce.
# Rewriting an unsafe character made "a b" and "a_b" one file; refusing it keeps
# every key's file its own, on every filesystem, with no path separator in it.
# Lower case only: "Job" and "job" are one file on a case-insensitive filesystem.
_SAFE = frozenset(string.ascii_lowercase + string.digits + "._-")
# A file name is at most 255 bytes on the common filesystems; the key plus the
# ".json" suffix and the ".tmp" an atomic save adds (9 bytes) must fit, with room
# left for a longer suffix, so an oversized key is refused here by name rather
# than failing later with an OS error.
MAX_KEY_LENGTH = 128


def save_step_done(checkpointer, key, step, state, trace, routing_error):
    """Save a finished result, or block replay of an unsaved gated effect.

    A read-only failure keeps the old snapshot. Save failures are chained to
    the routing error; process interrupts during either save propagate directly.
    """
    snapshot = {
        "cursor": step.name,
        "step_done": True,
        "state": state,
        "trace": trace,
    }
    try:
        checkpointer.save(key, snapshot)
    except Exception as save_error:
        if step.effect in (WRITES, MODEL_CALL):
            marker = {
                "cursor": step.name,
                "result_not_saved": True,
                "state": {},
                "trace": trace,
            }
            try:
                checkpointer.save(key, marker)
            except Exception as marker_error:
                marker_error.__cause__ = save_error
                raise routing_error from marker_error
        raise routing_error from save_error


def check_result_saved(snapshot, where):
    """Refuse an unsaved finished result before executing steps or predicates."""
    if snapshot.get("result_not_saved"):
        raise ResumeRefused(
            "step %r finished but its result could not be saved" % snapshot["cursor"],
            where,
            "inspect what the step wrote and then clear that run's checkpoint to start again",
        )


class MemoryCheckpointer(Checkpointer):
    """Process-local checkpointer: keeps snapshots in a dict (deep-copied).

    Good for tests and single-process pauses. Holds arbitrary Python state (no
    JSON constraint), but does not survive process exit -- use FileCheckpointer
    for crash recovery across processes.
    """

    def __init__(self):
        self._store = {}

    def save(self, key, snapshot):
        """Store a deep copy of ``snapshot`` so later state mutation can't bleed in."""
        self._store[key] = copy.deepcopy(snapshot)

    def load(self, key):
        """Return a deep copy of the snapshot under ``key`` (or None)."""
        snap = self._store.get(key)
        return copy.deepcopy(snap) if snap is not None else None

    def clear(self, key):
        """Drop the snapshot under ``key`` if present."""
        self._store.pop(key, None)


class FileCheckpointer(Checkpointer):
    """JSON-file checkpointer for cross-process crash recovery.

    Each ``key`` is a ``<key>.json`` file under a directory; a key holding a
    character outside ``a-z0-9._-``, an empty key or one longer than
    ``MAX_KEY_LENGTH`` characters raises ValueError, so no two keys can name one
    file, on a case-insensitive filesystem too. State must be
    JSON-serialisable (the price of surviving a process exit). Writes are atomic
    (temp file + rename) so a crash mid-write can't corrupt the snapshot.
    """

    def __init__(self, directory: str):
        self.directory = directory
        os.makedirs(directory, exist_ok=True)

    def _path(self, key):
        if (
            not isinstance(key, str)
            or not key
            or len(key) > MAX_KEY_LENGTH
            or not set(key) <= _SAFE
        ):
            suggestion = (
                "".join(c if c in _SAFE else "_" for c in str(key).lower())[
                    :MAX_KEY_LENGTH
                ]
                or "run"
            )
            raise ValueError(
                "checkpoint key %r is not a file name of its own: a key is "
                "1 to %d lower-case letters, digits, '.', '_' and '-' only "
                "(a-z0-9._-); pass a key such as %r" % (key, MAX_KEY_LENGTH, suggestion)
            )
        return os.path.join(self.directory, key + ".json")

    def where(self, key):
        """The snapshot file under ``key``, which a user removes to start afresh."""
        return self._path(key)

    def save(self, key, snapshot):
        """Atomically write ``snapshot`` as JSON (temp file + os.replace)."""
        path = self._path(key)
        tmp = path + ".%s.tmp" % uuid.uuid4().hex
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(snapshot, fh, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def load(self, key) -> Optional[dict]:
        """Return the JSON snapshot under ``key``, or None if absent."""
        path = self._path(key)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def clear(self, key):
        """Remove the snapshot file under ``key`` if present."""
        path = self._path(key)
        if os.path.exists(path):
            os.remove(path)
