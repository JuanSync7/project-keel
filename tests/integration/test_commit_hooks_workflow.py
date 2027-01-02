"""
title: Integration — CI sets up a clone and runs every commit hook
kind: tests
layer: n/a
summary: Holds .github/workflows/commit-hooks.yml to what it is for: on every push it sets up a fresh clone with `make setup`, runs each commit hook over every file, and makes real commits through the installed hooks. A dropped step, a skipped hook or a hook that accepts anything must fail.

The commits are made for real here, in a small repository whose hooks are stubs.
"""

import copy
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

import hermetic_git
import optional_deps

yaml = optional_deps.importorskip("yaml", extra="template")
pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOWS = _ROOT / ".github" / "workflows"
_SETUP = "make setup PY=python"
_HOOKS = ".venv/bin/pre-commit run --all-files --show-diff-on-failure"
_COMMITS = "a commit runs the installed hooks"


def _load(name: str) -> Dict[str, Any]:
    data = yaml.safe_load((_WORKFLOWS / name).read_text(encoding="utf-8"))
    # YAML 1.1 reads an unquoted on key as true.
    return {("on" if key is True else key): value for key, value in data.items()}


def _job(data: Dict[str, Any]) -> Dict[str, Any]:
    job: Dict[str, Any] = data["jobs"]["hooks"]
    return job


def faults(data: Dict[str, Any], base: Dict[str, Any]) -> List[str]:
    """Each way *data* is not the workflow this module describes."""
    found = [
        "%s differs from ci.yml" % key
        for key in ("on", "permissions", "concurrency")
        if data.get(key) != base[key]
    ]
    jobs = data.get("jobs") or {}
    if list(jobs) != ["hooks"]:
        return found + ["the jobs are %s" % sorted(jobs)]
    job = jobs["hooks"]
    for part in (data, job, *job["steps"]):
        # An env could carry SKIP, which pre-commit reads to leave a hook out, and
        # another shell could go on after a command that failed.
        unset = ("env", "if", "continue-on-error", "shell", "defaults")
        found += ["%s is set" % key for key in unset if key in part]
    first = job["steps"][0]
    if first.get("with", {}).get("fetch-depth") != 0:
        found.append("the history is cut, and the secret scan reads all of it")
    runs = [step["run"] for step in job["steps"] if "run" in step]
    if runs[1:3] != [_SETUP, _HOOKS]:
        found.append("the steps are not the setup, then every hook: %s" % runs[1:3])
    if [step.get("name") for step in job["steps"] if "run" in step][3:] != [_COMMITS]:
        found.append("the last step is not the real commits")
    return found


def test_the_workflow_sets_up_a_clone_and_runs_every_hook() -> None:
    assert faults(_load("commit-hooks.yml"), _load("ci.yml")) == []


_PLANTS: Dict[str, Callable[[Dict[str, Any]], object]] = {
    "fewer events": lambda d: d.update(on=["push"]),
    "a wider token": lambda d: d["permissions"].update(contents="write"),
    "no cancel": lambda d: d.pop("concurrency"),
    "another job": lambda d: d["jobs"].update(more=_job(d)),
    "a skipped hook": lambda d: _job(d).update(env={"SKIP": "ruff"}),
    "a skipped hook in one step": lambda d: _job(d)["steps"][-2].update(
        env={"SKIP": "ruff"}
    ),
    "a condition": lambda d: _job(d)["steps"][-1].update({"if": "false"}),
    "a failure let through": lambda d: _job(d)["steps"][-2].update(
        {"continue-on-error": True}
    ),
    "a shell that goes on after a failure": lambda d: _job(d)["steps"][-1].update(
        shell="bash {0}"
    ),
    "that shell for every step": lambda d: d.update(
        defaults={"run": {"shell": "bash {0}"}}
    ),
    "a shallow clone": lambda d: _job(d)["steps"][0]["with"].update({"fetch-depth": 1}),
    "no setup": lambda d: _job(d)["steps"].pop(-3),
    "no hooks": lambda d: _job(d)["steps"].pop(-2),
    "one hook": lambda d: _job(d)["steps"][-2].update(run=_HOOKS + " ruff"),
    "no commit": lambda d: _job(d)["steps"].pop(),
}


@pytest.mark.parametrize("plant", sorted(_PLANTS))
def test_a_drifted_workflow_is_refused(plant: str) -> None:
    data = copy.deepcopy(_load("commit-hooks.yml"))
    _PLANTS[plant](data)
    assert faults(data, _load("ci.yml")), plant


@pytest.mark.parametrize(
    "pre_commit, commit_msg, green",
    [
        ("exit 0", 'grep -q "^chore: " "$1"', True),
        ("exit 1", 'grep -q "^chore: " "$1"', False),
        ("exit 0", "exit 0", False),
        ("exit 0", "exit 1", False),
        ("exit 0", None, False),
    ],
)
def test_the_commits_fail_unless_both_hooks_judge_them(
    tmp_path: Path, pre_commit: str, commit_msg: Optional[str], green: object
) -> None:
    """The step's own shell lines, run as GitHub runs them."""
    [script] = [
        step["run"]
        for step in _job(_load("commit-hooks.yml"))["steps"]
        if step.get("name") == _COMMITS
    ]
    repo = tmp_path / "repo"
    repo.mkdir()
    env = hermetic_git.git_env(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    for name, body in (("pre-commit", pre_commit), ("commit-msg", commit_msg)):
        if body is not None:
            hook = repo / ".git" / "hooks" / name
            hook.parent.mkdir(exist_ok=True)
            hook.write_text("#!/bin/sh\n%s\n" % body, encoding="utf-8")
            hook.chmod(0o755)
    ran = subprocess.run(
        ["bash", "-e", "-c", script], cwd=repo, env=env, capture_output=True, text=True
    )
    assert (ran.returncode == 0) is green, ran.stdout + ran.stderr
