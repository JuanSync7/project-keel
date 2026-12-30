"""
title: Integration — a project that edited its manifest updates into a template that adds a key or a block near the edit
kind: tests
layer: n/a
summary: Proves with a real `copier update` that the template can add a block to config/project.json without a conflict, even in a project that edited the last value of the file, and a server setting beside the one a project changed. The project's value must stay and the template's must arrive.

A block appended at the very end rewrites the closing line of the one before it, which
the project's edit touches too. So this test holds where a new block may go. The older
template is a clone with the `tool_spec` block cut out; no commit or key is named.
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

_BLOCK = "tool_spec"
_MANIFESTS = ("config/project.json.jinja", "config/project.json")
# Spelled as repetitions so this file holds no marker text: the leftover-marker
# tree scans read it too.
_OPEN = "<" * 7
_MINE = "edited by the project"
_SETTING = "a_setting_of_a_later_keel"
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


def _next_to(text, server, after):
    """*text* as a later template: one more setting of *server*, on the line
    below its *after*."""
    lines = text.splitlines(keepends=True)
    start = next(
        i for i, ln in enumerate(lines) if ln.startswith('    "%s": {' % server)
    )
    at = next(i for i in range(start, len(lines)) if '"%s": ' % after in lines[i])
    if at == start:  # the server is one line: the setting joins it
        whole = '"%s": ' % after
        lines[at] = lines[at].replace(whole, '"%s": 1, %s' % (_SETTING, whole))
    else:
        lines.insert(at + 1, '      "%s": 1,\n' % _SETTING)
    return "".join(lines)


def _updated(tmp_path, monkeypatch, older, edit, newer):
    """config/project.json of a project generated from the template with *older*
    applied to its manifests, changed by *edit*, then really updated to the
    template with *newer* applied. The update must stop nowhere."""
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
        (template / name).write_text(older(text), encoding="utf-8")
    _git(template, "commit", "--quiet", "--allow-empty", "-am", "an older template")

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
    manifest.write_text(edit(manifest.read_text(encoding="utf-8")), encoding="utf-8")
    with doc_stamps.pinned_day(doc_stamps.epoch_of(day(2))):
        _git(project, "commit", "--quiet", "-am", "the project edits its manifest")

    update_epoch = doc_stamps.epoch_of(day(3))
    with doc_stamps.pinned_day(update_epoch):
        for name, text in current.items():
            (template / name).write_text(newer(text), encoding="utf-8")
        _git(template, "commit", "--quiet", "-am", "the template adds to it")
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
    return result


def test_a_changed_port_and_a_new_setting_of_the_same_server_both_survive(
    tmp_path, monkeypatch
):
    changed = {"rest": ('"port": 8000', 8123), "grpc": ('"port": 50051', 50123)}

    def edit(text):
        for old, port in changed.values():
            assert text.count(old) == 1, old
            text = text.replace(old, '"port": %d' % port)
        return text

    def newer(text):
        return _next_to(_next_to(text, "grpc", "workers"), "rest", "max_request_bytes")

    result = _updated(tmp_path, monkeypatch, str, edit, newer)
    for server, (_old, port) in changed.items():
        settings = json.loads(result)["transports"][server]
        assert (settings["port"], settings[_SETTING]) == (port, 1), settings


def test_a_project_that_edited_its_last_manifest_value_updates_without_a_conflict(
    tmp_path, monkeypatch
):
    keys = []

    def edit(rendered):
        assert '"%s"' % _BLOCK not in rendered
        edited, key = _edit_last_scalar(rendered)
        keys.append(key)
        return edited

    result = _updated(tmp_path, monkeypatch, _without_block, edit, str)
    data = json.loads(result)
    assert _BLOCK in data
    assert _MINE in result and any(
        value == _MINE
        for block in data.values()
        if isinstance(block, dict)
        for name, value in block.items()
        if name == keys[0]
    )
