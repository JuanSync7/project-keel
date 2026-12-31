"""
title: Integration — a make target that selects tests fails when zero tests ran
kind: tests
layer: n/a
summary: Proves that every make target that runs tests fails when no test ran, or when all of them were skipped.

The targets are read from the Makefile and every makefile it includes. An include that
cannot be read is a failure.
"""

import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import makefile_copy
import script_copy

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("make") is None, reason="make not installed"),
]

# What a test-tier recipe needs to run in a project of its own, beside the
# Makefile and every makefile it includes (tests/makefile_copy.py): pytest's
# configuration and the suite's conftest. Recipe entry scripts and their imports
# are derived; pytest configuration and the manifest are runtime data.
_SHIPPED = (
    "pyproject.toml",
    "config/project.json",
    "tests/conftest.py",
)

_PASS = "def test_passes():\n    assert True\n"
_SKIP = "import pytest\n\n\ndef test_skipped():\n    pytest.skip('not here')\n"
_FAIL = "def test_fails():\n    assert False\n"


def _makefiles():
    """The Makefile and every makefile it includes, as the gate walks them. An
    include that walk cannot read refuses: its targets would go untested."""
    problems = []
    walked = cs.walk_makefiles(str(_ROOT), problems.append)
    if not walked:
        problems.append("Makefile: no readable root Makefile")
    if problems:
        raise AssertionError("cannot discover the test tiers: " + "; ".join(problems))
    return walked


def _tiers():
    """target -> all its `-m` markers (None: the whole suite), for every recipe that
    runs pytest in this project's Makefile and the makefiles it includes."""
    return cs.pytest_selections(_makefiles())


def _recipe_scripts():
    """Every script a test-tier target's recipe reaches, sorted."""
    rules = cs._make_rules("\n".join(text for _, text in _makefiles()))
    scripts = set()
    for target in _tiers():
        scripts.update(cs._scripts_reachable_from(rules, target))
    return tuple(sorted(scripts))


# A module-level name, so tests/integration/test_script_copy.py can evaluate
# the copy roster and prove the copy complete.
_RECIPE_SCRIPTS = _recipe_scripts()

# The ship set the scratch project declares, whatever the host configures: a
# generated project ships an empty tests.ship_set, which test-ship refuses
# before any selection reaches the empty-selection guard.
_SCRATCH_SHIP = ["tests/test_ship_scratch.py"]


@pytest.fixture(scope="module", autouse=True)
def _pristine(tmp_path_factory):
    """The files every scratch project starts from, copied from the checkout
    once: finding what the recipes' scripts import takes longer than most runs."""
    root = tmp_path_factory.mktemp("pristine")
    makefile_copy.copy_makefiles(root, _ROOT)
    script_copy.copy_with_imports(root, _ROOT, _SHIPPED + _RECIPE_SCRIPTS)
    _PRISTINE.append(root)
    yield
    _PRISTINE.clear()


_PRISTINE = []


def _scratch(tmp_path, selections=None):
    """A project carrying the test tiers and nothing to test; `selections`
    replaces make_targets.empty_test_selections."""
    root = tmp_path / "proj"
    shutil.copytree(_PRISTINE[0], root)
    path = root / "config" / "project.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["tests"]["ship_set"] = _SCRATCH_SHIP
    # Two workers still split a run; two more only start and wait.
    manifest["tests"]["workers"] = 2
    if selections is not None:
        manifest["make_targets"]["empty_test_selections"] = selections
    path.write_text(json.dumps(manifest), encoding="utf-8")
    # Explicit module selections must exist to reach conftest's session guard;
    # missing paths are pytest usage errors rather than empty selections.
    for rel in _ship_paths(root):
        module = root / rel
        module.parent.mkdir(parents=True, exist_ok=True)
        module.write_text("", encoding="utf-8")
    return root


def _ship_paths(root):
    """Return the configured tests.ship_set paths of the project at root."""
    key = ("tests", "ship_set")
    return config_loader.resolve(
        config_loader.read(str(root)),
        config_loader.rows(key),
        config_loader.CONFIG_FILE,
        environ={},
    )[key]


def _add_test(root, name, marker, body):
    head = "import pytest\n\n"
    if marker:
        head += "pytestmark = pytest.mark.%s\n\n" % marker
    (root / "tests" / ("test_%s.py" % name)).write_text(
        head + body.replace("import pytest\n\n\n", ""), encoding="utf-8"
    )


def _make(root, target, *, addopts=""):
    r = subprocess.run(
        ["make", "--no-print-directory", "PY=" + shlex.quote(sys.executable), target],
        cwd=str(root),
        env=build_child_env(extra={"PYTEST_ADDOPTS": addopts}),
        capture_output=True,
        text=True,
        timeout=_child_timeout(),
    )
    return r.returncode, r.stdout + r.stderr


def _child_timeout():
    key = ("tests", "child_timeout_seconds")
    return config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(key),
        config_loader.CONFIG_FILE,
    )[key]


def _pytest(root, *args, addopts=""):
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"] + list(args),
        cwd=str(root),
        env=build_child_env(extra={"PYTHONPATH": "src:.", "PYTEST_ADDOPTS": addopts}),
        capture_output=True,
        text=True,
        timeout=_child_timeout(),
    )
    return r.returncode, r.stdout + r.stderr


def test_every_tier_target_fails_over_an_empty_selection(tmp_path):
    tiers = _tiers()
    # A pass over zero derived targets proves nothing: the whole suite and at
    # least one marker tier must have been found.
    assert len(tiers) >= 2 and any(None in markers for markers in tiers.values()), tiers
    for target, markers in sorted(tiers.items()):
        root = _scratch(tmp_path / target)
        if None not in markers:
            # Something to deselect, so the empty selection is the marker's own.
            _add_test(root, "unmarked", None, _PASS)
        code, out = _make(root, target)
        assert code != 0, (target, out[-2000:])
        assert "make_targets.empty_test_selections" in out, (target, out[-2000:])


def test_ship_paths_run_only_their_tests_and_name_an_empty_narrowing(tmp_path):
    root = _scratch(tmp_path)
    paths = _ship_paths(root)
    assert paths, "the ship recipe must select at least one module"
    selected = root / paths[0]
    selected.write_text(_PASS, encoding="utf-8")
    _add_test(root, "outside_ship", None, _FAIL)
    code, out = _make(root, "test-ship")
    assert code == 0 and "1 passed" in out, out[-2000:]

    code, out = _make(root, "test-ship", addopts="-k zzz_nomatch")
    assert code != 0 and "zero tests ran" in out, out[-2000:]
    assert "make_targets.empty_test_selections" in out, out[-2000:]
    assert paths[0] in out and "-k zzz_nomatch" in out, out[-2000:]

    selected.write_text(_SKIP, encoding="utf-8")
    code, out = _make(root, "test-ship")
    assert code != 0 and "zero tests ran" in out, out[-2000:]
    assert "make_targets.empty_test_selections" in out, out[-2000:]


@pytest.mark.parametrize(
    "addopts",
    [
        "-k test_passes",
        "-xk test_passes",
        "-qktest_passes",
        "-munit",
        "--deselect=tests/test_unit.py::test_other",
        "tests/test_unit.py::test_passes",
        "-k 'unterminated",
    ],
)
def test_full_gate_refuses_addopts_but_tiers_and_direct_pytest_can_narrow(
    tmp_path, addopts
):
    root = _scratch(tmp_path)
    _add_test(root, "unit", "unit", _PASS + "\ndef test_other():\n    assert True\n")
    code, out = _make(root, "test", addopts=addopts)
    assert code != 0, out[-2000:]
    assert "full gate" in out and "PYTEST_ADDOPTS" in out, out[-2000:]
    assert "Error 2" in out, out[-2000:]
    if "unterminated" not in addopts:
        code, out = _make(root, "unit", addopts=addopts)
        assert code == 0 and ("1 passed" in out or "2 passed" in out), out[-2000:]
        code, out = _pytest(root, addopts=addopts)
        assert code == 0 and ("1 passed" in out or "2 passed" in out), out[-2000:]
        code, out = _pytest(root, "--keel-full-gate", addopts=addopts)
        assert code != 0 and "full gate" in out and "PYTEST_ADDOPTS" in out, out[-2000:]


def test_direct_pytest_narrows_and_harmless_addopts_pass_the_full_gate(tmp_path):
    root = _scratch(tmp_path)
    _add_test(root, "unit", "unit", _PASS + "\ndef test_other():\n    assert True\n")
    code, out = _pytest(root, "-k", "test_passes")
    assert code == 0 and "1 passed" in out, out[-2000:]
    code, out = _make(root, "test", addopts="-q -p no:cacheprovider -x")
    assert code == 0 and "2 passed" in out, out[-2000:]
    assert not (root / ".evidence").exists()
