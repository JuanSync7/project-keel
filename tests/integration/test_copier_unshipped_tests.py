"""
title: Integration — an update takes the tests of keel's own tools out of a project and nothing of the project's
kind: tests
layer: n/a
summary: Real `copier update` runs from a template that shipped the tests of keel's own tools to this one, which does not (ADR K-0033). The older template is this working tree with the `_exclude` entries this step added below tests/, and the manifest rows of those files, put back, so the test names no commit. A project that changed nothing loses every such test, helper and fixture with exit 0, no conflict and no word on stderr, keeps each test that judges project files, loses the case that moved from a gate to its `test_*_proof.py`, and passes its own structure gate, which resolves each `template-test:` on the recorded `_commit`. A project with a changed keel test under tests/unit/scripts/ and one under tests/integration/, and tests of its own in each place the entries reach, keeps them all byte for byte; only the changed ones are named, with what to do, and those run. A test it then copies back with the upgrade guide's command, spelled with the recorded `_commit`, survives the next update unnamed. Copier's own matcher and the job's agree on every tracked file below tests/, and each `test_*_proof.py` stays behind beside a gate that ships. Excluded from generated projects with the other `test_copier_*.py` meta-tests.
"""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git
import optional_deps

optional_deps.importorskip("copier", extra="template")
pathspec = optional_deps.importorskip("pathspec", extra="template")
# copier's own matcher; a private name that moved is a collection error.
_pathspec_pattern = importlib.import_module("copier._main")._pathspec_pattern

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import keep_edited_retired as job  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not ((_ROOT / ".git").exists() and (_ROOT / "copier.yml").is_file()),
        reason="needs a git checkout of the template",
    ),
]

_DIR = "tests/unit/scripts"
_UNIT = "tests/unit"
_INTEGRATION = "tests/integration"
_CHANGED = _DIR + "/test_atomic_write.py"
_CHANGED_GATE = _INTEGRATION + "/test_write_guard.py"
_COPIED = _DIR + "/test_exit_codes.py"
_OWN_TEXT = (
    '"""\ntitle: ours\nsummary: The project\'s own test.\n"""\n\n'
    "import pytest\n\npytestmark = pytest.mark.%s\n\n\n"
    "def test_ours():\n    assert True\n"
)
# One test of the project's own in each place an `_exclude` entry reaches.
_OWN = {
    _DIR + "/test_our_script.py": _OWN_TEXT % "unit",
    _UNIT + "/test_our_helper.py": _OWN_TEXT % "unit",
    _INTEGRATION + "/test_our_recipe.py": _OWN_TEXT % "integration",
}
# Listed among the step's entries and new with them, so no older version ships it.
_PROOFS = _INTEGRATION + "/test_*_proof.py"
_NEVER_SHIPPED = {"tests/integration/test_idempotence_keel.py", _PROOFS}
# A gate that ships, and a case its older version held and its proof holds here.
_SPLIT_GATE = _INTEGRATION + "/test_document_kinds_gate.py"
_MOVED_CASE = "\n\ndef test_a_case_that_moved():\n    assert True\n"
_FIRST, _LAST = '  - "tests/unit/scripts"\n', '  - "tests/root_config_cli.py"\n'
_MANIFEST_TWIN = "config/project.json.jinja"
_ROW = '{%- if false %}\n      "tests/'


def _step_block(text):
    """The lines of copier.yml *text* from the step's first entry to its last."""
    assert text.count(_FIRST) == 1 and text.count(_LAST) == 1
    return text[text.index(_FIRST) : text.index(_LAST) + len(_LAST)]


def _entries(block):
    lines = [ln.strip() for ln in block.splitlines()]
    return [ln[len('- "') : -1] for ln in lines if ln.startswith('- "')]


def _gone(work):
    """Every tracked file below tests/ the step's entries leave out."""
    entries = _entries(_step_block((_ROOT / "copier.yml").read_text(encoding="utf-8")))
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "tests"],
        cwd=_ROOT,
        env=hermetic_git.git_env(work),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    files = [f for f in listed.split("\0") if f]
    return entries, files, [f for f in files if job._left_out(f, entries)]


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
    kept = "".join('  - "%s"\n' % entry for entry in sorted(_NEVER_SHIPPED))
    config.write_text(text.replace(_step_block(text), kept), encoding="utf-8")
    twin = template / _MANIFEST_TWIN
    text = twin.read_text(encoding="utf-8")
    assert text.count(_ROW) > 5
    text = text.replace(_ROW, _ROW.replace("false", "true"))
    twin.write_text(text, encoding="utf-8")
    gate = template / _SPLIT_GATE
    gate.write_text(gate.read_text(encoding="utf-8") + _MOVED_CASE, encoding="utf-8")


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
    assert (project / "tests/fixtures/isolation").is_dir()
    assert (project / _CHANGED_GATE).is_file()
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


def _left(project, work):
    """The files of the step, and the project's own, that *project* holds."""
    held = {f for f in _gone(work)[2] if (project / f).exists()}
    return sorted(held | {f for f in _OWN if (project / f).exists()})


def test_copiers_matcher_and_the_jobs_leave_out_the_same_tests(tmp_path):
    """The migration reads `_exclude` without copier, so the two must agree."""
    entries, files, gone = _gone(tmp_path)
    assert len(gone) > 170, len(gone)
    spec = pathspec.PathSpec.from_lines(_pathspec_pattern, entries)
    assert gone == [f for f in files if spec.match_file(f)]
    for entry in entries:
        assert any(job._left_out(f, [entry]) for f in files), entry


def test_each_proof_stays_beside_a_gate_that_ships(tmp_path):
    """The name alone keeps a proof back, so a proof whose gate is gone, renamed or
    left behind too would leave projects without the test that judges their files."""
    _entries_, files, gone = _gone(tmp_path)
    tail = "_proof.py"
    proofs = [f for f in files if f.endswith(tail) and job._left_out(f, [_PROOFS])]
    assert len(proofs) >= 15, proofs
    for proof in proofs:
        gate = proof[: -len(tail)] + ".py"
        assert proof in gone, proof
        assert gate in files and gate not in gone, "%s proves no shipped gate" % proof


def test_an_untouched_project_loses_the_tests_without_a_word(tmp_path):
    _template, project, env, result = _project(tmp_path, {})

    assert "kept " not in result.stderr, result.stderr
    assert _left(project, tmp_path) == []
    assert not (project / _DIR).exists()
    assert not (project / "tests/fixtures/isolation").exists()
    for stays in ("test_exit_gate.py", "test_idempotence.py", "test_slow_test_loop.py"):
        assert (project / _INTEGRATION / stays).is_file(), stays
    gate = (project / _SPLIT_GATE).read_text(encoding="utf-8")
    assert gate == (_ROOT / _SPLIT_GATE).read_text(encoding="utf-8")
    text = (project / "config/project.json").read_text(encoding="utf-8")
    assert _CHANGED not in text  # its allowlist row
    assert _INTEGRATION + '/test_isolation_gate.py": {' not in text
    _passes_its_structure_gate(project, env)


def test_an_update_keeps_a_changed_test_and_the_projects_own(tmp_path):
    addition = "\n\ndef test_our_addition():\n    assert True\n"
    changed = {
        path: (_ROOT / path).read_text(encoding="utf-8") + addition
        for path in (_CHANGED, _CHANGED_GATE)
    }
    template, project, env, result = _project(tmp_path, {**changed, **_OWN})

    assert _left(project, tmp_path) == sorted([*changed, *_OWN])
    for path, text in {**changed, **_OWN}.items():
        assert (project / path).read_text(encoding="utf-8") == text, path
    named = sorted(ln for ln in result.stderr.splitlines() if ln.startswith("kept "))
    assert len(named) == len(changed), named
    for line, path in zip(named, sorted(changed), strict=True):
        assert line.startswith("kept %s: you changed it" % path), line
        assert "git rm %s" % path in line, line
    for path in _OWN:
        assert path not in result.stderr, result.stderr
    _passes_its_structure_gate(project, env)
    argv = [sys.executable, "-m", "pytest", "-v", "-n", "0", "-p", "no:cacheprovider"]
    picked = ["-k", "test_ours or test_our_addition"]
    ran = _run([*argv, *changed, *_OWN, *picked], project, env)
    for path in changed:
        assert "%s::test_our_addition PASSED" % path in ran.stdout, ran.stdout
    for path in _OWN:
        assert "%s::test_ours PASSED" % path in ran.stdout, ran.stdout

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
    assert _left(project, tmp_path) == sorted([*changed, *_OWN, _COPIED])
    assert (project / _COPIED).read_text(encoding="utf-8") == shown
    assert "kept " not in again.stderr, again.stderr
