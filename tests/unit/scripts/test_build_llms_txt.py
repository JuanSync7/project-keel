"""
title: Unit — llms.txt and llms-full.txt hold only the levels the project serves
kind: tests
layer: n/a
summary: scripts/jobs/build_llms_txt.py writes the agent front door into wiki/; a node outside config/project.json corpus.served_visibilities is absent from both files, the configured list rather than a literal decides which nodes those are, a refused level exits CONFIG with nothing written, and the job run as its own process from outside the repository writes both files rather than skipping.
"""

import importlib
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import build_corpus as bc  # noqa: E402
import build_llms_txt as llms  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

_CODEWORD = "CODEWORD-ZEBRA"


@pytest.mark.parametrize(
    "data", [b"{broken", b"\xff", b"[]", b"{}", b'{"nodes": null}', b'{"nodes": {}}']
)
def test_broken_corpus_preserves_both_exports(tmp_path, capsys, data):
    _project(tmp_path)
    (tmp_path / "wiki/corpus.json").write_bytes(data)
    out = tmp_path / "site"
    out.mkdir()
    for name in ("llms.txt", "llms-full.txt"):
        (out / name).write_bytes(b"previous export")
    assert llms.main(["--root", str(tmp_path), "--out-dir", "site"]) == ExitCode.CONFIG
    assert {p.name: p.read_bytes() for p in out.iterdir()} == {
        "llms.txt": b"previous export",
        "llms-full.txt": b"previous export",
    }
    assert "corpus.json" in capsys.readouterr().err


def test_valid_corpus_exports_are_a_fixed_point(tmp_path):
    _project(tmp_path)
    args = ["--root", str(tmp_path), "--out-dir", "site"]
    assert llms.main(args) == ExitCode.OK
    before = _written(tmp_path / "site")
    assert llms.main(args) == ExitCode.OK
    assert _written(tmp_path / "site") == before


def test_both_llms_exports_use_the_base_url(tmp_path):
    _project(tmp_path)
    path = tmp_path / "docs/open.md"
    path.write_text(_doc("open", "[self](open.md#zebra-part)"), encoding="utf-8")
    args = ["--root", str(tmp_path), "--out-dir", "site", "--base-url", "/project"]
    assert llms.main(args) == ExitCode.OK
    written = _written(tmp_path / "site")
    assert "](/project/wiki?id=open)" in written["llms.txt"]
    assert "[self](/project/wiki?id=open#zebra-part)" in written["llms-full.txt"]
    assert llms.main(args) == ExitCode.OK
    assert _written(tmp_path / "site") == written


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list chmod 000 directories")
def test_unlistable_directory_preserves_both_exports(tmp_path, capsys):
    _project(tmp_path)
    args = ["--root", str(tmp_path), "--out-dir", "site"]
    assert llms.main(args) == ExitCode.OK
    out = tmp_path / "site"
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    blocked = tmp_path / "docs"
    blocked.chmod(0)
    try:
        assert llms.main(args) == ExitCode.CONFIG
    finally:
        blocked.chmod(0o700)
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    assert "docs" in capsys.readouterr().err


@pytest.mark.parametrize("path", [5, True, [], {}])
def test_malformed_node_path_preserves_both_exports(tmp_path, capsys, path):
    _project(tmp_path)
    args = ["--root", str(tmp_path), "--out-dir", "site"]
    assert llms.main(args) == ExitCode.OK
    out = tmp_path / "site"
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    corpus_path = tmp_path / "wiki/corpus.json"
    corpus = json.loads(corpus_path.read_text("utf-8"))
    corpus["nodes"][0]["path"] = path
    corpus_path.write_text(json.dumps(corpus), encoding="utf-8")
    assert llms.main(args) == ExitCode.CONFIG
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    assert "corpus.json" in capsys.readouterr().err


def _doc(doc_id, body, visibility=None):
    head = "---\ntitle: %s\nkind: doc\nsummary: About %s.\nid: %s\nowner: alice\n" % (
        doc_id,
        doc_id,
        doc_id,
    )
    if visibility is not None:
        head += "visibility: %s\n" % visibility
    return head + "---\n# %s\n\n## Zebra part\n\n%s\n" % (doc_id, body)


def _project(root, served=None):
    """A scratch project with an internal doc and a confidential README whose
    body is the codeword, its corpus built; returns the confidential node ids."""
    config = {} if served is None else {"corpus": {"served_visibilities": served}}
    files = {
        "config/project.json": json.dumps(config),
        "docs/open.md": _doc("open", "zebra text"),
        "docs/secret/README.md": _doc("secret", _CODEWORD, "confidential"),
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    nodes = bc.build_corpus(str(root))["nodes"]
    (root / "wiki").mkdir()
    (root / "wiki" / "corpus.json").write_text(
        json.dumps({"schema_version": 1, "leave_out": [], "nodes": nodes}),
        encoding="utf-8",
    )
    hidden = sorted(n["node_id"] for n in nodes if n["visibility"] == "confidential")
    assert hidden, "the scratch corpus must hold a confidential node"
    return hidden


def _written(out):
    files = sorted(p for p in out.rglob("*") if p.is_file())
    assert files, "the export wrote nothing"
    return {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in files}


@pytest.mark.parametrize("name", ["llms.txt", "llms-full.txt"])
def test_interrupted_publication_keeps_the_previous_text(tmp_path, monkeypatch, name):
    _project(tmp_path)
    out = tmp_path / "site"
    out.mkdir()
    path = out / name
    path.write_text("previous complete text", encoding="utf-8")
    replace = os.replace
    seen = []

    def publish(source, destination):
        source, destination = Path(source), Path(destination)
        assert source.parent == destination.parent and source != destination
        if destination == path:
            assert path.read_text("utf-8") == "previous complete text"
            assert source.read_text("utf-8") != "previous complete text"
            seen.append(source)
            raise InterruptedError("interrupted before publication")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", publish)
    with pytest.raises(InterruptedError, match="before publication"):
        llms.main(["--root", str(tmp_path), "--out-dir", str(out)])
    assert len(seen) == 1
    assert path.read_text("utf-8") == "previous complete text"
    assert {p.name for p in out.iterdir()} <= {"llms.txt", "llms-full.txt"}


def test_neither_llms_file_holds_a_confidential_node(tmp_path):
    _project(tmp_path)
    out = tmp_path / "site"
    assert llms.main(["--root", str(tmp_path), "--out-dir", str(out)]) is ExitCode.OK
    written = _written(out)
    assert sorted(written) == ["llms-full.txt", "llms.txt"]
    for rel, text in written.items():
        assert _CODEWORD not in text, rel
        assert "docs/secret" not in text, rel
    assert "zebra text" in written["llms-full.txt"]


def test_llms_full_serves_the_configured_levels(tmp_path):
    """With `["public"]` configured, the internal doc is absent too."""
    _project(tmp_path, served=["public"])
    out = tmp_path / "site"
    assert llms.main(["--root", str(tmp_path), "--out-dir", str(out)]) is ExitCode.OK
    assert "zebra text" not in _written(out)["llms-full.txt"]


def test_a_refused_served_level_writes_nothing(tmp_path, capsys):
    _project(tmp_path, served=["unreadable-readme"])
    out = tmp_path / "site"
    assert (
        llms.main(["--root", str(tmp_path), "--out-dir", str(out)]) is ExitCode.CONFIG
    )
    assert not out.exists()
    assert "corpus.served_visibilities" in capsys.readouterr().err


def test_the_job_run_as_its_own_process_writes_both_files(tmp_path):
    """Run as make runs it, from outside the repository: the domain must import
    on the job's own path, or the job skips with exit 0 and writes nothing."""
    _project(tmp_path)
    out = tmp_path / "site"
    proc = subprocess.run(
        [sys.executable, "-I", str(_ROOT / "scripts" / "jobs" / "build_llms_txt.py")]
        + ["--root", str(tmp_path), "--out-dir", str(out)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        env=build_child_env(root=str(_ROOT)),
    )
    assert proc.returncode == 0, proc.stderr
    assert sorted(_written(out)) == ["llms-full.txt", "llms.txt"]


def test_external_output_preserved(escaped, monkeypatch):
    root, outside = escaped
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text("{}", encoding="utf-8")
    sentinel = outside / "llms.txt"
    before = b"external sentinel"
    sentinel.write_bytes(before)
    rc = llms.main(["--root", str(root), "--out-dir", "linked"])
    assert sentinel.read_bytes() == before
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize(
    "linked", [False, True], ids=["missing_target", "internal_parent_link"]
)
@pytest.mark.parametrize("relative_root", [False, True])
def test_missing_target_created(tmp_path, monkeypatch, linked, relative_root):
    root = tmp_path / "project"
    root.mkdir()
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text("{}", encoding="utf-8")
    target = root / "real"
    target.mkdir()
    if linked:
        (root / "alias").symlink_to(target, target_is_directory=True)
    parent = "alias" if linked else "real"
    monkeypatch.chdir(tmp_path)
    argument_root = "project" if relative_root else str(root)
    assert llms.main(["--root", argument_root, "--out-dir", parent]) == ExitCode.OK
    assert (target / "llms.txt").is_file()


def test_explicit_outside_root(escaped, monkeypatch):
    root, outside = escaped
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text("{}", encoding="utf-8")
    assert llms.main(["--root", str(root), "--out-dir", str(outside)]) == ExitCode.OK
    assert (outside / "llms-full.txt").is_file()


@pytest.fixture
def own_backend(tmp_path, monkeypatch):
    """A project tree whose `backend` is imported from tmp_path, with the
    real one set aside and put back."""
    saved = {
        k: sys.modules.pop(k)
        for k in list(sys.modules)
        if k == "backend" or k.startswith("backend.")
    }
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    yield tmp_path
    for key in [k for k in sys.modules if k == "backend" or k.startswith("backend.")]:
        del sys.modules[key]
    sys.modules.update(saved)
    importlib.invalidate_caches()


def test_a_showcase_package_that_raises_its_own_name_is_a_failure_at_its_line(
    own_backend, capsys
):
    """The package exists and its __init__ raises a ModuleNotFoundError that
    names `backend.showcase`: the exception text matches an absent module, the
    import system says the module is there, so it is the project's failure and
    the line names the file and the line (KEEL-OPTIMPORT-1)."""
    package = own_backend / "backend" / "showcase"
    package.mkdir(parents=True)
    (own_backend / "backend" / "__init__.py").write_text("")
    (package / "__init__.py").write_text(
        "\n\nraise ModuleNotFoundError('gone', name='backend.showcase')\n"
    )
    tmp_path = own_backend
    rc = llms.main(["--root", str(tmp_path), "--out-dir", str(tmp_path / "site")])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "backend/showcase/__init__.py:3" in err and "skipped" not in err, err


def test_a_backend_module_shadowing_its_package_is_a_failure(own_backend, capsys):
    """backend.py beside the backend package: the package wins the import, the
    module is not absent, and a ModuleNotFoundError naming it is a failure."""
    (own_backend / "backend.py").write_text("")
    package = own_backend / "backend"
    package.mkdir()
    (package / "__init__.py").write_text(
        "\nraise ModuleNotFoundError('x', name='backend')\n"
    )
    tmp_path = own_backend
    rc = llms.main(["--root", str(tmp_path), "--out-dir", str(tmp_path / "site")])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "backend/__init__.py:2" in err and "skipped" not in err, err


def test_a_plain_backend_module_is_a_failure(own_backend, capsys):
    (own_backend / "backend.py").write_text("")
    out = own_backend / "site"
    rc = llms.main(["--root", str(own_backend), "--out-dir", str(out)])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "backend.showcase" in err and "skipped" not in err, err
    assert not out.exists()


def test_a_showcase_that_fails_to_import_is_a_failure_naming_its_file(
    tmp_path, monkeypatch, capsys
):
    """An ImportError raised inside the showcase domain is the project's own
    failure (KEEL-IMPORTSKIP-1), not a showcase the project left out; the line
    names the job's own file and line where nothing deeper raised it."""
    broken = types.ModuleType("backend.showcase")
    monkeypatch.setitem(sys.modules, "backend.showcase", broken)
    rc = llms.main(["--root", str(tmp_path), "--out-dir", str(tmp_path / "site")])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "load_showcase" in err and "skipped" not in err, err
    assert re.search(r"build_llms_txt\.py:\d+", err), err


def test_a_project_without_the_showcase_domain_skips_and_says_so(own_backend, capsys):
    package = own_backend / "backend"
    package.mkdir()
    (package / "__init__.py").write_text("")
    rc = llms.main(["--root", str(own_backend), "--out-dir", str(own_backend / "site")])
    assert rc is ExitCode.OK
    err = capsys.readouterr().err
    assert "skipped" in err and "backend.showcase" in err, err


def test_an_output_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path,
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", encoding="utf-8")
    kept = tmp_path / "kept.txt"
    kept.write_bytes(b"a file of the project that a link names")
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "llms.txt").symlink_to("../kept.txt")
    rc = llms.main(["--root", str(tmp_path), "--out-dir", "site"])
    assert kept.read_bytes() == b"a file of the project that a link names"
    assert rc == ExitCode.USAGE
