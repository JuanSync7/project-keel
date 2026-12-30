"""
title: Integration — a clone of the working tree carries every file a commit would
kind: tests
layer: n/a
summary: Tracked edits, staged files and files not yet added to git reach the clone without changing the source index; ignored local files stay out.
"""

import datetime
import os
import subprocess
from pathlib import Path

import pytest
from run_date import RunDateError, load
from scripts.child_env import build_child_env

import hermetic_git
from child_read import child_timeout

pytestmark = pytest.mark.integration


@pytest.fixture
def source(tmp_path, monkeypatch):
    for key, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(key, value)
    root = tmp_path / "source"
    root.mkdir()
    (root / ".gitignore").write_text("*.ignored\n", encoding="utf-8")
    (root / "tracked.txt").write_text("original\n", encoding="utf-8")
    (root / "stat-only.txt").write_text("unchanged\n", encoding="utf-8")
    (root / "binary.bin").write_bytes(b"\x00original\xff")
    for argv in (("init", "-q"), ("add", "."), ("commit", "-qm", "fixture")):
        _git(root, *argv)
    return root


def _git(root, *argv):
    return subprocess.run(
        ["git", *argv],
        cwd=str(root),
        env=build_child_env(),
        capture_output=True,
        check=True,
        timeout=child_timeout(),
    ).stdout


@pytest.mark.parametrize("name", ["new.py", "nested/new file.py", "line\nbreak.py"])
def test_an_untracked_file_reaches_the_clone_as_a_commit_would_take_it(
    source, tmp_path, name
):
    path = source / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("untracked\n", encoding="utf-8")
    path.chmod(0o755)
    before = (source / ".git/index").read_bytes()
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert (dest / name).read_text(encoding="utf-8") == "untracked\n"
    assert (dest / name).stat().st_mode & 0o111
    assert _git(dest, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", name) == (
        name.encode() + b"\0"
    )
    assert _git(dest, "status", "--porcelain") == b""
    assert (source / ".git/index").read_bytes() == before


def test_an_untracked_file_whose_name_is_not_utf_8_is_carried(source, tmp_path):
    name = os.fsdecode(b"caf\xe9.txt")
    try:
        (source / name).write_text("latin-1\n", encoding="utf-8")
    except OSError as exc:
        pytest.skip("this file system takes only UTF-8 names: %s" % exc)
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert (dest / name).read_text(encoding="utf-8") == "latin-1\n"
    assert _git(dest, "status", "--porcelain") == b""


def test_an_untracked_link_is_carried_as_a_link(source, tmp_path):
    (source / "dangling").symlink_to("nowhere")
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert os.readlink(dest / "dangling") == "nowhere"


def test_an_untracked_nested_repository_leaves_an_empty_directory(source, tmp_path):
    """What a clone of the commit `git add` would make holds: the link, no file."""
    nested = source / "nested"
    nested.mkdir()
    _git(nested, "init", "-q")
    (nested / "inner.txt").write_text("another repository\n", encoding="utf-8")
    _git(nested, "add", ".")
    _git(nested, "commit", "-qm", "inner")
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert list((dest / "nested").iterdir()) == []


def test_replay_commit_uses_yesterdays_gate_date(source, tmp_path, monkeypatch):
    policy = load(Path(__file__).resolve().parents[2])
    assert policy is not None
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    monkeypatch.setenv(policy.env, yesterday.isoformat())
    for key, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(key, value)
    (source / "tracked.txt").write_text("changed\n", encoding="utf-8")
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert _git(dest, "show", "-s", "--format=%as%n%cs").decode().splitlines() == [
        yesterday.isoformat(),
        yesterday.isoformat(),
    ]


@pytest.mark.parametrize("raw", ["", "yesterday", "2001-01-01", "2999-01-01"])
def test_a_date_that_is_not_the_runs_refuses_before_cloning(
    source, tmp_path, monkeypatch, raw
):
    policy = load(Path(__file__).resolve().parents[2])
    assert policy is not None
    monkeypatch.setenv(policy.env, raw)
    dest = tmp_path / "clone"
    with pytest.raises(RunDateError):
        hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert not dest.exists()


@pytest.mark.parametrize(
    "change",
    ["modified", "deleted", "renamed", "mode", "binary", "intent-to-add", "touch"],
)
def test_replay_preserves_patch_and_stale_source_index(source, tmp_path, change):
    tracked = source / "tracked.txt"
    if change == "modified":
        tracked.write_text("changed\n", encoding="utf-8")
    elif change == "deleted":
        tracked.rename(tmp_path / "removed.txt")
    elif change == "renamed":
        tracked.rename(source / "renamed.txt")
        _git(source, "add", "-A")
    elif change == "mode":
        tracked.chmod(0o755)
    elif change == "binary":
        (source / "binary.bin").write_bytes(b"\x00changed\xfe")
    elif change == "intent-to-add":
        (source / "new.txt").write_text("new\n", encoding="utf-8")
        _git(source, "add", "-N", "new.txt")
    old_patch = _git(source, "diff", "HEAD", "--binary")
    # A content-identical file with stale stats makes diff HEAD refresh the index.
    stat_only = source / "stat-only.txt"
    aged = stat_only.stat().st_mtime_ns - 86_400_000_000_000
    os.utime(stat_only, ns=(aged, aged))
    index = source / ".git/index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    patch = _git(source, "diff-index", "-p", "--binary", "--find-renames", "HEAD")
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before, "diff-index"
    assert patch == old_patch
    assert bool(patch) == (change != "touch")
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before
    assert _git(dest, "status", "--porcelain") == b""
    for name in (
        "tracked.txt",
        "renamed.txt",
        "stat-only.txt",
        "binary.bin",
        "new.txt",
    ):
        original = source / name
        copied = dest / name
        assert original.exists() == copied.exists()
        if original.exists():
            assert copied.read_bytes() == original.read_bytes()
            assert copied.stat().st_mode == original.stat().st_mode


@pytest.mark.parametrize("staging", ["tracked", "staged", "intent-to-add"])
def test_replay_keeps_edits_and_ignores_local_files(source, tmp_path, staging):
    (source / "local.ignored").write_text("local\n", encoding="utf-8")
    name = "tracked.txt" if staging == "tracked" else "new.txt"
    (source / name).write_text("changed\n", encoding="utf-8")
    if staging == "staged":
        _git(source, "add", name)
    elif staging == "intent-to-add":
        _git(source, "add", "-N", name)
    before = (source / ".git/index").read_bytes()
    dest = tmp_path / "clone"
    assert hermetic_git.clone_including_worktree(source, dest, tmp_path) == dest
    assert (dest / name).read_bytes() == b"changed\n"
    assert not (dest / "local.ignored").exists()
    assert _git(dest, "status", "--porcelain") == b""
    assert (source / ".git/index").read_bytes() == before
