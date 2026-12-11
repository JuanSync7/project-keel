"""
title: optional_import — an absent optional dependency told apart from the project's own import failure
kind: script
layer: n/a
summary: environment_gap(exc, declared, root) returns a sentence naming what the host lacks when exc is a ModuleNotFoundError whose `name` is one of the declared optional modules, or a SyntaxError under an interpreter older than config/project.json layers.backend.python's floor, and None for every other exception, so a caller that gets None reports a failure; failure_site(exc, root) names the file and line the exception was raised in. The decision reads the exception's attributes and never its message text; an ImportError that is not a ModuleNotFoundError, or whose name is not declared, is the project's own failure, and a floor that cannot be read leaves a SyntaxError a failure. It ends no process and reads one config file. Stdlib and config_loader only, 3.6-safe, because the pre-commit schema hook runs it under the host's python3. It is not a reporter (the caller writes the line through exit_codes.report) and not for a dependency whose absence is itself an error (that caller reports it).
effect: read-only
"""

import os
import sys
import traceback

import config_loader

__all__ = ["environment_gap", "failure_site"]

_FLOOR_OPERATORS = (">=", "~=", "==")


def _interpreter():
    """The running interpreter's (major, minor); a seam the tests replace."""
    return sys.version_info[0], sys.version_info[1]


def _declared_floor(root):
    """(major, minor) from config/project.json layers.backend.python's first
    clause, or None when the file, the key or a readable version is absent."""
    try:
        config = config_loader.read(root)
    except config_loader.ConfigError:
        return None
    layers = config.get("layers")
    backend = layers.get("backend") if isinstance(layers, dict) else None
    spec = backend.get("python") if isinstance(backend, dict) else None
    if not isinstance(spec, str):
        return None
    version = spec.split(",")[0].strip()
    for operator in _FLOOR_OPERATORS:
        if version.startswith(operator):
            version = version[len(operator) :].strip()
            break
    parts = version.split(".")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]), int(parts[1])
    return None


def environment_gap(exc, declared, root):
    """A sentence naming what this host lacks when *exc* says only that, else
    None, and None means the project's own code failed.

    *declared* is the module names the caller treats as optional. A
    ModuleNotFoundError whose `name` is exactly one of them is the module
    missing from the host; the same name on a plain ImportError (the module is
    there but lacks a symbol) is a broken installation, and a name below or
    beside a declared one is the project's own import graph. A SyntaxError is
    the host's only when the interpreter is older than the floor *root*'s
    config/project.json declares.
    """
    if isinstance(exc, ModuleNotFoundError):
        if exc.name is not None and exc.name in declared:
            return "the optional module %s is not installed" % exc.name
        return None
    if isinstance(exc, SyntaxError):
        floor = _declared_floor(root)
        running = _interpreter()
        if floor is not None and running < floor:
            return "Python %d.%d is older than the %d.%d the project declares" % (
                running + floor
            )
    return None


def failure_site(exc, root):
    """The file and line *exc* was raised in, as `path:line` (the path relative
    to *root* when it lies below it), or a stated unknown."""
    path, line = None, None
    if isinstance(exc, SyntaxError):
        path, line = exc.filename, exc.lineno
    else:
        for frame in traceback.extract_tb(exc.__traceback__):
            if not frame.filename.startswith("<"):
                path, line = frame.filename, frame.lineno
    if not path:
        return "a file that could not be determined"
    real_root = os.path.realpath(root)
    real_path = os.path.realpath(path)
    if real_path.startswith(real_root + os.sep):
        path = os.path.relpath(real_path, real_root)
    return "%s:%s" % (path, line)
