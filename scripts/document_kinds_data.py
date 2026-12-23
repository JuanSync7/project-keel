"""
title: Document kind homes and lifecycle vocabularies
kind: script
layer: n/a
summary: The one registry of shipped document kinds, their allowed folders, statuses and defence-record obligation. Homes include descendants; a dot means root files only and ** means every folder. Data only, stdlib-only and 3.6-safe; imports only typing, reads and writes nothing. Projects add rows through config/project.json document_kinds.extra, never by rebinding these rows.
effect: read-only
"""

from typing import Any, Dict

__all__ = ["DOCUMENT_KINDS"]

_GENERAL = ("draft", "stable", "deprecated", "template")

DOCUMENT_KINDS: Dict[str, Dict[str, Any]] = {
    "readme": {"homes": ("**",), "statuses": _GENERAL, "defence_record": False},
    "rules": {"homes": ("**",), "statuses": _GENERAL, "defence_record": False},
    "package": {
        "homes": ("src", "runtimes"),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "module": {
        "homes": ("src", "runtimes"),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "tests": {"homes": ("tests",), "statuses": _GENERAL, "defence_record": False},
    "test-doc": {
        "homes": ("test-docs",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    # Every folder: a directory a project declares in structure.extra_toplevel
    # needs a kind for a plain document without a config row for it.
    "doc": {
        "homes": ("**",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "spec": {
        "homes": ("docs/specs",),
        "statuses": _GENERAL,
        "defence_record": True,
    },
    "design": {
        "homes": ("docs/design",),
        "statuses": _GENERAL,
        "defence_record": True,
    },
    "adr": {
        "homes": ("docs/adr",),
        "statuses": ("proposed", "accepted", "superseded"),
        "defence_record": False,
    },
    "config": {
        "homes": ("config", ".claude"),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "script": {"homes": ("scripts",), "statuses": _GENERAL, "defence_record": False},
    "agent": {"homes": ("agents",), "statuses": _GENERAL, "defence_record": False},
    "mcp": {"homes": ("mcp",), "statuses": _GENERAL, "defence_record": False},
    "api": {"homes": ("api",), "statuses": _GENERAL, "defence_record": False},
    "wiki": {"homes": ("wiki",), "statuses": _GENERAL, "defence_record": False},
    "demo": {"homes": ("demo",), "statuses": _GENERAL, "defence_record": False},
    "model": {"homes": ("models",), "statuses": _GENERAL, "defence_record": False},
    "eval": {"homes": ("evals",), "statuses": _GENERAL, "defence_record": False},
    "container": {
        "homes": ("containers",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "ops": {"homes": ("ops",), "statuses": _GENERAL, "defence_record": False},
    "tool": {
        "homes": ("agents/tools",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
}
