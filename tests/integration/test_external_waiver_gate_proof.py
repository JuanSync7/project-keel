"""
title: Integration — the external-waiver gate catches each planted waiver
kind: tests
layer: n/a
summary: Proves that the gate on lint suppressions for `external` codes catches a stale one, a code no gate owns and an empty scope, in a throwaway project.

The gate itself, test_external_waiver_gate.py, ships to projects; its proof stays in
the template (ADR K-0033).
"""

import json

import pytest
from test_external_waiver_gate import _CUSTOM_GATE, _ROOT, stale_external_waivers

from script_copy import copy_with_imports

pytestmark = pytest.mark.integration


def _project(tmp_path, codes, text):
    root = tmp_path / "project"
    (root / "chosen").mkdir(parents=True)
    copy_with_imports(root, _ROOT, ["config/project.json"])
    (root / "pyproject.toml").write_text(
        "[tool.ruff.lint]\nexternal = %s\n" % json.dumps(codes), encoding="utf-8"
    )
    (root / "Makefile").write_text(
        "CODE_ROOTS := chosen absent\nPY_ROOTS := $(wildcard $(CODE_ROOTS))\n",
        encoding="utf-8",
    )
    (root / "chosen" / "probe.py").write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "value = 1  # noqa: F401\n",
            ["chosen/probe.py:1: stale external waiver F401"],
        ),
        (
            "import os\nvalue = 1  # noqa: F401\n",
            ["chosen/probe.py:2: stale external waiver F401"],
        ),
        (
            "import os  # noqa: F401, S603\n",
            ["chosen/probe.py:1: stale external waiver S603"],
        ),
        ("import os  # noqa: F401 -- compatibility import\n", []),
    ],
)
def test_waivers_match_both_code_and_line_in_the_project_scope(
    tmp_path, text, expected
):
    root = _project(tmp_path, ["F401", "S603"], text)
    # A stale waiver outside PY_ROOTS must not expand this project's lint scope.
    (root / "outside.py").write_text("value = 1  # noqa: F401\n", encoding="utf-8")
    assert stale_external_waivers(root) == expected


@pytest.mark.parametrize(
    ("codes", "text", "message"),
    [
        ([], "value = 1\n", "zero codes"),
        (["F401"], "value = '# noqa: F401'\n", "zero Ruff waivers"),
        (["UNKNOWN999"], "value = 1\n", "UNKNOWN999.*no named custom gate"),
        (["DROP001"], "value = 1\n", "DROP001.*no named custom gate"),
    ],
)
def test_empty_or_unowned_policies_fail_loudly(tmp_path, codes, text, message):
    root = _project(tmp_path, codes, text)
    with pytest.raises(AssertionError, match=message):
        stale_external_waivers(root)


def test_custom_codes_require_the_owner_and_do_not_count_as_ruff_codes(tmp_path):
    root = _project(tmp_path, ["DROP001"], "value = 1\n")
    copy_with_imports(root, _ROOT, [_CUSTOM_GATE])
    with pytest.raises(AssertionError, match="zero Ruff codes"):
        stale_external_waivers(root)
    (root / "pyproject.toml").write_text(
        '[tool.ruff.lint]\nexternal = ["F401", "DROP001"]\n', encoding="utf-8"
    )
    (root / "chosen" / "probe.py").write_text(
        "import os  # noqa: F401\nvalue = 1  # noqa: DROP001\n", encoding="utf-8"
    )
    assert stale_external_waivers(root) == []


def test_empty_make_scope_fails_loudly(tmp_path):
    root = _project(tmp_path, ["F401"], "import os  # noqa: F401\n")
    (root / "Makefile").write_text("PY_ROOTS :=\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="PY_ROOTS: zero roots"):
        stale_external_waivers(root)
