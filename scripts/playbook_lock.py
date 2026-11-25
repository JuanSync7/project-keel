"""
title: Read the paths a playbook lock records
kind: script
layer: n/a
summary: The one reader of the playbook lock file for every gate and job that must leave a recorded copy alone, and of the `playbook_copies` block of config/project.json. It reads no vault and ends no process; stdlib-only and 3.6-safe because copier runs the document jobs under its own interpreter in a generated project, which scripts/playbook_copies.py cannot do.
effect: read-only
"""

# 3.6-safe and stdlib-only on purpose: scripts/jobs/restamp_docs.py and
# scripts/jobs/stamp_docs.py import this module and copier runs them under its
# own interpreter, where the host python3 may be 3.6.
import json
import os
from typing import Any, Dict, FrozenSet, Tuple

import config_loader

__all__ = ["LOCK_SCHEMA", "LockUnreadable", "configured", "recorded_paths"]

# The shape scripts/playbook_copies.py writes: {schema, playbooks: {id: {digest,
# files: {root-relative path: sha256}}}}.
LOCK_SCHEMA = "keel-playbook-copies/1"
_BLOCK = "playbook_copies"
_KEYS = (
    (_BLOCK, "copies_dir"),
    (_BLOCK, "lock"),
    (_BLOCK, "pins"),
)


class LockUnreadable(Exception):
    """The lock cannot be read, parsed or trusted; the message says why."""


def configured(root: str) -> Tuple[str, str, Dict[str, Any]]:
    """The copies directory, the lock path and the pins of *root*'s
    `playbook_copies` block, through scripts/config_loader.py. Raises
    config_loader.ConfigError for a manifest or value it refuses."""
    values = config_loader.resolve(
        config_loader.read(root),
        config_loader.rows(*_KEYS),
        config_loader.CONFIG_FILE,
    )
    return values[_KEYS[0]], values[_KEYS[1]], values[_KEYS[2]]


def _inside(path: object, copies_dir: str) -> bool:
    # The prefix is the whole rule: a recorded path is skipped by a gate, so a
    # stray entry must never name a file outside the copies directory.
    if not isinstance(path, str) or "\\" in path:
        return False
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    return path.startswith(copies_dir.rstrip("/") + "/")


def recorded_paths(root: str) -> FrozenSet[str]:
    """The root-relative paths the configured lock records, as a set; empty
    when the lock file does not exist. Raises LockUnreadable for a lock that is
    a link, is not a file, cannot be parsed, has another schema or shape, or
    records a path outside the configured copies directory, and
    config_loader.ConfigError for a config it refuses."""
    copies_dir, lock, _pins = configured(root)
    full = os.path.join(root, lock)
    if os.path.islink(full):
        raise LockUnreadable("%s is a link; the lock must be a plain file" % lock)
    if not os.path.lexists(full):
        return frozenset()
    try:
        with open(full, "rb") as fh:
            value = json.loads(fh.read().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise LockUnreadable("%s cannot be read as JSON (%s)" % (lock, exc)) from exc
    rows = value.get("playbooks") if isinstance(value, dict) else None
    if not isinstance(value, dict) or value.get("schema") != LOCK_SCHEMA:
        raise LockUnreadable("%s is not a %s lock" % (lock, LOCK_SCHEMA))
    if not isinstance(rows, dict):
        raise LockUnreadable("%s has no playbooks table" % lock)
    found = set()
    for name, row in rows.items():
        files = row.get("files") if isinstance(row, dict) else None
        if not isinstance(files, dict):
            raise LockUnreadable("%s: playbook %r has no files table" % (lock, name))
        for path in files:
            if not _inside(path, copies_dir):
                raise LockUnreadable(
                    "%s records %r, which is outside the copies directory %s"
                    % (lock, path, copies_dir)
                )
            found.add(path)
    return frozenset(found)
