"""
title: Unit — the check_structure state guard puts back what run_checks rebinds
kind: tests
layer: n/a
summary: Tests the helper that puts scripts/check_structure.py back as it was after a test ran it on another folder, so one test cannot affect the next.

The names to restore are read from `run_checks` itself. A module without it, one whose
source cannot be read, or one that declares no global is refused. An in-place change to
a saved list is undone too. A state that one check adds to the gate and `run_checks`
does not reset fails here, before it can carry one run's facts into the next.
"""

import ast
import importlib.util
import inspect
import sys
import textwrap
from pathlib import Path
from types import ModuleType

import pytest

import gate_state

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
from jobs import conflict_guard  # noqa: E402

pytestmark = pytest.mark.unit


def _module(name: str, source: str) -> ModuleType:
    """A module run from *source* in memory, so inspect cannot read it."""
    module = ModuleType(name)
    exec(compile(source, "<%s>" % name, "exec"), module.__dict__)
    return module


def _file_module(tmp_path: Path, name: str, source: str) -> ModuleType:
    """A module imported from a file, so inspect reads its source."""
    path = tmp_path / ("%s.py" % name)
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rebound_names_are_read_from_run_checks():
    names = gate_state.rebound_names(cs)
    assert {"ROOT", "errors", "warnings", "_CONFIG_READ", "_READ_REPORTED"} <= names


def test_a_module_without_run_checks_is_refused():
    with pytest.raises(gate_state.GateStateError, match="no run_checks"):
        gate_state.rebound_names(_module("no_run", "X = 1\n"))


def test_a_run_checks_whose_source_cannot_be_read_is_refused():
    module = _module("no_source", "def run_checks(root):\n    return []\n")
    with pytest.raises(gate_state.GateStateError, match="cannot read"):
        gate_state.rebound_names(module)


def test_a_run_checks_that_declares_no_global_is_refused(tmp_path):
    module = _file_module(
        tmp_path, "no_global", "def run_checks(root):\n    return []\n"
    )
    with pytest.raises(gate_state.GateStateError, match="declares no global"):
        gate_state.rebound_names(module)


def test_restore_undoes_a_run_over_a_temporary_tree(tmp_path):
    """The case that failed make unit: a run over a temporary tree, then the
    real registry read in the same process."""
    before_root = cs.ROOT
    before_names = cs._defined_profile_names()
    saved = gate_state.snapshot(cs)
    (tmp_path / "config").mkdir()
    cs.run_checks(str(tmp_path), project_checks=False)
    # Without the restore the reader judges the temporary tree.
    assert str(tmp_path) == cs.ROOT and cs._defined_profile_names() is None
    gate_state.restore(cs, saved)
    assert before_root == cs.ROOT
    assert cs._defined_profile_names() == before_names
    assert before_names is not None and {"ai", "cuda", "langgraph"} <= before_names


def test_restore_undoes_an_in_place_append():
    saved = gate_state.snapshot(cs)
    length = len(cs.errors)
    cs.errors.append("planted")
    gate_state.restore(cs, saved)
    assert len(cs.errors) == length and "planted" not in cs.errors


# State that outlives a run on purpose, by module and name, with the reason.
_KEPT = {
    ("spawn_flow.py", "_NODES"): "held weakly by tree: it goes when the tree goes",
    ("config_loader.py", "_ANNOUNCED"): "a default is announced once per process",
    ("expiring_tier.py", "_RECORD"): "off until a caller asks for a recording",
}
_CONTAINERS = frozenset(
    ("Counter", "OrderedDict", "WeakKeyDictionary", "deque", "dict", "list", "set")
)
_CACHES = frozenset(("cache", "lru_cache"))


def _last_name(node):
    node = node.func if isinstance(node, ast.Call) else node
    return getattr(node, "attr", getattr(node, "id", None))


def _starts_empty(value):
    if isinstance(value, (ast.List, ast.Tuple)):
        return isinstance(value, ast.List) and not value.elts
    if isinstance(value, ast.Dict):
        return not value.keys
    if not isinstance(value, ast.Call):
        return False
    filled = [arg for arg in value.args if getattr(arg, "elts", True)]
    return _last_name(value) == "defaultdict" or (
        _last_name(value) in _CONTAINERS and not filled
    )


def _module_level(body):
    """Each statement that runs at import, those under an if or a try too."""
    for node in body:
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for field in ("body", "orelse", "finalbody", "handlers"):
                yield from _module_level(getattr(node, field, ()))


def _run_state(source):
    """The names in *source* that can carry one run's facts into the next: a
    module-level container that starts empty, a global a function rebinds, and a
    function under a cache decorator. Not seen: a container that starts with
    content and is changed in place, a mutable default argument, an attribute of
    a function, a class or another module, a cache called as a function, and an
    object such as a SimpleNamespace."""
    tree = ast.parse(source)
    names = set()
    for node in _module_level(tree.body):
        value = getattr(node, "value", None)
        for target in getattr(node, "targets", [getattr(node, "target", None)]):
            pairs = [(target, value)]
            if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple):
                pairs = zip(target.elts, value.elts, strict=False)
            names |= {
                t.id for t, v in pairs if isinstance(t, ast.Name) and _starts_empty(v)
            }
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            names.update(node.names)
        if any(_last_name(d) in _CACHES for d in getattr(node, "decorator_list", ())):
            names.add(node.name)
    return names


def _resets(source):
    """The names the function in *source* assigns in a direct statement of its
    body, under no condition, from a value that does not read the name itself."""
    names = set()
    for node in ast.parse(textwrap.dedent(source)).body[0].body:
        if isinstance(node, ast.Assign):
            read = {n.id for n in ast.walk(node.value) if isinstance(n, ast.Name)}
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)} - read
    return names


@pytest.mark.parametrize(
    "source",
    [
        "_X = set()\ndef check_Q():\n    _X.add(1)\n",
        "_X: dict = {}\ndef check_Q():\n    seen = _X\n    seen[1] = 2\n",
        "_X = []\n",
        "_X = set(())\n",
        "_X, _Y = set(), 1\n",
        "if True:\n    _X = {}\n",
        "try:\n    import x\nexcept ImportError:\n    _X = []\n",
        "_X = collections.defaultdict(list)\n",
        "_X = None\ndef check_Q():\n    global _X\n    _X = 1\n",
        "@functools.lru_cache(maxsize=None)\ndef _X(path):\n    return path\n",
        "@functools.cache\ndef _X(path):\n    return path\n",
    ],
)
def test_each_way_to_keep_state_is_seen(source):
    assert _run_state(source) == {"_X"}


def test_only_an_unconditional_assignment_of_a_fresh_value_resets():
    assert _resets(
        "def run():\n    global _A, _B, _C\n    _A = {}\n    _B = _B\n"
        "    if x:\n        _C = {}\n"
    ) == {"_A"}


def test_a_constant_and_a_local_are_not_state():
    assert not _run_state(
        "_X = {'a': 1}\n_Y = frozenset()\n_Z = set(_X)\ndef f():\n    seen = set()\n"
    )


def test_run_checks_resets_all_state_a_run_can_leave():
    """Every state in the gate or a module it imports is assigned by run_checks,
    or stands in _KEPT with its reason."""
    reset = gate_state.rebound_names(cs) & _resets(inspect.getsource(cs.run_checks))
    kept = set()
    modules = conflict_guard.job_closure(
        str(_ROOT / "scripts/check_structure.py"), str(_ROOT)
    )
    for relpath, path in modules:
        name = Path(relpath).name
        state = _run_state(Path(path).read_text(encoding="utf-8"))
        state -= reset if name == "check_structure.py" else set()
        kept |= {(name, each) for each in state}
    assert kept == set(_KEPT), (
        "make it a tuple or a frozenset, add it to run_checks' global statement and "
        "reset it there, or add it to _KEPT with a reason: %s"
        % sorted(kept ^ set(_KEPT))
    )
