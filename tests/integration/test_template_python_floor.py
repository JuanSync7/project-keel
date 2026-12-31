"""
title: Template Python release floor
summary: Backend ranges and toolchain releases respect the template's Python floor, including exclusions and broad ranges.

The code that ships also lints clean for every Python a project may answer.
"""

import subprocess
import sys
from itertools import product
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from packaging.version import Version

import optional_deps

_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATE_ONLY = not (_ROOT / "copier.yml").is_file()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(_TEMPLATE_ONLY, reason="template-only: needs copier.yml"),
]


@pytest.mark.parametrize("release", ["3.9", "3.9.9", "2.7"])
def test_toolchain_question_refuses_releases_below_the_template_floor(release):
    yaml = optional_deps.importorskip("yaml", extra="template")
    sandbox = optional_deps.importorskip("jinja2.sandbox", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    verdict = (
        sandbox.SandboxedEnvironment()
        .from_string(questions["toolchain_python"]["validator"])
        .render(backend_python=">=2.7", toolchain_python=release)
    )
    assert "3.10" in verdict and "toolchain_python" in verdict


@pytest.mark.parametrize("floor", [">=3", "!=3.12.*", "<3.12", "", ">=3.10, <4"])
def test_toolchain_question_keeps_existing_supported_ranges(floor):
    yaml = optional_deps.importorskip("yaml", extra="template")
    sandbox = optional_deps.importorskip("jinja2.sandbox", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    verdict = (
        sandbox.SandboxedEnvironment()
        .from_string(questions["toolchain_python"]["validator"])
        .render(backend_python=floor, toolchain_python="3.11")
    )
    assert verdict.strip() == ""


def test_toolchain_validator_requires_packaging_acceptance_and_the_template_floor():
    yaml = optional_deps.importorskip("yaml", extra="template")
    sandbox = optional_deps.importorskip("jinja2.sandbox", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    validator = sandbox.SandboxedEnvironment().from_string(
        questions["toolchain_python"]["validator"]
    )
    for floor, release in product(
        [">=3", "", "!=3.11", "<4", "==3.*", ">=3.10", "~=3.11"],
        ["3.9", "3.10", "3.11", "3.12", "4.0"],
    ):
        expected = SpecifierSet(floor).contains(Version(release)) and Version(
            release
        ) >= Version("3.10")
        verdict = validator.render(backend_python=floor, toolchain_python=release)
        assert (verdict.strip() == "") == expected, (floor, release, verdict)


@pytest.mark.parametrize(
    ("floor", "accepted"),
    [
        (">=3", True),
        (">=3.9", True),
        (">3.9.9", True),
        ("~=3.9", True),
        ("==3.*", True),
        ("==3.9.*", False),
        ("<3.10", False),
        ("<=3.9.99", False),
        (">=3.11,<3.11", False),
        (">=3.10,<4,!=3.*", False),
        (">=3.10,<=3.10,!=3.10", False),
        (">=4,<4", False),
        ("~=3.10.2,!=3.10.*", False),
        ("==3.11.*,!=3.11.*", False),
        (">=3.10,<3.10.2,!=3.10,!=3.10.1", False),
        (">=3.9,>=3.10", True),
        (">=3.10,>=3.9", True),
        ("", True),
        ("<4", True),
        ("!=3.11", True),
        ("!=3.*", True),
        ("!=3.*,!=4.*", True),
        (">=3.10", True),
        (">3.10", True),
        ("~=3.10.2", True),
        ("==3.11.*", True),
        ("==3.10", True),
        (">=3.10,<3.10.3,!=3.10,!=3.10.1", True),
        (">=3.10,<3.12,!=3.10.*", True),
        (">=3.10,!=3.*", True),
        ("<=3.10", True),
        ("<3.10.1", True),
    ],
)
def test_backend_question_requires_a_possible_release_at_or_above_the_floor(
    floor, accepted
):
    yaml = optional_deps.importorskip("yaml", extra="template")
    sandbox = optional_deps.importorskip("jinja2.sandbox", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    verdict = (
        sandbox.SandboxedEnvironment()
        .from_string(questions["backend_python"]["validator"])
        .render(backend_python=floor)
        .strip()
    )
    assert (verdict == "") == accepted, (floor, verdict)
    if not accepted:
        assert "3.10" in verdict


def test_template_floor_regressions_are_excluded_from_generated_projects():
    yaml = optional_deps.importorskip("yaml", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    assert "tests/integration/test_template_python_floor.py" in questions["_exclude"]


@pytest.mark.parametrize("target", ["py310", "py311", "py312", "py313", "py314"])
def test_the_tree_lints_clean_for_every_backend_floor(target):
    """ruff takes its target from requires-python, which a project's
    `backend_python` answer sets: a module that is standard library from 3.11 sorts
    elsewhere there, so a fresh project failed its first `make lint`."""
    optional_deps.importorskip("ruff", extra="dev")
    argv = [sys.executable, "-m", "ruff", "check", "--no-cache", "--quiet"]
    ran = subprocess.run(
        [*argv, "--target-version", target, "."],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


def test_ruff_leaves_a_pinned_page_out_however_it_is_called():
    """The commit hook names the files it was given, with --force-exclude: without
    the exclusion ruff-format rewrites a page `make check-agent-kit` then fails."""
    optional_deps.importorskip("ruff", extra="dev")
    pinned = sorted(
        path.relative_to(_ROOT).as_posix()
        for path in (_ROOT / ".agents" / "skills").rglob("*.py")
    )
    assert pinned, "keel pins no page with code -- zero items"
    for command in (["check"], ["format", "--check"]):
        argv = [sys.executable, "-m", "ruff", *command, "--no-cache", "--force-exclude"]
        ran = subprocess.run(
            [*argv, *pinned], cwd=str(_ROOT), capture_output=True, text=True
        )
        assert ran.returncode == 0, ran.stdout + ran.stderr
        assert "No Python files found" in ran.stderr, ran.stdout + ran.stderr
