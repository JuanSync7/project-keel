"""
title: Integration — an update takes the tests of keel's own scripts out of a project and nothing of the project's
kind: tests
layer: n/a
summary: Real `copier update` runs from a template that shipped tests/unit/scripts/ to this one, which does not (ADR K-0033). The older template is this working tree with its two `_exclude` entries and the allowlist rows of those tests put back, so the test names no commit. A project that changed nothing loses the directory with exit 0, no conflict and no word on stderr, and passes its own structure gate, which resolves each `template-test:` on the recorded `_commit`. A project with a changed keel test and a test of its own keeps both byte for byte; only the changed one is named, with what to do, and both still run. A test it then copies back with the upgrade guide's command, spelled with the recorded `_commit`, survives the next update unnamed. Excluded from generated projects with the other `test_copier_*.py` meta-tests.
"""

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

_DIR = "tests/unit/scripts"
_TWINS = "tests/integration/test_check_twins_gate.py"
_CHANGED = _DIR + "/test_atomic_write.py"
_COPIED = _DIR + "/test_exit_codes.py"
_OWN = _DIR + "/test_our_script.py"
_OWN_TEXT = (
    '"""\ntitle: ours\nsummary: The project\'s own test of its own script.\n"""\n\n'
    "import pytest\n\npytestmark = pytest.mark.unit\n\n\n"
    "def test_ours():\n    assert True\n"
)
_MANIFEST_TWIN = "config/project.json.jinja"
_ROW = '{%- if false %}\n      "' + _DIR + "/"


def _run(argv, cwd, env):
    r = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True)
    assert r.returncode == 0, "%s: %s%s" % (argv, r.stdout, r.stderr)
    return r


def _commit(root, env, message):
    _run(["git", "add", "-A"], root, env)
    _run(["git", "commit", "-qm", message], root, env)


def _update(project, env):
    argv = ["update", "--trust", "--defaults", "--vcs-ref", "HEAD", "--quiet"]
    return _run([sys.executable, "-m", "copier"] + argv, project, env)


def _older(template):
    """Turn the checkout *template* into one that ships the tests."""
    config = template / "copier.yml"
    text = config.read_text(encoding="utf-8")
    for path in (_DIR, _TWINS):
        entry = '  - "%s"\n' % path
        assert text.count(entry) == 1, path
        text = text.replace(entry, "")
    config.write_text(text, encoding="utf-8")
    twin = template / _MANIFEST_TWIN
    text = twin.read_text(encoding="utf-8")
    assert text.count(_ROW) > 1
    text = text.replace(_ROW, _ROW.replace("false", "true"))
    twin.write_text(text, encoding="utf-8")


def _project(tmp_path, changes):
    """(template, project, env) after one update from the older template, over a
    project that committed *changes* ({path: text})."""
    work = tmp_path / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    env["COPIER_CACHE_DIR"] = str(work / "cache")
    template, project = tmp_path / "template", tmp_path / "project"
    hermetic_git.clone_including_worktree(str(_ROOT), str(template), str(work))
    head = _run(["git", "rev-parse", "HEAD"], template, env).stdout.strip()
    _older(template)
    _commit(template, env, "the older template")
    argv = ["copy", "--trust", "--defaults", "--vcs-ref", "HEAD", "--quiet"]
    answers = ["--data", "frontend_stack=none", "--data", "showcase=false"]
    _run(
        [sys.executable, "-m", "copier"]
        + argv
        + answers
        + [str(template), str(project)],
        tmp_path,
        env,
    )
    assert len(list((project / _DIR).glob("test_*.py"))) > 100
    assert (project / _TWINS).is_file()
    _run(["git", "init", "-q", "-b", "main"], project, env)
    _commit(project, env, "generated")
    for rel, text in changes.items():
        (project / rel).write_text(text, encoding="utf-8")
    if changes:
        _commit(project, env, "the project's work")
    _run(["git", "read-tree", "-u", "--reset", head], template, env)
    _commit(template, env, "the tests stop shipping")
    return template, project, env, _update(project, env)


def _passes_its_structure_gate(project, env):
    _run([sys.executable, "scripts/check_structure.py"], project, env)


def _left(project):
    return sorted(
        p.relative_to(project).as_posix() for p in project.glob(_DIR + "/*.py")
    )


def test_an_untouched_project_loses_the_tests_without_a_word(tmp_path):
    _template, project, env, result = _project(tmp_path, {})

    assert "kept " not in result.stderr, result.stderr
    assert not (project / _DIR).exists()
    assert not (project / _TWINS).exists()
    text = (project / "config/project.json").read_text(encoding="utf-8")
    assert _DIR + "/test_atomic_write.py" not in text  # its allowlist row
    _passes_its_structure_gate(project, env)


def test_an_update_keeps_a_changed_test_and_the_projects_own(tmp_path):
    changed = (_ROOT / _CHANGED).read_text(encoding="utf-8") + (
        "\n\ndef test_our_addition():\n    assert True\n"
    )
    template, project, env, result = _project(
        tmp_path, {_CHANGED: changed, _OWN: _OWN_TEXT}
    )

    assert _left(project) == [_CHANGED, _OWN]
    assert (project / _CHANGED).read_text(encoding="utf-8") == changed
    assert (project / _OWN).read_text(encoding="utf-8") == _OWN_TEXT
    (named,) = [ln for ln in result.stderr.splitlines() if ln.startswith("kept ")]
    assert named.startswith("kept %s: you changed it" % _CHANGED), named
    assert "git rm %s" % _CHANGED in named, named
    assert _OWN not in result.stderr, result.stderr
    _passes_its_structure_gate(project, env)
    argv = [sys.executable, "-m", "pytest", "-v", "-n", "0", "-p", "no:cacheprovider"]
    ran = _run(argv + [_DIR, "-k", "test_ours or test_our_addition"], project, env)
    assert "test_our_script.py::test_ours PASSED" in ran.stdout, ran.stdout
    assert "test_atomic_write.py::test_our_addition PASSED" in ran.stdout, ran.stdout

    # The guide's way back: the test of the version the project records.
    answers = (project / ".copier-answers.yml").read_text(encoding="utf-8")
    key = "_commit: "
    (commit,) = [ln[len(key) :] for ln in answers.splitlines() if ln.startswith(key)]
    shown = _run(["git", "show", "%s:%s" % (commit, _COPIED)], template, env).stdout
    (project / _COPIED).write_text(shown, encoding="utf-8")
    _commit(project, env, "copy a test back")
    (template / "docs/newer.txt").write_text("newer\n", encoding="utf-8")
    _commit(template, env, "the template moves on")
    again = _update(project, env)

    assert (project / "docs/newer.txt").is_file()
    assert _left(project) == [_CHANGED, _COPIED, _OWN]
    assert (project / _COPIED).read_text(encoding="utf-8") == shown
    assert "kept " not in again.stderr, again.stderr
