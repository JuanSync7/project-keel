"""
title: pytest markers read from source — which collected tests a marker call applies to
kind: script
layer: n/a
summary: Reads `pytest.mark` calls from a test file's source and says which tests each one applies to, without importing any test. The end-to-end coverage gate and requirement traceability use it, so both count a marker only when pytest would run its test.

A definition counts only when pytest would collect it under the project's own ini
settings (`collection_rule_from_ini` reads them with collection switched off).
`nonrunning_tests` names the tests the source says never run, `skippable_tests` those
a skip, a condition, a fixture or an `xfail` may stop from proving anything.

It judges by name. A marker reached through another name, a base class from another
file, a conftest's `collect_ignore` and a change made at run time are not seen
(docs/guides/limits-and-troubleshooting.md).
tests/integration/test_requirement_traceability.py compares its reading with
pytest's own collection. It writes nothing and is never run.
"""

from __future__ import annotations

import ast
import contextlib
import fnmatch
import io
import os
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

if TYPE_CHECKING or __package__:
    from .module_identity import register_module
else:
    from module_identity import register_module

__all__ = [
    "CollectionRule",
    "MarkerError",
    "collected",
    "collection_rule_from_ini",
    "dir_recursed",
    "file_collected",
    "full_rule",
    "is_marker",
    "marked_tests",
    "marker_ids",
    "nonrunning_tests",
    "skip_helpers",
    "skippable_tests",
]

# pytest's exit codes for "ran, with or without failures or tests": anything
# else means it never got as far as reading the ini (a usage or internal error).
_PYTEST_RAN = (0, 1, 5)


class MarkerError(Exception):
    """The collection rule could not be read: pytest is not importable, did not
    configure, or took its ini from outside the project."""


class CollectionRule(NamedTuple):
    """The four ini values that decide what pytest collects as a test:
    `python_functions`, `python_classes`, `python_files` and `norecursedirs`."""

    functions: tuple[str, ...]
    classes: tuple[str, ...]
    files: tuple[str, ...]
    norecurse: tuple[str, ...]


def is_marker(node, marker):
    """True when *node* is the attribute chain `<anything>.mark.<marker>`, or
    `mark.<marker>` on the bare name `from pytest import mark` binds."""
    if not (isinstance(node, ast.Attribute) and node.attr == marker):
        return False
    base = node.value
    return (isinstance(base, ast.Attribute) and base.attr == "mark") or (
        isinstance(base, ast.Name) and base.id == "mark"
    )


def collected(name, patterns):
    """True when pytest collects *name* under *patterns*: each is a prefix, or
    a glob when it holds a glob character, as pytest's own matcher reads it."""
    return any(
        name.startswith(p) or (any(c in p for c in "*?[") and fnmatch.fnmatch(name, p))
        for p in patterns
    )


_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
# A class that defines either is one pytest refuses to collect, with a warning.
_CONSTRUCTORS = ("__init__", "__new__")
# The attribute pytest reads on a module, class or function: false means
# "not a test".
_SWITCH = "__test__"


def _bound(stmt):
    """The names *stmt* binds or deletes in its own scope: a def, a class, an
    import, an assignment target, exception or pattern capture, and the same
    inside a block, where whether it runs cannot be read from source. A bare
    annotation binds no value; comprehension targets belong to their own scope,
    while walruses bind here. A nested def or class binds only its own name."""
    names, stack = set(), [stmt]
    while stack:
        node = stack.pop()
        if isinstance(node, _DEFS + (ast.ClassDef,)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(a.asname or a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.Lambda) or (
            isinstance(node, ast.AnnAssign) and node.value is None
        ):
            pass
        elif isinstance(node, ast.comprehension):
            # Iteration targets are local even when Python inlines the
            # comprehension (PEP 709); walruses in its expressions are not.
            stack.extend([node.iter] + node.ifs)
        else:
            kind = node.__class__.__name__
            if kind in ("ExceptHandler", "MatchAs", "MatchStar") and node.name:
                names.add(node.name)
            elif kind == "MatchMapping" and node.rest:
                names.add(node.rest)
            if isinstance(node, ast.Name) and isinstance(
                node.ctx, (ast.Store, ast.Del)
            ):
                names.add(node.id)
            stack.extend(ast.iter_child_nodes(node))
    return names


def _plain_assignments(stmt):
    """(target, value) for each target of `<target> = <value>` and of
    `<target>: <type> = <value>`; nothing for any other statement."""
    if isinstance(stmt, ast.Assign):
        return [(target, stmt.value) for target in stmt.targets]
    if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
        return [(stmt.target, stmt.value)]
    return []


def _on(value):
    # Only a constant can be read from source; anything computed is taken as
    # "off", so the marker under it is reported rather than counted.
    return isinstance(value, ast.Constant) and bool(value.value)


def _scope(body):
    """(live, off, bound) for the statements of one module or class body.
    *live* holds id() of each statement that is still what one of its names
    holds when the scope ends: a later statement that binds or deletes the
    same name replaces an earlier one, and pytest collects only what the
    name holds last. *off* holds each name given a `__test__` that is not a
    true constant, by `<name>.__test__ = ...` or, for the scope itself, under
    the name `__test__`. *bound* is every name the scope binds."""
    last, off = {}, set()
    for stmt in body:
        bound = _bound(stmt)
        for name in bound:
            last[name] = stmt
        for target, value in _plain_assignments(stmt):
            if isinstance(target, ast.Name):
                switched, named = target.id, target.id
            elif isinstance(target, ast.Attribute) and isinstance(
                target.value, ast.Name
            ):
                switched, named = target.value.id, target.attr
            else:
                continue
            if named != _SWITCH:
                continue
            if _on(value):
                off.discard(switched)
            else:
                off.add(switched)
            bound.discard(_SWITCH)
        if _SWITCH in bound:
            # Bound by unpacking or inside a block: its value cannot be read
            # from source, so it is taken as off.
            off.add(_SWITCH)
    return {id(stmt) for stmt in last.values()}, off, set(last)


def _items(value):
    return value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]


def _added(value):
    """The growth that adds each mark of *value*: what a name or a call holds
    cannot be read."""
    readable = isinstance(value, (ast.List, ast.Tuple))
    return (None, value.elts) if readable else (_UNREADABLE, [])


def _mark_items(stmt):
    return _items(stmt.value)


# Stands for a change to `pytestmark` whose result cannot be read from source.
_UNREADABLE = ast.Constant(value="unreadable pytestmark")


def _pytestmark_growth(stmt):
    """(position, items) when *stmt* changes the list `pytestmark` holds in place;
    None for any other statement. *position* is the literal index `.insert` names,
    None for the end, or _UNREADABLE when the resulting order cannot be read."""
    for target in getattr(stmt, "targets", ()):
        if (
            isinstance(target, ast.Subscript)
            and getattr(target.value, "id", None) == "pytestmark"
        ):
            return _UNREADABLE, []
    if isinstance(stmt, ast.AugAssign):
        named = isinstance(stmt.target, ast.Name) and stmt.target.id == "pytestmark"
        return _added(stmt.value) if named and isinstance(stmt.op, ast.Add) else None
    call = stmt.value if isinstance(stmt, ast.Expr) else None
    if not (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "pytestmark"
    ):
        return None
    args = call.args
    # A keyword or an unpacked argument hides what the call adds or moves.
    hidden = call.keywords or any(isinstance(a, ast.Starred) for a in args)
    method = None if hidden else call.func.attr
    if method == "append" and len(args) == 1:
        return None, [args[0]]
    if method == "extend" and len(args) == 1:
        return _added(args[0])
    if method == "insert" and len(args) == 2:
        # Read by shape: evaluating an odd literal can raise.
        node, sign = args[0], 1
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            node, sign = node.operand, -1 if isinstance(node.op, ast.USub) else 1
        index = getattr(node, "value", None)
        return sign * index if type(index) is int else _UNREADABLE, [args[1]]
    return None if method in ("count", "index", "copy") else (_UNREADABLE, [])


def full_rule(config):
    """The CollectionRule of a pytest *config*, read from the running session's ini
    so that a project that renames its tests is judged by its own rule."""
    names = ("python_functions", "python_classes", "python_files", "norecursedirs")
    return CollectionRule(*(tuple(config.getini(name)) for name in names))


def file_collected(rel, patterns):
    """True when pytest collects the file at POSIX path *rel* as a test module:
    a pattern with no `/` is matched against the file name; a relative pattern
    containing `/` matches the path's suffix, as pytest's fnmatch_ex does for
    the absolute paths its collector supplies."""
    name = rel.rsplit("/", 1)[-1]
    return any(
        fnmatch.fnmatch("/" + rel, "*/" + p) if "/" in p else fnmatch.fnmatch(name, p)
        for p in patterns
    )


def dir_recursed(path, rel, patterns):
    """True when pytest enters the directory at *path* (POSIX path *rel* below
    the project root) while collecting. It never enters `__pycache__`, the root
    of a virtual environment (a `pyvenv.cfg`, or a `conda-meta/history`), or a
    directory a `norecursedirs` pattern in *patterns* matches: a pattern with
    no `/` against the directory's name, any other against the end of its path,
    as pytest's own matcher does."""
    name = rel.rsplit("/", 1)[-1]
    if name == "__pycache__":
        return False
    if os.path.isfile(os.path.join(path, "pyvenv.cfg")) or os.path.isfile(
        os.path.join(path, "conda-meta", "history")
    ):
        return False
    return not file_collected(rel, patterns)


def _is_pytestmark(stmt):
    """Whether *stmt* assigns to `pytestmark`; _pytestmark_growth reads a change
    in place, `+=` included."""
    targets = [target for target, _ in _plain_assignments(stmt)]
    return any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in targets)


def _class_definitions(body, outer):
    bindings: dict[str, list[ast.stmt]] = {}
    for stmt in body:
        for name in _bound(stmt):
            bindings.setdefault(name, []).append(stmt)
    definitions = dict(outer)
    for name, statements in bindings.items():
        definitions.pop(name, None)
        if len(statements) == 1 and isinstance(statements[0], ast.ClassDef):
            definitions[name] = statements[0]
    return definitions


def _class_mro(stmt, definitions, resolve, seen=frozenset()):
    """The C3 order of proven bases, or None for unresolved/invalid inheritance."""
    if id(stmt) in seen:
        return None
    parents, orders = [], []
    for base in stmt.bases:
        origin = resolve(base)
        if origin in _TESTCASES or (isinstance(base, ast.Name) and base.id == "object"):
            parent = origin or "object"
            order = [parent, "object"] if origin in _TESTCASES else [parent]
        else:
            parent = definitions.get(base.id) if isinstance(base, ast.Name) else None
            if parent is None or parent.lineno >= stmt.lineno:
                return None
            order = _class_mro(parent, definitions, resolve, seen | {id(stmt)})
            if order is None:
                return None
        parents.append(parent)
        orders.append(list(order))
    if len(set(parents)) != len(parents):
        return None
    orders.append(parents)
    result = [stmt]
    while any(orders):
        orders = [order for order in orders if order]
        head = next(
            (
                order[0]
                for order in orders
                if all(order[0] not in other[1:] for other in orders)
            ),
            None,
        )
        if head is None:
            return None
        result.append(head)
        for order in orders:
            if order[0] == head:
                order.pop(0)
    return result


def _test_inventory(tree, rule):
    """(name, definition, outer marks, unittest class skip, classes) for proven
    tests; *classes* is the lineage of each class around it, outermost first.

    Both marker placement and skip detection consume the effective namespace:
    an earlier MRO binding shadows later bases even when it is not a test.
    Unknown bases supply no inherited methods; a class retains its own tests.
    """
    resolve = _import_resolver(tree)
    out = []

    def visit(
        bodies,
        prefix,
        definitions,
        marks,
        skipped,
        *,
        testcase=False,
        off_classes=frozenset(),
        switched_off=frozenset(),
        families=(),
    ):
        namespace, disabled = {}, set()
        for index, body in enumerate(bodies):
            _, off, _ = _scope(body)
            if _SWITCH not in namespace and (_SWITCH in off or index in switched_off):
                return
            for name in off:
                if name not in namespace:
                    disabled.add(name)
            last = {}
            for stmt in body:
                for name in _bound(stmt):
                    last[name] = stmt
            for name, stmt in last.items():
                namespace.setdefault(name, stmt)
        functions = ("test",) if testcase else rule[0]
        found = [
            (name, stmt)
            for name, stmt in namespace.items()
            if name not in disabled
            and isinstance(stmt, _DEFS)
            and collected(name, functions)
            and not _fixture_or_property(stmt, resolve)
        ]
        if testcase and not found:
            fallback = namespace.get("runTest")
            if isinstance(fallback, _DEFS):
                found = [("runTest", fallback)]
        for name, stmt in found:
            out.append((prefix + name, stmt, marks, skipped, families))
        if testcase:
            return
        definitions = _class_definitions(bodies[0], definitions)
        off_classes = off_classes | {
            id(definition)
            for name, definition in definitions.items()
            if name in disabled
        }
        for name, stmt in namespace.items():
            if name in disabled or not isinstance(stmt, ast.ClassDef):
                continue
            lineage = _class_mro(stmt, definitions, resolve)
            if lineage is None:
                # Pytest still collects methods the class defines itself. Only
                # inherited methods and switches require a resolved lineage.
                lineage = [stmt]
            case = any(isinstance(base, str) and base in _TESTCASES for base in lineage)
            if not case and not collected(name, rule[1]):
                continue
            local = [base for base in lineage if isinstance(base, ast.ClassDef)]
            class_bodies = [base.body for base in local]
            if not case and any(
                _scope(body)[2].intersection(_CONSTRUCTORS) for body in class_bodies
            ):
                continue
            inherited_marks = [
                mark
                for base in reversed(local)
                for mark in _scope_marks(base.body, base.decorator_list)
                # unittest's class decorators stop nothing on a plain class.
                if case or not resolve(mark).startswith("unittest.")
            ]
            class_skip = case and any(
                _unittest_skip(base.decorator_list, resolve) for base in local
            )
            visit(
                class_bodies,
                prefix + name + "::",
                definitions,
                inherited_marks + marks,
                skipped or class_skip,
                testcase=case,
                off_classes=off_classes,
                switched_off={
                    index for index, base in enumerate(local) if id(base) in off_classes
                },
                families=(*families, local),
            )

    visit([tree.body], "", {}, _scope_marks(tree.body), skipped=False)
    return out


def marked_tests(tree, marker, rule):
    """{id(call): [test, ...]} for every `<marker>(...)` call in *tree* that
    sits where pytest reads a marker: the collected tests it applies to, each
    as `function` or `Class::method`, sorted. An empty list means it applies to
    no test pytest collects: a helper, a replaced definition, a class pytest
    refuses, a fixture, an imported name or an empty scope. Same-file bases supply
    inherited tests in MRO order; an unresolved base supplies none. Skips are
    judged separately, over the same inventory. A call anywhere else (a function
    body, an argument of another call) has no entry."""
    out = {}

    def take(nodes, tests):
        for node in nodes:
            if isinstance(node, ast.Call) and is_marker(node.func, marker):
                out[id(node)] = sorted(set(out.get(id(node), [])) | set(tests))

    def visit_dead(body):
        for stmt in body:
            growth = _pytestmark_growth(stmt)
            if _is_pytestmark(stmt):
                take(_mark_items(stmt), [])
            elif growth:
                take(growth[1], [])
            elif isinstance(stmt, _DEFS + (ast.ClassDef,)):
                take(stmt.decorator_list, [])
                if isinstance(stmt, ast.ClassDef):
                    visit_dead(stmt.body)

    visit_dead(tree.body)
    for name, stmt, marks, *_ in _test_inventory(tree, rule):
        take(stmt.decorator_list + marks, [name])
    return out


def marker_ids(call):
    """(ids, None) when every argument of the marker *call* is a positional
    string literal and there is at least one; ([], reason) otherwise. An
    f-string, a name, a keyword or a non-string constant cannot be read from
    source, so it is an error rather than a guess."""
    if call.keywords:
        return [], "takes no keyword argument"
    if not call.args:
        return [], "names no id"
    ids = []
    for arg in call.args:
        if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
            return [], "takes string literals only"
        ids.append(arg.value)
    return ids, None


def _scope_marks(body, decorators=()):
    marks = []
    for stmt in body:
        growth = _pytestmark_growth(stmt)
        if _is_pytestmark(stmt):
            marks = _mark_items(stmt)
        elif growth:
            position, items = growth
            if position is _UNREADABLE or any(
                isinstance(i, ast.Starred) for i in items
            ):
                items, position = items + [_UNREADABLE], None
            at = len(marks) if position is None else position
            marks = marks[:at] + items + marks[at:]
        elif "pytestmark" in _bound(stmt):
            marks = []
    # Pytest appends decorators, innermost first, to a class's own pytestmark.
    return marks + list(reversed(decorators))


# The classes unittest exports that make a class a TestCase; pytest collects both.
_TESTCASES = frozenset({"unittest.TestCase", "unittest.IsolatedAsyncioTestCase"})


def _imported(stmt):
    """{name: dotted origin} the absolute import *stmt* binds, else {}."""
    if isinstance(stmt, ast.Import):
        return {
            a.asname or a.name.split(".")[0]: a.name
            if a.asname
            else a.name.split(".")[0]
            for a in stmt.names
        }
    if isinstance(stmt, ast.ImportFrom) and stmt.level == 0 and stmt.module:
        return {a.asname or a.name: stmt.module + "." + a.name for a in stmt.names}
    return {}


def _import_resolver(tree, *, guess=False):
    """Resolve names and attributes through this module's direct imports. A name
    rebound, or imported in a block, has no known origin, unless *guess* follows
    those too for a reader that asks what MAY stop a test."""
    bindings: dict[str, str] = {}

    def public(name):
        # unittest re-exports these from the modules that define them.
        for private in ("unittest.case.", "unittest.async_case."):
            if name.startswith(private):
                return "unittest." + name[len(private) :]
        return name

    def resolve(node):
        if isinstance(node, ast.Call):
            return resolve(node.func)
        if isinstance(node, ast.Name):
            return public(bindings.get(node.id, ""))
        if isinstance(node, ast.Attribute):
            base = resolve(node.value)
            return public(base + "." + node.attr) if base else ""
        return ""

    for stmt in tree.body:
        assigned = _plain_assignments(stmt) if guess else []
        origins = {t.id: resolve(v) for t, v in assigned if isinstance(t, ast.Name)}
        for name in _bound(stmt):
            bindings.pop(name, None)
        bindings.update(_imported(stmt) or origins)
    for stmt in ast.walk(tree) if guess else ():
        walrus = isinstance(stmt, ast.NamedExpr)
        given = [(stmt.target, stmt.value)] if walrus else _plain_assignments(stmt)
        local = {t.id: resolve(v) for t, v in given if isinstance(t, ast.Name)}
        for name, origin in {**local, **_imported(stmt)}.items():
            bindings[name] = bindings.get(name) or origin
    return resolve


def _fixture_or_property(stmt, resolve):
    return any(
        resolve(node)
        in ("pytest.fixture", "pytest_asyncio.fixture", "builtins.property")
        or (isinstance(node, ast.Name) and node.id == "property")
        for node in stmt.decorator_list
    )


def _applies(mark, name):
    """Whether the skip or xfail *mark* called *name* applies to its test: True or
    False when literals say so, None when only a run can tell."""
    if name.endswith(".skip") or not isinstance(mark, ast.Call):
        return True
    unit = name.startswith("unittest.")
    # unittest's second positional argument is its reason.
    given = mark.args[: 1 if unit else None]
    given += [k.value for k in mark.keywords if k.arg in ("condition", None)]
    # Pytest evaluates a string as an expression, so its own truth says nothing.
    says = {
        bool(c.value) != name.endswith("Unless")
        if isinstance(c, ast.Constant) and (unit or not isinstance(c.value, str))
        else None
        for c in given
    }
    return True if True in says or not says else None if None in says else False


def _nonrunning_marks(marks, resolve):
    xfail_decided = False
    for node in marks:
        if node is _UNREADABLE:
            return True
        name = resolve(node)
        applies = _applies(node, name)
        if name in ("pytest.mark.skip", "pytest.mark.skipif") and applies:
            return True
        if name != "pytest.mark.xfail" or xfail_decided or applies is False:
            # Pytest moves past false conditions to the next applicable mark.
            continue
        cannot_run = isinstance(node, ast.Call) and any(
            k.arg == "run" and isinstance(k.value, ast.Constant) and not k.value.value
            for k in node.keywords
        )
        if applies and cannot_run:
            return True
        # One that may not apply and cannot run: pytest stops or tries the next.
        xfail_decided = bool(applies) or not cannot_run
    return False


def _unittest_skip(decorators, resolve):
    return any(
        name in ("unittest.skip", "unittest.skipIf", "unittest.skipUnless")
        and _applies(node, name)
        for node, name in ((node, resolve(node)) for node in decorators)
    )


def _case_marks(decorators, outer_marks, resolve):
    """The marks of each parameter case, closest first; none for an empty set."""
    own = list(reversed(decorators))
    cases: list[list[ast.expr]] = [[]]
    for node in own + outer_marks:
        if not (
            isinstance(node, ast.Call) and resolve(node) == "pytest.mark.parametrize"
        ):
            continue
        values = (
            node.args[1]
            if len(node.args) > 1
            else next((k.value for k in node.keywords if k.arg == "argvalues"), None)
        )
        if not isinstance(values, (ast.List, ast.Tuple)):
            continue
        if not values.elts:
            return []
        dimension = []
        for value in values.elts:
            param_marks = []
            if isinstance(value, ast.Call) and resolve(value) == "pytest.param":
                for keyword in value.keywords:
                    if keyword.arg == "marks":
                        param_marks = _mark_items(keyword)
            dimension.append(param_marks)
        cases = [case + marks for case in cases for marks in dimension]
    # Pytest puts parameter marks after function marks but before class/module.
    return [own + marks + outer_marks for marks in cases]


def nonrunning_tests(tree, rule):
    """The tests a skip or an `xfail(run=False)` with no condition, or a literal
    one, always stops. A test under a pytestmark whose order cannot be read is
    reported too; docs/guides/limits-and-troubleshooting.md has the limits."""
    out = set()
    resolve = _import_resolver(tree)
    module_skip = any(
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and resolve(stmt.value) == "pytest.skip"
        and any(
            k.arg == "allow_module_level" and _on(k.value) for k in stmt.value.keywords
        )
        for stmt in tree.body
    )

    for name, stmt, marks, skipped, _ in _test_inventory(tree, rule):
        if (
            module_skip
            or skipped
            or _unittest_skip(stmt.decorator_list, resolve)
            or all(
                _nonrunning_marks(case, resolve)
                for case in _case_marks(stmt.decorator_list, marks, resolve)
            )
        ):
            out.add(name)
    return out


# What ends a test unproven: a call or raise under pytest, unittest or
# tests/optional_deps.py, a mark, and a set-up hook the runner calls by name.
_STOPS = {"skip", "importorskip", "xfail", "SkipTest", "require_or_skip"}
_STOP_MARKS = {"skip", "skipif", "xfail", "skipIf", "skipUnless", "expectedFailure"}
_SETUPS = {"setup_module", "setup_class", "setup_method", "setup_function"}
_SETUPS |= {"setUpModule", "setUpClass", "setUp", "asyncSetUp"}


class _Scope(NamedTuple):
    """A file, or a class with its bases, whose names a test sees. *names* holds the
    definitions of each, a list per base, nearest first, and those of a fixture under
    `@` and the name pytest uses. *runs* is what every test in reach runs, and *stop*
    what may stop the file while it is read."""

    rel: str
    resolve: Callable
    owed: dict
    is_file: bool
    names: dict
    runs: list
    stop: Any = None


def _parts(nodes, closed=()):
    """*nodes* and all below them, but of a definition of a *closed* type only its
    decorators and defaults, and of a `pytest.param` not its own marks."""
    parts = list(nodes)
    for part in parts:
        if isinstance(part, closed):
            args = getattr(part, "args", None)
            parts += getattr(part, "decorator_list", [])
            parts += filter(None, args.defaults + args.kw_defaults) if args else []
        elif isinstance(part, ast.Call) and ast.unparse(part.func).endswith("param"):
            parts += part.args
        else:
            parts += ast.iter_child_nodes(part)
    return parts


def _called(node):
    # A bare decorator, a bare raised class and a named mark are used as calls.
    if isinstance(node, ast.Call):
        return node
    return ast.copy_location(ast.Call(func=node, args=[], keywords=[]), node)


def _scope_of(owners, rel, resolve, owed):
    """The _Scope of a module, or of a class and its bases, in *owners*."""
    names, runs = {}, []
    for owner in owners:
        own = {}
        for part in _parts(owner.body, (*_DEFS, ast.ClassDef)):
            if isinstance(part, (*_DEFS, ast.Assign, ast.AnnAssign)):
                for name in _bound(part):
                    # One in a block may or may not replace the one before it.
                    before = [] if part in owner.body else own.get(name, [])
                    own[name] = [part, *before]
        for name, nodes in own.items():
            names.setdefault(name, []).append(nodes)
    # Of two fixtures with one public name pytest takes the last by attribute first.
    for name, (nodes, *_) in sorted(names.items()):
        runs += [("self", name)] if name in _SETUPS else []
        for mark in [m for n in nodes for m in getattr(n, "decorator_list", ())]:
            if resolve(mark) in ("pytest.fixture", "pytest_asyncio.fixture"):
                given = {k.arg: k.value for k in getattr(mark, "keywords", ())}
                public = "@%s" % (getattr(given.get("name"), "value", None) or name)
                names.setdefault(public, []).insert(0, nodes)
                if "autouse" in given and getattr(given["autouse"], "value", True):
                    runs.append(("fixture", public))
    for one in [stmt for stmt in owner.body if isinstance(stmt, ast.ClassDef)]:
        methods = [node for node in one.body if isinstance(node, _DEFS)]
        names.update({"%s.%s" % (one.name, m.name): [[m]] for m in methods})
    return _Scope(rel, resolve, owed, isinstance(owner, ast.Module), names, runs)


def _stop_of(how, name, view, at, seen):
    """The first stop behind *name*, used in *view[at]* as *how* says. *view* holds
    the scopes a test sees, outermost first: pytest looks a fixture up from the test
    outward, whoever asks for it, and Python a function in the file that calls it."""
    everywhere = range(len(view) if how == "fixture" else at + 1)
    files = [i for i in everywhere if view[i].is_file]
    places = {"fixture": everywhere, "outer": everywhere, "self": [at], "super": [at]}
    for place in reversed(places.get(how, files)):
        found = view[place].names.get(name, [])
        further = how == "super" or (how == "outer" and place == at)
        nodes = sum(found[1:] if further else found[:1], [])
        for node in nodes:
            if (id(node), how == "import") not in seen:
                seen.add((id(node), how == "import"))
                stop = _stop_in(node, view, place, seen, how, name)
                if stop:
                    return stop
        if nodes:
            break
    return None


def _stop_in(node, view, at, seen, how="call", own=""):
    """(where, what) of the first thing in *node* that may stop a test, itself or
    through what it uses. When *how* is "import", for what runs while a file is read,
    a nested function is only defined and a mark only made; when it is a fixture's
    or a test's, the arguments are fixtures, *own* the one it overrides."""
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        node = _called(node.value)
    importing = how == "import"
    then = "import" if importing else "call"
    nodes = node.body if importing and hasattr(node, "body") else [node]
    scope, calls, uses = view[at], [], []
    file = next(s for s in reversed(view[: at + 1]) if s.is_file)
    if how in ("test", "fixture", "outer") and isinstance(node, _DEFS):
        args = node.args
        given = args.posonlyargs + args.args
        given = given[: len(given) - len(args.defaults)]
        pairs = zip(args.kwonlyargs, args.kw_defaults, strict=True)
        given += [arg for arg, default in pairs if default is None]
        asked = ["@" + arg.arg for arg in given]
        uses = [("outer" if one == own else "fixture", one) for one in asked]
    for part in _parts(nodes, (*_DEFS, ast.Lambda) if importing else ()):
        bare = [part.exc] if isinstance(part, ast.Raise) and part.exc else []
        bare += getattr(part, "decorator_list", ())
        calls += [part] if isinstance(part, ast.Call) else map(_called, bare)
    for call in calls:
        func = call.func
        attr, on = getattr(func, "attr", ""), getattr(func, "value", None)
        # A name this file gives to something is read there, with its arguments.
        local = isinstance(func, ast.Name) and func.id in file.names
        name = "" if local else scope.resolve(func)
        home, _, tail = name.removesuffix(".Exception").rpartition(".")
        stops = home in ("pytest", "unittest", "optional_deps") and tail in _STOPS
        if home == "optional_deps":
            # The guard of an extra this project owes fails, never skips.
            extra = [k.value for k in call.keywords if k.arg == "extra"]
            extra = getattr((extra + call.args[1:2] + [None])[0], "value", "")
            stops = stops and "extra:%s" % extra not in scope.owed
        if home in ("pytest.mark", "unittest") and tail in _STOP_MARKS:
            stops = not importing and _applies(call, name) is not False
        if stops or attr == "skipTest":
            return "%s:%d" % (scope.rel, call.lineno), name or attr
        if isinstance(func, ast.Name):
            uses.append((then, func.id))
        elif attr in ("getfixturevalue", "usefixtures") and not importing:
            args = [getattr(arg, "value", None) for arg in call.args]
            uses += [("fixture", "@%s" % arg) for arg in args]
        elif isinstance(on, ast.Call) and ast.unparse(on.func) == "super":
            uses.append(("super", attr))
        elif isinstance(on, ast.Name):
            mine = on.id in ("self", "cls") and not scope.is_file
            uses.append(("self", attr) if mine else (then, "%s.%s" % (on.id, attr)))
    stops = (_stop_of(use, name, view, at, seen) for use, name in uses)
    return next(filter(None, stops), None)


def skip_helpers(tree, rel, inherited):
    """*inherited* with the names the file *rel* adds for the files below it, for
    `skippable_tests` to look up. An `extra:<name>` the caller puts in *inherited*
    names one that is never absent."""
    scope = _scope_of([tree], rel, _import_resolver(tree, guess=True), inherited)
    above = inherited.get("", [])
    stop = _stop_in(tree, [*above, scope], len(above), set(), "import")
    return {**inherited, "": [*above, scope._replace(stop=stop)]}


def skippable_tests(tree, rule, rel, owed, conftest):
    """{test: (where, what)} for each test of the file *rel* that may end without
    a pass; one parameter case nothing may stop is enough to leave it out. *owed*
    names the extras this project always installs; *conftest* gives the tree of the
    `conftest.py` at a path, or None where there is none."""
    inherited = {"extra:" + name: ("", "") for name in owed}
    for end in [i for i, char in enumerate(rel) if char == "/"]:
        above = rel[:end] + "/conftest.py"
        parsed = conftest(above)
        if parsed is not None:
            inherited = skip_helpers(parsed, above, inherited)
    files = skip_helpers(tree, rel, inherited)[""]
    resolve = files[-1].resolve
    out = {}
    for name, node, marks, _, families in _test_inventory(tree, rule):
        view = files + [_scope_of(one, rel, resolve, inherited) for one in families]
        last, seen = len(view) - 1, set()
        stops = [scope.stop for scope in view] + [
            _stop_of(how, one, view, i, seen)
            for i, scope in enumerate(view)
            for how, one in scope.runs
            if i == last or one not in ("setup_function", "setup_method")
        ]
        stops.append(_stop_in(node, view, last, seen, "test"))
        cases = [
            [
                ("%s:%d" % (rel, node.lineno), "an unreadable pytestmark")
                if mark is _UNREADABLE
                else _stop_in(_called(mark), view, last, set())
                for mark in case
            ]
            for case in _case_marks(node.decorator_list, marks, resolve)
        ] or [[("%s:%d" % (rel, node.lineno), "an empty set")]]
        stops += cases[0] if all(map(any, cases)) else []
        out[name] = next(filter(None, stops), None)
    return {name: stop for name, stop in out.items() if stop}


class _Probe:
    """A pytest plugin that records the collection rule once pytest has read
    its ini, then reports collection as already done so no test file is read."""

    rule = None
    inipath = None

    def pytest_configure(self, config):
        self.rule = full_rule(config)
        self.inipath = config.inipath

    def pytest_collection(self, session):
        return True


def collection_rule_from_ini(root, tests_root):
    """The CollectionRule pytest would use for the tests under
    *root*/*tests_root*, read without a running session: pytest starts in
    process, reads its ini as it would for that directory, and collects
    nothing. Raises MarkerError when pytest is not importable, did not
    configure, or found its ini outside *root* (a parent directory's file would
    judge this project by another project's rule)."""
    try:
        import pytest
    except ImportError as exc:
        raise MarkerError(
            "pytest is not importable (%s); install the `dev` extra" % exc
        ) from None
    probe = _Probe()
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        code = pytest.main(
            ["--collect-only", "-q", "--noconftest", "-p", "no:cacheprovider"]
            + ["--rootdir", str(root), os.path.join(str(root), tests_root)],
            plugins=[probe],
        )
    if probe.rule is None or int(code) not in _PYTEST_RAN:
        raise MarkerError(
            "pytest could not read its collection rule for %s (exit %d)"
            % (tests_root, int(code))
        )
    if probe.inipath is not None:
        real_root = os.path.realpath(str(root))
        ini = os.path.realpath(str(probe.inipath))
        if os.path.commonpath([real_root, ini]) != real_root:
            raise MarkerError(
                "pytest read its ini from outside the project (%s); give the "
                "project its own [tool.pytest.ini_options]" % os.path.basename(ini)
            )
    return probe.rule


register_module(__name__, __file__)
