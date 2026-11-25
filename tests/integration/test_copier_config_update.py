"""
title: Integration — a project that edited its manifest's last value updates into a template that adds a block
kind: tests
layer: n/a
summary: A real `copier update` of the REAL template, measured on config/project.json. An older template is a clone with the `playbook_copies` block cut out, a project is generated from it, the project edits the last scalar of whichever block is last in its rendered manifest, and the template then gets the block back. The update must exit 0, leave nothing unmerged and no conflict marker, keep the project's value and carry the block. A block appended after the last one rewrites that block's closing line, which the project's own edit touches too, so the position of a new block is what this test holds; it names no commit and no key. Excluded from generated projects with the other `test_copier_*.py` meta-tests.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import doc_stamps
import hermetic_git
import optional_deps

copier = optional_deps.importorskip("copier", extra="template")
optional_deps.importorskip("copier.errors", extra="template")
# copier runs `_tasks` and `_migrations` through plumbum, whose `local.env` is a
# snapshot taken at import (test_copier_update.py says why).
plumbum = optional_deps.importorskip("plumbum", extra="template")

_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (_ROOT / ".git").exists(),
        reason="update needs a git checkout of the template, not a tarball",
    ),
    pytest.mark.skipif(
        not (_ROOT / "copier.yml").is_file(),
        reason="not a copier template — this is a generated project",
    ),
]

_BLOCK = "playbook_copies"
_MANIFESTS = ("config/project.json.jinja", "config/project.json")
# Spelled as repetitions so this file holds no marker text: the leftover-marker
# tree scans read it too.
_OPEN = "<" * 7
_MINE = "edited by the project"
_SCALAR = re.compile(r'^(\s+"[^"]+": )(null|true|false|-?[0-9.]+|"[^"]*")(,?)$')


def _git(cwd, *argv):
    r = subprocess.run(("git",) + argv, cwd=str(cwd), capture_output=True, text=True)
    assert r.returncode == 0, "git %s failed:\n%s%s" % (
        " ".join(argv),
        r.stdout,
        r.stderr,
    )
    return r.stdout


def _without_block(text):
    """*text* as a template that never had the block: its lines cut out, and
    the comma of the line above when the block was the last one."""
    lines = text.splitlines(keepends=True)
    start = next(i for i, ln in enumerate(lines) if ln.startswith('  "%s": {' % _BLOCK))
    end = next(
        i for i in range(start, len(lines)) if lines[i].rstrip() in ("  }", "  },")
    )
    last = lines[end].rstrip() == "  }"
    del lines[start : end + 1]
    if last:
        lines[start - 1] = lines[start - 1].rstrip().rstrip(",") + "\n"
    return "".join(lines)


def _edit_last_scalar(text):
    """(*text* with the last scalar line before the manifest's closing brace
    set to a string of the project's own, that line's key)."""
    lines = text.splitlines(keepends=True)
    for i in range(len(lines) - 1, -1, -1):
        found = _SCALAR.match(lines[i].rstrip("\n"))
        if found:
            lines[i] = '%s"%s"%s\n' % (found.group(1), _MINE, found.group(3))
            return "".join(lines), found.group(1).strip().rstrip(":").strip('"')
    raise AssertionError("no scalar line in the rendered manifest")


def test_a_project_that_edited_its_last_manifest_value_updates_without_a_conflict(
    tmp_path, monkeypatch
):
    work = tmp_path / "work"
    work.mkdir()
    for var, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(var, value)
    monkeypatch.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    template = hermetic_git.clone_including_worktree(_ROOT, work / "template", work)

    current = {
        name: (template / name).read_text(encoding="utf-8") for name in _MANIFESTS
    }
    for name, text in current.items():
        (template / name).write_text(_without_block(text), encoding="utf-8")
    _git(template, "commit", "--quiet", "-am", "an older template without the block")

    newest = doc_stamps.newest_stamp(template)
    day = lambda n: newest + __import__("datetime").timedelta(days=n)  # noqa: E731
    project = work / "toy"
    with doc_stamps.pinned_day(doc_stamps.epoch_of(day(1))):
        copier.run_copy(
            str(template),
            str(project),
            data={"project_name": "toy", "frontend_stack": "none"},
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        _git(project, "init", "--quiet", "-b", "main")
        _git(project, "add", "-A")
        _git(project, "commit", "--quiet", "-m", "generated")

    manifest = project / "config" / "project.json"
    rendered = manifest.read_text(encoding="utf-8")
    assert '"%s"' % _BLOCK not in rendered
    edited, key = _edit_last_scalar(rendered)
    manifest.write_text(edited, encoding="utf-8")
    with doc_stamps.pinned_day(doc_stamps.epoch_of(day(2))):
        _git(project, "commit", "--quiet", "-am", "the project edits its last value")

    update_epoch = doc_stamps.epoch_of(day(3))
    with doc_stamps.pinned_day(update_epoch):
        for name, text in current.items():
            (template / name).write_text(text, encoding="utf-8")
        _git(template, "commit", "--quiet", "-am", "the template adds the block")
    proc = subprocess.run(
        [sys.executable, "-m", "copier", "update", "--trust", "--defaults"]
        + ["--vcs-ref", "HEAD", "--quiet"],
        cwd=str(project),
        capture_output=True,
        text=True,
        env=dict(os.environ, **doc_stamps.day_env(update_epoch)),
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _git(project, "ls-files", "-u") == "", proc.stderr
    result = manifest.read_text(encoding="utf-8")
    assert _OPEN not in result
    data = json.loads(result)
    assert _BLOCK in data
    assert _MINE in result and any(
        value == _MINE
        for block in data.values()
        if isinstance(block, dict)
        for name, value in block.items()
        if name == key
    )
