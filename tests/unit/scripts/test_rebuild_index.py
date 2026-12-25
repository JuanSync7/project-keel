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


def test_a_write_that_fails_leaves_the_earlier_index_whole(
    tmp_path, monkeypatch, capsys
):
    root = tmp_path / "project"
    root.mkdir()
    (root / "INDEX.md").write_bytes(b"the earlier index\n")

    def full(_fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    assert job.main(["--root", str(root), "--out", "INDEX.md"]) == ExitCode.FAILED
    error = capsys.readouterr().err
    assert "INDEX.md" in error and "No space left on device" in error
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


@pytest.mark.parametrize("absolute", [False, True])
def test_index_links_are_relative_to_its_output_folder(tmp_path, absolute):
    (tmp_path / "README.md").write_text("---\ntitle: Root\n---\n")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "README.md").write_text("---\ntitle: Docs\n---\n")
    output = tmp_path / "wiki" / "generated" / "INDEX.md"
    out = str(output) if absolute else "wiki/generated/INDEX.md"
    args = ["--root", str(tmp_path), "--out", out]
    assert job.main(args) == ExitCode.OK
    first = output.read_bytes()
    assert "(../../README.md)" in output.read_text()
    assert "(../../docs/README.md)" in output.read_text()
    assert job.main(args) == ExitCode.OK
    assert output.read_bytes() == first


@pytest.mark.parametrize("absolute", [False, True])
def test_stdout_can_preview_links_for_an_output_folder(tmp_path, capsys, absolute):
    (tmp_path / "README.md").write_text("---\ntitle: Root\n---\n")
    output = tmp_path / "wiki/generated/INDEX.md"
    link_base = str(output.parent) if absolute else "wiki/generated"
    assert (
        job.main(["--root", str(tmp_path), "--out", "-", "--link-base", link_base])
        == ExitCode.OK
    )
    preview = capsys.readouterr().out.encode("utf-8")
    assert not output.parent.exists()
    assert job.main(["--root", str(tmp_path), "--out", str(output)]) == ExitCode.OK
    assert preview == output.read_bytes()


def test_symlinked_root_produces_the_same_index(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "README.md").write_text("---\ntitle: Root\n---\n")
    alias = tmp_path / "alias"
    alias.symlink_to(root, target_is_directory=True)
    args = ["--out", "wiki/INDEX.md"]
    assert job.main(["--root", str(root)] + args) == ExitCode.OK
    expected = (root / "wiki/INDEX.md").read_bytes()
    assert job.main(["--root", str(alias)] + args) == ExitCode.OK
    assert (root / "wiki/INDEX.md").read_bytes() == expected


@pytest.mark.parametrize("opener", ["----", "---x"])
def test_prefix_opener_is_not_index_frontmatter(tmp_path, opener):
    path = tmp_path / "README.md"
    path.write_text(opener + "\ntitle: wrong\n---\n")
    assert job._title_of(str(path)) != "wrong"


def test_title_fallback_is_relative_to_selected_root(tmp_path):
    path = tmp_path / "sub" / "README.md"
    path.parent.mkdir()
    path.write_text("# No frontmatter\n")
    assert " — sub/README.md\n" in job.build_index(str(tmp_path))


@pytest.mark.parametrize("folder", ["node_modules/pkg", "build", "dist", ".hidden"])
def test_index_uses_shared_walk_exclusions(tmp_path, folder):
    path = tmp_path / folder / "README.md"
    path.parent.mkdir(parents=True)
    path.write_text("---\ntitle: Excluded\n---\n")
    assert "Excluded" not in job.build_index(str(tmp_path))


@pytest.mark.parametrize("title", ['"Quoted"', "'Quoted'"])
def test_bom_and_quoted_titles(tmp_path, title):
    (tmp_path / "README.md").write_text("\ufeff---\ntitle: " + title + "\n---\n")
    assert " — Quoted\n" in job.build_index(str(tmp_path))


@pytest.mark.parametrize("broken", ["encoding", "dangling"])
def test_unreadable_readme_is_a_named_refusal(tmp_path, capsys, broken):
    path = tmp_path / "README.md"
    if broken == "encoding":
        path.write_bytes(b"\xff")
    else:
        path.symlink_to("absent.md")
    assert (
        job.main(["--root", str(tmp_path), "--out", "wiki/INDEX.md"]) == ExitCode.USAGE
    )
    assert "README.md" in capsys.readouterr().err
    assert not (tmp_path / "wiki").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list chmod 000 directories")
def test_unlistable_directory_refuses_index_before_publication(tmp_path, capsys):
    blocked = tmp_path / "locked"
    blocked.mkdir()
    (blocked / "README.md").write_text("# Locked\n")
    blocked.chmod(0)
    try:
        result = job.main(["--root", str(tmp_path), "--out", "wiki/INDEX.md"])
    finally:
        blocked.chmod(0o700)
    assert result == ExitCode.USAGE
    assert "locked" in capsys.readouterr().err
    assert not (tmp_path / "wiki").exists()
