"""
title: Integration — the banned-API gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate test_banned_api_gate.py can fail: a literal reflection over a banned name is reported, and an unreadable policy is refused. The gate itself, test_banned_api_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

from test_banned_api_gate import (  # noqa: E402
    banned_findings,
    banned_policy,
)

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


def _project(tmp_path, text):
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    # The fixture uses the real policy too: adding a banned API must exercise it.
    (root / "pyproject.toml").write_bytes((_ROOT / "pyproject.toml").read_bytes())
    (root / "src" / "probe.py").write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    "text",
    [
        'import functools\ngetattr(functools, "cache")\n',
        'import functools as ft\ngetattr(ft, "lru_cache")\n',
        "from functools import *\n",
        'import functools\ngetattr(functools, "cache", None)\n',
        'import functools\ngetattr(\n functools, "cache"\n)\n',
        'import functools\ngetattr(functools, "cache")  # noqa: TID251\n',
    ],
)
def test_literal_bypasses_are_findings(tmp_path, text):
    findings = banned_findings(_project(tmp_path, text))
    assert len(findings) == 1 and "src/probe.py:" in findings[0], findings


@pytest.mark.parametrize(
    "text",
    [
        "import functools\ngetattr(functools, name)\n",
        'getattr(obj, "cache")\n',
        'import functools\ngetattr(functools, "reduce")\n',
        'import functools\ngetattr(functools, "cache")  # noqa: TID251 -- tests the adapter\n',
        "from functools import *  # noqa: TID251 -- tests wildcard compatibility\n",
        "text = 'getattr(functools, \"cache\")'\n",
    ],
)
def test_dynamic_names_objects_and_reasoned_waivers_are_clean(tmp_path, text):
    assert banned_findings(_project(tmp_path, text)) == []


def test_policy_is_read_from_pyproject(tmp_path):
    root = _project(tmp_path, 'import example\ngetattr(example, "blocked")\n')
    (root / "pyproject.toml").write_text(
        "[tool.ruff.lint.flake8-tidy-imports.banned-api]\n"
        '"example.blocked".msg = "fixture policy"\n',
        encoding="utf-8",
    )
    findings = banned_findings(root)
    assert len(findings) == 1 and "example.blocked" in findings[0], findings


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "no banned-api policy"),
        ("[tool.ruff.lint.flake8-tidy-imports.banned-api]\n", "empty or malformed"),
        (
            "[tool.ruff.lint.flake8-tidy-imports]\nbanned-api = []\n",
            "empty or malformed",
        ),
        (
            '[tool.ruff.lint.flake8-tidy-imports.banned-api]\n"example.blocked" = "bad"\n',
            "malformed banned-api",
        ),
        (
            '[tool.ruff.lint.flake8-tidy-imports.banned-api]\n"example.blocked" = {}\n',
            "malformed banned-api",
        ),
        (
            '[tool.ruff.lint.flake8-tidy-imports.banned-api]\nexample.msg = "bad name"\n',
            "malformed banned-api",
        ),
    ],
)
def test_unreadable_banned_policy_cannot_pass(tmp_path, text, message):
    (tmp_path / "pyproject.toml").write_text(text, encoding="utf-8")
    with pytest.raises(st.SourceTreeError, match=message):
        banned_policy(tmp_path)


def test_no_python_file_cannot_pass(tmp_path):
    (tmp_path / "pyproject.toml").write_bytes((_ROOT / "pyproject.toml").read_bytes())
    with pytest.raises(st.SourceTreeError, match="zero items"):
        banned_findings(tmp_path)
