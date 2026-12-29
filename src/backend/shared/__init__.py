"""
title: Backend shared
layer: backend
public_api: yes
summary: Domain-meaningful types/models shared across backend features, including the project's identity read from the manifest; more than 100 nested JSON containers or an unusable identity shape raises IdentityUnreadable naming the repair.
"""

from __future__ import annotations

import json
import os

from backend.util import JsonTooDeep, check_json_depth

__all__ = ["display_title", "project_identity", "IdentityUnreadable"]


class IdentityUnreadable(ValueError):
    """The manifest cannot supply an identity; the message names its repair."""


_MANIFEST = ("config", "project.json")
# What reading an absent or malformed manifest raises.
_UNREADABLE = (OSError, ValueError)


def display_title(name: str) -> str:
    """Turn a project slug into a human display title.

    ``"acme_widgets" -> "Acme Widgets"``. This is deliberately the SAME derivation
    copier's computed ``project_title`` answer uses, so a project generated as
    "Acme Widgets" and one renamed to ``acme_widgets`` later present identically.
    Kept pure (no disk) so it is unit-testable and so callers decide where the
    name comes from.
    """
    return name.replace("_", " ").replace("-", " ").title()


def project_identity(root: str) -> tuple[str, str]:
    """Return ``(name, title)`` for the project rooted at *root*.

    Read from ``config/project.json`` — the manifest the project is already
    required to keep true (CONVENTIONS §15, enforced by ``check_H``) — rather than
    baked in at generation from a copier answer. An answer is frozen the moment
    the project is created and silently wrong the first time it is renamed; the
    manifest is the one place a rename is obliged to touch.

    A project with no manifest, no name in it or an empty one is unnamed: it gets
    the root directory's own name, which is real information, and never a hardcoded
    literal. Any other fault, an unreadable or malformed manifest or a name that is
    no string, raises IdentityUnreadable naming the file and repair.
    """
    root = os.path.abspath(root)
    try:
        with open(os.path.join(root, *_MANIFEST), encoding="utf-8") as fh:
            data = json.load(fh)
        check_json_depth(data)
    except (RecursionError, JsonTooDeep) as exc:
        raise IdentityUnreadable(
            "config/project.json is nested too deeply; repair the manifest"
        ) from exc
    except FileNotFoundError:  # noqa: DROP001 -- a project with no manifest is unnamed, as documented
        data = {}
    except _UNREADABLE as exc:
        raise IdentityUnreadable(
            "config/project.json cannot be read as JSON (%s); repair the manifest"
            % type(exc).__name__
        ) from exc
    if not isinstance(data, dict):
        raise IdentityUnreadable(
            "config/project.json must be an object; repair the manifest"
        )
    name = data.get("name", "")
    if not isinstance(name, str):
        raise IdentityUnreadable(
            "config/project.json name must be a string; repair the manifest"
        )
    if not name:
        name = os.path.basename(root)
    return name, display_title(name)
