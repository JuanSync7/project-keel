"""
title: Integration — the pip cache gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate on pip download caching catches each planted fault: a missing or wrong cache, a key that names the wrong files, and an install that is missing or runs only sometimes.

The gate itself, test_pip_cache_gate.py, ships to projects; its proof stays in
the template (ADR K-0033).
"""

from pathlib import Path
from typing import Any, Dict, Tuple

import pytest
from test_pip_cache_gate import cache_faults
from test_toolchain_gate import _workflows

pytestmark = pytest.mark.integration


def _workflow(
    tmp_path: Path, *, install: str = "pip install -e .", paths: str = "pyproject.toml"
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Write a one-job workflow fixture and its pyproject.toml under tmp_path."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "fixture"\n')
    setup: Dict[str, Any] = {
        "uses": "actions/setup-python@v6",
        "with": {"cache": "pip", "cache-dependency-path": paths},
    }
    run: Dict[str, Any] = {"run": install}
    return {"extra.yaml": {"jobs": {"build": {"steps": [setup, run]}}}}, setup, run


@pytest.mark.parametrize(
    "fault",
    [
        "missing-cache",
        "wrong-cache",
        "missing-path",
        "missing-file",
        "unread-file",
        "missing-install",
        "conditional-install",
        "shell-conditional-install",
        "soft-install",
        "missing-setup",
    ],
)
def test_cache_faults_fail_closed(tmp_path, fault):
    workflows, setup, run = _workflow(tmp_path)
    assert cache_faults(tmp_path, workflows) == (1, [])
    if fault == "missing-cache":
        del setup["with"]["cache"]
    elif fault == "wrong-cache":
        setup["with"]["cache"] = "poetry"
    elif fault == "missing-path":
        del setup["with"]["cache-dependency-path"]
    elif fault == "missing-file":
        setup["with"]["cache-dependency-path"] = "missing.lock"
    elif fault == "unread-file":
        (tmp_path / "unread.lock").write_text("")
        setup["with"]["cache-dependency-path"] += "\nunread.lock"
    elif fault == "missing-install":
        run["run"] = "echo no-install"
    elif fault == "conditional-install":
        run["if"] = "steps.python.outputs.cache-hit != true"
    elif fault == "shell-conditional-install":
        run["run"] = (
            "[ '${{ steps.python.outputs.cache-hit }}' != true ] && pip install -e ."
        )
    elif fault == "soft-install":
        run["continue-on-error"] = True
    elif fault == "missing-setup":
        del setup["uses"]
    assert cache_faults(tmp_path, workflows)[1], fault


@pytest.mark.parametrize("installer", ["pip", "pip3", "python -m pip"])
def test_requirements_constraints_and_working_directories_are_keyed(
    tmp_path, installer
):
    package = tmp_path / "package"
    package.mkdir()
    workflows, _, run = _workflow(
        tmp_path,
        install=installer
        + " install -e ./package --requirement=reqs.txt -cconstraints.lock",
        paths="package/pyproject.toml\nreqs.txt\nconstraints.lock\nnested.txt",
    )
    (package / "pyproject.toml").write_text('[project]\nname = "fixture"\n')
    (tmp_path / "reqs.txt").write_text("-r nested.txt\n")
    (tmp_path / "nested.txt").write_text("example==1\n")
    (tmp_path / "constraints.lock").write_text("example==1\n")
    assert cache_faults(tmp_path, workflows) == (1, [])
    run["working-directory"] = "package"
    run["run"] = (
        installer + " install -e . -r../reqs.txt --constraint=../constraints.lock"
    )
    assert cache_faults(tmp_path, workflows) == (1, [])
    setup = workflows["extra.yaml"]["jobs"]["build"]["steps"][0]
    setup["with"]["cache-dependency-path"] = "package/pyproject.toml"
    assert cache_faults(tmp_path, workflows)[1], "unkeyed requirements passed"


def test_reader_discovers_additional_workflows_and_all_setup_steps(tmp_path):
    _workflow(tmp_path)
    folder = tmp_path / ".github" / "workflows"
    folder.mkdir(parents=True)
    for name in ("first.yml", "additional.yaml"):
        (folder / name).write_text(
            "jobs:\n  build:\n    steps:\n"
            "      - uses: actions/setup-python@v6\n"
            "        with:\n          cache: pip\n"
            "          cache-dependency-path: pyproject.toml\n"
            "      - run: pip install -e .\n"
            "      - uses: actions/setup-python@v6\n"
            "        with:\n          cache: pip\n"
            "          cache-dependency-path: pyproject.toml\n"
            "      - run: pip install -e .\n"
        )
    assert cache_faults(tmp_path, _workflows(tmp_path)) == (4, [])
    assert cache_faults(tmp_path, {})[1], "zero setup steps passed"


def test_missing_install_input_is_a_failure(tmp_path):
    workflows, _, _ = _workflow(tmp_path, install="pip install -r absent.txt")
    with pytest.raises(AssertionError, match="install input does not exist"):
        cache_faults(tmp_path, workflows)


@pytest.mark.parametrize("editable", ["--editable=.[dev]", "-e.[dev]"])
def test_attached_editable_options_read_the_project(tmp_path, editable):
    workflows, _, _ = _workflow(tmp_path, install="pip install " + editable)
    assert cache_faults(tmp_path, workflows) == (1, [])


@pytest.mark.parametrize("install", ["make setup", "make setup PY=python"])
def test_make_setup_installs_the_project(tmp_path: Path, install: str) -> None:
    workflows, setup, run = _workflow(tmp_path, install=install)
    assert cache_faults(tmp_path, workflows) == (1, [])
    run["if"] = "false"
    assert cache_faults(tmp_path, workflows)[1], "a conditional setup passed"
    del run["if"]
    for other in ("make setup-docs", "make setup -n", "make setup MAKEFLAGS=-n"):
        run["run"] = other
        assert cache_faults(tmp_path, workflows)[1], other
    (tmp_path / "other.txt").write_text("")
    run["run"] = install
    setup["with"]["cache-dependency-path"] = "other.txt"
    assert cache_faults(tmp_path, workflows)[1], "an unkeyed setup passed"


def test_a_project_named_in_requirements_is_also_keyed(tmp_path):
    workflows, setup, _ = _workflow(
        tmp_path,
        install="pip install -r requirements.txt",
        paths="requirements.txt\npyproject.toml",
    )
    (tmp_path / "requirements.txt").write_text("-e .\n")
    assert cache_faults(tmp_path, workflows) == (1, [])
    setup["with"]["cache-dependency-path"] = "requirements.txt"
    assert cache_faults(tmp_path, workflows)[1], "unkeyed editable project passed"
