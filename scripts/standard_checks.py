#!/usr/bin/env python3
"""
title: standard_checks — vault code standards that run on any repository
kind: script
layer: n/a
summary: Judges a repository's Python against the owner's code rules with no config/project.json in it, so a repository not made from keel is held to the same rule keel holds itself. The one rule today is R-CODE-12, a package's public names are one literal `__all__`; `judge_init` reads an `__init__.py` from its syntax tree, never by substring, and finds no `__all__`, one that is not a single top-level list or tuple of string literals (computed, assigned twice, assigned inside a block, or changed by a mutating list method, an item or slice assignment or a del of an item, where merely reading it, as in `__all__.count(x)`, is not a change; only a store at module scope counts, so an `__all__` local to a function or class is not the module's), a name listed twice, and a listed name the module does not bind (a def, class, import, assignment, loop or with target, or a submodule file or folder beside it; a star import leaves a name it cannot prove unbound a finding of its own). check_structure check_C calls the same function, so keel's own gate and this runner cannot disagree. `--root DIR` names the repository (default the working directory) and `--roots DIR...` the code roots under it (default the repository root itself), each walked without following a link and without a directory whose name starts with a dot or is __pycache__. A run that finds no Python file exits 13 with its own message, and so does a run that finds Python but no `__init__.py`, since a pass over nothing is not a pass; a folder or an `__init__.py` it cannot read is printed with its path and ends the run at 13 too (a finding elsewhere still exits 1), since unknown is not a pass. Findings go to stdout as path:line: message, then one stderr line; exit 1 when any, 2 for a root that is missing or leaves the repository. Not for a package that has no `__init__.py` (keel's check_C reports that under src/) and not for the names a package should export (R-CODE-12's other half, a private import, is check_D). Stdlib-only and Python 3.6-safe because check_structure imports it under the hook interpreter; its skipped-directory rule is a constant here and not a config key because a repository it judges has no config.
effect: read-only
"""

import argparse
import ast
import os
import sys
from typing import Iterator, List, Optional, Sequence, Set, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import exit_codes as _helper  # noqa: E402

__all__ = [
    "RULE",
    "find_inits",
    "judge_init",
    "judge_roots",
    "main",
    "python_files",
]

RULE = "R-CODE-12"

_PRUNED_NAME = "__pycache__"
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_BLOCK_FIELDS = ("body", "orelse", "finalbody")


def _string_of(node):
    """The str a literal node holds, else None (3.6 ast.Str and 3.8+ Constant)."""
    kind = node.__class__.__name__
    if kind == "Str":
        return node.s
    if kind == "Constant" and isinstance(node.value, str):
        return node.value
    return None


def _target_names(target, out):
    if isinstance(target, ast.Name):
        out.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for item in target.elts:
            _target_names(item, out)
    elif isinstance(target, ast.Starred):
        _target_names(target.value, out)


def _bind(statements, out):
    """Collect into *out* the names a module's top-level statements bind, looking
    into if, try, for, while and with blocks but not into a def or class body.
    Return True when one of them is a star import."""
    star = False
    for stmt in statements:
        if isinstance(stmt, _DEFINITIONS):
            out.add(stmt.name)
        elif isinstance(stmt, ast.Import):
            for alias in stmt.names:
                out.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                if alias.name == "*":
                    star = True
                else:
                    out.add(alias.asname or alias.name)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                _target_names(target, out)
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            _target_names(stmt.target, out)
        else:
            if isinstance(stmt, (ast.For, ast.AsyncFor)):
                _target_names(stmt.target, out)
            if isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    if item.optional_vars is not None:
                        _target_names(item.optional_vars, out)
            for field in _BLOCK_FIELDS:
                if _bind(getattr(stmt, field, None) or [], out):
                    star = True
            for handler in getattr(stmt, "handlers", None) or []:
                if _bind(handler.body, out):
                    star = True
    return star


def _beside(package_dir, name):
    """True when *name* is a submodule file or package folder of *package_dir*."""
    if not package_dir or not name.isidentifier():
        return False
    return os.path.isfile(os.path.join(package_dir, name + ".py")) or os.path.isfile(
        os.path.join(package_dir, name, "__init__.py")
    )


def _is_all(node):
    return isinstance(node, ast.Name) and node.id == "__all__"


# the list methods that change a list in place; any other attribute of __all__ reads
_MUTATORS = frozenset(
    ("append", "extend", "insert", "remove", "pop", "clear", "sort", "reverse")
)

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _walk(node, *, into_scopes):
    """Every node under *node*. A def, class or lambda is skipped whole when
    *into_scopes* is False, so only module-scope nodes come out; when True it is
    entered unless it binds its own `__all__`, which is then not the module's."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _SCOPES) and not (
            into_scopes and not _binds_locally(child)
        ):
            continue
        yield child
        yield from _walk(child, into_scopes=into_scopes)


def _binds_locally(scope):
    """True when *scope* stores `__all__` as its own name and does not declare
    it `global`, so a store or a method call there never reaches the module."""
    own = list(_walk(scope, into_scopes=False))
    declared = any(isinstance(n, ast.Global) and "__all__" in n.names for n in own)
    stored = any(_is_all(n) and isinstance(n.ctx, (ast.Store, ast.Del)) for n in own)
    return stored and not declared


def _literal_defs(tree):
    """The top-level plain or annotated assignments whose target is __all__."""
    return [
        stmt
        for stmt in tree.body
        if (isinstance(stmt, ast.Assign) and any(_is_all(t) for t in stmt.targets))
        or (
            isinstance(stmt, ast.AnnAssign)
            and stmt.value is not None
            and _is_all(stmt.target)
        )
    ]


def judge_init(source, package_dir=None):
    """Judge one `__init__.py` against R-CODE-12 and return (line, message) pairs.

    *source* is the file's text; *package_dir*, when given, is its folder, so a
    listed submodule counts as bound. Raises SyntaxError or ValueError for text
    that does not parse: a caller reports that its own way."""
    tree = ast.parse(source)
    stores = [
        n
        for n in _walk(tree, into_scopes=False)
        if _is_all(n) and isinstance(n.ctx, (ast.Store, ast.Del))
    ]
    module_stores = {id(n) for n in stores}
    changes = [
        n
        for n in _walk(tree, into_scopes=True)
        if (isinstance(n, ast.Attribute) and _is_all(n.value) and n.attr in _MUTATORS)
        or (
            isinstance(n, ast.Subscript)
            and _is_all(n.value)
            and isinstance(n.ctx, (ast.Store, ast.Del))
        )
        # a def that says `global __all__` and stores it rebinds the module's
        or (
            _is_all(n)
            and isinstance(n.ctx, (ast.Store, ast.Del))
            and id(n) not in module_stores
        )
    ]
    found: List[Tuple[int, str]] = []
    found.extend(
        (node.lineno, "__all__ is changed after it is written, and it is one literal")
        for node in changes
    )
    defs = _literal_defs(tree)
    if not stores and not changes:
        return [(1, "defines no __all__ (public API surface)")]
    if len(stores) != 1 or len(defs) != 1:
        line = min([n.lineno for n in stores] or [1])
        found.append(
            (
                line,
                "__all__ is not one top-level assignment (assigned twice, built, or inside a block)",
            )
        )
        return sorted(found)
    value = defs[0].value
    if not isinstance(value, (ast.List, ast.Tuple)):
        found.append((defs[0].lineno, "__all__ is not a list or tuple literal"))
        return sorted(found)
    names = []
    for elt in value.elts:
        text = _string_of(elt)
        if text is None:
            found.append(
                (elt.lineno, "__all__ holds an element that is not a string literal")
            )
        else:
            names.append((elt.lineno, text))
    seen: Set[str] = set()
    for line, text in names:
        if text in seen:
            found.append((line, "__all__ lists %r twice" % text))
        seen.add(text)
    bound: Set[str] = set()
    star = _bind(tree.body, bound)
    for line, text in names:
        if text in bound or _beside(package_dir, text):
            continue
        if star:
            found.append(
                (
                    line,
                    "__all__ lists %r, which a star import may or may not bind: import it by name"
                    % text,
                )
            )
        else:
            found.append(
                (line, "__all__ lists %r, which this module does not bind" % text)
            )
    return sorted(found)


def python_files(base, unreadable=None):
    """Every .py file under *base*, sorted, without following a link into a
    folder and without a folder whose name starts with a dot or is __pycache__.

    A folder the walk cannot list is appended to *unreadable* as (path, error)
    when a list is given, because a folder that vanishes from the scan would let
    the run read as a pass over code nobody judged."""

    def _note(exc):
        if unreadable is not None:
            unreadable.append((exc.filename or base, exc))

    out = []
    for dirpath, dirnames, filenames in os.walk(base, onerror=_note):
        dirnames[:] = sorted(
            d for d in dirnames if not d.startswith(".") and d != _PRUNED_NAME
        )
        out.extend(
            os.path.join(dirpath, f) for f in sorted(filenames) if f.endswith(".py")
        )
    return out


def find_inits(files):
    """The `__init__.py` files among *files*."""
    return [f for f in files if os.path.basename(f) == "__init__.py"]


def _rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def _findings_for(path, root):
    """(findings, unjudged) for one `__init__.py`: a file that cannot be read
    is unjudged, since nothing was learned about it; one that cannot be parsed
    is a finding."""
    rel = _rel(path, root)
    try:
        with open(path, encoding="utf-8-sig") as fh:
            source = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return [], [(rel, "could not read (%s)" % exc)]
    try:
        pairs = judge_init(source, os.path.dirname(path))
    except (SyntaxError, ValueError) as exc:
        return [(rel, 1, "cannot parse (%s)" % exc)], []
    return [(rel, line, message) for line, message in pairs], []


def judge_roots(root, roots):
    """Walk each of *roots* (paths under *root*) and judge every `__init__.py`.

    Return (python file count, `__init__.py` count, findings as (path, line,
    message), unjudged as (path, reason)). A folder or file the run could not
    read is unjudged, never absent."""
    files: List[str] = []
    unreadable: List[Tuple[str, BaseException]] = []
    for base in roots:
        files.extend(python_files(base, unreadable))
    inits = find_inits(sorted(set(files)))
    findings = []
    unjudged = [
        (_rel(path, root), "could not read (%s)" % exc) for path, exc in unreadable
    ]
    for path in inits:
        found, skipped = _findings_for(path, root)
        findings.extend(found)
        unjudged.extend(skipped)
    return len(set(files)), len(inits), findings, sorted(set(unjudged))


def _resolve_roots(root, names):
    """The absolute code roots, or an error sentence. A root must be a folder
    inside *root*."""
    real = os.path.realpath(root)
    out = []
    for name in names:
        full = os.path.realpath(os.path.join(real, name))
        if full != real and not full.startswith(real + os.sep):
            return None, "%s leaves the repository" % name
        if not os.path.isdir(full):
            return None, "%s is not a folder" % name
        out.append(full)
    return out, ""


def _iter_lines(findings) -> Iterator[str]:
    for path, line, message in findings:
        yield "%s:%d: %s" % (path, line, message)


def main(argv: Optional[Sequence[str]] = None):
    """Run the standards over one repository and return an ExitCode member."""
    ap = argparse.ArgumentParser(
        description="Judge a repository's Python against the vault code standards "
        "(R-CODE-12: a package's public names are one literal __all__). Needs no "
        "config/project.json."
    )
    ap.add_argument(
        "--root",
        default=".",
        help="the repository to judge (default: the working directory)",
    )
    ap.add_argument(
        "--roots",
        nargs="+",
        default=["."],
        help="the code roots under --root (default: the repository root itself)",
    )
    args = ap.parse_args(argv)
    root = os.path.realpath(args.root)
    if not os.path.isdir(root):
        return _helper.report(
            _helper.ExitCode.USAGE,
            "standard_checks: the repository is not a folder",
            args.root,
            "pass --root a folder",
        )
    bases, problem = _resolve_roots(root, args.roots)
    if bases is None:
        return _helper.report(
            _helper.ExitCode.USAGE,
            "standard_checks: a code root cannot be used",
            problem,
            "pass --roots folders inside --root",
        )
    python_count, init_count, findings, unjudged = judge_roots(root, bases)
    for text in _iter_lines(findings):
        print(text)
    for path, reason in unjudged:
        print("%s: %s" % (path, reason))
    if findings:
        return _helper.report(
            _helper.ExitCode.FAILED,
            "standard_checks: %s failed" % RULE,
            "%d finding(s) in %d __init__.py file(s), and %d path(s) could not be read"
            % (len(findings), init_count, len(unjudged)),
            "fix each line printed above, then run it again",
        )
    if unjudged:
        return _helper.report(
            _helper.ExitCode.NOTHING_JUDGED,
            "standard_checks: could not judge %d path(s)" % len(unjudged),
            "the folders and files printed above could not be read",
            "make them readable by this user, then run it again",
        )
    if python_count == 0:
        return _helper.report(
            _helper.ExitCode.NOTHING_JUDGED,
            "standard_checks: no Python file found",
            "under %s" % " ".join(args.roots),
            "pass --roots the folders that hold the code",
        )
    if init_count == 0:
        return _helper.report(
            _helper.ExitCode.NOTHING_JUDGED,
            "standard_checks: %d Python file(s) but no __init__.py to judge"
            % python_count,
            "under %s" % " ".join(args.roots),
            "pass --roots the folders that hold the packages",
        )
    print("%s: %d __init__.py file(s) judged, none failing" % (RULE, init_count))
    return _helper.ExitCode.OK


if __name__ == "__main__":
    _helper.finish(main())
