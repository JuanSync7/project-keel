"""
title: Confined rebuild_index mutations
summary: External sentinel preservation, usable internal links and explicit output policy.
"""

import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import rebuild_index as job  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def test_external_output_preserved(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.chdir(root)
    sentinel = outside / "INDEX.md"
    before = b"external sentinel"
    sentinel.write_bytes(before)
    rc = job.main(["--root", str(root), "--out", "linked/INDEX.md"])
    assert sentinel.read_bytes() == before
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize(
    "linked", [False, True], ids=["missing_target", "internal_parent_link"]
)
def test_missing_target_created(tmp_path, monkeypatch, linked):
    root = tmp_path / "project"
    root.mkdir()
    target = root / "real"
    target.mkdir()
    if linked:
        (root / "alias").symlink_to(target, target_is_directory=True)
    parent = "alias" if linked else "real"
    assert job.main(["--root", str(root), "--out", parent + "/INDEX.md"]) == ExitCode.OK
    assert (target / "INDEX.md").is_file()


def test_explicit_outside_root(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.chdir(root)
    assert (
        job.main(["--root", str(root), "--out", str(outside / "INDEX.md")])
        == ExitCode.OK
    )


def test_a_write_that_fails_leaves_the_earlier_index_whole(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    (root / "INDEX.md").write_bytes(b"the earlier index\n")

    def full(_fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    try:
        code = job.main(["--root", str(root), "--out", "INDEX.md"])
    except OSError:
        code = None
    assert code != ExitCode.OK
    assert (root / "INDEX.md").read_bytes() == b"the earlier index\n"
    assert sorted(p.name for p in root.iterdir()) == ["INDEX.md"]


def test_an_output_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    root.mkdir()
    kept = root / "kept.md"
    kept.write_bytes(b"a file of the project that a link names")
    (root / "INDEX.md").symlink_to("kept.md")
    monkeypatch.chdir(root)
    rc = job.main(["--root", str(root), "--out", "INDEX.md"])
    assert kept.read_bytes() == b"a file of the project that a link names"
    assert rc == ExitCode.USAGE
