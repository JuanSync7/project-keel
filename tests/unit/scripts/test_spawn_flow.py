"""
title: Unit — spawn_flow (what environment a module starts a child process with)
kind: tests
layer: n/a
summary: Tests that the child-process analysis stands alone: it takes a parsed module and returns its findings, imports nothing back from the structure check, and two modules judged in turn do not affect each other.

The rule itself is tested through check_X in test_check_x.py and
test_check_structure_python_sources.py.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import child_env  # noqa: E402
import spawn_flow  # noqa: E402
from jobs import conflict_guard  # noqa: E402

pytestmark = pytest.mark.unit

_BAD = "import subprocess\nsubprocess.run(['x'])\n"
_FLOW = "import subprocess\nrun = subprocess.run\nrun(['x'])\n"


def _judged(source):
    module = spawn_flow._Module(ast.parse(source), ())
    return (
        spawn_flow._spawn_module_findings(module, "scripts/x.py"),
        spawn_flow._spawn_flow_module(module, "scripts/x.py"),
    )


def test_findings_are_returned_and_nothing_is_kept_between_modules():
    bad = _judged(_BAD)
    assert len(bad[0]) == 1 and bad[0][0].startswith("scripts/x.py:2: "), bad
    assert _judged("x = 1\n") == ([], [])
    assert sum(map(len, _judged(_FLOW))) >= 1
    assert _judged(_BAD) == bad


def test_the_analysis_reaches_no_check_structure():
    closure = conflict_guard.job_closure(
        str(_ROOT / "scripts/spawn_flow.py"), str(_ROOT)
    )
    names = {Path(relpath).name for relpath, _path in closure}
    assert "child_env_copy.py" in names, names
    assert "check_structure.py" not in names


def test_it_imports_alone_and_prints_nothing(tmp_path):
    done = subprocess.run(
        [sys.executable, "-c", "import spawn_flow"],
        cwd=str(tmp_path),
        env=child_env.build_child_env(extra={"PYTHONPATH": str(_ROOT / "scripts")}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
