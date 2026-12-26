"""
title: Run-state reset test — every module global a check changes is one run_checks resets
summary: Reads scripts/check_structure.py for module-level names that a function rebinds or changes in place by name, and holds each to the names run_checks gives a fresh value before its first check. A change made through another name, a parameter, an attribute or a nested container is not seen.
"""

import ast
from pathlib import Path

import check_structure as cs
import pytest

_CHANGERS = frozenset(
    [
        "add",
        "append",
        "clear",
        "discard",
        "extend",
        "insert",
        "pop",
        "popitem",
        "remove",
        "setdefault",
        "update",
    ]
)


def _changed_globals(source):
    """Module-level names of *source* that some function rebinds through
    global, or changes in place without holding a local of the same name."""
    tree = ast.parse(source)
    bound = set()
    for node in tree.body:
        targets = getattr(node, "targets", [getattr(node, "target", None)])
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            bound |= {t.id for t in targets if isinstance(t, ast.Name)}
    changed = set()
    for func in _functions(tree):
        _scan(func, bound, frozenset(), changed)
    return changed


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _functions(node):
    """The functions directly inside *node*: not those nested in another one."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _FUNCTIONS):
            yield child
        else:
            yield from _functions(child)


def _own(func):
    """Every node of *func* outside the functions nested in it."""
    pending = list(ast.iter_child_nodes(func))
    while pending:
        node = pending.pop()
        if not isinstance(node, _FUNCTIONS):
            yield node
            pending.extend(ast.iter_child_nodes(node))


def _scan(func, bound, outer, changed):
    """Add to *changed* the names of *bound* that *func* or a function nested in
    it changes; *outer* holds the locals of the functions around it."""
    nodes = list(_own(func))
    declared = {n for g in nodes if isinstance(g, ast.Global) for n in g.names}
    local = {a.arg for a in nodes if isinstance(a, ast.arg)} | outer
    local |= {n.id for n in nodes if isinstance(n, ast.Name) and _stored(n)}
    local -= declared
    changed |= declared & bound
    changed |= ({_changed_in_place(node) for node in nodes} & bound) - local
    for inner in _functions(func):
        _scan(inner, bound, local, changed)


def _reset_names(source):
    """The globals run_checks assigns in its own body before its first try,
    which is where the checks run."""
    (run,) = [
        node
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name == "run_checks"
    ]
    kinds = [isinstance(node, ast.Try) for node in run.body]
    assert any(kinds), "run_checks has no try: name where its checks start"
    before = run.body[: kinds.index(True)]
    declared = {n for g in before if isinstance(g, ast.Global) for n in g.names}
    return declared & {
        target.id
        for node in before
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def _stored(name):
    return isinstance(name.ctx, (ast.Store, ast.Del))


def _changed_in_place(node):
    """The plain name *node* changes in place, else None."""
    if isinstance(node, ast.Subscript) and _stored(node):
        held = node.value
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in _CHANGERS
    ):
        held = node.func.value
    else:
        return None
    return held.id if isinstance(held, ast.Name) else None


def test_run_checks_resets_every_global_a_check_changes():
    source = Path(cs.__file__).read_text(encoding="utf-8")
    changed = _changed_globals(source)
    assert {"errors", "_CONFIG_READ", "_RUN_MEMO"} <= changed
    kept = changed - _reset_names(source)
    assert not kept, (
        "run_checks does not reset these, so one run's answer reaches the next: %s"
        " -- declare each global in run_checks and give it a fresh value there"
        % sorted(kept)
    )


def test_a_new_global_the_reset_forgets_is_found():
    source = Path(cs.__file__).read_text(encoding="utf-8")
    source += "\n_NEWCOMER = {}\n\ndef _new():\n    _NEWCOMER['a'] = 1\n"
    kept = _changed_globals(source) - _reset_names(source)
    assert kept == {"_NEWCOMER"}


def test_a_declared_global_with_no_fresh_value_is_not_reset():
    source = (
        "def run_checks():\n    global _SEEN, _LATE, _FRESH\n    _FRESH = {}\n"
        "    try:\n        check()\n    finally:\n        _LATE = None\n    _SEEN = {}\n"
    )
    assert _reset_names(source) == {"_FRESH"}


@pytest.mark.parametrize(
    "body",
    [
        "global _SEEN; _SEEN = {}",
        "_SEEN['a'] = 1",
        "_SEEN['a'] += 1",
        "del _SEEN['a']",
        "_SEEN.update(a=1)",
        "_SEEN.setdefault('a', 1)",
    ],
)
def test_the_finder_sees_each_kind_of_change(body):
    source = "_SEEN = {}\n\ndef check():\n    %s\n" % body
    assert _changed_globals(source) == {"_SEEN"}


@pytest.mark.parametrize(
    "source",
    [
        "_SEEN = {}\ndef check(_SEEN):\n    _SEEN['a'] = 1\n",
        "_SEEN = {}\ndef check():\n    _SEEN = {}\n    _SEEN['a'] = 1\n",
        "_SEEN = {}\ndef check():\n    return _SEEN.get('a')\n",
        "_SEEN = {}\ndef check(_SEEN):\n    def inner():\n        _SEEN['a'] = 1\n",
    ],
)
def test_the_finder_leaves_locals_and_reads_alone(source):
    assert _changed_globals(source) == set()


@pytest.mark.parametrize(
    "source",
    [
        "_SEEN = {}\ndef check():\n    _SEEN['a'] = 1\n    def inner(_SEEN):\n"
        "        pass\n",
        "_SEEN = {}\ndef check():\n    def inner():\n        _SEEN['a'] = 1\n",
        "_SEEN = {}\nclass Check:\n    def run(self):\n        _SEEN['a'] = 1\n",
    ],
)
def test_the_finder_reads_nested_functions_apart(source):
    assert _changed_globals(source) == {"_SEEN"}
