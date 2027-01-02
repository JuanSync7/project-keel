"""
title: Integration — keel's second Python release runs the whole suite in shares
kind: tests
layer: n/a
summary: Holds .github/workflows/python-second.yml to the sharded suite in suite-shards.yml, so the second Python release runs the whole suite, and proves the judge refuses drift.

suite-shards.yml is held to ci.yml by tests/integration/test_suite_shards.py. The
differences allowed here are the Python release, pytest's -v, the artifact names, the
last job's name and verdict step, and no plan job: pull requests and pushes to main
are the only triggers.
"""

import copy
import json
import subprocess
from pathlib import Path

import pytest
from child_env import build_child_env

import optional_deps

yaml = optional_deps.importorskip("yaml", extra="template")
pytestmark = pytest.mark.integration
_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOW = ".github/workflows/python-second.yml"
_BASE = ".github/workflows/suite-shards.yml"
_TEST = "tests/integration/test_python_second_wiring.py"
_PREFIX = "python-second-shard-"
# Reporting only: tests/selection_guard.py accepts -v because it selects nothing.
_REPORTING = {"PYTEST_ADDOPTS": "-v"}
_VERDICT = {
    "name": "every shard did its part",
    "run": 'echo "shard: ${{ needs.shard.result }}"\n'
    '[ "${{ needs.shard.result }}" = success ]\n',
}


def _load(relative):
    data = yaml.safe_load((_ROOT / relative).read_text("utf-8"))
    # YAML 1.1 reads an unquoted on key as true.
    return {("on" if key is True else key): value for key, value in data.items()}


def expected_workflow(base):
    """What python-second.yml must hold, derived from suite-shards.yml."""
    shard = copy.deepcopy(base["jobs"]["shard"])
    del shard["needs"], shard["if"]
    for step in shard["steps"]:
        if str(step.get("uses", "")).startswith("actions/setup-python@"):
            step["with"]["python-version"] = (
                "${{ steps.toolchain.outputs.python_second }}"
            )
        if "suite_shards.py run" in step.get("run", ""):
            step["env"] = {**step["env"], **_REPORTING}
        if str(step.get("uses", "")).startswith("actions/upload-artifact@"):
            step["with"]["name"] = _PREFIX + "${{ matrix.shard }}"
    judge = copy.deepcopy(base["jobs"]["suite"])
    del judge["name"]
    judge["needs"] = ["shard"]
    after = judge["steps"][1:]
    for step in after:
        del step["if"]
        if "pattern" in step.get("with", {}):
            step["with"]["pattern"] = _PREFIX + "*"
    judge["steps"] = [_VERDICT, *after]
    return {
        "name": "python-second",
        "on": {"pull_request": None, "push": {"branches": ["main"]}},
        "permissions": base["permissions"],
        "concurrency": base["concurrency"],
        "jobs": {"shard": shard, "suite-second": judge},
    }


def workflow_faults(data, base):
    """Refuse an empty input and any part that differs from the derived one."""
    if not data or not base:
        return ["no workflow or base workflow judged"]
    want = expected_workflow(base)
    faults = [
        "%s differs" % key
        for key in sorted({*want, *data} - {"jobs"})
        if data.get(key) != want.get(key)
    ]
    jobs = data.get("jobs") or {}
    faults += [
        "job %s differs" % name
        for name in sorted({*want["jobs"], *jobs})
        if jobs.get(name) != want["jobs"].get(name)
    ]
    return faults


def test_the_second_python_workflow_is_the_sharded_suite_on_that_release():
    assert workflow_faults(_load(_WORKFLOW), _load(_BASE)) == []


def _run(job, text):
    return next(s for s in job["steps"] if text in s.get("run", ""))


def _shard(data):
    return data["jobs"]["shard"]


_PLANTS = {
    "triggers": lambda d: d.update(on=["push", "pull_request"]),
    "literal-python": lambda d: _shard(d)["steps"][2]["with"].update(
        {"python-version": "3.11"}
    ),
    "extra-job": lambda d: d["jobs"].update(lint=_shard(d)),
    "extra-run": lambda d: _shard(d)["steps"].append({"run": "make lint"}),
    "lost-run": lambda d: _shard(d)["steps"].remove(_run(_shard(d), "site-data")),
    "no-suite": lambda d: _shard(d)["steps"].remove(_run(_shard(d), "suite_shards")),
    "reordered": lambda d: _shard(d)["steps"].reverse(),
    "no-env": lambda d: _run(_shard(d), "suite_shards").pop("env"),
    "narrowed": lambda d: _run(_shard(d), "suite_shards")["env"].update(
        PYTEST_ADDOPTS="-k unit"
    ),
    "history": lambda d: _shard(d)["steps"][0]["with"].update({"fetch-depth": 1}),
    "permissions": lambda d: d["permissions"].update(contents="write"),
    "no-concurrency": lambda d: d.pop("concurrency"),
    "fail-fast": lambda d: _shard(d)["strategy"].update({"fail-fast": True}),
    "lost-share": lambda d: _shard(d)["strategy"]["matrix"]["shard"].pop(),
    "judge-skips": lambda d: d["jobs"]["suite-second"].pop("if"),
    "no-judge": lambda d: d["jobs"]["suite-second"]["steps"].pop(),
}


@pytest.mark.parametrize("plant", sorted(_PLANTS))
def test_the_judge_refuses_a_drifted_second_python_workflow(plant):
    data, base = json.loads(json.dumps([_load(_WORKFLOW), _load(_BASE)]))
    _PLANTS[plant](data)
    assert workflow_faults(data, base), plant


def test_the_judge_refuses_empty_inputs():
    assert workflow_faults({}, _load(_BASE))
    assert workflow_faults(_load(_WORKFLOW), {})


@pytest.mark.parametrize(
    "result, green",
    [("success", True), ("failure", False), ("cancelled", False), ("skipped", False)],
)
def test_the_last_job_is_green_only_when_every_shard_passed(result, green):
    script = _load(_WORKFLOW)["jobs"]["suite-second"]["steps"][0]["run"]
    assert script.count("${{ needs.shard.result }}") == 2
    script = script.replace("${{ needs.shard.result }}", result)
    # GitHub runs a `run:` with `bash -e`.
    ran = subprocess.run(
        ["bash", "-e", "-c", script],
        env=build_child_env(),
        capture_output=True,
        timeout=60,
    )
    assert (ran.returncode == 0) is green


def test_second_python_workflow_and_its_gate_are_keel_only():
    excluded = yaml.safe_load((_ROOT / "copier.yml").read_text("utf-8"))["_exclude"]
    assert _WORKFLOW in excluded
    assert _TEST in excluded


def test_generated_toolchain_keeps_the_primary_choice_and_disables_python_second():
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
    assert toolchain["python_second"] is None
