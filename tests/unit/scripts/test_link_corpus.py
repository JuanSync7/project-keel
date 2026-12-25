"""
title: Confined link_corpus mutations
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

import link_corpus as job  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def test_external_output_preserved(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.setattr(job, "ROOT", str(root))
    sentinel = outside / "corpus.json"
    before = b'{"nodes": []}'
    sentinel.write_bytes(before)
    rc = job.main(["--corpus", "linked/corpus.json"])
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
    monkeypatch.setattr(job, "ROOT", str(root))
    (target / "corpus.json").write_text('{"nodes": []}', encoding="utf-8")
    assert job.main(["--corpus", parent + "/corpus.json"]) == ExitCode.OK
    assert (target / "corpus.json").is_file()


def test_explicit_outside_root(escaped, monkeypatch):
    root, outside = escaped
    (outside / "corpus.json").write_text('{"nodes": []}', encoding="utf-8")
    monkeypatch.setattr(job, "ROOT", str(root))
    assert job.main(["--corpus", str(outside / "corpus.json")]) == ExitCode.OK


@pytest.mark.parametrize("interrupt", [False, True])
def test_readers_see_only_complete_replacements(tmp_path, monkeypatch, interrupt):
    path = tmp_path / "corpus.json"
    before = b'{"nodes": [{"node_id": "a", "tags": ["shared"]}, {"node_id": "b", "tags": ["shared"]}]}\n'
    path.write_bytes(before)
    replace = os.replace
    seen = []

    def publish(source, destination):
        source, destination = Path(source), Path(destination)
        assert destination == path
        assert source.parent == destination.parent and source != destination
        assert path.read_bytes() == before
        linked = json.loads(source.read_text("utf-8"))
        assert linked["nodes"][0]["links"][0]["to"] == "b"
        seen.append(source)
        if interrupt:
            raise InterruptedError("interrupted before publication")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", publish)
    if interrupt:
        assert job.main(["--corpus", str(path)]) == ExitCode.FAILED
        assert path.read_bytes() == before
    else:
        assert job.main(["--corpus", str(path)]) == ExitCode.OK
        assert json.loads(path.read_text("utf-8"))["nodes"][0]["links"][0]["to"] == "b"
    assert len(seen) == 1
    assert list(tmp_path.iterdir()) == [path]


def test_a_corpus_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    root.mkdir()
    kept = root / "kept.json"
    kept.write_bytes(b'{"nodes": []}')
    (root / "corpus.json").symlink_to("kept.json")
    monkeypatch.setattr(job, "ROOT", str(root))
    rc = job.main(["--corpus", "corpus.json"])
    assert kept.read_bytes() == b'{"nodes": []}'
    assert rc == ExitCode.USAGE


def test_negative_limit_is_refused_without_mutation():
    corpus = {"nodes": [{"node_id": "a", "tags": ["x"]}]}
    before = json.dumps(corpus)
    with pytest.raises(ValueError, match="max_links"):
        job.link_corpus(corpus, max_links=-1)
    assert json.dumps(corpus) == before


def test_negative_cli_limit_is_usage(tmp_path, capsys):
    assert (
        job.main(["--corpus", str(tmp_path / "absent"), "--max-links", "-1"])
        == ExitCode.USAGE
    )
    assert "max-links" in capsys.readouterr().err


@pytest.mark.parametrize(
    "payload", [b"{broken", b"[]", b'{"nodes": null}', b'{"nodes": [5]}', b"\xff"]
)
def test_broken_corpus_is_a_named_refusal(tmp_path, capsys, payload):
    path = tmp_path / "corpus.json"
    path.write_bytes(payload)
    assert job.main(["--corpus", str(path)]) == ExitCode.USAGE
    assert "corpus.json" in capsys.readouterr().err
    assert path.read_bytes() == payload


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a read-only directory")
def test_a_read_only_corpus_directory_is_a_named_failure(tmp_path, capsys):
    folder = tmp_path / "wiki"
    folder.mkdir()
    path = folder / "corpus.json"
    path.write_bytes(b'{"nodes": []}')
    folder.chmod(0o500)
    try:
        result = job.main(["--corpus", str(path)])
    finally:
        folder.chmod(0o700)
    assert result == ExitCode.FAILED
    assert "corpus.json" in capsys.readouterr().err
    assert path.read_bytes() == b'{"nodes": []}'
    assert [p.name for p in folder.iterdir()] == ["corpus.json"]


def test_dangling_corpus_is_refused(tmp_path):
    path = tmp_path / "corpus.json"
    path.symlink_to("absent.json")
    assert job.main(["--corpus", str(path)]) == ExitCode.USAGE


@pytest.mark.parametrize("limit", [0, 1, 2, 8])
def test_nonnegative_limits_bound_keywords_and_preserve_authored_edges(limit):
    corpus = {
        "nodes": [
            {
                "node_id": str(index),
                "tags": ["topic"],
                "links": [{"to": str((index + 1) % 6), "kind": "link"}],
            }
            for index in range(6)
        ]
    }
    job.link_corpus(corpus, max_links=limit)
    for node in corpus["nodes"]:
        assert node["links"][0]["kind"] == "link"
        keywords = [edge for edge in node["links"] if edge["kind"] == "keyword"]
        assert len(keywords) == min(limit, len(corpus["nodes"]) - 1)
    linked = json.dumps(corpus, sort_keys=True)
    job.link_corpus(corpus, max_links=limit)
    assert json.dumps(corpus, sort_keys=True) == linked


def test_an_absent_corpus_is_a_stated_skip(tmp_path, capsys):
    assert job.main(["--corpus", str(tmp_path / "corpus.json")]) == ExitCode.OK
    assert "skipping" in capsys.readouterr().out


@pytest.mark.skipif(os.geteuid() == 0, reason="root can search a chmod 000 directory")
def test_a_corpus_under_an_unsearchable_directory_is_refused_not_skipped(
    tmp_path, capsys
):
    folder = tmp_path / "wiki"
    folder.mkdir()
    (folder / "corpus.json").write_bytes(b'{"nodes": []}')
    folder.chmod(0)
    try:
        result = job.main(["--corpus", str(folder / "corpus.json")])
    finally:
        folder.chmod(0o700)
    assert result == ExitCode.USAGE
    assert "corpus.json" in capsys.readouterr().err


def test_a_corpus_under_a_file_is_refused_not_skipped(tmp_path, capsys):
    (tmp_path / "wiki").write_bytes(b"")
    rc = job.main(["--corpus", str(tmp_path / "wiki" / "corpus.json")])
    assert rc == ExitCode.USAGE
    assert "corpus.json" in capsys.readouterr().err
