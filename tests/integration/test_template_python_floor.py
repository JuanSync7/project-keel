"""
title: Template Python release floor
summary: Backend ranges and toolchain releases respect the template's Python floor, including exclusions and broad ranges. At a 3.14 floor, generated ruff pins py313 for scripts/ alone and the shipped Python stays format clean. The code that ships also lints clean for every Python a project may answer.
Keel's own mypy judges for the floor, whatever release runs it.

"""

import json
import shutil
import subprocess
import sys
from itertools import product
from pathlib import Path

import optional_import
import pytest
from packaging.specifiers import SpecifierSet
from packaging.version import Version

import optional_deps

try:
    import tomllib
except ImportError:
    import tomli as tomllib

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

from child_env import build_child_env

_TEMPLATE_ONLY = not (_ROOT / "copier.yml").is_file()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(_TEMPLATE_ONLY, reason="template-only: needs copier.yml"),
]


def test_keels_types_are_judged_for_the_floor_and_not_for_the_release_that_runs_mypy():
    """An API newer than the floor is then a type error, not a failure on old Pythons."""
    pyproject = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    judged = pyproject["tool"]["mypy"]["python_version"]
    assert pyproject["project"]["requires-python"] == ">=" + judged
    twin = (_ROOT / "pyproject.toml.jinja").read_text(encoding="utf-8")
    assert "python_version = " not in twin, "a project's floor is its own answer"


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


def _rendered_pyproject(floor):
    """The text a generated project's pyproject.toml gets for *floor*."""
    sandbox = optional_deps.importorskip("jinja2.sandbox", extra="template")
    return (
        sandbox.SandboxedEnvironment(keep_trailing_newline=True)
        .from_string((_ROOT / "pyproject.toml.jinja").read_text(encoding="utf-8"))
        .render(
            backend_python=floor,
            project_slug="demo",
            project_title="Demo",
            transports=[],
        )
    )


@pytest.mark.parametrize(
    "floor",
    [
        ">=3.10",
        ">=3",
        "<3.14",
        ">=3.13",
        ">3.13.5",
        ">=3.10,<4",
        "!=3.13.*,>=3.10",
        ">=3.14",
        ">= 3.14",
        ">3.14,<4",
        "~=3.14",
        "==3.14.*",
        "==3.14.1",
        ">=3.10,>=3.15",
        ">=3.14,>=3.10",
        ">=4",
        "==4.*",
        "<=3.20,!=3.14",
    ],
)
def test_generated_ruff_caps_only_the_scripts_folder(floor, tmp_path):
    """ruff takes its target from requires-python, and its py314 style drops the
    parentheses of `except (A, B):`, which scripts/ keeps for older floors. A
    floor of 3.14 or higher therefore pins py313 for that folder alone; the
    project's own target stays the one ruff reads from the floor."""
    ruff = tomllib.loads(_rendered_pyproject(floor))["tool"]["ruff"]
    (tmp_path / "pyproject.toml").write_text(
        "[project]\nrequires-python = %s\n" % json.dumps(floor), encoding="utf-8"
    )
    lowest = optional_import.required_min(str(tmp_path))
    capped = lowest is not None and lowest >= (3, 14)
    assert "target-version" not in ruff
    assert ruff.get("per-file-target-version") == (
        {"scripts/**": "py313"} if capped else None
    )


def _shipped_python_files():
    """The tracked Python files copier.yml does not leave out of every project."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    pathspec = optional_deps.importorskip("pathspec", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    # pathspec 1.0 renamed the dialect and deprecates the older name.
    dialect = (
        "gitignore"
        if int(pathspec.__version__.split(".")[0]) >= 1
        else ("gitwildmatch")
    )
    always = pathspec.PathSpec.from_lines(
        dialect, [line for line in questions["_exclude"] if "{%" not in line]
    )
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=str(_ROOT),
        env=build_child_env(),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.split("\0")
    return [name for name in listed if name and not always.match_file(name)]


@pytest.mark.parametrize("floor", [">=3.14", ">=3.15"])
def test_shipped_python_passes_ruff_at_a_new_floor(tmp_path, floor):
    """A generated project with a 3.14 or 3.15 floor passes its lint and format
    checks: each shipped file is formatted the same under the floor's target, or
    sits under the per-file py313 target. The project's own files outside
    scripts/ keep the 3.14 syntax."""
    shipped = _shipped_python_files()
    assert "scripts/check_structure.py" in shipped
    assert "tests/conftest.py" in shipped
    for name in shipped:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(_ROOT / name), str(tmp_path / name))
    (tmp_path / "pyproject.toml").write_text(
        _rendered_pyproject(floor), encoding="utf-8"
    )
    # A t-string is a syntax error below py314.
    (tmp_path / "src" / "own_module.py").write_text(
        'NAME = "demo"\nGREETING = t"{NAME}"\n', encoding="utf-8"
    )
    # The lint reports syntax the target lacks; the format check does not.
    for command in (["format", "--check", "."], ["check", "."]):
        result = subprocess.run(
            [sys.executable, "-m", "ruff", *command, "--no-cache"],
            cwd=str(tmp_path),
            env=build_child_env(),
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        if command[0] == "format":
            # A run that skips a file passes too, so the count is part of it.
            judged = "%d files already formatted" % (len(shipped) + 1)
            assert judged in result.stdout, result.stdout


@pytest.mark.parametrize(
    "floor",
    [">=3.14,", ",>=3.14", ">=3.10,,<4", ">=3.10, ", ">=3.10, ,<4", ",", " , "],
)
def test_backend_question_refuses_an_empty_clause(floor):
    """The answer is written to requires-python as typed, and ruff cannot parse
    a specifier list that holds an empty clause."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    sandbox = optional_deps.importorskip("jinja2.sandbox", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    verdict = (
        sandbox.SandboxedEnvironment()
        .from_string(questions["backend_python"]["validator"])
        .render(backend_python=floor)
    )
    assert "empty clause" in verdict, (floor, verdict)


def test_template_floor_regressions_are_excluded_from_generated_projects():
    yaml = optional_deps.importorskip("yaml", extra="template")
    questions = yaml.safe_load((_ROOT / "copier.yml").read_text(encoding="utf-8"))
    assert "tests/integration/test_template_python_floor.py" in questions["_exclude"]


@pytest.mark.parametrize(
    "guide", ["generate-and-upgrade.md", "generate-and-upgrade.md.jinja"]
)
def test_both_upgrade_guides_say_which_python_scripts_are_held_to(guide):
    text = (_ROOT / "docs/guides" / guide).read_text(encoding="utf-8")
    assert "tool.ruff.per-file-target-version" in text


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


def test_ruff_leaves_a_pinned_page_out_however_it_is_called() -> None:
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
