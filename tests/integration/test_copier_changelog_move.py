"""
title: Integration — an update moves a project's root changelog to docs/internals and loses no line of it
kind: tests
layer: n/a
summary: A real `copier update` from a template that rendered `CHANGELOG.md` at the repository root to this one, which renders it at `config/project.json` `changelog.path`. The older template is this working tree with the twin moved back, so the test names no commit. An unedited changelog arrives at the new path and leaves the root; an edited one arrives byte for byte, both paths named on stderr and git following the rename; and a project that already holds its own file at the new path keeps both texts and is told to merge them, with check_Q red until the root one is gone. Excluded from generated projects with the other `test_copier_*.py` meta-tests.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git
import optional_deps

optional_deps.importorskip("copier", extra="template")

_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not ((_ROOT / ".git").exists() and (_ROOT / "copier.yml").is_file()),
        reason="needs a git checkout of the template",
    ),
]

_OLD = "CHANGELOG.md"
_NEW = "docs/internals/CHANGELOG.md"
_LAST = "- Generated from Project Keel.\n"
_OURS = (
    "- Fixed the café menu.  \n"
    "\n"
    "### Added\n"
    "- A first feature.\n"
    "\n"
    "## [0.1.0] — 2026-01-02\n"
    "- First release.\n"
)


def _run(argv, cwd, env, *, check=True):
    r = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True)
    assert not check or r.returncode == 0, "%s: %s%s" % (argv, r.stdout, r.stderr)
    return r


def _commit(root, env, message):
    _run(["git", "add", "-A"], root, env)
    _run(["git", "commit", "-qm", message], root, env)


def _write(root, rel, text):
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(text.encode("utf-8"))


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    """(template, env, project): a project generated while the template still
    rendered the changelog at the root, and the template moved on to this tree."""
    base = tmp_path_factory.mktemp("changelog_move")
    work = base / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    env["COPIER_CACHE_DIR"] = str(work / "cache")
    template, project = base / "template", base / "project"
    hermetic_git.clone_including_worktree(str(_ROOT), str(template), str(work))
    head = _run(["git", "rev-parse", "HEAD"], template, env).stdout.strip()
    (template / _NEW).rename(template / _OLD)
    (template / (_NEW + ".jinja")).rename(template / (_OLD + ".jinja"))
    _commit(template, env, "the older template")
    _run(
        [sys.executable, "-m", "copier", "copy", "--trust", "--defaults"]
        + ["--vcs-ref", "HEAD", "--quiet", "--data", "frontend_stack=none"]
        + [str(template), str(project)],
        base,
        env,
    )
    assert (project / _OLD).is_file() and not (project / _NEW).exists()
    _run(["git", "init", "-q", "-b", "main"], project, env)
    _commit(project, env, "generated")
    _run(["git", "read-tree", "-u", "--reset", head], template, env)
    _commit(template, env, "the changelog moves")
    return template, env, project


def _updated(generated, tmp_path, files):
    """(project, env, the update's result) for a copy of the generated project
    that committed *files* before it updated."""
    _template, env, source = generated
    project = tmp_path / "project"
    _run(["git", "clone", "-q", str(source), str(project)], tmp_path, env)
    for rel, text in files.items():
        _write(project, rel, text)
    if files:
        _commit(project, env, "the project's own")
    result = _run(
        [sys.executable, "-m", "copier", "update", "--trust", "--defaults"]
        + ["--vcs-ref", "HEAD", "--quiet"],
        project,
        env,
        check=False,
    )
    return project, env, result


def _changelog_errors(project, env):
    r = _run([sys.executable, "scripts/check_structure.py"], project, env, check=False)
    return [
        ln
        for ln in r.stdout.splitlines()
        if ln.startswith("ERROR ") and "CHANGELOG" in ln
    ]


def test_an_unedited_changelog_moves_and_leaves_the_root(generated, tmp_path):
    before = (generated[2] / _OLD).read_bytes()
    project, env, result = _updated(generated, tmp_path, {})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (project / _OLD).exists()
    assert (project / _NEW).read_bytes() == before
    assert [p.name for p in (project / "docs/internals").iterdir()] == [_OLD]
    manifest = json.loads((project / "config/project.json").read_text("utf-8"))
    assert manifest["changelog"]["path"] == _NEW
    gate = _run([sys.executable, "scripts/check_structure.py"], project, env)
    assert "ERROR " not in gate.stdout


def test_an_edited_changelog_moves_byte_for_byte_and_is_named(generated, tmp_path):
    ours = (generated[2] / _OLD).read_text("utf-8").replace(_LAST, _OURS)
    assert _OURS in ours
    project, env, result = _updated(generated, tmp_path, {_OLD: ours})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (project / _OLD).exists()
    assert (project / _NEW).read_bytes() == ours.encode("utf-8")
    assert "carried %s to %s" % (_OLD, _NEW) in result.stderr
    assert "relative links now start from docs/internals/" in result.stderr
    assert "this update carried %s to %s" % (_OLD, _NEW) in result.stderr
    assert _changelog_errors(project, env) == []

    _commit(project, env, "updated")
    log = _run(["git", "log", "--follow", "--format=%s", "--", _NEW], project, env)
    assert log.stdout.splitlines() == ["updated", "the project's own", "generated"]


def test_a_project_that_moved_its_changelog_already_loses_nothing(generated, tmp_path):
    """It holds a text at both paths: neither is replaced in silence."""
    root = (generated[2] / _OLD).read_text("utf-8").replace(_LAST, _OURS)
    own = "# History\n\nOurs, kept here before the template did.\n\n## [Unreleased]\n"
    project, env, result = _updated(generated, tmp_path, {_OLD: root, _NEW: own})

    assert (project / _OLD).read_bytes() == root.encode("utf-8")
    assert "kept %s" % _OLD in result.stderr
    assert "the project already holds its own %s" % _NEW in result.stderr
    assert "Ours, kept here before the template did.\n" in (project / _NEW).read_text()
    assert any(
        "ERROR %s:1: changelog at the repository root" % _OLD in e
        for e in _changelog_errors(project, env)
    )
