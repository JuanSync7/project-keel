"""
title: Integration — every CI adapter runs exactly config/project.json ci_pipeline.steps, in order
kind: tests
layer: n/a
summary: config/project.json `ci_pipeline.steps` is the one statement of what CI runs, and each adapter file present (`ci_pipeline.adapters`: .github/workflows/ci.yml, .gitlab-ci.yml) is held to it through tests/ci_adapters.py parity_faults. The GitHub workflow has exactly its shipped top-level keys, triggers, job set, per-job and per-step keys, setup values and configured env maps: foreign keys and every missing mapping key, added jobs or steps, job or step conditions, changed triggers, boolean checkout depth, a job `timeout-minutes` that is missing or is no whole number above zero (any other number is the project's own choice), duplicate or merged keys and unreadable YAML are rejected with file/key diagnostics; equivalent YAML passes. In the template, tests/integration/test_ci_pipeline_gate_proof.py holds every job of every workflow keel ships to a `timeout-minutes`. The GitLab rule reads the same in tests/ci_adapters.py, features.md and deterministic-checks.md. In a project, the `ci_pipeline` answer in .copier-answers.yml picks what is judged. The cases that plant each fault are in tests/integration/test_ci_pipeline_gate_proof.py, which stays in the template.
"""

from pathlib import Path

import pytest

import ci_adapters

_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.integration


def test_every_adapter_present_runs_the_configured_steps_in_order():
    faults = ci_adapters.parity_faults(_ROOT)
    assert faults == [], "\n".join(faults)


def test_every_workflow_limits_permissions_and_pins_external_actions() -> None:
    faults = ci_adapters.workflow_faults(_ROOT)
    assert faults == [], "\n".join(faults)


def test_the_gitlab_rule_reads_the_same_in_the_module_and_both_docs():
    """The rule is stated once in each of three places, in the same words,
    and names every key of the module's closed vocabularies."""
    words = " ".join(ci_adapters.__doc__.split())
    start = words.index("The GitLab judge guards whether")
    rule = words[start : words.index('equals `"0"`.', start) + len('equals `"0"`.')]
    for doc in ("docs/reference/features.md", "docs/guides/deterministic-checks.md"):
        assert rule in " ".join((_ROOT / doc).read_text("utf-8").split()), doc
    for key in ci_adapters.GITLAB_GLOBAL_KEYS | ci_adapters.GITLAB_PLACEMENT_KEYS:
        assert "`%s`" % key in rule, key
