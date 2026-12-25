"""
title: Integration — an update retires the vault playbook reader and deletes no copy a project pinned
kind: tests
layer: n/a
summary: A real `copier update` from a template that shipped `playbooks/`, the `playbook_copies` config block and its reader to this one, which ships none of them (ADR K-0032). The older template is this working tree with those put back, so the test names no commit. A project that pinned nothing updates with exit 0, no conflict and no `playbooks/`, and passes its own structure gate. A project that pinned and synced a copy gets an ordinary conflict in config/project.json, because it edited the block the template deletes, and a refusal that names the finish command; once the block is dropped and the update finished, each copy and the lock hold the bytes the project committed, the directory's labels are back, each kept file is named on stderr with `git rm`, and the structure gate asks for one thing, a declaration of the directory. Excluded from generated projects with the other `test_copier_*.py` meta-tests.
"""

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git
import optional_deps

optional_deps.importorskip("copier", extra="template")

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
import conflict_guard  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not ((_ROOT / ".git").exists() and (_ROOT / "copier.yml").is_file()),
        reason="needs a git checkout of the template",
    ),
]

_MANIFEST = "config/project.json"
_ANCHOR = '  "tool_spec": {\n'
_BLOCK = (
    '  "playbook_copies": {\n'
    '    "copies_dir": "playbooks",\n'
    '    "lock": "playbooks/playbooks.lock.json",\n'
    '    "pins": {}\n'
    "  },\n"
)
_PINNED = '"pins": {"demo": {"digest": "%s", "files": ["run.py"]}}' % ("a" * 64)
_LABEL = (
    "---\nschema: keel-doc/1\ntitle: Playbooks\nkind: %s\nlayer: n/a\nstatus: "
    "template\nowner: TBD\npublic_api: none\ntags: []\nsummary: Copies.\nid: %s\n"
    "created: 2026-01-01\nupdated: 2026-01-01\nvisibility: internal\n"
    "canonical: true\n%s---\n\n# Playbooks\n"
)
# What the older template held and this one does not.
_SHIPPED = {
    "playbooks/README.md": _LABEL % ("doc", "playbooks-readme", "form: reference\n"),
    "playbooks/AGENTS.md": _LABEL % ("rules", "playbooks-agent", ""),
    "playbooks/CLAUDE.md": "@AGENTS.md\n",
    "scripts/playbook_copies.py": '"""\ntitle: the retired reader\n"""\n',
}
# What a sync wrote in the project.
_SYNCED = {
    "playbooks/demo/run.py": "print('the copy')\n",
    "playbooks/playbooks.lock.json": '{"schema": "keel-playbook-copies/1"}\n',
}


def _run(argv, cwd, env, *, check=True):
    r = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True)
    assert not check or r.returncode == 0, "%s: %s%s" % (argv, r.stdout, r.stderr)
    return r


def _commit(root, env, message):
    _run(["git", "add", "-A"], root, env)
    _run(["git", "commit", "-qm", message], root, env)


def _write(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def _updated(tmp_path, pinned):
    """(project, env, the update's result) for a project generated from the
    older template and updated to this one."""
    work = tmp_path / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    env["COPIER_CACHE_DIR"] = str(work / "cache")
    template, project = tmp_path / "template", tmp_path / "project"
    hermetic_git.clone_including_worktree(str(_ROOT), str(template), str(work))
    head = _run(["git", "rev-parse", "HEAD"], template, env).stdout.strip()
    _write(template, _SHIPPED)
    for name in (_MANIFEST, _MANIFEST + ".jinja"):
        text = (template / name).read_text(encoding="utf-8")
        assert text.count(_ANCHOR) == 1
        _write(template, {name: text.replace(_ANCHOR, _BLOCK + _ANCHOR)})
    _commit(template, env, "the older template")

    copier = [sys.executable, "-m", "copier"]
    _run(
        copier
        + ["copy", "--trust", "--defaults", "--vcs-ref", "HEAD", "--quiet"]
        + ["--data", "frontend_stack=none", str(template), str(project)],
        tmp_path,
        env,
    )
    _run(["git", "init", "-q", "-b", "main"], project, env)
    if pinned:
        _write(project, _SYNCED)
        text = (project / _MANIFEST).read_text(encoding="utf-8")
        _write(project, {_MANIFEST: text.replace('"pins": {}', _PINNED)})
    _commit(project, env, "generated")

    _run(["git", "read-tree", "-u", "--reset", head], template, env)
    _commit(template, env, "the reader is retired")
    result = _run(
        copier + ["update", "--trust", "--defaults", "--vcs-ref", "HEAD", "--quiet"],
        project,
        env,
        check=False,
    )
    return project, env, result


def _structure_errors(project, env):
    r = _run([sys.executable, "scripts/check_structure.py"], project, env, check=False)
    return [ln for ln in r.stdout.splitlines() if ln.startswith("ERROR ")]


def test_a_project_with_no_pin_loses_the_directory_and_the_block(tmp_path):
    project, env, result = _updated(tmp_path, pinned=False)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "playbook" not in result.stderr
    assert not any((project / rel).exists() for rel in _SHIPPED)
    assert not (project / "playbooks").exists()
    manifest = json.loads((project / _MANIFEST).read_text(encoding="utf-8"))
    assert "playbook_copies" not in manifest
    assert _structure_errors(project, env) == []


def test_a_project_with_a_pinned_copy_keeps_every_byte_and_is_told(tmp_path):
    project, env, result = _updated(tmp_path, pinned=True)

    # The project edited the block the template deletes, so the update stops.
    assert result.returncode != 0
    ((_job, items, finish),) = conflict_guard.read_refusals(result.stderr)
    assert [path for path, _line in items] == [_MANIFEST]
    theirs = _run(["git", "show", ":3:" + _MANIFEST], project, env).stdout
    assert "playbook_copies" not in theirs
    _write(project, {_MANIFEST: theirs})
    _run(["git", "add", _MANIFEST], project, env)
    done = _run(shlex.split(finish), project, env)

    for rel, text in _SYNCED.items():
        assert (project / rel).read_text(encoding="utf-8") == text
        assert "git rm %s" % rel in done.stderr, done.stderr
    for name in ("README.md", "AGENTS.md", "CLAUDE.md"):
        assert (project / "playbooks" / name).is_file(), name
    assert not (project / "scripts/playbook_copies.py").exists()
    errors = _structure_errors(project, env)
    assert any("playbooks/" in e and "structure.extra_toplevel" in e for e in errors), (
        errors
    )

    text = (project / _MANIFEST).read_text(encoding="utf-8")
    data = json.loads(text)
    data["structure"]["extra_toplevel"].append("playbooks")
    _write(project, {_MANIFEST: json.dumps(data, indent=2) + "\n"})
    left = _structure_errors(project, env)
    assert not any("structure.extra_toplevel" in e for e in left), left
