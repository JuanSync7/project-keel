"""
title: Integration — the empty-selection guard catches each planted selection
kind: tests
layer: n/a
summary: Proves that the guard on empty test runs tells a skipped, narrowed, declared or stale selection from a run that tested something, on a throwaway project.

The projects are made up. The gate itself, test_empty_selection.py, ships to
projects; its proof stays in the template (ADR K-0033).
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
from child_env import build_child_env  # noqa: E402
from test_empty_selection import (  # noqa: E402, F401 -- `_pristine` is autouse here too
    _PASS,
    _add_test,
    _child_timeout,
    _make,
    _pristine,
    _scratch,
    _ship_paths,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("make") is None, reason="make not installed"),
]


_SKIP = "import pytest\n\n\ndef test_skipped():\n    pytest.skip('not here')\n"


_XFAIL = (
    "import pytest\n\n\n@pytest.mark.xfail(reason='known', strict=True)\n"
    "def test_known():\n    assert False\n"
)


_FAIL = "def test_fails():\n    assert False\n"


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


def test_a_skip_only_selection_fails(tmp_path):
    root = _scratch(tmp_path)
    _add_test(root, "smoke_skipped", "smoke", _SKIP)
    code, out = _make(root, "smoke")
    assert code != 0 and "zero tests ran" in out, out[-2000:]
    code, out = _make(root, "test")
    assert code != 0 and "zero tests ran" in out, out[-2000:]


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


def test_a_declared_empty_selection_passes_with_its_reason(tmp_path):
    reason = "no smoke surface yet"
    root = _scratch(tmp_path / "empty", {"smoke": reason})
    _add_test(root, "unmarked", None, _PASS)
    code, out = _make(root, "smoke")
    assert code == 0 and reason in out, out[-2000:]

    root = _scratch(tmp_path / "passing")
    _add_test(root, "smoke_passes", "smoke", _PASS)
    code, out = _make(root, "smoke")
    assert code == 0, out[-2000:]

    root = _scratch(tmp_path / "xfail")
    _add_test(root, "smoke_xfail", "smoke", _XFAIL)
    code, out = _make(root, "smoke")
    assert code == 0, out[-2000:]


def test_a_declaration_goes_stale_once_a_test_runs(tmp_path):
    root = _scratch(tmp_path, {"smoke": "no smoke surface yet"})
    _add_test(root, "smoke_passes", "smoke", _PASS)
    code, out = _make(root, "smoke")
    assert code != 0, out[-2000:]
    assert "stale: make_targets.empty_test_selections.smoke" in out, out[-2000:]


def test_collect_only_and_real_failures_are_untouched(tmp_path):
    root = _scratch(tmp_path / "co")
    _add_test(root, "unmarked", None, _PASS)
    code, out = _pytest(root, "--co", "-m", "smoke")
    assert code == 5, out[-2000:]
    assert "make_targets.empty_test_selections" not in out, out[-2000:]
    # --setup-plan and --setup-only run a session with no call phase by design,
    # so, like a listing, they keep pytest's own exit code.
    for mode in ("--setup-plan", "--setup-only"):
        code, out = _pytest(root, mode)
        assert code == 0, (mode, out[-2000:])
        assert "zero tests ran" not in out, (mode, out[-2000:])

    root = _scratch(tmp_path / "fail")
    _add_test(root, "fails", None, _FAIL)
    _add_test(root, "skipped", None, _SKIP)
    code, out = _pytest(root)
    assert code == 1, out[-2000:]


def test_a_narrowed_selection_is_named_and_never_declarable(tmp_path):
    # A run narrowed by a path or -k is not "the whole suite", and a marker
    # declaration cannot exempt it: the message says what was selected.
    root = _scratch(tmp_path, {"smoke": "no smoke surface yet"})
    _add_test(root, "unmarked", None, _PASS)
    code, out = _pytest(root, "tests/test_unmarked.py", "-k", "zzz_nomatch")
    assert code == 5, out[-2000:]
    assert "the whole suite" not in out, out[-2000:]
    assert "tests/test_unmarked.py" in out and "-k zzz_nomatch" in out, out[-2000:]
    code, out = _pytest(root, "-m", "smoke", "-k", "zzz_nomatch")
    assert code == 5, out[-2000:]
    assert "-m smoke -k zzz_nomatch" in out, out[-2000:]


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


@pytest.mark.parametrize(
    "args",
    [
        ["-ktest_passes"],
        ["-m=unit"],
        ["tests/test_unit.py::test_passes"],
        ["--deselect=tests/test_unit.py::test_other"],
    ],
)
def test_full_gate_flag_refuses_command_line_narrowing(tmp_path, args):
    root = _scratch(tmp_path)
    _add_test(root, "unit", "unit", _PASS)
    code, out = _pytest(root, "--keel-full-gate", *args)
    assert code != 0 and "full gate" in out and "command line" in out, out[-2000:]


def test_pytest_selections_reads_every_recipe_line():
    text = "both:\n\t$(PY) -m pytest -m unit\n\t$(PY) -m pytest -m integration\n"
    assert cs.pytest_selections([("Makefile", text)]) == {
        "both": ("unit", "integration")
    }
