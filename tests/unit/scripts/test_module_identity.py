"""
title: Unit — script module identity across import spellings
summary: Both import orders share a module, its classes and its package attribute; all imports and package attributes are restored for the next test on the worker.
"""

import importlib
import importlib.util
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit
_ROOT = Path(__file__).resolve().parents[3]
_MODULES = (
    "atomic_write",
    "config_loader",
    "child_env",
    "bounded_match",
    "corpus_level",
    "doc_review",
    "pytest_markers",
    "refactor_practice",
    "run_evals",
)


@pytest.fixture
def fresh_imports(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Restore even dependency imports and their bindings on existing packages."""
    saved_modules = sys.modules.copy()
    packages = {
        name: (module, vars(module).copy())
        for name, module in saved_modules.items()
        if module is not None and hasattr(module, "__path__")
    }
    monkeypatch.syspath_prepend(str(_ROOT))
    monkeypatch.syspath_prepend(str(_ROOT / "scripts"))
    try:
        yield
    finally:
        for name in set(sys.modules) - set(saved_modules):
            del sys.modules[name]
        sys.modules.update(saved_modules)
        for module, attributes in packages.values():
            for name in set(vars(module)) - set(attributes):
                delattr(module, name)
            vars(module).update(attributes)


@pytest.mark.parametrize("module_name", _MODULES)
@pytest.mark.parametrize("first_prefix", ["", "scripts."])
def test_both_spellings_share_module_and_class(
    fresh_imports: None,
    monkeypatch: pytest.MonkeyPatch,
    module_name: str,
    first_prefix: str,
) -> None:
    package = importlib.import_module("scripts")
    for name in (module_name, "scripts." + module_name):
        sys.modules.pop(name, None)
    monkeypatch.delattr(package, module_name, raising=False)
    loaded = importlib.import_module(first_prefix + module_name)
    # Some CLI modules define functions only. A test class defined in their
    # namespace proves class and mutable state identity without adding API.
    exec("class IdentityProbe:\n    pass\n", loaded.__dict__)
    bare = importlib.import_module(module_name)
    dotted = importlib.import_module("scripts." + module_name)
    assert loaded is bare is dotted
    assert bare.IdentityProbe is dotted.IdentityProbe
    assert getattr(package, module_name) is loaded


@pytest.mark.parametrize("module_name", _MODULES)
def test_exec_module_requires_registration(
    fresh_imports: None, module_name: str
) -> None:
    spec = importlib.util.spec_from_file_location(
        "unregistered_script", _ROOT / "scripts" / (module_name + ".py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with pytest.raises(ImportError, match="register the module before exec_module"):
        spec.loader.exec_module(module)


@pytest.mark.parametrize(
    "module_name",
    ["identity_example", "scripts.identity_example"],
)
def test_a_bare_or_scripts_name_claims_both_names(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, module_name: str
) -> None:
    from scripts.module_identity import register_module

    module = ModuleType(module_name)
    for name in ("identity_example", "scripts.identity_example"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, module_name, module)
    register_module(module_name, str(_ROOT / "scripts" / "identity_example.py"))
    assert sys.modules["identity_example"] is module
    assert sys.modules["scripts.identity_example"] is module


def test_a_second_copy_never_replaces_the_shared_module(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scripts
    from scripts.module_identity import register_module

    first, second = ModuleType("identity_example"), ModuleType("second_copy")
    path = str(_ROOT / "scripts" / "identity_example.py")
    for name in ("identity_example", "scripts.identity_example"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, "identity_example", first)
    monkeypatch.setitem(sys.modules, "second_copy", second)
    register_module("identity_example", path)
    register_module("second_copy", path)
    assert vars(scripts)["identity_example"] is first
    assert sys.modules["scripts.identity_example"] is first


@pytest.mark.parametrize("module_name", ["second_copy", "scripts.second_copy"])
def test_a_made_up_name_claims_nothing(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, module_name: str
) -> None:
    from scripts.module_identity import register_module

    module = ModuleType(module_name)
    for name in ("identity_example", "scripts.identity_example"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, module_name, module)
    package = importlib.import_module("scripts")
    register_module(module_name, str(_ROOT / "scripts" / "identity_example.py"))
    assert "identity_example" not in sys.modules
    assert "scripts.identity_example" not in sys.modules
    assert not hasattr(package, "identity_example")
    assert sys.modules[module_name] is module


@pytest.mark.parametrize(
    "later",
    ["jobs.identity_example", "identity_example"],
)
def test_a_later_spelling_is_bound_to_the_first_module(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, later: str
) -> None:
    from scripts.module_identity import register_module

    path = str(_ROOT / "scripts" / "jobs" / "identity_example.py")
    for name in (later, "identity_example", "scripts.jobs.identity_example"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.delitem(sys.modules, "jobs", raising=False)
    first = ModuleType("scripts.jobs.identity_example")
    monkeypatch.setitem(sys.modules, first.__name__, first)
    with monkeypatch.context() as unreachable:
        unreachable.setattr(sys, "path", [])
        register_module(first.__name__, path)
    # The import system hands back whatever sys.modules holds after execution.
    second = ModuleType(later)
    monkeypatch.setitem(sys.modules, later, second)
    register_module(later, path)
    assert sys.modules[later] is first
    assert sys.modules["identity_example"] is first


def test_a_run_as_main_keeps_its_own_entry(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.module_identity import register_module

    first, run = ModuleType("identity_example"), ModuleType("__main__")
    monkeypatch.setitem(sys.modules, "identity_example", first)
    monkeypatch.delitem(sys.modules, "scripts.identity_example", raising=False)
    monkeypatch.setitem(sys.modules, "__main__", run)
    register_module("__main__", str(_ROOT / "scripts" / "identity_example.py"))
    assert sys.modules["__main__"] is run
    assert sys.modules["scripts.identity_example"] is first


def test_a_foreign_module_of_the_same_stem_is_not_shared(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts.module_identity import register_module

    foreign = ModuleType("identity_example")
    foreign.__file__ = str(tmp_path / "identity_example.py")
    module = ModuleType("scripts.identity_example")
    monkeypatch.setitem(sys.modules, "identity_example", foreign)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    register_module(module.__name__, str(_ROOT / "scripts" / "identity_example.py"))
    assert sys.modules["scripts.identity_example"] is module
    assert sys.modules["identity_example"] is foreign


def test_conflict_guard_registers_when_only_the_package_is_importable(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "module_identity",
        "scripts.module_identity",
        "conflict_guard",
        "jobs.conflict_guard",
        "scripts.jobs.conflict_guard",
    ):
        monkeypatch.delitem(sys.modules, name, raising=False)
    inside = str(_ROOT / "scripts")
    monkeypatch.setattr(
        sys, "path", [p for p in sys.path if not str(Path(p)).startswith(inside)]
    )
    package = importlib.import_module("scripts.jobs")
    monkeypatch.delattr(package, "conflict_guard", raising=False)
    loaded = importlib.import_module("scripts.jobs.conflict_guard")
    assert sys.modules["conflict_guard"] is loaded


@pytest.mark.parametrize(
    "module_name",
    ["pkg_copy.scripts.identity_example", "pkg_copy.identity_example", "a.b.c"],
)
def test_a_dotted_name_under_another_package_claims_nothing(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, module_name: str
) -> None:
    from scripts.module_identity import register_module

    module = ModuleType(module_name)
    for name in ("identity_example", "scripts.identity_example"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, module_name, module)
    package = importlib.import_module("scripts")
    register_module(module_name, str(_ROOT / "scripts" / "identity_example.py"))
    assert "identity_example" not in sys.modules
    assert "scripts.identity_example" not in sys.modules
    assert not hasattr(package, "identity_example")


@pytest.mark.parametrize("package_state", ["absent", "foreign", "unresolvable"])
def test_package_binding_respects_its_directory(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, package_state: str
) -> None:
    from scripts.module_identity import register_module

    module = ModuleType("identity_example")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    foreign = ModuleType("scripts")
    foreign.__path__ = [str(_ROOT / "other_scripts")]
    states: dict[str, Callable[[], object]] = {
        "absent": lambda: sys.modules.pop("scripts", None),
        "foreign": lambda: monkeypatch.setitem(sys.modules, "scripts", foreign),
        "unresolvable": lambda: sys.modules.pop("scripts", None),
    }
    states[package_state]()
    paths = {"absent": sys.path, "foreign": sys.path, "unresolvable": []}
    monkeypatch.setattr(sys, "path", paths[package_state])
    register_module(module.__name__, str(_ROOT / "scripts" / "identity_example.py"))
    package = sys.modules.get("scripts")
    expected = {"absent": module, "foreign": None, "unresolvable": None}
    assert getattr(package, "identity_example", None) is expected[package_state]
    assert sys.modules["scripts.identity_example"] is module


@pytest.mark.parametrize(
    "first",
    ["restamp_docs", "jobs.restamp_docs", "scripts.jobs.restamp_docs"],
)
def test_a_nested_script_is_one_module_under_every_spelling(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, first: str
) -> None:
    monkeypatch.syspath_prepend(str(_ROOT / "scripts" / "jobs"))
    names = ("restamp_docs", "jobs.restamp_docs", "scripts.jobs.restamp_docs")
    for name in names:
        monkeypatch.delitem(sys.modules, name, raising=False)
    package = importlib.import_module("scripts.jobs")
    monkeypatch.delattr(package, "restamp_docs", raising=False)
    monkeypatch.delitem(sys.modules, "jobs", raising=False)
    loaded = importlib.import_module(first)
    assert [importlib.import_module(name) for name in names] == [loaded] * 3
    assert package.restamp_docs is loaded
    assert sys.modules["jobs"].restamp_docs is loaded


@pytest.mark.parametrize(
    "dotted",
    [
        "jobs.conflict_guard",
        "jobs.rebuild_index",
        "jobs.restamp_docs",
        "hooks.on_stop_doc_review",
    ],
)
def test_the_scripts_imported_twice_share_one_module(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, dotted: str
) -> None:
    folder, name = dotted.split(".")
    # Both folders, spelled out: the import gate reads each path it finds here.
    monkeypatch.syspath_prepend(str(_ROOT / "scripts" / "jobs"))
    monkeypatch.syspath_prepend(str(_ROOT / "scripts" / "hooks"))
    for spelling in (name, dotted, "scripts." + dotted):
        monkeypatch.delitem(sys.modules, spelling, raising=False)
    package = importlib.import_module("scripts." + folder)
    monkeypatch.delattr(package, name, raising=False)
    monkeypatch.delitem(sys.modules, folder, raising=False)
    loaded = importlib.import_module(name)
    assert importlib.import_module("scripts." + dotted) is loaded
    assert importlib.import_module(dotted) is loaded
    assert getattr(sys.modules[folder], name) is loaded
    assert getattr(package, name) is loaded


def test_a_bare_folder_name_that_cannot_be_bound_is_not_claimed(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.module_identity import register_module

    module = ModuleType("identity_example")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.delitem(sys.modules, "jobs", raising=False)
    monkeypatch.setattr(sys, "path", [])
    path = _ROOT / "scripts" / "jobs" / "identity_example.py"
    register_module(module.__name__, str(path))
    assert sys.modules["scripts.jobs.identity_example"] is module
    assert "jobs.identity_example" not in sys.modules


@pytest.mark.parametrize("folder", ["", "jobs"])
@pytest.mark.parametrize(
    "foreign", ["scripts/__init__.py", "scripts.py", "jobs/__init__.py"]
)
def test_a_foreign_scripts_on_the_path_is_never_executed(
    fresh_imports: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    foreign: str,
    folder: str,
) -> None:
    from scripts.module_identity import register_module

    (tmp_path / foreign).parent.mkdir(exist_ok=True)
    (tmp_path / foreign).write_text("raise RuntimeError('ran')\n", encoding="utf-8")
    module = ModuleType("identity_example")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    for name in ("scripts", "scripts.jobs", "jobs"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(str(tmp_path))
    path = _ROOT / "scripts" / folder / "identity_example.py"
    register_module(module.__name__, str(path))
    package = foreign.split("/")[0].removesuffix(".py")
    loaded = sys.modules.get(package)
    assert str(tmp_path) not in str(getattr(loaded, "__path__", ""))


class _Refusing:
    """A finder that fails the import of one name."""

    def __init__(self, name: str, error: type) -> None:
        self.name, self.error = name, error

    def find_spec(self, name: str, path: object, target: object = None) -> None:
        if name == self.name:
            raise self.error(name)


def test_a_finder_that_fails_leaves_the_package_unbound(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.module_identity import register_module

    module = ModuleType("identity_example")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.delitem(sys.modules, "scripts", raising=False)
    refusing = _Refusing("scripts", ImportError)
    monkeypatch.setattr(sys, "meta_path", [refusing, *sys.meta_path])
    register_module(module.__name__, str(_ROOT / "scripts" / "identity_example.py"))
    assert sys.modules["identity_example"] is module
    assert "scripts" not in sys.modules


@pytest.mark.parametrize("error", [ImportError, SyntaxError])
def test_conflict_guard_loads_without_the_identity_helper(
    fresh_imports: None, monkeypatch: pytest.MonkeyPatch, error: type
) -> None:
    monkeypatch.delitem(sys.modules, "module_identity", raising=False)
    refusing = _Refusing("module_identity", error)
    monkeypatch.setattr(sys, "meta_path", [refusing, *sys.meta_path])
    spec = importlib.util.spec_from_file_location(
        "identity_probe_guard", _ROOT / "scripts" / "jobs" / "conflict_guard.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    assert module.register_module is None
