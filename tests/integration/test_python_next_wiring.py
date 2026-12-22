"""
title: Integration — keel's next Python release tests the configured suite
kind: tests
layer: n/a
summary: The keel-only workflow runs an ordered subset of ci_pipeline.steps with identical commands and environments, including make test, whose environment adds only pytest's -v; checkout and setup match CI apart from the Python release. Pull requests and pushes to main are its only triggers. Bad in-memory fixtures prove each judge refuses drift and empty inputs.
"""

import copy
import json
from pathlib import Path

import pytest
from scripts import config_loader

import ci_adapters
import optional_deps

yaml = optional_deps.importorskip("yaml", extra="template")
pytestmark = pytest.mark.integration
_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOW = ".github/workflows/python-next.yml"
_TEST = "tests/integration/test_python_next_wiring.py"
_RUNS = (
    "make secrets-install",
    "make fe-install",
    "make site-data",
    "make test",
)
# Reporting only: tests/selection_guard.py accepts -v because it selects nothing.
_REPORTING = {"PYTEST_ADDOPTS": "-v"}


def with_reporting(step):
    """The pipeline step as this workflow runs it: make test also names each test."""
    if step.get("run") != "make test":
        return step
    return {**step, "env": {**step.get("env", {}), **_REPORTING}}


def run_faults(steps, pipeline):
    """Refuse empty runs, drift in command/env, reordered runs or a missing suite."""
    if not steps or not pipeline:
        return ["no run steps judged"]
    faults = []
    pipeline = [with_reporting(step) for step in pipeline]
    cursor = 0
    for step in steps:
        while cursor < len(pipeline) and pipeline[cursor] != step:
            cursor += 1
        if cursor == len(pipeline):
            faults.append("run step is not an in-order pipeline member: %r" % step)
        cursor += 1
    if not any(step.get("run") == "make test" for step in steps):
        faults.append("no make test step")
    return faults


def workflow_faults(data, pipeline):
    """Hold the single job, triggers, setup and test-only run selection to scope."""
    if not data or not pipeline:
        return ["no workflow or configured steps judged"]
    setup = copy.deepcopy(ci_adapters.GITHUB_CONSTANTS["setup_steps"])
    setup[2]["with"]["python-version"] = "${{ steps.toolchain.outputs.python_next }}"
    runs = [
        with_reporting(step)
        for step in pipeline
        if "pip install" in step["run"] or step["run"] in _RUNS
    ]
    if len(runs) != len(_RUNS) + 1:
        return ["configured pipeline lacks required installation or suite steps"]
    expected = {
        "name": "python-next",
        "on": {"pull_request": None, "push": {"branches": ["main"]}},
        "permissions": {"contents": "read"},
        "jobs": {"test": {"runs-on": "ubuntu-24.04", "steps": setup + runs}},
    }
    # YAML 1.1 treats an unquoted on key as true; both spellings mean the trigger.
    normalized = {("on" if key is True else key): value for key, value in data.items()}
    return (
        []
        if normalized == expected
        else ["python-next workflow differs from its test-only contract"]
    )


def _inputs():
    data = yaml.safe_load((_ROOT / _WORKFLOW).read_text("utf-8"))
    loaded = config_loader.read(str(_ROOT))
    pipeline = config_loader.resolve(
        loaded, config_loader.rows(("ci_pipeline",)), config_loader.CONFIG_FILE
    )[("ci_pipeline",)]["steps"]
    return data, pipeline


def test_next_python_workflow_runs_the_pipeline_subset_and_only_the_suite():
    data, pipeline = _inputs()
    assert workflow_faults(data, pipeline) == []
    steps = data["jobs"]["test"]["steps"]
    runs = [step for step in steps if "run" in step and step.get("id") != "toolchain"]
    assert run_faults(runs, pipeline) == []
    assert run_faults([], pipeline)
    assert run_faults(runs, [])
    assert run_faults(list(reversed(runs)), pipeline)
    assert run_faults([step for step in runs if step["run"] != "make test"], pipeline)
    changed = copy.deepcopy(runs)
    changed[-1]["env"] = {}
    assert run_faults(changed, pipeline)
    changed[-1]["env"] = {**runs[-1]["env"], "PYTEST_ADDOPTS": "-k unit"}
    assert run_faults(changed, pipeline)
    assert run_faults([{"run": "make lint"}] + runs, pipeline)
    assert run_faults([{"run": "unknown"}] + runs, pipeline)
    assert workflow_faults({}, pipeline)
    assert workflow_faults(data, [])
    for edit in (
        "triggers",
        "python",
        "extra-job",
        "extra-run",
        "history",
        "permissions",
    ):
        bad = copy.deepcopy(data)
        if edit == "triggers":
            bad[True if True in bad else "on"] = ["push", "pull_request"]
        elif edit == "python":
            bad["jobs"]["test"]["steps"][2]["with"]["python-version"] = "3.14"
        elif edit == "extra-job":
            bad["jobs"]["lint"] = bad["jobs"]["test"]
        elif edit == "extra-run":
            bad["jobs"]["test"]["steps"].append({"run": "make lint"})
        elif edit == "history":
            bad["jobs"]["test"]["steps"][0]["with"]["fetch-depth"] = 1
        else:
            bad["permissions"]["contents"] = "write"
        assert workflow_faults(bad, pipeline), edit
    assert workflow_faults(data, [{"run": "make test"}])


def test_next_python_workflow_and_its_gate_are_keel_only():
    excluded = yaml.safe_load((_ROOT / "copier.yml").read_text("utf-8"))["_exclude"]
    assert _WORKFLOW in excluded
    assert _TEST in excluded


def test_generated_toolchain_keeps_the_primary_choice_and_disables_python_next():
    jinja2 = optional_deps.importorskip("jinja2", extra="template")
    text = (_ROOT / "config/project.json.jinja").read_text("utf-8")
    block = text.split('  "toolchain": {', 1)[1].split("\n  },", 1)[0]
    rendered = (
        jinja2.Environment(undefined=jinja2.StrictUndefined)
        .from_string("{" + block + "}")
        .render(toolchain_python="3.12")
    )
    toolchain = json.loads(rendered)
    assert toolchain["python"] == "3.12"
    assert toolchain["python_next"] is None
