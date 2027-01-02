"""
title: Unit — makefile_reader (the rules of a Makefile and the make calls they run)
kind: tests
layer: n/a
summary: Tests that the Makefile reader stands alone: text in, rules and goals out, what it cannot settle handed back, nothing imported from the structure check, and the structure check's older names are the same objects.

How each form of rule and recipe is read is tested through check_structure, in
test_check_structure_readers.py and test_check_w.py.
"""

import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs
import child_env
import makefile_reader
from jobs import conflict_guard

pytestmark = pytest.mark.unit

_TEXT = "all: lint ## [local] everything\n\t$(MAKE) test\n\nlint:\n\truff check\n"


def test_rules_and_the_goals_they_run_come_from_text_alone() -> None:
    rules = makefile_reader.make_target_rules(_TEXT)
    assert [(r.target, list(r.prereqs)) for r in rules] == [
        ("all", ["lint"]),
        ("lint", []),
    ]
    assert makefile_reader._recursions("$(MAKE) -C sub test && make lint")[0] == [
        "lint"
    ]


def test_a_rule_it_cannot_read_is_handed_back() -> None:
    unmodelled: list[tuple[int, str, str]] = []
    makefile_reader.make_target_rules("helper: ; rm -rf out\n", unmodelled=unmodelled)
    assert unmodelled == [(1, "inline", "helper")]


def test_the_structure_check_hands_on_the_same_objects() -> None:
    for name in ("make_target_rules", "MakeRule", "_recursions", "_logical_lines"):
        assert getattr(cs, name) is getattr(makefile_reader, name), name


def test_the_reader_reaches_no_check_structure() -> None:
    closure = conflict_guard.job_closure(
        str(_ROOT / "scripts/makefile_reader.py"), str(_ROOT)
    )
    names = {Path(relpath).name for relpath, _path in closure}
    assert "markdown_reader.py" in names, names
    assert "check_structure.py" not in names


def test_it_imports_alone_and_prints_nothing(tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-c", "import makefile_reader"],
        cwd=str(tmp_path),
        env=child_env.build_child_env(extra={"PYTHONPATH": str(_ROOT / "scripts")}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
