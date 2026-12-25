"""
title: One script module under sibling and package import names
summary: Registers a loaded module under each of its names and binds it on its folder's packages, importing none that another directory holds; only the file's own names claim anything, each bound to the module registered first, so a packaged or by-path copy binds nothing; execution without a sys.modules entry raises ImportError. Stdlib-only and Python 3.6-safe.
"""

import importlib
import importlib.util
import os
import sys
from typing import Any, Callable, Dict

__all__ = ["register_module"]

# One literal name each: a computed load reads as a load of any module.
_PACKAGES: Dict[str, Callable[[], Any]] = {
    "scripts": lambda: importlib.import_module("scripts"),
    "hooks": lambda: importlib.import_module("hooks"),
    "jobs": lambda: importlib.import_module("jobs"),
    "scripts.hooks": lambda: importlib.import_module("scripts.hooks"),
    "scripts.jobs": lambda: importlib.import_module("scripts.jobs"),
}


def _holds(locations: Any, folder: str) -> bool:
    return folder in [os.path.realpath(p) for p in locations or []]


def _package(name: str, folder: str) -> Any:
    """The package `name` if it is the one at `folder`, else None.

    Its location is checked before it is imported, and its parent's before it
    is looked up: looking up `a.b` imports `a`.
    """
    parent = name.rpartition(".")[0]
    if parent and _package(parent, os.path.dirname(folder)) is None:
        return None
    package: Any = sys.modules.get(name)
    if package is None:
        if name not in _PACKAGES:
            return None
        try:
            spec = importlib.util.find_spec(name)
        except ImportError:  # noqa: DROP001 -- no such package on the path, so none to bind
            return None
        if spec is None or not _holds(spec.submodule_search_locations, folder):
            return None
        package = _PACKAGES[name]()
    return package if _holds(getattr(package, "__path__", []), folder) else None


def _same_file(module: Any, filename: str) -> bool:
    """Whether `module` was loaded from `filename`; one that states no file
    cannot be told apart and counts as it."""
    found = getattr(module, "__file__", None) or filename
    return os.path.realpath(found) == os.path.realpath(filename)


def register_module(module_name: str, filename: str) -> None:
    """Share a module and its classes between hook and package imports.

    The caller must already be in sys.modules, as normal imports arrange.
    A dotted name already present there skips Python's package binding, so
    bind it explicitly on each package that is the directory holding it.
    A different package on the path is left alone and never imported. A file
    in a folder below this one is also shared as `folder.name`, only where
    that package takes the attribute. Only the file's own names claim
    anything: `name`, `scripts.name` (with its folder), `folder.name` and
    `__main__`. Any other, a packaged copy or a second copy loaded by path,
    claims no name, so a copy never stands in for the live file. Every name
    is bound to the module of this file registered first.
    """
    name = os.path.splitext(os.path.basename(filename))[0]
    module = sys.modules.get(module_name)
    if module is None:
        raise ImportError(
            "%s was executed without being registered in sys.modules; "
            "import it, or register the module before exec_module" % name
        )
    here = os.path.realpath(os.path.dirname(os.path.abspath(filename)))
    # The folders of a nested script below this file's own directory.
    below = os.path.relpath(here, os.path.dirname(os.path.realpath(__file__)))
    nested = [] if below.split(os.sep)[0] in (os.curdir, os.pardir) else [below]
    nested = nested[0].split(os.sep) if nested else []
    package_name = ".".join(["scripts"] + nested)
    bare = ".".join(nested)
    names = [name, package_name + "." + name] + ([bare + "." + name] if bare else [])
    if module_name != "__main__" and module_name not in names:
        return
    shared = next(
        (
            other
            for other in (sys.modules[n] for n in names if n in sys.modules)
            if other is not module and _same_file(other, filename)
        ),
        module,
    )
    if module_name != "__main__":
        # The import statement returns, and binds, what this entry holds.
        sys.modules[module_name] = shared
    sys.modules.setdefault(name, shared)
    dotted = sys.modules.setdefault(package_name + "." + name, shared)
    # A namespace package has no declared module attributes to type against.
    package = _package(package_name, here)
    if package is not None:
        setattr(package, name, dotted)
    if nested:
        # An alias its package lacks as an attribute breaks `folder.name.attr`.
        package = _package(bare, here)
        if package is not None:
            setattr(package, name, sys.modules.setdefault(bare + "." + name, shared))


register_module(__name__, __file__)
