"""
title: Integration — the install-source gate catches each planted step
kind: tests
layer: n/a
summary: Proves that the gate on install steps catches a step that ignores the configured package mirrors, for each way to write an install, put in a copy of the CI workflow.
@covers scripts/install_sources.py

A wired step put in the same copy is no fault. The gate itself,
test_install_sources_gate.py, ships to projects; its proof stays in the template
(ADR K-0033).
"""

import shutil
from pathlib import Path

import pytest
from test_install_sources_gate import _faults

import optional_deps

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("make") is None, reason="make not installed"),
]
_WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def _workflows_copy(folder):
    """(a copy of the workflows under *folder*, its ci.yml). A project whose CI
    is GitLab's alone ships no ci.yml, so there the copy's is one bare job."""
    workflows = folder / "workflows"
    ci = workflows / "ci.yml"
    if (_WORKFLOWS / "ci.yml").is_file():
        shutil.copytree(str(_WORKFLOWS), str(workflows))
    else:
        workflows.mkdir(parents=True)
        ci.write_text("jobs: {test: {steps: [{run: make fe-install}]}}\n")
    return workflows, ci


@pytest.mark.parametrize(
    "run",
    [
        "pip3 install requests",
        "python -m pip install requests",
        "python3 -m pip install -e .",
        "/usr/bin/pip install requests",
        "cd . && pip -q install requests",
        "npm i left-pad",
        "npm add left-pad",
        "npx playwright install chromium",
        "npx -y playwright@1.49 install",
        "npm exec playwright install",
        "pnpm install",
        "yarn install",
        "yarn",
        "echo start\nyarn add left-pad",
        "sudo pip install requests",
        "PIP_NO_CACHE_DIR=1 pip install requests",
        # A literal mirror passes the set check and is caught with the source null.
        "pip install requests --index-url https://pypi.mirror.example.invalid/simple/",
        "npm ci --registry https://npm.mirror.example.invalid/registry/",
    ],
    ids=lambda run: run.replace("\n", " / "),
)
def test_an_unwired_install_step_put_in_a_copy_of_ci_yml_is_a_fault(tmp_path, run):
    yaml = optional_deps.importorskip("yaml", extra="template")
    workflows, ci = _workflows_copy(tmp_path)
    doc = yaml.safe_load(ci.read_text("utf-8"))
    next(iter(doc["jobs"].values()))["steps"].append({"run": run})
    ci.write_text(yaml.safe_dump(doc))
    judged, faults = _faults(tmp_path, workflows)
    assert faults and all(run.strip() in f for f in faults), faults


def test_a_wired_pip3_step_put_in_a_copy_of_ci_yml_is_no_fault(tmp_path):
    """The differential: the injected cases are faults because they are
    unwired, not because the judge refuses any new install."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    workflows, ci = _workflows_copy(tmp_path)
    before, _ = _faults(tmp_path / "a", workflows)
    doc = yaml.safe_load(ci.read_text("utf-8"))
    run = 'index=$(python scripts/install_sources.py python_index) && pip3 install x ${index:+--index-url "$index"}'
    next(iter(doc["jobs"].values()))["steps"].append({"run": run})
    ci.write_text(yaml.safe_dump(doc))
    judged, faults = _faults(tmp_path / "b", workflows)
    assert judged == before + 1 and faults == [], faults
