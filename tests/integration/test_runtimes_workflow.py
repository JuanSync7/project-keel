"""
title: Integration — CI runs the runtime tests on the engine the base install leaves out
kind: tests
layer: n/a
summary: .github/workflows/runtimes.yml runs on every push and pull request with ci.yml's read-only token and concurrency group, declares the langgraph surface required so a missing engine fails instead of skipping, and runs tests/unit/runtimes on the oldest release pyproject.toml's `langgraph` extra allows and again after an upgrade to the newest; every test path it names exists, every test module that guards an import of langgraph is one it runs, and none guards it with a bare pytest.importorskip, which would skip there. The base pipeline (config/project.json `ci_pipeline.steps`) never installs LangGraph.
"""

import sys
from pathlib import Path

import pytest

import ci_adapters
import optional_deps
import source_tree

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

yaml = optional_deps.importorskip("yaml", extra="template")

pytestmark = pytest.mark.integration

_WORKFLOW = _ROOT / ".github" / "workflows" / "runtimes.yml"
_SUITE = "tests/unit/runtimes"


def _document():
    return yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))


def _runs():
    return [s["run"] for s in _document()["jobs"]["langgraph"]["steps"] if "run" in s]


def test_the_job_runs_on_every_push_with_the_engine_required():
    document = _document()
    assert document[True] == ["push", "pull_request"]  # YAML 1.1 reads `on` as true
    job = document["jobs"]["langgraph"]
    assert job["env"][optional_deps.ENV_VAR] == "langgraph"
    assert not any("if" in part for part in (job, *job["steps"]))


def test_the_job_has_the_base_workflows_token_and_cancels_its_own_stale_runs():
    document = _document()
    base = yaml.safe_load(_WORKFLOW.with_name("ci.yml").read_text(encoding="utf-8"))
    assert document["permissions"] == base["permissions"] == {"contents": "read"}
    assert document["concurrency"] == base["concurrency"]


def test_the_suite_runs_on_the_floor_of_the_extra_and_then_on_the_newest():
    project = (_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    before, after = 'langgraph = ["langgraph>=', '"]'
    floors = [
        line[len(before) : -len(after)]
        for line in project.splitlines()
        if line.startswith(before) and line.endswith(after)
    ]
    assert len(floors) == 1 and floors[0].replace(".", "").isdigit(), (
        "pyproject.toml's langgraph extra is no longer one `>=` floor"
    )
    kept = [
        run
        for run in _runs()
        if "pip install" in run or run.split()[-1] == _SUITE  # the four in question
    ]
    oldest, first, newest, second = kept
    assert optional_deps.SURFACES["langgraph"].split()[-1] in oldest
    assert '"langgraph==%s"' % floors[0] in oldest
    assert "pip install --upgrade langgraph " in newest
    assert "pytest" in first and first == second


def test_the_job_runs_every_module_that_guards_the_engine():
    guard = 'importorskip("langgraph"'
    texts = {
        str(path.relative_to(_ROOT)): path.read_text(encoding="utf-8-sig")
        for path in source_tree.glob_outside_left_out(
            _ROOT, _ROOT / "tests", "**/test_*.py"
        )
        if path != Path(__file__)
    }
    bare = [rel for rel, text in sorted(texts.items()) if "pytest." + guard in text]
    assert not bare, "use optional_deps.importorskip(..., extra=...): %s" % bare
    guarded = {rel for rel, text in texts.items() if guard in text}
    assert len(guarded) > 1, guarded
    named = {word for run in _runs() for word in run.split() if word[:6] == "tests/"}
    assert all((_ROOT / path).exists() for path in named), named
    assert {p for p in guarded if not p.startswith(_SUITE + "/")} == named - {_SUITE}


def test_the_base_pipeline_installs_no_langgraph():
    steps = ci_adapters.pipeline(_ROOT)["steps"]
    assert steps and not any("langgraph" in step["run"] for step in steps)
