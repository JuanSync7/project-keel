#!/usr/bin/env python3
"""CO-02 package surface: a package's `__init__.py` names its public names in one literal `__all__`, and code outside
the package imports only those names, never a file inside (R-CODE-12).

For a changed `__init__.py` that binds any public name (a name not starting with `_`) at module level:
- CO02-NO-ALL: it has no `__all__`.
- CO02-ALL-NOT-LITERAL: `__all__` is not one module-level `__all__ = [...]` (or a tuple) of string literals, or it is
  bound again, added to, deleted or changed in place anywhere in the file.
- CO02-ALL-UNBOUND: a name in `__all__` is not bound at module level in that file (a def, a class, an assignment, a
  type alias or an import). A star import binds nothing the check can see, so it never makes a listed name bound.
For every import in a changed python file, resolved against the head tree (absolute ones from the config's
`import_roots`, relative ones from the file's own folder; a folder with no `__init__.py` is passed
through); an import that resolves to nothing in the tree is someone
else's package and is not judged:
- CO02-REACH-IN: it reaches a private module or subpackage (named with one leading `_`, Keel's rule) of a package
  it is outside: `import pkg._impl`, `from pkg._impl import x`, `from pkg import _impl`, `from ..b._impl import x`, or
  `pkg._impl` after `import pkg`. A public module (`pkg.core`) may be imported.
- CO02-NOT-EXPORTED: from outside a package, it takes a name from the package's `__init__.py` that is not in a literal
  `__all__` there (a package with no literal `__all__` exports nothing), or star-imports a package with none.
Keel's check_D holds the same forms, absolute private imports refused even from inside the package, so a project
under both gives one answer. Two differences: CO-02 also checks relative imports into a sibling's private module,
which check_D misses, and it adds the `__all__` checks.
A public subpackage is its own way in: its own `__init__.py` is judged. Files matching `reach_in_allowed_globs` (tests, by
default) may reach in: that exception is a trial, and the owner has not ruled on it.
Threat model: a conformance check on code an agent writes, not a sandbox. Imports done by name at run time
(importlib, `__import__`) are not followed; CO-01 refuses them in programs, and the review of the change is the
control for libraries.
EMPTY when the change holds no python file; INPUT when a changed file, or an `__init__.py` an import lands on, does
not parse, or a path in the tree leaves the export through a symlink.
Usage: co02_package_surface.py --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import ast
import os
import posixpath
import sys

import _common as C

CHECK = "CO-02"
INIT, ALL = "__init__.py", "__all__"
FUTURE = "__future__"
NESTED = ("body", "orelse", "finalbody", "handlers")  # the statement lists a module-level block runs as module code
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)  # their bodies bind names in another scope


def literal_text(node):
    """-> the text of a string literal, else None. Python 3.6 reads it as Str, later ones as Constant."""
    kind = type(node).__name__
    value = node.value if kind == "Constant" else node.s if kind == "Str" else None
    return value if isinstance(value, str) else None


def module_statements(body):
    """Every statement that runs at module level: the module body and, recursively, the bodies of its if, try, with,
    for and while blocks, but never a def or class body."""
    for stmt in body:
        yield stmt
        if isinstance(stmt, SCOPES):
            continue
        for field in NESTED:
            for child in getattr(stmt, field, None) or []:
                inner = child.body if isinstance(child, ast.ExceptHandler) else [child]
                for nested in module_statements(inner):
                    yield nested


def target_names(target):
    """-> the plain names an assignment target binds: `x`, `x, y`, `[x, *y]`; an attribute or item binds none."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, ast.Starred):
        return target_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for elt in target.elts for n in target_names(elt)]
    return []


def module_bindings(tree):
    """-> (the names bound at module level, whether a star import hides more)."""
    names, star = set(), False
    for stmt in module_statements(tree.body):
        if isinstance(stmt, SCOPES):
            names.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            names.update(n for t in stmt.targets for n in target_names(t))
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            names.update(target_names(stmt.target))
        elif type(stmt).__name__ == "TypeAlias":  # `type X = ...`, a statement of python 3.12 and later
            names.add(stmt.name.id)
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            names.update(target_names(stmt.target))
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            names.update(n for item in stmt.items if item.optional_vars is not None
                         for n in target_names(item.optional_vars))
        elif isinstance(stmt, ast.Import):
            names.update(a.asname or a.name.split(".")[0] for a in stmt.names)
        elif isinstance(stmt, ast.ImportFrom) and stmt.module != FUTURE:
            for alias in stmt.names:
                if alias.name == "*":
                    star = True
                else:
                    names.add(alias.asname or alias.name)
    return names, star


def literal_all(tree):
    """-> ("absent", None, 0), ("literal", [names], line) or ("other", None, line) for the file's `__all__`. Literal means
    one module-level `__all__ = [...]` or `(...)` of string literals and no other store, delete, augmented assignment,
    attribute or item use of `__all__` anywhere in the file."""
    stores, touched = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == ALL and not isinstance(node.ctx, ast.Load):
            stores.append(node)
        elif isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.value, ast.Name) \
                and node.value.id == ALL:
            touched.append(node)  # __all__.append(...), __all__[0] = ..., __all__.extend: changed in place
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id == ALL:
            touched.append(node)
    if not stores and not touched:
        return "absent", None, 0
    line = (stores or touched)[0].lineno
    top = [s for s in tree.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and literal_target(s)]
    value = top[0].value if len(top) == 1 else None
    texts = [literal_text(e) for e in value.elts] if isinstance(value, (ast.List, ast.Tuple)) else None
    if len(stores) != 1 or touched or texts is None or None in texts:
        return "other", None, line
    return "literal", texts, line


def literal_target(stmt):
    """True for `__all__ = ...` or `__all__: T = ...` with a value: one plain target and nothing else."""
    if isinstance(stmt, ast.Assign):
        return len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == ALL
    return isinstance(stmt.target, ast.Name) and stmt.target.id == ALL and stmt.value is not None


def judge_init(path, tree):
    """-> the findings for one changed `__init__.py`."""
    names, star = module_bindings(tree)
    public = sorted(n for n in names if not n.startswith("_"))
    kind, listed, line = literal_all(tree)
    if kind == "absent":
        if not public:
            return []
        return [{"id": "CO02-NO-ALL", "message": "%s: the package binds public names (%s) and has no `__all__`. List "
                 "the names meant for others in one literal `__all__ = [...]`; a name left out is private."
                 % (path, ", ".join(public[:5]) + (", ..." if len(public) > 5 else ""))}]
    if kind == "other":
        return [{"id": "CO02-ALL-NOT-LITERAL", "message": "%s line %d: `__all__` must be one module-level assignment "
                 "of a list or tuple of string literals, never built, added to or changed later, so a script can read "
                 "the package's surface without running it." % (path, line)}]
    unbound = [n for n in listed if n not in names]
    if unbound:
        hidden = " A star import binds nothing the check can see: import each name by name." if star else ""
        return [{"id": "CO02-ALL-UNBOUND", "message": "%s line %d: `__all__` lists %s, which the file does not bind at "
                 "module level. Import or define each listed name in the `__init__.py` itself; a submodule is not a "
                 "public name.%s" % (path, line, ", ".join(unbound), hidden)}]
    return []


class Tree(object):
    """The head export as the imports see it: which paths are packages, plain modules, and what each package
    exports. Every path is relative to the export, with forward slashes; '' is the export's root folder."""

    def __init__(self, head, roots):
        self.head, self.roots = head, roots
        self.real = os.path.realpath(head)
        self.exports = {}  # package folder -> ("literal", names) or ("none", None)

    def full(self, rel):
        full = os.path.join(self.head, *[p for p in rel.split("/") if p])
        if not (os.path.realpath(full) + os.sep).startswith(self.real + os.sep) and \
                os.path.realpath(full) != self.real:
            raise C.Refusal(C.INPUT, "path %s in the export resolves outside it through a symlink. The export holds "
                                     "real files only." % rel)
        return full

    def is_package(self, folder):
        return os.path.isfile(self.full(posixpath.join(folder, INIT)))

    def is_module(self, folder, name):
        return os.path.isfile(self.full(posixpath.join(folder, name + ".py"))) and \
            not os.path.isdir(self.full(posixpath.join(folder, name)))

    def is_folder(self, folder):
        return os.path.isdir(self.full(folder))

    def root_of(self, parts):
        """-> the import root the absolute module `parts` lives under, or None for someone else's. The first part may be
        a plain folder (python imports through one with no `__init__.py`) when a package or module is reached below it."""
        for root in self.roots:
            top = folder = "" if root == "." else root
            for part in parts:
                if self.is_package(posixpath.join(folder, part)) or self.is_module(folder, part):
                    return top
                folder = posixpath.join(folder, part)
                if not self.is_folder(folder):
                    break
        return None

    def exported(self, package):
        """-> the names a package's literal `__all__` lists, or None when it has no literal `__all__`."""
        if package not in self.exports:
            path = posixpath.join(package, INIT)
            try:
                with open(self.full(path), encoding="utf-8") as f:
                    tree = ast.parse(f.read(), filename=path)
            except (OSError, UnicodeDecodeError, SyntaxError, ValueError, RecursionError) as e:
                raise C.Refusal(C.INPUT, "%s, which an import in the change lands on, cannot be parsed (%s). Fix it."
                                % (path, type(e).__name__))
            kind, names, _ = literal_all(tree)
            self.exports[package] = names if kind == "literal" else None
        return self.exports[package]


def inside(path, package):
    """True when the file `path` sits in the folder `package` or below it."""
    return package == "" or path.startswith(package + "/")


def private(name):
    """True for a private name: one leading underscore, never a dunder such as `__init__` (Keel's rule)."""
    return name.startswith("_") and not name.startswith("__")


def walk_module(path, node, files):
    """-> (the folder an import's module path starts from, its parts) or None when it lands outside the export.
    An absolute module starts at its import root; `from ..x import y` climbs from the file's own folder."""
    parts = node.module.split(".") if node.module else []
    if node.level:
        folder = posixpath.dirname(path)
        for _ in range(node.level - 1):
            if folder in ("", "."):
                return None  # climbs above the export: python refuses it too
            folder = posixpath.dirname(folder)
        return folder, parts
    root = files.root_of(parts) if parts else None
    return (root, parts) if root is not None else None


def private_crossing(path, start, parts, files, absolute=False):
    """-> the dotted path up to the first private part whose package `path` is outside, else None. A private
    part is a module file or a subpackage whose name starts with one underscore. An absolute import of one is
    refused even from inside its package, as Keel's check_D does: inside a package, private modules are imported
    relatively."""
    folder = start
    for i, part in enumerate(parts):
        if private(part) and files.is_package(folder) and (absolute or not inside(path, folder)) and (
                files.is_package(posixpath.join(folder, part)) or files.is_module(folder, part)):
            return ".".join(parts[:i + 1]) or part
        folder = posixpath.join(folder, part)
        if not files.is_folder(folder):
            return None
    return None


def reach_in(path, line, target):
    return {"id": "CO02-REACH-IN", "message": "%s line %d: the import reaches %s, a private module of its package "
            "(its name starts with `_`). Import the name from the package itself, and export it there in `__all__` "
            "if it is meant for others." % (path, line, target)}


def not_exported(path, line, name, package):
    where = package or "the export root"
    return {"id": "CO02-NOT-EXPORTED", "message": "%s line %d: %s is not in the literal `__all__` of %s/__init__.py, so "
            "it is not public. Add it to `__all__` there if it is meant for others, or do not import it from outside."
            % (path, line, name, where)}


def dotted_of(node, bound):
    """-> the absolute module an attribute chain's base names (`pkg.sub` for `pkg.sub` after `import pkg.sub`),
    else None."""
    if isinstance(node, ast.Name):
        return bound.get(node.id)
    if isinstance(node, ast.Attribute):
        base = dotted_of(node.value, bound)
        return base + "." + node.attr if base else None
    return None


def judge_imports(path, tree, files):
    """-> the findings for the imports in one changed file, against the head export `files`."""
    found, bound = [], {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                walk = walk_module(path, ast.ImportFrom(module=alias.name, names=[], level=0), files)
                hit = walk and private_crossing(path, walk[0], walk[1], files, absolute=True)
                if hit:
                    found.append(reach_in(path, node.lineno, alias.name))
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    bound[alias.name.split(".")[0]] = alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module != FUTURE:
            walk = walk_module(path, node, files)
            if walk is None:
                continue
            hit = private_crossing(path, walk[0], walk[1], files, absolute=not node.level)
            if hit:
                found.append(reach_in(path, node.lineno, ("." * node.level) + hit))
                continue
            folder = posixpath.join(walk[0], *walk[1]) if walk[1] else walk[0]
            if not files.is_package(folder) or inside(path, folder):
                continue
            listed = files.exported(folder)
            for alias in node.names:
                name = alias.name
                if name == "*":
                    if listed is None:
                        found.append(not_exported(path, node.lineno, "the star import", folder))
                elif files.is_package(posixpath.join(folder, name)) or files.is_module(folder, name):
                    if private(name):
                        found.append(reach_in(path, node.lineno, posixpath.join(folder, name)))
                elif listed is None or name not in listed:
                    found.append(not_exported(path, node.lineno, name, folder))
    for node in ast.walk(tree):  # pkg._sub after `import pkg`, from outside pkg
        if isinstance(node, ast.Attribute) and private(node.attr):
            dotted = dotted_of(node.value, bound)
            walk = dotted and walk_module(path, ast.ImportFrom(module=dotted, names=[], level=0), files)
            if walk and private_crossing(path, walk[0], walk[1] + [node.attr], files):
                found.append(reach_in(path, node.lineno, dotted + "." + node.attr))
    return found


def settings(cfg):
    """-> (the import roots, the globs allowed to reach in), each checked before any file is judged."""
    roots = cfg.get("import_roots")
    if not isinstance(roots, list) or not roots or not all(isinstance(r, str) and r for r in roots) or \
            any(C.clean_path(r) is None or r.startswith("/") for r in roots):
        raise C.Refusal(C.CONFIG, "the checks' config key 'import_roots' must be a non-empty list of folders inside "
                                  "the node, such as [\".\", \"src\"], and is %r. Restore it in checks/config.json."
                        % (roots,))
    allowed, = C.glob_lists(cfg, ["reach_in_allowed_globs"])
    return [C.clean_path(r) for r in roots], allowed


def judge(args):
    cfg = C.defaults()
    roots, allowed = settings(cfg)
    files = Tree(args.head, roots)
    paths = C.changed_sources(args, cfg)
    findings = []
    for path in paths:
        tree = C.parse(args.head, path)
        if posixpath.basename(path) == INIT:
            findings.extend(judge_init(path, tree))
        if not C.matches(path, allowed):
            findings.extend(judge_imports(path, tree, files))
    return len(paths), findings


if __name__ == "__main__":
    sys.exit(C.run(CHECK, judge, sys.argv[1:]))
