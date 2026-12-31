"""
title: Integration — the frontend lockfile gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate test_frontend_lockfile_gate.py can fail: a lockfile that is untracked, missing or drifted from its manifest is reported. The gate itself, test_frontend_lockfile_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import json
import subprocess
import sys
from pathlib import Path, PurePosixPath

import pytest

import hermetic_git

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

from test_frontend_lockfile_gate import (  # noqa: E402
    _LOCKFILE,
    _MANIFEST,
    NoRepository,
    _read_json,
    lockfile_faults,
)

pytestmark = pytest.mark.integration


# The fixture's FE_APPS glob, in the Makefile's shape.
_GLOB = "web/*/" + _MANIFEST


def _scratch_repo(tmp_path, name, lock_root, *, track_lock=True, write_lock=True):
    repo = tmp_path / name
    app = repo / "web" / "app"
    app.mkdir(parents=True)
    (app / _MANIFEST).write_text(
        json.dumps({"name": "app", "dependencies": {"left-pad": "^1.3.0"}})
    )
    if write_lock:
        (app / _LOCKFILE).write_text(
            json.dumps({"lockfileVersion": 3, "packages": {"": lock_root}})
        )
    home = tmp_path / (name + "-git")
    home.mkdir()
    env = hermetic_git.git_env(home)
    git = ["git", "-C", str(repo)]
    subprocess.run(git + ["init", "-q"], env=env, check=True)
    subprocess.run(git + ["add", "web/app/" + _MANIFEST], env=env, check=True)
    if write_lock and track_lock:
        subprocess.run(git + ["add", "web/app/" + _LOCKFILE], env=env, check=True)
    subprocess.run(git + ["commit", "-qm", "app"], env=env, check=True)
    return repo, env


# Spelled out rather than read off _SECTIONS, so a section dropped there has a
# row that fails.
@pytest.mark.parametrize(
    "section",
    [
        "dependencies",
        "devDependencies",
        "optionalDependencies",
        "peerDependencies",
    ],
)
def test_a_drift_in_any_recorded_section_is_a_fault(tmp_path, section):
    matching = {"name": "app", "dependencies": {"left-pad": "^1.3.0"}}
    repo, env = _scratch_repo(tmp_path, "drift", matching)
    manifest = repo / "web" / "app" / _MANIFEST
    grown = _read_json(manifest)
    grown[section] = dict(grown.get(section, {}), vitest="^3.0.0")
    manifest.write_text(json.dumps(grown))
    (fault,) = lockfile_faults(repo, _GLOB, None, env)[1]
    assert section in fault and "vitest" in fault


@pytest.mark.parametrize(
    "text, message",
    [
        ('{"lockfileVersion": 1, "packages": {"": {}}}', "lockfileVersion 1"),
        ('{"packages": {"": {}}}', "lockfileVersion None"),
        ('{"lockfileVersion": 3}', 'no root entry packages[""]'),
        ('{"lockfileVersion": 3, "packages": {}}', 'no root entry packages[""]'),
        ("{not json", "cannot read the manifest or the lockfile"),
    ],
)
def test_a_lockfile_with_no_root_record_is_a_fault(tmp_path, text, message):
    repo, env = _scratch_repo(tmp_path, "shape", {})
    (repo / "web" / "app" / _LOCKFILE).write_text(text)
    (fault,) = lockfile_faults(repo, _GLOB, None, env)[1]
    assert message in fault


def test_the_lockfile_check_fails_an_untracked_missing_or_drifted_lockfile(tmp_path):
    matching = {"name": "app", "dependencies": {"left-pad": "^1.3.0"}}
    repo, env = _scratch_repo(tmp_path, "ok", matching)
    assert lockfile_faults(repo, _GLOB, None, env) == ([PurePosixPath("web/app")], [])
    assert lockfile_faults(repo, _GLOB, "web/app", env)[1] == []
    # The declared stack is held too: one git does not track is a fault.
    assert lockfile_faults(repo, _GLOB, "web/other", env)[1]

    repo, env = _scratch_repo(tmp_path, "untracked", matching, track_lock=False)
    (fault,) = lockfile_faults(repo, _GLOB, None, env)[1]
    assert "does not track" in fault

    repo, env = _scratch_repo(tmp_path, "absent", matching, write_lock=False)
    (fault,) = lockfile_faults(repo, _GLOB, None, env)[1]
    assert "has no" in fault

    repo, env = _scratch_repo(tmp_path, "drifted", matching)
    manifest = repo / "web" / "app" / _MANIFEST
    grown = dict(_read_json(manifest), devDependencies={"vitest": "^3.0.0"})
    manifest.write_text(json.dumps(grown))
    (fault,) = lockfile_faults(repo, _GLOB, None, env)[1]
    assert "devDependencies" in fault and "vitest" in fault

    outside = tmp_path / "no-repo"
    outside.mkdir()
    with pytest.raises(NoRepository):
        lockfile_faults(outside, _GLOB, None, env)
