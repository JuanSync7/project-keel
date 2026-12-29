"""
title: Scoped checkout imports
summary: project_imports puts the checkout's root, scripts/ and src/ on sys.path for one block, ahead of its other folders, and restores the path after; load_module executes a file under a unique name, restoring that module-cache entry on failure. Stdlib-only and Python 3.6-safe. Writes nothing.
"""

import importlib.util
import os
import sys
from contextlib import contextmanager
from types import ModuleType
from typing import Iterator

__all__ = ["project_imports", "load_module"]


def _is_inside(path: str, folder: str) -> bool:
    """Whether *path*, its links resolved, is below *folder*. An entry nobody can
    resolve is not: import skips it too, and '' has no answer in a deleted folder."""
    try:
        return os.path.realpath(path).startswith(folder)
    except (OSError, TypeError, ValueError):
        return False


@contextmanager
def project_imports(root: str) -> Iterator[None]:
    """Supply checkout dependencies and restore the caller's search path. One the
    path lacks goes first. One it holds moves ahead of the checkout's other folders:
    an editable install puts src/ after an entry script's own folder, whose app.py
    would then answer for src/app. A folder outside, ahead of those, keeps its place."""
    before = sys.path[:]
    try:
        paths = [root, os.path.join(root, "scripts"), os.path.join(root, "src")]
        # Python resolves links in an entry script's folder; root may hold one.
        inside = os.path.join(os.path.realpath(root), "")
        own = [path not in paths and _is_inside(path, inside) for path in before]
        at = own.index(True) if True in own else len(before)
        late = [path for path in paths if path not in before[:at]]
        missing = [path for path in late if path not in before]
        moved = [path for path in late if path in before]
        after = [path for path in before[at:] if path not in moved]
        sys.path[:] = missing + before[:at] + moved + after
        yield
    finally:
        sys.path[:] = before


def load_module(path: str, name: str) -> ModuleType:
    """Execute a file with its own module identity, independent of bare imports."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load module at %s" % path)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(name)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
        raise
    return module
