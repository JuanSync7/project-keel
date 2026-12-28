"""
title: Unit — record_shipped_targets (what keel shipped behind each make target)
kind: tests
layer: n/a
summary: Tests the record of what keel shipped behind each make target. With it a project re-proves only the targets it has changed.

A target counts as changed when its recipe, a program it runs or imports, or a target it
calls has changed. A program named only in a docstring or a message does not count. When
the record, or a line outside any rule, cannot be trusted, every target runs. A template
that cannot be read exits 1 and writes nothing.
"""

import json
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import record_shipped_targets as job  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

_MAKEFILE = """PY = python3
.PHONY: one two all
# a comment
one: ## [local] One
\t$(PY) scripts/one.py \\
\t  --flag
two: ## [local] Two
\t@echo two
all: two ## [local] All
\t$(MAKE) one
"""


def _tree(root, **files):
    held = {
        "Makefile": _MAKEFILE,
        "scripts/one.py": '"""Runs scripts/two.py."""\nimport helper\n',
        "scripts/helper.py": 'P = "jobs/deep.py"\nM = "see scripts/two.py for it"\n',
        "scripts/jobs/deep.py": "",
        "scripts/two.py": "",
    }
    held.update(files)
    for rel, text in held.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def project(tmp_path):
    """A project as shipped, its record written."""
    root = _tree(tmp_path)
    (root / "config").mkdir()
    record = json.dumps(job.shipped(str(root)))
    (root / job.RECORD).write_text(record, encoding="utf-8")
    return root


def _why(root, *more, **how):
    texts = [(root / "Makefile").read_text(encoding="utf-8"), *more]
    found = job.changed_targets(str(root), texts, **how)
    return {name: why for name, why in found.items() if why}


def test_a_makefile_is_cut_into_rules_and_lines_outside_them():
    parts = job.statements(_MAKEFILE + "A := 1\ndefine B\nx: y\nendef\n%.o: ; @x\n")
    assert [names for names, _ in parts] == [None, ["one"], ["two"], ["all"]] + 3 * [
        None
    ]
    assert parts[1][1].endswith("scripts/one.py \\\n\t  --flag")
    assert parts[5][1] == "define B\nx: y\nendef"


def test_a_recipe_reaches_imports_and_named_paths_but_no_prose(project):
    reached = job._Programs(str(project)).reached("$(PY) scripts/one.py")
    assert reached == {"scripts/one.py", "scripts/helper.py", "scripts/jobs/deep.py"}


def test_an_untouched_project_has_no_reason(project):
    assert _why(project) == {}


def test_a_program_two_steps_away_brings_back_the_target_and_its_callers(project):
    (project / "scripts/jobs/deep.py").write_text("x = 1\n", encoding="utf-8")
    why = "it reaches scripts/jobs/deep.py, which is not as keel shipped it"
    assert _why(project) == {"one": why, "all": "it runs `one`: " + why}


def test_a_new_program_a_shipped_name_now_finds_is_a_change(project):
    (project / "scripts/jobs/helper.py").write_text("", encoding="utf-8")
    assert "scripts/jobs/helper.py" in _why(project)["one"]


def test_a_rule_given_more_by_the_project_changed(project):
    assert _why(project, "two: one\n")["two"] == "its rule changed"
    assert _why(project, "two: export X = 1\n")["two"] == "its rule changed"


def test_an_added_variable_counts_only_when_something_could_read_it(project):
    assert _why(project, "MINE = 1\n") == {}
    assert set(_why(project, "MINE = 1\n", exported={"MINE"})) == {"one", "two", "all"}
    assert set(_why(project, "PY = true\n")) == {"one", "two", "all"}


def test_a_shipped_line_that_is_gone_runs_every_target(project):
    text = _MAKEFILE.replace("PY = python3\n", "")
    (project / "Makefile").write_text(text, encoding="utf-8")
    assert set(_why(project).values()) == {
        "a line keel shipped outside any rule changed or is gone"
    }


def test_no_digest_in_the_record_is_shaped_like_a_key(tmp_path):
    """A secret scanner reads a target such as `secret-scan` followed by ten or
    more unbroken letters and digits as a leaked key, and a project commits
    this record."""
    rules = "".join("secret-%d: ## [local] X\n\t@echo %d\n" % (n, n) for n in range(99))
    record = job.shipped(str(_tree(tmp_path, Makefile=_MAKEFILE + rules)))
    digests = list(record["shared"])
    digests += list(record["programs"].values()) + list(record["targets"].values())
    assert len(digests) > 99
    assert [d for d in digests if re.search(r"[\w.=+/-]{10}", d)] == []
    assert len(set(record["targets"].values())) == len(record["targets"])


def test_main_writes_the_record_and_names_a_template_it_cannot_read(
    project, tmp_path_factory, monkeypatch, capsys
):
    dest = tmp_path_factory.mktemp("dest")
    (dest / "config").mkdir()
    monkeypatch.setattr(job, "ROOT", str(dest))
    empty = tmp_path_factory.mktemp("empty")
    assert job.main(["--template", str(empty)]) == ExitCode.FAILED
    assert "was not written" in capsys.readouterr().err
    assert not (dest / job.RECORD).exists()
    assert job.main(["--template", str(project)]) == ExitCode.OK
    assert json.loads((dest / job.RECORD).read_text()) == job.shipped(str(project))
