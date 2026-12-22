"""
title: Confined build_corpus mutations
summary: External sentinel preservation, usable internal links and explicit output policy.
"""

import json
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import build_corpus as job  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def test_confined_source_build_is_a_fixed_point(tmp_path, monkeypatch):
    (tmp_path / "source.md").write_text(
        "---\nid: source\nvisibility: internal\n---\nbody\n", "utf-8"
    )
    (tmp_path / "alias.md").symlink_to(tmp_path / "source.md")
    args = ["--root", str(tmp_path)]
    assert job.main(args) == ExitCode.OK
    output = tmp_path / "wiki/corpus.json"
    first = output.read_bytes()
    assert job.main(args) == ExitCode.OK
    assert output.read_bytes() == first
    monkeypatch.chdir(tmp_path.parent)
    assert job.build_corpus(tmp_path.name) == job.build_corpus(str(tmp_path))


@pytest.mark.parametrize("visit", [1, 2], ids=["visibility-walk", "source-walk"])
def test_unlistable_source_tree_preserves_corpus(tmp_path, monkeypatch, capsys, visit):
    source_dir = tmp_path / "docs"
    source_dir.mkdir()
    (source_dir / "guide.md").write_text("---\nid: guide\n---\n", "utf-8")
    output = tmp_path / "wiki/corpus.json"
    output.parent.mkdir()
    output.write_bytes(b"previous corpus")
    scandir = os.scandir
    visits = []

    def listing(path):
        if os.fspath(path) == str(source_dir):
            visits.append(path)
            if len(visits) == visit:
                raise PermissionError(13, "listing refused", str(source_dir))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", listing)
    assert job.main(["--root", str(tmp_path)]) == ExitCode.CONFIG
    assert output.read_bytes() == b"previous corpus"
    assert "docs" in capsys.readouterr().err


@pytest.mark.parametrize("rel", ["bad.md", "src/bad.py"])
@pytest.mark.parametrize(
    "fault", ["encoding", "unreadable", "external-link", "dangling-link"]
)
def test_source_refusal_preserves_corpus(tmp_path, monkeypatch, capsys, rel, fault):
    root = tmp_path / "project"
    source = root / rel
    source.parent.mkdir(parents=True)
    output = root / "wiki/corpus.json"
    output.parent.mkdir()
    output.write_bytes(b"previous corpus")
    if fault == "external-link":
        outside = tmp_path / "outside"
        outside.write_text(
            '"""title: Outside\nsummary: Outside.\n"""'
            if rel.endswith(".py")
            else "---\nid: outside\n---\n"
        )
        source.symlink_to(outside)
    elif fault == "dangling-link":
        source.symlink_to(root / "absent")
    elif fault == "encoding":
        source.write_bytes(b"\xff")
    else:
        source.mkdir()
        # A listed source may become a directory before it is opened.
        monkeypatch.setattr(
            job,
            "sorted_tree",
            lambda root, leave_out: [(str(source.parent), [], [source.name])],
        )
        monkeypatch.setattr(
            job, "walked_paths", lambda root: {str(source): [str(source)]}
        )
    rc = job.main(["--root", str(root)])
    assert rc == ExitCode.CONFIG
    assert output.read_bytes() == b"previous corpus"
    err = capsys.readouterr().err
    assert rel in err
    assert "source" in err
    assert "config/project.json cannot be used" not in err


def test_external_output_preserved(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    sentinel = outside / "corpus.json"
    before = b"external sentinel"
    sentinel.write_bytes(before)
    rc = job.main(["--root", str(root), "--out", "linked/corpus.json"])
    assert sentinel.read_bytes() == before
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize(
    "linked", [False, True], ids=["missing_target", "internal_parent_link"]
)
@pytest.mark.parametrize("relative_root", [False, True])
def test_missing_target_created(tmp_path, monkeypatch, linked, relative_root):
    root = tmp_path / "project"
    root.mkdir()
    target = root / "real"
    target.mkdir()
    if linked:
        (root / "alias").symlink_to(target, target_is_directory=True)
    parent = "alias" if linked else "real"
    monkeypatch.chdir(tmp_path)
    argument_root = "project" if relative_root else str(root)
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    assert (
        job.main(["--root", argument_root, "--out", parent + "/corpus.json"])
        == ExitCode.OK
    )
    assert (target / "corpus.json").is_file()


def test_explicit_outside_root(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    assert (
        job.main(["--root", str(root), "--out", str(outside / "corpus.json")])
        == ExitCode.OK
    )


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("interrupt", [False, True])
def test_readers_see_only_complete_replacements(
    tmp_path, monkeypatch, existing, interrupt
):
    path = tmp_path / "wiki" / "corpus.json"
    path.parent.mkdir()
    before = b'{"nodes": [], "generation": "old"}\n'
    if existing:
        path.write_bytes(before)
    corpus = {"nodes": [], "generation": "new"}
    monkeypatch.setattr(job, "build_corpus", lambda root: corpus)
    replace = os.replace
    seen = []

    def publish(source, destination):
        source, destination = Path(source), Path(destination)
        assert destination == path
        assert source.parent == destination.parent and source != destination
        assert json.loads(source.read_text("utf-8")) == corpus
        assert path.read_bytes() == before if existing else not path.exists()
        seen.append(source)
        if interrupt:
            raise InterruptedError("interrupted before publication")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", publish)
    args = ["--root", str(tmp_path)]
    if interrupt:
        with pytest.raises(InterruptedError, match="before publication"):
            job.main(args)
        assert path.read_bytes() == before if existing else not path.exists()
    else:
        assert job.main(args) == ExitCode.OK
        assert json.loads(path.read_text("utf-8")) == corpus
    assert len(seen) == 1
    assert list(path.parent.iterdir()) == ([path] if path.exists() else [])


def test_an_output_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    root.mkdir()
    kept = root / "kept.json"
    kept.write_bytes(b"a file of the project that a link names")
    (root / "corpus.json").symlink_to("kept.json")
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    rc = job.main(["--root", str(root), "--out", "corpus.json"])
    assert kept.read_bytes() == b"a file of the project that a link names"
    assert rc == ExitCode.USAGE
