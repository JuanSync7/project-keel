"""
title: Integration — the toolchain gate catches each planted fault
kind: tests
layer: n/a
summary: Proves test_toolchain_gate.py can fail: each planted runner, version, setup-order, floor, recipe-order and second-release fault is reported. The gate ships to projects; this proof stays in the template (ADR K-0033).
"""

import config_loader
import pytest
from test_toolchain_gate import (
    _CHECKER,
    _FE_INSTALL,
    _STEP_ID,
    _expression,
    _floors,
    _toolchain,
    python_faults,
    recipe_faults,
    runner_faults,
    second_python_faults,
    second_workflow_faults,
    setup_faults,
)

pytestmark = pytest.mark.integration


def test_a_moving_or_unlisted_runner_is_reported():
    images = _toolchain()["runner_images"]

    def one(runs_on):
        return {"w.yml": {"on": {"push": None}, "jobs": {"j": {"runs-on": runs_on}}}}

    assert runner_faults(one("ubuntu-latest"), images)[1]
    assert runner_faults(one("ubuntu-22.04"), images)[1]
    assert runner_faults(one(["self-hosted", "ubuntu-latest"]), images)[1]
    assert runner_faults({"w.yml": {"jobs": {"j": {"steps": []}}}}, images)[1]
    assert runner_faults(one(images[0]), images)[1] == []


def test_the_loader_refuses_a_runner_list_that_pins_nothing():
    rows = config_loader.rows(("toolchain", "runner_images"))

    def resolved(images):
        loaded = {"toolchain": {"runner_images": images}}
        return config_loader.resolve(loaded, rows, config_loader.CONFIG_FILE)

    # A list naming a moving label, a blank label, or no label at all pins no
    # image, so the gate would judge against nothing it can hold.
    # A space around a moving label still names it: the label is judged stripped.
    for images in (
        [],
        ["ubuntu-latest"],
        ["ubuntu-24.04", "macos-latest"],
        [" "],
        ["ubuntu-latest "],
        ["ubuntu-24.04", " macos-latest\t"],
    ):
        with pytest.raises(config_loader.ConfigError) as refused:
            resolved(images)
        assert "toolchain.runner_images" in "\n".join(refused.value.lines), images
    pinned = ["ubuntu-24.04", "ubuntu-22.04-arm"]
    assert resolved(pinned)[("toolchain", "runner_images")] == pinned


def test_a_setup_step_without_its_toolchain_source_is_reported():
    toolchain = {
        "id": _STEP_ID,
        "run": 'python3 %s versions >> "$GITHUB_OUTPUT"' % (_CHECKER),
    }
    node = {"uses": "actions/setup-node@v6", "with": {"node-version": "22"}}
    fed = {
        "uses": "actions/setup-node@v6",
        "with": {"node-version": _expression("node")},
    }

    def job(*steps):
        return {"w.yml": {"jobs": {"j": {"runs-on": "x", "steps": list(steps)}}}}

    assert setup_faults(job(toolchain, node))[1], "a literal node-version passed"
    assert setup_faults(job(fed, toolchain))[1], "a setup before its source passed"
    assert setup_faults(job(fed))[1], "a setup with no toolchain step passed"
    assert setup_faults(job(toolchain, fed)) == (1, [])
    for output in ("python", "python_second"):
        python = {
            "uses": "actions/setup-python@v6",
            "with": {"python-version": _expression(output)},
        }
        assert setup_faults(job(toolchain, python)) == (1, [])
        assert setup_faults(job(python, toolchain))[1]
    for value in ("3.14", _expression("unknown"), _expression("node")):
        python = {"uses": "actions/setup-python@v6", "with": {"python-version": value}}
        assert setup_faults(job(toolchain, python))[1]


def test_a_python_outside_a_floor_is_reported():
    bad = python_faults("3.11", [("layers.backend.python", ">=3.12")])
    assert bad and "toolchain.python" in bad[0]
    assert python_faults("3.12", [("layers.backend.python", ">=3.10,<3.13")]) == []


def test_an_install_before_the_node_check_is_reported():
    reordered = "%s:\n\t(cd x && npm install)\n\t$(PY) %s node\n" % (
        _FE_INSTALL,
        _CHECKER,
    )
    assert recipe_faults(reordered), "an install before the check passed"


def test_a_second_release_outside_the_floors_is_reported():
    floors = _floors()
    assert second_python_faults("3.11", None, floors) == []
    assert second_python_faults("3.11", "3.14", [("backend", ">=3.10,<3.14")])
    assert second_python_faults("3.11", "3.14", [("requires-python", ">=3.15")])
    assert second_python_faults("3.14", "3.11", [("backend", ">=3.12")])
    for value in ("3.11", "3.11.0", "3.11.9"):
        assert second_python_faults("3.11", value, floors)
    for value in ("3.10", "3.14"):
        assert second_python_faults("3.11", value, floors) == []
    assert second_python_faults("3.11", "3.14", [])
    assert second_python_faults("3.9", "3.10", [("backend", ">=3.10")]) == []


def test_a_release_and_its_installer_configured_apart_are_reported():
    installer = {
        "uses": "actions/setup-python@v6",
        "with": {"python-version": _expression("python_second")},
    }
    installing = {"w.yml": {"jobs": {"test": {"steps": [installer]}}}}
    absent = {"w.yml": {"jobs": {"test": {"steps": []}}}}
    assert second_workflow_faults(installing, None)
    assert second_workflow_faults(absent, "3.14")
    assert second_workflow_faults({}, None)
    # A project that chose GitLab alone ships no workflow: only a release set
    # with nothing to install it is a fault there.
    assert second_workflow_faults({}, None, may_ship_none=True) == []
    assert second_workflow_faults({}, "3.14", may_ship_none=True)
    assert second_workflow_faults(installing, None, may_ship_none=True)
    assert second_workflow_faults(installing, "3.14") == []
    assert second_workflow_faults(absent, None) == []
