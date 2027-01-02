"""
title: Integration — the generator's own entry points stay wired up
kind: tests
layer: n/a
summary: Guards the ways a new project is generated: `make new` must give copier a real template path and refuse uncommitted changes, and CI must install copier so its tests never skip. This file needs no optional package, so it never skips itself.

Copier records the path exactly as given. A plain `.` would point at the generated
project itself, and `copier update` would crash there. A dirty template would record a
commit that exists only in copier's temporary clone.

The case that plants a red collection runs only in a private user namespace. It skips
where the host cannot make one, and fails on any other fault.
"""

import argparse
import ast
import errno
import importlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import config_loader
import pytest
from child_env import build_child_env

import ci_adapters
import optional_deps
import source_tree
from copier_collection import PREFIX
from script_copy import copy_with_imports

_ROOT = Path(__file__).resolve().parents[2]

# Self-neutralising downstream. `_exclude` prunes these modules at GENERATION, but
# copier's `_exclude` can never retire a file on `copier update` — it renders the old
# template copy with the UNION of the old and new excludes precisely so nothing is
# deleted (copier/_main.py). So a project generated BEFORE the prune landed still ships
# them, and `copier update` hands it the newer ci.yml that installs the `template`
# extra and declares it required — turning its CI red via the very update meant
# to fix CI (measured: 6 of 8 failed). A meta-test only means anything where a
# `copier.yml` exists, so say so here rather than relying on pruning alone.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (_ROOT / "copier.yml").is_file(),
        reason="not a copier template — this is a generated project",
    ),
]


def _make_n_new(**overrides):
    """The `new` recipe as make would run it — expanded, but not executed."""
    argv = ["make", "-n", "new", "DEST=probe-dest-never-created"]
    argv += ["%s=%s" % kv for kv in overrides.items()]
    r = subprocess.run(argv, cwd=str(_ROOT), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def _recipe_line(stdout, needle):
    """One expanded recipe line (backslash continuations rejoined) containing needle."""
    lines = stdout.splitlines()
    hits = [i for i, ln in enumerate(lines) if needle in ln]
    assert len(hits) == 1, "expected exactly one %r line in:\n%s" % (needle, stdout)
    i = hits[0]
    block = [lines[i]]
    while block[-1].rstrip().endswith("\\"):
        i += 1
        block.append(lines[i])
    return "\n".join(block)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_make_new_hands_copier_a_resolvable_template_path():
    """`make new` is keel's advertised generator entry point, and copier stores the
    source argument verbatim in the generated project's `.copier-answers.yml`. With
    a relative argument the recorded origin is re-resolved against the *project's*
    cwd on update: copier clones the project as if it were the template and git dies
    with `pathspec '<keel sha>' did not match any file(s) known to git` — a raw
    plumbum traceback, no diagnostic. So the argument must be absolute and must
    actually be this template (`copier.yml` present)."""
    argv = shlex.split(_recipe_line(_make_n_new(), "copier copy"))
    # `copier copy [options] SRC DEST` — take SRC positionally from the end rather
    # than as "the word after `copy`", which broke the moment --vcs-ref was added.
    assert argv[-1] == "probe-dest-never-created", (
        "DEST is not the last argument of the copy recipe: %r" % argv
    )
    src = Path(argv[-2])

    assert src.is_absolute(), (
        "`make new` passes copier the relative template path %r; copier records it "
        "verbatim as _src_path, so `copier update` in the generated project resolves "
        "it against the project and fails" % str(src)
    )
    assert src.resolve() == _ROOT.resolve()
    assert (src / "copier.yml").is_file(), (
        "%s is not a copier template root (no copier.yml)" % src
    )


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_make_new_pins_the_template_revision_it_generates_from():
    """With no `--vcs-ref`, copier does not use HEAD — `Template.ref` is None and it
    resolves `self.ref or get_latest_tag(...)` (copier/_template.py), i.e. the newest
    TAG. Harmless only while keel has no tags; the moment `v0.1.0` is cut (the
    outstanding pass-1 item) `make new` starts generating from the tag, so a
    maintainer smoke-testing a template change gets a project that silently does not
    contain it. Every automated copier test already pins `vcs_ref="HEAD"`; the shipped
    recipe must be explicit too, and overridable for a release smoke-test."""
    line = _recipe_line(_make_n_new(), "copier copy")
    argv = shlex.split(line)

    assert "--vcs-ref" in argv, (
        "`make new` passes copier no --vcs-ref, so once keel is tagged it generates "
        "from the newest tag instead of the working checkout:\n" + line
    )
    assert argv[argv.index("--vcs-ref") + 1] == "HEAD", (
        "the default template revision must be HEAD (the checkout the user is "
        "looking at), not %r" % argv[argv.index("--vcs-ref") + 1]
    )

    # ...and overridable, so cutting a release can smoke-test the tag itself.
    pinned = shlex.split(_recipe_line(_make_n_new(VCS_REF="v9.9.9"), "copier copy"))
    assert pinned[pinned.index("--vcs-ref") + 1] == "v9.9.9", (
        "VCS_REF= does not override the default revision"
    )


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_make_new_starts_copier_under_the_child_environment_allowlist(
    tmp_path: Path,
) -> None:
    """The recipe line itself runs, with a stand-in for copier: a variable nobody
    declared, which may be a credential, never reaches copier or a template task."""
    (tmp_path / "copier.py").write_text(
        "import os, sys\n"
        "print(sys.argv[1], os.environ.get('KEEL_TEST_NOT_ALLOWLISTED', 'unset'))\n",
        encoding="utf-8",
    )
    copy_with_imports(tmp_path, _ROOT, ["scripts/child_exec.py"])
    (tmp_path / "config").mkdir()
    shutil.copy(_ROOT / "config" / "project.json", tmp_path / "config")
    argv = shlex.split(_recipe_line(_make_n_new(PY=sys.executable), "--vcs-ref"))
    run = subprocess.run(
        argv,
        cwd=str(tmp_path),
        env=build_child_env(extra={"KEEL_TEST_NOT_ALLOWLISTED": "leaked"}),
        capture_output=True,
        text=True,
    )
    assert (run.returncode, run.stdout) == (0, "copy unset\n"), run.stderr


@pytest.mark.skipif(
    shutil.which("make") is None or shutil.which("git") is None,
    reason="needs make and git",
)
def test_make_new_refuses_a_template_that_is_not_a_git_checkout(tmp_path):
    """`git status --porcelain 2>/dev/null` prints nothing AND discards rc=128 outside
    a repository, so the dirty-tree guard read a ZIP download or an
    `rsync --exclude=.git` copy as *clean* and generated happily. copier then records
    no `_commit` at all and the project can never `copier update` — the exact harm the
    guard exists to prevent, waved through by the guard itself. Being repo-less is not
    a dirtiness question, so ALLOW_DIRTY must NOT override it."""
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    guard = _recipe_line(_make_n_new(), "rev-parse")

    r = subprocess.run(
        ["sh", "-c", guard], cwd=str(plain), capture_output=True, text=True
    )
    assert r.returncode == 2, (
        "`make new` does not refuse a non-git template, so it hands the user a "
        "project with no recorded `_commit` and no way to update:\n"
        + r.stdout
        + r.stderr
    )
    assert "git" in r.stdout.lower(), "the refusal must say what is wrong"

    forced = subprocess.run(
        ["sh", "-c", _recipe_line(_make_n_new(ALLOW_DIRTY="1"), "rev-parse")],
        cwd=str(plain),
        capture_output=True,
        text=True,
    )
    assert forced.returncode == 2, (
        "ALLOW_DIRTY=1 overrode the not-a-git-checkout refusal; it is an escape hatch "
        "for uncommitted work, and no amount of it can produce a `_commit`"
    )


@pytest.mark.skipif(
    shutil.which("make") is None or shutil.which("git") is None,
    reason="needs make and git",
)
def test_make_new_refuses_a_dirty_template(tmp_path):
    """The other half of the resolvable-origin contract. From a dirty template copier
    commits the working changes into its own throwaway clone and records THAT sha as
    `_commit` — a commit no clone of keel has ever seen, so the generated project dies
    on the same `pathspec ... did not match` as the relative-path bug. `make new` must
    refuse, with an `ALLOW_DIRTY=1` escape hatch for template authors iterating.

    Drives the real recipe text against real git repos rather than pinning a string."""

    def run_guard(stdout, cwd):
        return subprocess.run(
            ["sh", "-c", _recipe_line(stdout, "git status --porcelain")],
            cwd=str(cwd),
            capture_output=True,
            text=True,
        )

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=str(repo), capture_output=True, text=True)

    clean = run_guard(_make_n_new(), repo)
    assert clean.returncode == 0, "the guard rejects a CLEAN tree:\n" + clean.stdout

    (repo / "wip.txt").write_text("uncommitted work\n")
    dirty = run_guard(_make_n_new(), repo)
    assert dirty.returncode == 2, (
        "`make new` does not refuse a dirty template, so it can hand the user a project "
        "whose `_commit` exists only in copier's throwaway clone:\n" + dirty.stdout
    )
    assert "ALLOW_DIRTY" in dirty.stdout, "the refusal must name its escape hatch"

    allowed = run_guard(_make_n_new(ALLOW_DIRTY="1"), repo)
    assert allowed.returncode == 0, "ALLOW_DIRTY=1 must override the refusal"


def _shipped_ci_steps():
    """{adapter name: its steps} for every CI adapter keel ships, the GitLab one
    read from its `.jinja` twin (tests/ci_adapters.py shipped)."""
    adapters = ci_adapters.shipped(_ROOT)
    assert adapters, (
        "keel ships no CI adapter of config/project.json ci_pipeline.adapters"
    )
    return {
        name: ci_adapters.adapter_steps(path, name) for name, path in adapters.items()
    }


def test_ci_installs_the_optional_template_extra():
    """`template = ["copier>=9"]` is an optional extra. Until CI installs it, every
    copier test skips and the generation/update gates are decorative. Held for
    every CI adapter keel ships."""
    for name, steps in _shipped_ci_steps().items():
        installs = [s["run"] for s in steps if "pip install -e" in s["run"]]
        assert installs, "%s no longer does an editable install of the project" % name
        assert any("template" in run for run in installs), (
            "no %s step installs the `template` extra, so copier is absent and every "
            "tests/integration/test_copier_*.py silently skips:\n"
            % name
            + "\n".join(installs)
        )


def test_ci_declares_the_template_surface_required_for_the_suite():
    """Installing the extra is not enough: a broken install would degrade back to a
    silent skip. The suite step must declare the `template` surface required so a
    missing copier is a hard collection error in CI (a bare local clone leaves the
    declaration unset and still skips gracefully). Held for every CI adapter keel
    ships.

    Named surface, not just "the variable is present": declaring `dev,transport` and
    quietly dropping `template` would satisfy a mere-presence check while putting the
    generation and update gates straight back to sleep."""
    for name, steps in _shipped_ci_steps().items():
        suite = [s for s in steps if s["run"] == "make test"]
        assert len(suite) == 1, "expected exactly one `make test` step in %s" % name
        env = suite[0]["env"]
        assert "KEEL_REQUIRED_EXTRAS" in env, (
            "the %s step that runs the suite declares no required surfaces, so a "
            "missing `template` extra would skip the copier tests instead of "
            "failing: %s" % (name, env)
        )
        assert "template" in env["KEEL_REQUIRED_EXTRAS"].split(","), (
            "the %s suite step declares required surfaces but not `template`, so the "
            "copier generation/update gates can silently skip in CI again: %s"
            % (name, env)
        )


_IMPORT_CALLS = {"importorskip", "import_module", "__import__"}

# How a copier load in a test module reaches copier.
_ROUTED = "routed"  # optional_deps.importorskip(..., extra="template")
_SKIPS = "skips"  # any other importorskip, which CI's declaration cannot reach
_PLAIN = "plain"  # an import statement, importlib.import_module or __import__
_UNRESOLVED = "unresolved"  # an import call whose callee the scan cannot name

# The import functions a callee can resolve to, by qualified name.
_CALLEE_KINDS = {
    "importlib.import_module": _PLAIN,
    "__import__": _PLAIN,
    "builtins.__import__": _PLAIN,
    "pytest.importorskip": _SKIPS,
}
_ROUTED_CALLEE = "optional_deps.importorskip"
# The parameter each import function takes the module name in, by keyword.
_MODULE_KEYWORDS = {"module", "modname", "name"}
_COPIER_MODULE = re.compile(r"copier(\.[A-Za-z_]\w*)*")
# A name bound to something the scan cannot name: a parameter, a loop target,
# a call's result, or two different bindings in one scope.
_UNKNOWN = "<unknown>"
_DEF = "<def>"  # a function or class this module defines
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPE_NODES = (*_FUNCTIONS, ast.ClassDef, ast.Lambda, ast.Module)


def _is_copier(name):
    return _COPIER_MODULE.fullmatch(name) is not None


class _Scope:
    """The names one module, class, function or lambda body binds."""

    def __init__(self, node, parent):
        self.node = node
        self.parent = parent
        self.names = {}

    def bind(self, name, value):
        self.names.setdefault(name, []).append(value)


def _outer_parts(node):
    """The parts of a def, class or lambda that run where it is written."""
    parts = list(getattr(node, "decorator_list", []))
    if isinstance(node, ast.ClassDef):
        return parts + node.bases + [kw.value for kw in node.keywords]
    defaults = node.args.defaults + [d for d in node.args.kw_defaults if d]
    return parts + defaults


def _direct_bindings(node):
    """The (name, value) pairs *node* binds itself, and the nodes under it
    that may bind more."""
    if isinstance(node, ast.Import):
        heads = [(a, a.name.split(".")[0]) for a in node.names]
        return [(a.asname or h, a.name if a.asname else h) for a, h in heads], []
    if isinstance(node, ast.ImportFrom):
        prefix = "." * node.level + (node.module or "")
        return [
            (a.asname or a.name, "%s.%s" % (prefix, a.name)) for a in node.names
        ], []
    if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = [(t.id, node.value) for t in targets if isinstance(t, ast.Name)]
        rest = [t for t in targets if not isinstance(t, ast.Name)]
        return names, [*rest, node.value]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return [(name, _UNKNOWN) for name in node.names], []
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return [(node.id, _UNKNOWN)], []
    # An except handler or a match capture binds its name to what was raised
    # or matched, which the scan cannot name.
    name = getattr(node, "name", None)
    bound = [(name, _UNKNOWN)] if isinstance(name, str) else []
    return bound, list(ast.iter_child_nodes(node))


def _scopes(tree):
    """Each scope node in *tree* mapped to the _Scope of the names it binds."""
    scopes = {}

    def build(node, parent):
        scope = scopes[node] = _Scope(node, parent)
        if not isinstance(node, (ast.Module, ast.ClassDef)):
            args = node.args
            for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                scope.bind(arg.arg, _UNKNOWN)
            for arg in (args.vararg, args.kwarg):
                if arg is not None:
                    scope.bind(arg.arg, _UNKNOWN)
        pending = list(node.body) if isinstance(node.body, list) else [node.body]
        while pending:
            child = pending.pop()
            if isinstance(child, _SCOPE_NODES):
                if not isinstance(child, ast.Lambda):
                    scope.bind(child.name, _DEF)
                pending.extend(_outer_parts(child))
                build(child, scope)
                continue
            names, rest = _direct_bindings(child)
            for name, value in names:
                scope.bind(name, value)
            pending.extend(rest)

    build(tree, None)
    return scopes


def _resolve(name, scope, seen):
    """What *name* refers to where *scope* reads it, as _qualified returns."""
    current = scope
    while current is not None:
        # A class body's names are not visible inside the methods it defines.
        visible = current is scope or not isinstance(current.node, ast.ClassDef)
        if visible and name in current.names:
            values = set()
            for value in current.names[name]:
                if isinstance(value, ast.expr):
                    value = (
                        _UNKNOWN
                        if id(value) in seen
                        else _qualified(value, current, seen | {id(value)})
                    )
                values.add(value)
            return values.pop() if len(values) == 1 else _UNKNOWN
        current = current.parent
    return "__import__" if name == "__import__" else None


def _qualified(expr, scope, seen=frozenset()):
    """The dotted name *expr* refers to; _UNKNOWN when it is bound to something
    the scan cannot name, None when nothing in the module binds it."""
    if isinstance(expr, ast.Name):
        return _resolve(expr.id, scope, seen)
    if isinstance(expr, ast.Attribute):
        base = _qualified(expr.value, scope, seen)
        if base is None:
            return None
        return _UNKNOWN if base in (_UNKNOWN, _DEF) else "%s.%s" % (base, expr.attr)
    return _UNKNOWN


def _argument(call, position, keywords):
    """The string constant *call* passes at *position* or by one of *keywords*."""
    values = [kw.value for kw in call.keywords if kw.arg in keywords]
    if len(call.args) > position:
        values.append(call.args[position])
    if len(values) == 1 and isinstance(values[0], ast.Constant):
        value = values[0].value
        return value if isinstance(value, str) else None
    return None


def _is_routed_callee(callee):
    return callee == _ROUTED_CALLEE or callee.endswith("." + _ROUTED_CALLEE)


def _load_kind(node, scope):
    """How *node* loads copier or a copier submodule, or None when it does not."""
    if isinstance(node, ast.Import):
        return _PLAIN if any(_is_copier(a.name) for a in node.names) else None
    if isinstance(node, ast.ImportFrom):
        return _PLAIN if node.level == 0 and _is_copier(node.module or "") else None
    if not isinstance(node, ast.Call):
        return None
    # A module name computed at run time cannot be read here, so such a call is
    # not judged; the named-modules backstop in the contract test still holds
    # the two gate modules.
    module = _argument(node, 0, _MODULE_KEYWORDS)
    if module is None or not _is_copier(module):
        return None
    callee = _qualified(node.func, scope)
    if callee in _CALLEE_KINDS:
        return _CALLEE_KINDS[callee]
    if callee not in (None, _UNKNOWN, _DEF) and _is_routed_callee(callee):
        extra = _argument(node, 1, {"extra"})
        return _ROUTED if extra == "template" else _SKIPS
    # A bare name bound to something unnamed, such as an alias assigned from a
    # call or a parameter, may be an import function, so it fails closed; so
    # does any callee spelled like one that resolves to nothing known.
    if callee == _UNKNOWN and isinstance(node.func, ast.Name):
        return _UNRESOLVED
    spelled = getattr(node.func, "attr", getattr(node.func, "id", None))
    return _UNRESOLVED if spelled in _IMPORT_CALLS else None


def _routes(stmt, scope):
    """Whether *stmt* is itself a routed copier load, run whenever it is reached."""
    value = getattr(stmt, "value", None)
    plain_statement = isinstance(stmt, (ast.Expr, ast.Assign, ast.AnnAssign))
    return (
        plain_statement
        and isinstance(value, ast.Call)
        and _load_kind(value, scope) == _ROUTED
    )


def _copier_loads(text):
    """Each copier load in *text* as (line, kind, ok), in source order.

    A routed load is ok. A plain load is ok when a routed load runs before it
    on every path that reaches it. Any other load is not ok.
    """
    # A module that only names copier in a string, such as the render scan in
    # test_copier_ship_set.py, loads nothing, so it has no loads to judge.
    tree = ast.parse(text)
    scopes = _scopes(tree)
    loads = set()

    def body(stmts, scope, sink, relying, *, guarded):
        # A function runs when it is called, which for a test is after the
        # module has finished importing, so a function defined here starts
        # guarded when this body is guarded by its end.
        end = guarded or any(_routes(s, scope) for s in stmts)
        block(stmts, guarded, scope, end, relying, sink)

    def relies(fn, relying):
        # Whether *fn* reaches a plain load, itself or through a function it
        # calls, when it is called before any guard has run.
        dry = set()
        body(fn.body, scopes[fn], dry, relying, guarded=False)
        return any(kind == _PLAIN and not ok for _, _, kind, ok in dry)

    def block(stmts, guarded, scope, deferred, relying, sink):
        # A routed load guards the statements after it in its block. One under
        # an if, a try or a loop guards only that inner block, because it may
        # not run.
        defs = [s for s in stmts if isinstance(s, _FUNCTIONS)]
        while True:  # each pass reaches one more link of a helper chain
            more = relying | {s.name for s in defs if relies(s, relying)}
            if more == relying:
                break
            relying = more
        now = guarded
        for stmt in stmts:
            if isinstance(stmt, (*_FUNCTIONS, ast.ClassDef)):
                for part in _outer_parts(stmt):
                    visit(part, now, scope, deferred, relying, sink)
            if isinstance(stmt, _FUNCTIONS):
                body(stmt.body, scopes[stmt], sink, relying, guarded=deferred)
            elif isinstance(stmt, ast.ClassDef):
                inner = scopes[stmt]
                ends = now or any(_routes(s, inner) for s in stmt.body)
                block(stmt.body, now, inner, deferred or ends, relying, sink)
            else:
                visit(stmt, now, scope, deferred, relying, sink)
            now = now or _routes(stmt, scope)

    def visit(node, guarded, scope, deferred, relying, sink):
        # A lambda is judged where it is written, not where it is called.
        scope = scopes.get(node, scope) if isinstance(node, ast.Lambda) else scope
        kind = _load_kind(node, scope)
        if kind is not None:
            ok = kind == _ROUTED or (kind == _PLAIN and guarded)
            sink.add((node.lineno, node.col_offset, kind, ok))
        # A call made before the guard, here or in a decorator or a default
        # that runs where its def stands, to a function that reaches a plain
        # load runs that load unguarded, so the call is the fault.
        called = getattr(getattr(node, "func", None), "id", None)
        if isinstance(node, ast.Call) and called in relying and not guarded:
            sink.add((node.lineno, node.col_offset, _PLAIN, False))
        for _, child in ast.iter_fields(node):
            if isinstance(child, list) and child and isinstance(child[0], ast.stmt):
                block(child, guarded, scope, deferred, relying, sink)
            elif isinstance(child, list):
                for item in child:
                    if isinstance(item, ast.AST):
                        visit(item, guarded, scope, deferred, relying, sink)
            elif isinstance(child, ast.AST):
                visit(child, guarded, scope, deferred, relying, sink)

    body(tree.body, scopes[tree], loads, frozenset(), guarded=False)
    return [(line, kind, ok) for line, _, kind, ok in sorted(loads)]


_ROUTE = 'optional_deps.importorskip("copier", extra="template")'

_LOAD_CASES = {
    "import": ("import copier\n", [(_PLAIN, False)]),
    "import_submodule_alias": ("import copier.vcs as v\n", [(_PLAIN, False)]),
    "from_import": ("from copier import run_copy\n", [(_PLAIN, False)]),
    "import_module": (
        'import importlib\nm = importlib.import_module("copier")\n',
        [(_PLAIN, False)],
    ),
    "dunder_import": ('__import__("copier")\n', [(_PLAIN, False)]),
    "routed": ("import optional_deps\ncopier = %s\n" % _ROUTE, [(_ROUTED, True)]),
    "routed_submodule": (
        "import optional_deps\n"
        't = optional_deps.importorskip("copier._tools", extra="template")\n',
        [(_ROUTED, True)],
    ),
    "routed_positional_extra": (
        'import optional_deps\noptional_deps.importorskip("copier", "template")\n',
        [(_ROUTED, True)],
    ),
    "routed_keywords": (
        "import optional_deps\n"
        'optional_deps.importorskip(module="copier", extra="template")\n',
        [(_ROUTED, True)],
    ),
    "routed_alias": (
        "import optional_deps as deps\n"
        'deps.importorskip("copier", extra="template")\nimport copier\n',
        [(_ROUTED, True), (_PLAIN, True)],
    ),
    "routed_from_import": (
        "from optional_deps import importorskip\n"
        'importorskip("copier", extra="template")\n',
        [(_ROUTED, True)],
    ),
    "other_extra": (
        'import optional_deps\noptional_deps.importorskip("copier", extra="docs")\n',
        [(_SKIPS, False)],
    ),
    "pytest_skip": (
        'import pytest\ncopier = pytest.importorskip("copier")\n',
        [(_SKIPS, False)],
    ),
    "aliased_pytest_skip": (
        'from pytest import importorskip as skip\nskip("copier")\n',
        [(_SKIPS, False)],
    ),
    "assigned_alias": (
        'import pytest\nload = pytest.importorskip\nload("copier")\n',
        [(_SKIPS, False)],
    ),
    "alias_rebound_in_another_scope": (
        'from pytest import importorskip as load\nload("copier")\n'
        "def test_other():\n    from json import loads as load\n",
        [(_SKIPS, False)],
    ),
    "alias_bound_two_ways": (
        "from optional_deps import importorskip as load\nimport pytest\n"
        'load = pytest.importorskip\nload("copier", extra="template")\n',
        [(_UNRESOLVED, False)],
    ),
    "parameter_callee": (
        'def test_x(load):\n    load("copier")\n',
        [(_UNRESOLVED, False)],
    ),
    "aliased_import_module": (
        'from importlib import import_module as load\nload("copier")\n',
        [(_PLAIN, False)],
    ),
    "keyword_import": (
        'import importlib\nimportlib.import_module(name="copier")\n',
        [(_PLAIN, False)],
    ),
    "unrelated_method": ('registry.import_module("copier")\n', [(_UNRESOLVED, False)]),
    "guard_then_import": (
        "import optional_deps\n%s\nimport copier\n" % _ROUTE,
        [(_ROUTED, True), (_PLAIN, True)],
    ),
    "import_before_guard": (
        "import optional_deps\nimport copier\n%s\n" % _ROUTE,
        [(_PLAIN, False), (_ROUTED, True)],
    ),
    "conditional_guard": (
        "import optional_deps\nif False:\n    %s\nimport copier\n" % _ROUTE,
        [(_ROUTED, True), (_PLAIN, False)],
    ),
    "deferred_guard": (
        "import optional_deps\ndef _g():\n    %s\nimport copier\n" % _ROUTE,
        [(_ROUTED, True), (_PLAIN, False)],
    ),
    "guard_in_test_function": (
        "import optional_deps\n"
        "def test_x():\n    %s\n    from copier import run_copy\n" % _ROUTE,
        [(_ROUTED, True), (_PLAIN, True)],
    ),
    "module_guard_reaches_function": (
        "import optional_deps\n%s\ndef f():\n    import copier\n" % _ROUTE,
        [(_ROUTED, True), (_PLAIN, True)],
    ),
    "module_guard_after_test": (
        "import optional_deps\ndef test_copy():\n    import copier\n%s\n" % _ROUTE,
        [(_PLAIN, True), (_ROUTED, True)],
    ),
    "method_before_module_guard": (
        "import optional_deps\n"
        "class TestX:\n    def test_a(self):\n        import copier\n%s\n" % _ROUTE,
        [(_PLAIN, True), (_ROUTED, True)],
    ),
    "function_called_before_guard": (
        "import optional_deps\ndef load():\n    import copier\nload()\n%s\n" % _ROUTE,
        [(_PLAIN, True), (_PLAIN, False), (_ROUTED, True)],
    ),
    "nested_function_called_before_guard": (
        "import optional_deps\ndef test_x():\n"
        "    def load():\n        import copier\n    load()\n    %s\n" % _ROUTE,
        [(_PLAIN, True), (_PLAIN, False), (_ROUTED, True)],
    ),
    "helper_in_decorator_before_guard": (
        "import optional_deps\nimport pytest\ndef cases():\n"
        "    from copier import run_copy\n    return [run_copy]\n"
        '@pytest.mark.parametrize("copy", cases())\n'
        "def test_copy(copy):\n    pass\n%s\n" % _ROUTE,
        [(_PLAIN, True), (_PLAIN, False), (_ROUTED, True)],
    ),
    "helper_in_default_before_guard": (
        "import optional_deps\ndef load():\n    import copier\n"
        "def test_copy(copier=load()):\n    pass\n%s\n" % _ROUTE,
        [(_PLAIN, True), (_PLAIN, False), (_ROUTED, True)],
    ),
    "helper_chain_called_before_guard": (
        "import optional_deps\ndef load():\n    import copier\n"
        "def build():\n    return load()\nbuild()\n%s\n" % _ROUTE,
        [(_PLAIN, True), (_PLAIN, False), (_ROUTED, True)],
    ),
    "helper_called_from_conditional_test": (
        "import optional_deps\ndef helper():\n    import copier\n"
        "if True:\n    def test_copy():\n        helper()\n%s\n" % _ROUTE,
        [(_PLAIN, True), (_ROUTED, True)],
    ),
    "no_guard_anywhere": (
        "def test_copy():\n    import copier\n",
        [(_PLAIN, False)],
    ),
    "string_only": ('names = {"copier"}\n', []),
    "string_call_argument": (
        'raise ValueError("copier.yml: top level is not a mapping")\n',
        [],
    ),
    "relative_import": ("from .copier import x\n", []),
    "other_package": ("import copierish\n", []),
}


@pytest.mark.parametrize(
    ("text", "loads"), list(_LOAD_CASES.values()), ids=list(_LOAD_CASES)
)
def test_each_copier_load_is_classified_by_how_it_reaches_copier(text, loads):
    assert [(kind, ok) for _, kind, ok in _copier_loads(text)] == loads


def _test_modules(root):
    """Every `test_*.py` under the checkout *root* tests/, sorted."""
    return source_tree.glob_outside_left_out(root, root / "tests", "**/test_*.py")


def test_copier_test_modules_hard_fail_when_the_surface_is_required():
    """Both halves of the guard live in the test modules themselves: whatever guards
    the `copier` import must route through `optional_deps`, or CI's declaration
    reaches a module that ignores it and the skip comes back.

    (The general "no module may silently skip a dependency CI installs" scan is in
    test_gate_scope.py, which ships downstream; this pins the two modules whose skip
    would specifically decommission the template's own gates.)"""
    guarded = []
    for path in _test_modules(_ROOT):
        # Skip THIS file. Its detector cases load copier in strings it parses,
        # and its own scan must not count itself as a guarded module: that made
        # `guarded` permanently non-empty and the backstop below unfireable.
        # Deleting every real copier test module left this test green
        # (measured: `1 passed`).
        if path.resolve() == Path(__file__).resolve():
            continue
        loads = _copier_loads(path.read_text())
        if not loads:
            continue
        guarded.append(path.name)
        faults = [(line, kind) for line, kind, ok in loads if not ok]
        assert not faults, (
            "%s loads copier where CI's required-surface declaration cannot reach "
            'it: each load must be optional_deps.importorskip(..., extra="template") '
            "or follow one that runs before it in its own block or an enclosing "
            "one, and nothing may skip copier another way. (line, kind): %s"
            % (path.name, faults)
        )
    # Named explicitly, not just "something was found": a rename or a rewrite that
    # drops the guard must be a failure, not a quietly smaller set.
    missing = {"test_copier_generation.py", "test_copier_update.py"} - set(guarded)
    assert not missing, (
        "these copier test modules no longer guard copier through optional_deps, so "
        "they can silently skip in CI again: %s (found: %s)"
        % (sorted(missing), guarded)
    )


# copier's `multiselect:` question type landed in 9.1.0. `_min_copier_version` exists
# to convert "your copier is too old" into copier's own clear message; declaring a
# floor BELOW the oldest release that can actually render this template turns the
# gate into a lie — 9.0.1 passes it and then dies with the exact mystery error the
# gate advertises preventing (`ValueError: Could not convert [] to string`).
_FEATURE_FLOORS = [
    ("9.1.0", "multiselect:", "multiselect questions"),
    # The `command:`/`when:` migration form landed in copier 9.3.0 ("add simpler
    # migrations configuration syntax", #1510). Measured in 9.2.0's source rather
    # than assumed: `migration_tasks` does `parse(migration["version"])` with no
    # guard, so an entry that carries `command:` instead of `version:` is a raw
    # KeyError mid-update — the unhandled-traceback shape this floor converts into
    # copier's own clear message. 9.3.0 branches on the format instead.
    ("9.3.0", "_stage ==", "new-format _migrations (command:/when:)"),
    # `_tasks` and the `{{ _copier_python }}` they run under are older than the
    # 9.3.0 floor; the row pins them to it so a floor lowered past them fails here.
    ("9.3.0", "_copier_python", "_tasks run under copier's own interpreter"),
    ("9.6.0", "_copier_operation", "a task or migration told copy from update"),
    # 9.7.1 writes a conflict's two sides into git's index in the wrong order, and
    # the resolver refuses a file whose sides disagree with its stages.
    ("9.8.0", "resolve_stamp_conflicts.py", "the order of a conflict's stages"),
]


def _yaml_keys_and_values(text):
    """copier.yml with every comment line dropped: what copier reads, not what
    the comments say about it."""
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def test_the_restamp_runs_one_way_wherever_copier_runs_it():
    """copier runs the copy task in every render an update makes (two scratch
    copies and the real project) and the last migration once more. A mode flag
    on one invocation and not the others made their stamp lines disagree: one
    `.rej` per governed document under `--conflict rej`, and 105 of 113
    documents stale when generating into a repository with history (both
    measured). So every invocation of the writer carries the same arguments,
    except the migration's `--finish-with` pair: it changes only the command a
    refusal names, never a byte the writer writes, and a copy has no update to
    finish (tests/integration/test_copier_job_conflict_refusal.py)."""
    used = _yaml_keys_and_values((_ROOT / "copier.yml").read_text())
    calls = [ln.strip() for ln in used.splitlines() if "restamp_docs.py" in ln]
    assert len(calls) >= 2, "the copy task and the update migration both restamp"
    finish = ', "--finish-with", "{{ _copier_python }}"'
    argv = {re.sub(r"^(- )?(command: )?", "", c).replace(finish, "") for c in calls}
    assert len(argv) == 1, "restamp invocations differ: %s" % sorted(argv)


def _migrations(used):
    """[(command, when)] of copier.yml's `_migrations`, in order, read as text
    (this module imports nothing optional, so no yaml)."""
    lines = used.splitlines()
    start = lines.index("_migrations:")
    entries = []
    for ln in lines[start + 1 :]:
        if ln and not ln.startswith(" "):
            break
        stripped = ln.strip()
        if stripped.startswith("- command:"):
            entries.append([stripped[len("- command:") :].strip(), None])
        elif stripped.startswith("when:") and entries:
            entries[-1][1] = stripped[len("when:") :].strip()
    return [tuple(e) for e in entries]


def test_the_stamp_resolver_runs_after_the_merge_and_just_before_the_restamp():
    """copier writes conflict markers in `_apply_update`, after every `_tasks`
    run, so only an `after` migration sees them. The resolver must precede the
    restamp migration: the restamp rewrites the project side of a conflicted
    document's stamp (an identical-sides conflict no reader resolves, measured
    on a 7f0a68b project) and, on a project whose check_structure.py conflicts,
    crashes before anything after it runs. The restamp stays last."""
    entries = _migrations(_yaml_keys_and_values((_ROOT / "copier.yml").read_text()))
    assert len(entries) >= 2
    assert "restamp_docs.py" in entries[-1][0], entries[-1]
    command, when = entries[-2]
    assert "scripts/jobs/resolve_stamp_conflicts.py" in command, entries[-2]
    assert when == "\"{{ _stage == 'after' }}\"", when
    assert sum("resolve_stamp_conflicts.py" in c for c, _ in entries) == 1


def _stamp_order_fault(entries):
    """Name what is wrong with the order of the document-stamp migrations, or
    return None. The stamp must follow every migration that changes which
    documents exist (the `rm` entries, keep_edited_retired, declare_no_app) and
    precede the resolver and the restamp: before the resolver so a stamp-only
    conflict is not made one, before the restamp so the stamped documents are
    dated."""
    names = [c for c, _ in entries]
    hits = [i for i, c in enumerate(names) if "scripts/jobs/stamp_docs.py" in c]
    if len(hits) != 1:
        return "stamp_docs.py appears %d times, want 1" % len(hits)
    at = hits[0]
    if entries[at][1] != "\"{{ _stage == 'after' }}\"":
        return "stamp_docs.py is not an after-stage migration: %s" % entries[at][1]
    for earlier in ("keep_edited_retired.py", "declare_no_app.py"):
        idx = [i for i, c in enumerate(names) if earlier in c]
        if not idx or max(idx) > at:
            return "stamp_docs.py runs before %s" % earlier
    for later in ("resolve_stamp_conflicts.py", "restamp_docs.py"):
        idx = [i for i, c in enumerate(names) if later in c]
        if not idx or min(idx) < at:
            return "stamp_docs.py runs after %s" % later
    return None


def test_the_document_stamp_runs_after_the_retirements_and_before_the_resolver():
    """An edited retired document copier put back must be stamped, and a stamp
    written before keep_edited_retired restores it would be lost with the file."""
    entries = _migrations(_yaml_keys_and_values((_ROOT / "copier.yml").read_text()))
    assert _stamp_order_fault(entries) is None, _stamp_order_fault(entries)


def test_a_reordered_stamp_migration_is_named_not_passed():
    """The order check can fail: each constructed reordering is refused with
    its own reason, so a green pin is not a pass over nothing."""
    when = "\"{{ _stage == 'after' }}\""
    good = [
        ("scripts/jobs/keep_edited_retired.py", when),
        ("scripts/jobs/declare_no_app.py", when),
        ("scripts/jobs/stamp_docs.py", when),
        ("scripts/jobs/resolve_stamp_conflicts.py", when),
        ("scripts/jobs/restamp_docs.py", when),
    ]
    assert _stamp_order_fault(good) is None
    stamp = good[2]
    first = [stamp] + good[:2] + good[3:]
    assert "before keep_edited_retired" in _stamp_order_fault(first)
    late = good[:2] + good[3:] + [stamp]
    assert "after resolve_stamp_conflicts" in _stamp_order_fault(late)
    assert "appears 0" in _stamp_order_fault(good[:2] + good[3:])
    assert "not an after-stage" in _stamp_order_fault(
        good[:2] + [(stamp[0], "x")] + good[3:]
    )


class _Parsed(Exception):
    """A script's own parser accepted its arguments."""


def _script_commands():
    """Each `_tasks` and `_migrations` command of copier.yml, as its argument list."""
    if not (_ROOT / "copier.yml").is_file():
        # A generated project skips this module, and pytest collects no empty table
        # (pyproject.toml empty_parameter_set_mark).
        return [["no copier.yml"]]
    text = _yaml_keys_and_values((_ROOT / "copier.yml").read_text())
    lists = [
        ln[ln.index("[") :] for ln in text.splitlines() if "_copier_python }}" in ln
    ]
    return [json.loads(one)[1:] for one in lists if ".py" in one]


@pytest.mark.parametrize("command", _script_commands(), ids=lambda c: " ".join(c)[-60:])
def test_each_update_command_is_one_its_script_accepts(command, monkeypatch):
    """copier stops an update at the first command that fails, half done."""
    parse = argparse.ArgumentParser.parse_args

    def parsed(self, args=None, namespace=None):
        parse(self, args, namespace)
        raise _Parsed

    script = _ROOT / command[0]
    monkeypatch.syspath_prepend(str(_ROOT / "scripts" / "jobs"))
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", parsed)
    with pytest.raises(_Parsed):
        importlib.import_module(script.stem).main(command[1:])


def test_declared_copier_floor_covers_every_feature_the_template_uses():
    """`_min_copier_version` must be >= the newest copier feature copier.yml relies
    on. A floor that admits a copier which then crashes is worse than no floor: the
    user is told the version was checked."""
    text = (_ROOT / "copier.yml").read_text()
    declared = None
    for line in text.splitlines():
        if line.startswith("_min_copier_version:"):
            declared = line.split(":", 1)[1].strip().strip("\"'")
    assert declared, "copier.yml declares no _min_copier_version"
    as_tuple = tuple(int(p) for p in declared.split("."))

    for floor, marker, why in _FEATURE_FLOORS:
        if marker not in text:
            continue
        need = tuple(int(p) for p in floor.split("."))
        assert as_tuple >= need, (
            "copier.yml uses %s (needs copier >= %s) but declares "
            "_min_copier_version: %r — that version passes the gate and then fails "
            "to render" % (why, floor, declared)
        )


def test_an_exclusion_of_several_patterns_needs_the_copier_that_splits_it() -> None:
    """A copier before 9.18.0 reads the whole entry as one pattern, which matches
    nothing, so the files it names ship into every project and nothing fails."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    data = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    several = [e for e in data["_exclude"] if len(e.strip().splitlines()) > 1]
    declared = tuple(int(part) for part in data["_min_copier_version"].split("."))
    assert not several or declared >= (9, 18, 0), (declared, several)


# --- trust: every copier command a user is told to run carries it ---------------

_COPIER_CMD = re.compile(r"\bcopier\s+(copy|update)\b")


def _fenced_lines(text):
    """The lines inside ``` fences: what a reader copies and runs."""
    inside, out = False, []
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            inside = not inside
            continue
        if inside:
            out.append(line)
    return out


def _documented_copier_commands():
    """(where, line) for every copier invocation keel tells someone to run: the
    fenced blocks of every tracked Markdown file and Markdown template twin, the
    expanded `make new` recipe, and the showcase's setup steps."""
    found = []
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.md", "*.md.jinja"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
    )
    assert listed.returncode == 0, listed.stderr
    for rel in sorted(p for p in listed.stdout.split("\0") if p):
        path = _ROOT / rel
        if path.is_symlink() or not path.is_file():
            continue
        found.extend(
            (rel, line.strip())
            for line in _fenced_lines(path.read_text(encoding="utf-8"))
            if _COPIER_CMD.search(line)
        )
    if shutil.which("make") is not None:
        found.append(("make -n new", _recipe_line(_make_n_new(), "copier copy")))
    import backend.showcase as showcase  # keel-only: this module skips downstream

    found.extend(
        ("backend.showcase.SETUP_STEPS", step.command)
        for step in showcase.SETUP_STEPS
        if step.command and _COPIER_CMD.search(step.command)
    )
    return found


def test_every_documented_copier_command_carries_trust():
    """`_tasks` (the doc restamp) and `_migrations` (answer retirement) make keel
    an unsafe template, so copier REFUSES both `copy` and `update` without
    `--trust` (docs/adr/keel/K-0010-generation-needs-trust-to-stamp-docs.md). A command
    shown without the flag is a command that fails for the reader who copies it."""
    found = _documented_copier_commands()
    assert len(found) >= 3, (
        "found almost no copier commands -- is the scan broken? %r" % found
    )
    missing = [
        "%s: %s" % (where, line) for where, line in found if "--trust" not in line
    ]
    assert not missing, "copier commands without --trust:\n  " + "\n  ".join(missing)


# A private PID namespace under its own session: a planted red case can signal
# and outlive nothing of the host's, and bash stays PID 1 to reap what it leaves.
_ISOLATION = (
    "unshare",
    "-Upf",
    "--mount-proc",
    "setsid",
    "bash",
    "-c",
    '"$@"; exit $?',
    "reaper",
)


def _child_timeout():
    """The seconds a child process of a test may run, from the configuration."""
    key = ("tests", "child_timeout_seconds")
    return config_loader.resolve(
        config_loader.read(_ROOT), config_loader.rows(key), config_loader.CONFIG_FILE
    )[key]


# The errors with which a host refuses an unprivileged user namespace or the mount
# inside one. EACCES is what the ubuntu-24.04 runner answered in ci, and EPERM is
# what util-linux 2.32 prints here for a refused `unshare -m`. ENOSPC (a namespace
# limit of zero) and EINVAL (a kernel built without the namespace) are read from
# unshare(2) and user_namespaces(7) and were not seen on a host.
_NAMESPACE_REFUSALS = (errno.EACCES, errno.EPERM, errno.ENOSPC, errno.EINVAL)


def _is_namespace_refusal(probe):
    """Whether *probe* is `unshare` itself reporting one of `_NAMESPACE_REFUSALS`."""
    # unshare(1) ends with status 1 on its own error and 126 or 127 when it cannot
    # start the command, so status 1 keeps a missing `setsid` out of the refusals.
    # It reports a bad option before any system call, so EINVAL here is the kernel's.
    said = probe.stderr.strip().splitlines()[-1:]
    refused = tuple(": " + os.strerror(code) for code in _NAMESPACE_REFUSALS)
    return (
        probe.returncode == 1
        and bool(said)
        and said[0].startswith("unshare: ")
        and said[0].endswith(refused)
    )


def _require_private_namespace():
    """Skip the calling case on a host that has no `unshare` or refuses the namespace
    of `_ISOLATION`, and fail it where the isolation chain is broken any other way."""
    # Skip, never run unisolated: a planted fault is a real fault for the length of
    # the run, and nothing here can tell a disposable runner from a shared host.
    # Looked up first, because starting an installed `unshare` whose interpreter is
    # missing raises the same FileNotFoundError as starting none.
    if shutil.which(_ISOLATION[0]) is None:
        pytest.skip("unshare is not installed, so no planted red case runs")
    probe = subprocess.run(
        [*_ISOLATION, "true"],
        # The refusal is recognised by its error text, which `unshare` would
        # otherwise print in the host's language.
        env=build_child_env(extra={"LC_ALL": "C"}),
        capture_output=True,
        text=True,
        timeout=_child_timeout(),
    )
    if probe.returncode == 0:
        return
    said = probe.stderr.strip()
    if _is_namespace_refusal(probe):
        pytest.skip(
            "this host refuses a private user namespace, so no planted red case runs: %s"
            % said
        )
    # Absent and broken differ: a skip here would hide a missing tool on a host
    # that could have run the planted red cases.
    pytest.fail(
        "the isolation probe `%s` ended with exit %d and no namespace refusal: %s"
        % (shlex.join([*_ISOLATION, "true"]), probe.returncode, said or "no error text")
    )


def _collect_without_copier(root, paths, *, isolated=False, run_tests=False):
    """Observe collection in a fresh interpreter; isolate planted red cases."""
    command = [
        sys.executable,
        "-B",
        "-c",
        "import sys; from copier_collection import collect; "
        "from exit_codes import finish; "
        "finish(collect(sys.argv[2], sys.argv[3:], run_tests=sys.argv[1] == 'True'))",
        str(run_tests),
        str(root),
        *paths,
    ]
    if isolated:
        _require_private_namespace()
        command = [*_ISOLATION, *command]
    run = subprocess.run(
        command,
        cwd=root,
        env=build_child_env(
            extra={
                "PYTHONPATH": ":".join(
                    str(_ROOT / p) for p in ("tests", "scripts", "src", ".")
                ),
                "KEEL_REQUIRED_EXTRAS": "",
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        ),
        capture_output=True,
        text=True,
        timeout=_child_timeout(),
    )
    output = (
        "\n".join(
            line for line in run.stdout.splitlines() if not line.startswith(PREFIX)
        )
        + run.stderr
    )
    records = [
        line.removeprefix(PREFIX)
        for line in run.stdout.splitlines()
        if line.startswith(PREFIX)
    ]
    assert len(records) == 1, output
    return run.returncode, json.loads(records[0]), output


def _judge_copier_collection(result, scanned):
    """Every observed copier importer must collect as a template skip."""
    status, record, output = result
    runtime = {module for module, _name in record["attempts"]}
    crosscheck = "runtime=%d scan=%d; scan-only=%s; runtime-only=%s" % (
        len(runtime),
        len(scanned),
        sorted(scanned - runtime),
        sorted(runtime - scanned),
    )
    faults = []
    for module in sorted(runtime):
        reports = [
            (outcome, reason)
            for node, outcome, reason in record["reports"]
            if node == module
        ]
        # Importing a submodule first attempts its parent; the policy's reason
        # names the requested submodule while the finder can only see copier.
        expected = r"\bcopier(?:\.[A-Za-z_]\w*)* " + re.escape(
            "comes with the template extra; install with `%s`"
            % optional_deps.SURFACES["template"]
        )
        if not reports or any(
            outcome != "skipped" or re.search(expected, reason) is None
            for outcome, reason in reports
        ):
            faults.append("%s: expected template skip, got %s" % (module, reports))
    errors = [
        node for node, outcome, _reason in record["reports"] if outcome == "failed"
    ]
    assert runtime, "no copier imports observed; " + crosscheck + "\n" + output
    assert not faults, "\n".join(faults) + "\n" + crosscheck
    assert not errors, "collection errors: %s\n%s" % (errors, output)
    # A subtree consisting entirely of skipped modules collects no test items.
    assert status in (0, int(pytest.ExitCode.NO_TESTS_COLLECTED)), output
    # The scan also finds imports inside test bodies, which collection never runs.
    # Keep its inventory as failure diagnostics, without requiring those imports.
    return crosscheck


def test_copier_loading_modules_collect_with_the_template_skip(record_property):
    scanned = {
        path.relative_to(_ROOT).as_posix()
        for path in _test_modules(_ROOT)
        if path.resolve() != Path(__file__).resolve()
        and _copier_loads(path.read_text("utf-8"))
    }
    summary = _judge_copier_collection(
        _collect_without_copier(_ROOT, ["tests/"]), scanned
    )
    record_property("copier_inventory", summary)


_RUNTIME_RED_CASES = {
    "conditional_helper": "if True:\n    def load():\n        import copier\nload()\n",
    "bare_decorator": "def load(fn):\n    import copier\n    return fn\n@load\ndef test_example():\n    pass\n",
    "bare_importorskip": 'import pytest\npytest.importorskip("copier")\n',
}


@pytest.mark.parametrize("shape", _RUNTIME_RED_CASES)
def test_runtime_collection_rejects_unrouted_imports(tmp_path, shape):
    module = "test_%s.py" % shape
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / module).write_text(_RUNTIME_RED_CASES[shape], encoding="utf-8")
    result = _collect_without_copier(tmp_path, [module], isolated=True)
    with pytest.raises(AssertionError, match=module + ": expected template skip"):
        _judge_copier_collection(result, set())


def test_runtime_collection_rejects_a_real_module_bypass(tmp_path):
    """A real-tree collection goes red when one copied module bypasses policy."""
    tree = tmp_path / "tree"
    shutil.copytree(
        _ROOT / "tests", tree / "tests", ignore=shutil.ignore_patterns("__pycache__")
    )
    for source in _ROOT.iterdir():
        if source.name not in {"tests", ".git", ".codex-report"}:
            (tree / source.name).symlink_to(source, target_is_directory=source.is_dir())
    module = "tests/integration/test_copier_generation.py"
    path = tree / module
    path.write_text("import copier\n" + path.read_text("utf-8"), encoding="utf-8")
    result = _collect_without_copier(tree, ["tests/"], isolated=True)
    with pytest.raises(AssertionError, match=module + ": expected template skip"):
        _judge_copier_collection(result, set())


@pytest.mark.parametrize("dependency", ["copier", "copier.vcs"])
def test_runtime_collection_accepts_routed_imports(tmp_path, monkeypatch, dependency):
    monkeypatch.setenv("KEEL_REQUIRED_EXTRAS", "template")
    module = "test_routed.py"
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / module).write_text(
        'import optional_deps\noptional_deps.importorskip(%r, extra="template")\n'
        % dependency,
        encoding="utf-8",
    )
    summary = _judge_copier_collection(
        _collect_without_copier(tmp_path, [module]), {module}
    )
    assert "runtime=1 scan=1" in summary


def test_runtime_collection_preserves_body_only_modules_other_tests(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    routed = "test_routed.py"
    body_only = "test_body_only.py"
    (tmp_path / routed).write_text(
        'import optional_deps\noptional_deps.importorskip("copier", extra="template")\n',
        encoding="utf-8",
    )
    (tmp_path / body_only).write_text(
        "import optional_deps\n"
        "def test_needs_copier():\n"
        '    optional_deps.importorskip("copier", extra="template")\n'
        "def test_independent():\n"
        "    assert 2 + 2 == 4\n",
        encoding="utf-8",
    )
    summary = _judge_copier_collection(
        _collect_without_copier(tmp_path, [routed, body_only]), {routed, body_only}
    )
    assert "runtime=1 scan=2; scan-only=['test_body_only.py']" in summary
    status, record, output = _collect_without_copier(
        tmp_path, [body_only], run_tests=True
    )
    assert status == 0, output
    assert dict(record["tests"]) == {
        body_only + "::test_needs_copier": "skipped",
        body_only + "::test_independent": "passed",
    }, output


def _fake_unshare(tmp_path, monkeypatch, body, interpreter="/bin/sh"):
    """Put an `unshare` that runs *body* first on PATH; return the file it logs its arguments to."""
    calls = tmp_path / "unshare.calls"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "unshare"
    fake.write_text(
        '#!%s\necho "$*" >> %s\n%s\n' % (interpreter, shlex.quote(str(calls)), body),
        encoding="utf-8",
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", "%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]))
    return calls


_REFUSAL = "unshare: cannot change root filesystem propagation: Permission denied"


def test_a_planted_red_case_skips_where_no_namespace_can_be_made(tmp_path, monkeypatch):
    """A host that refuses the namespace skips the case, naming the refusal, and
    the planted module is never collected outside one."""
    calls = _fake_unshare(tmp_path, monkeypatch, "echo %r >&2\nexit 1" % _REFUSAL)
    module = "test_bare_importorskip.py"
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / module).write_text(
        _RUNTIME_RED_CASES["bare_importorskip"], encoding="utf-8"
    )
    with pytest.raises(pytest.skip.Exception, match=re.escape(_REFUSAL)):
        _collect_without_copier(tmp_path, [module], isolated=True)
    asked = calls.read_text("utf-8").splitlines()
    assert len(asked) == 1 and asked[0].endswith(" reaper true"), asked


def _probe_outcome():
    """How `_require_private_namespace` ends: "ran", or "skip" or "fail" with its message."""
    # Caught here, because a skip raised inside a test body would mark that test
    # skipped, and a test of the probe would then pass over nothing.
    try:
        _require_private_namespace()
    except pytest.skip.Exception as skipped:
        return "skip", str(skipped)
    except pytest.fail.Exception as failed:
        return "fail", str(failed)
    return "ran", ""


@pytest.mark.parametrize(
    "refusal",
    [
        _REFUSAL,
        "unshare: unshare failed: Operation not permitted",
        "unshare: unshare failed: No space left on device",
        "unshare: unshare failed: Invalid argument",
    ],
)
def test_each_refusal_of_the_namespace_skips(tmp_path, monkeypatch, refusal):
    _fake_unshare(tmp_path, monkeypatch, "echo %r >&2\nexit 1" % refusal)
    outcome, message = _probe_outcome()
    assert outcome == "skip" and refusal in message, (outcome, message)


@pytest.mark.parametrize(
    "status, said",
    [
        # A tool of the isolation chain is missing or not executable.
        (127, "unshare: failed to execute setsid: No such file or directory"),
        (126, "unshare: failed to execute setsid: Permission denied"),
        # `unshare` is too old for an option, or the chain's own shell failed.
        (1, "unshare: unrecognized option '--mount-proc'"),
        (1, "bash: line 1: reaper: command not found"),
        (1, ""),
        (2, "unshare: unshare failed: Operation not permitted"),
    ],
)
def test_a_broken_isolation_chain_fails_and_does_not_skip(
    tmp_path, monkeypatch, status, said
):
    """Only a refused namespace skips: any other probe failure is a fault to fix,
    and a skip would hide it on a host that could run the planted red cases."""
    calls = _fake_unshare(
        tmp_path, monkeypatch, "echo %s >&2\nexit %d" % (shlex.quote(said), status)
    )
    outcome, message = _probe_outcome()
    assert outcome == "fail", (outcome, message)
    assert "exit %d" % status in message and said in message, message
    assert len(calls.read_text("utf-8").splitlines()) == 1


def test_an_unshare_that_cannot_start_is_an_error_and_not_a_skip(tmp_path, monkeypatch):
    """An installed `unshare` whose interpreter is missing raises the same error as
    a missing one; only the missing one is the host having no tool."""
    _fake_unshare(
        tmp_path, monkeypatch, "exit 0", interpreter=str(tmp_path / "no-such-sh")
    )
    # Alone on PATH: a start that fails this way goes on to the next `unshare`
    # the path holds, and the host's own would answer.
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    with pytest.raises(FileNotFoundError):
        _probe_outcome()


def test_a_host_that_makes_the_namespace_does_not_skip(tmp_path, monkeypatch):
    calls = _fake_unshare(tmp_path, monkeypatch, "exit 0")
    assert _probe_outcome() == ("ran", "")
    assert len(calls.read_text("utf-8").splitlines()) == 1


def test_a_host_without_unshare_skips_the_planted_red_case(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    outcome, message = _probe_outcome()
    assert outcome == "skip" and "unshare is not installed" in message, message


def test_runtime_collection_refuses_an_empty_inventory():
    with pytest.raises(AssertionError, match="no copier imports observed"):
        _judge_copier_collection((0, {"attempts": [], "reports": []}, ""), set())
