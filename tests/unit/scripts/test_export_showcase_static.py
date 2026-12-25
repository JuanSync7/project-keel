"""
title: Unit — the static export snapshots only the levels the project serves
kind: tests
layer: n/a
summary: scripts/jobs/export_showcase_static.py writes the showcase API and the agent front door to static files that make site-static publishes; a node outside config/project.json corpus.served_visibilities is absent from every file it writes, the configured list rather than a literal decides which nodes those are, and a refused level exits CONFIG with nothing written.
"""

import importlib
import json
import os
import re
import sys
import types
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import build_corpus as bc  # noqa: E402
import build_llms_txt as llms  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import export_showcase_static as export  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

_CODEWORD = "CODEWORD-ZEBRA"
_RULES = {"config": config_loader, "levels": corpus_level}


@pytest.mark.parametrize("job", [export, llms], ids=["static", "llms"])
@pytest.mark.parametrize(
    "visibility", ["internal", "confidential"], ids=["served", "hidden"]
)
@pytest.mark.parametrize(
    "field",
    [
        "nodes",
        "node_id",
        "title",
        "summary",
        "text_excerpt",
        "path",
        "parent",
        "tags",
        "children",
        "links",
    ],
)
@pytest.mark.parametrize("wrong", [5, [5], None], ids=["scalar", "member", "null"])
def test_whole_corpus_shape_refused_before_any_export_write(
    tmp_path, capsys, job, visibility, field, wrong
):
    if wrong is None and field in ("path", "parent"):
        pytest.skip("the corpus shape explicitly permits null here")
    _project(tmp_path)
    args = ["--root", str(tmp_path), "--out-dir", "site"]
    assert job.main(args) == ExitCode.OK
    out = tmp_path / "site"
    for path in out.rglob("*"):
        if path.is_file():
            path.write_bytes(b"previous export: " + path.name.encode())
    before = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    corpus_path = tmp_path / "wiki/corpus.json"
    corpus = json.loads(corpus_path.read_text("utf-8"))
    if field == "nodes":
        corpus[field] = wrong
    else:
        # Visibility filtering must not conceal a malformed later node.
        corpus["nodes"][-1][field] = wrong
        corpus["nodes"][-1]["visibility"] = visibility
    corpus_path.write_text(json.dumps(corpus), encoding="utf-8")
    capsys.readouterr()
    assert job.main(args) == ExitCode.CONFIG
    err = capsys.readouterr().err
    assert field in err and "corpus.json" in err
    if field != "nodes":
        assert "node %d" % (len(corpus["nodes"]) - 1) in err
    assert {
        p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()
    } == before


@pytest.mark.parametrize("job", [export, llms], ids=["static", "llms"])
@pytest.mark.parametrize("field", ["path", "parent"])
def test_nullable_node_fields_still_export(tmp_path, job, field):
    _project(tmp_path)
    corpus_path = tmp_path / "wiki/corpus.json"
    corpus = json.loads(corpus_path.read_text("utf-8"))
    for node in corpus["nodes"]:
        node[field] = None
    corpus_path.write_text(json.dumps(corpus), encoding="utf-8")
    assert job.main(["--root", str(tmp_path), "--out-dir", "site"]) == ExitCode.OK


@pytest.mark.parametrize("job", [export, llms], ids=["static", "llms"])
@pytest.mark.parametrize("target", [5, [5], None])
def test_link_target_shape_refused_before_export_write(tmp_path, capsys, job, target):
    _project(tmp_path)
    args = ["--root", str(tmp_path), "--out-dir", "site"]
    assert job.main(args) == ExitCode.OK
    out = tmp_path / "site"
    for path in out.rglob("*"):
        if path.is_file():
            path.write_bytes(b"previous export")
    before = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    corpus_path = tmp_path / "wiki/corpus.json"
    corpus = json.loads(corpus_path.read_text("utf-8"))
    corpus["nodes"][-1]["links"] = [{"to": target}]
    corpus_path.write_text(json.dumps(corpus), encoding="utf-8")
    capsys.readouterr()
    assert job.main(args) == ExitCode.CONFIG
    err = capsys.readouterr().err
    assert "links" in err and "to" in err
    assert "node %d" % (len(corpus["nodes"]) - 1) in err
    assert {
        p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()
    } == before


def _doc(doc_id: str, body: str, visibility: str | None = None) -> str:
    head = "---\ntitle: %s\nkind: doc\nsummary: About %s.\nid: %s\nowner: alice\n" % (
        doc_id,
        doc_id,
        doc_id,
    )
    if visibility is not None:
        head += "visibility: %s\n" % visibility
    return head + "---\n# %s\n\n## Zebra part\n\n%s\n" % (doc_id, body)


def _project(root: Path, served: list[str] | None = None) -> list[str]:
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


def test_export_routes_relative_document_links_and_keeps_unserved_targets(
    tmp_path: Path,
) -> None:
    from backend.showcase import load_showcase

    _project(tmp_path)
    body = "[peer](peer.md#part) [secret](secret/README.md) `[code](peer.md)`"
    (tmp_path / "docs/open.md").write_text(_doc("open", body), encoding="utf-8")
    (tmp_path / "docs/peer.md").write_text(_doc("peer", "target"), encoding="utf-8")
    (tmp_path / "wiki/corpus.json").write_text(
        json.dumps(bc.build_corpus(str(tmp_path))), encoding="utf-8"
    )
    args = ["--root", str(tmp_path), "--out-dir", "site", "--base-url", "/project"]
    assert export.main(args) == ExitCode.OK
    output = tmp_path / "site/api/wiki/nodes.json"
    first = output.read_bytes()
    markdown = json.loads(first)["open"]["markdown"]
    assert "[peer](/project/wiki?id=peer#part)" in markdown
    assert "[secret](secret/README.md)" in markdown
    assert "`[code](peer.md)`" in markdown
    sc = load_showcase(
        str(tmp_path), served_visibilities={"public", "internal"}, **_RULES
    )
    assert markdown == sc.markdown("open", base_url="/project")
    assert "[peer](/project/wiki?id=peer#part)" in (
        tmp_path / "site/llms-full.txt"
    ).read_text("utf-8")
    assert export.main(args) == ExitCode.OK
    assert output.read_bytes() == first


def _written(out):
    files = sorted(p for p in out.rglob("*") if p.is_file())
    assert files, "the export wrote nothing"
    return {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in files}


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list chmod 000 directories")
def test_unlistable_directory_preserves_every_export(tmp_path, capsys):
    _project(tmp_path)
    args = ["--root", str(tmp_path), "--out-dir", "site"]
    assert export.main(args) == ExitCode.OK
    out = tmp_path / "site"
    before = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    blocked = tmp_path / "docs"
    blocked.chmod(0)
    try:
        assert export.main(args) == ExitCode.CONFIG
    finally:
        blocked.chmod(0o700)
    assert {
        p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()
    } == before
    assert "docs" in capsys.readouterr().err


def test_no_file_the_export_writes_holds_a_confidential_node(tmp_path):
    hidden = _project(tmp_path)
    out = tmp_path / "site"
    assert export.main(["--root", str(tmp_path), "--out-dir", str(out)]) is ExitCode.OK
    written = _written(out)
    for rel, text in written.items():
        assert _CODEWORD not in text, rel
    nodes = json.loads(written["api/wiki/nodes.json"])
    assert "open" in nodes
    assert not set(hidden) & set(nodes)


def test_export_shares_one_reading_and_is_a_fixed_point(tmp_path, monkeypatch):
    from scripts import corpus_level

    _project(tmp_path)
    walks = []
    real = corpus_level.chain_walk

    def counted(*args, **kwargs):
        walks.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(corpus_level, "chain_walk", counted)
    args = ["--root", str(tmp_path), "--out-dir", "site"]
    assert export.main(args) is ExitCode.OK
    # Loading preflights the chain once; every rendered output shares one walk.
    assert len(walks) == 2
    before = _written(tmp_path / "site")
    assert export.main(args) is ExitCode.OK
    assert _written(tmp_path / "site") == before


def test_the_export_serves_the_configured_levels(tmp_path):
    """With `["public"]` configured, the internal doc is absent too."""
    _project(tmp_path, served=["public"])
    out = tmp_path / "site"
    assert export.main(["--root", str(tmp_path), "--out-dir", str(out)]) is ExitCode.OK
    assert json.loads(_written(out)["api/wiki/nodes.json"]) == {}


def test_a_refused_served_level_writes_nothing(tmp_path, capsys):
    _project(tmp_path, served=["unreadable-readme"])
    out = tmp_path / "site"
    assert (
        export.main(["--root", str(tmp_path), "--out-dir", str(out)]) is ExitCode.CONFIG
    )
    assert not out.exists()
    assert "corpus.served_visibilities" in capsys.readouterr().err


@pytest.mark.parametrize(
    "spelling", ["dotdot", "parent-link", "leaf-link", "late-leaf-link"]
)
def test_manifest_escape(tmp_path, spelling):
    root = tmp_path / "project"
    _project(root)
    outside = tmp_path / "outside"
    sentinel = outside / "astro/public/api/overview.json"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_bytes(b"external sentinel\n")
    frontend = "../outside"
    if spelling == "parent-link":
        (root / "frontend").symlink_to(outside, target_is_directory=True)
        frontend = "frontend"
    elif spelling in ("leaf-link", "late-leaf-link"):
        frontend = "frontend"
        api = root / "frontend/astro/public/api"
        api.mkdir(parents=True)
        leaf = (
            api / "overview.json"
            if spelling == "leaf-link"
            else api.parent / "llms-full.txt"
        )
        leaf.symlink_to(sentinel)
    config = root / "config/project.json"
    config.write_text(
        json.dumps({"layers": {"frontend": {"root": frontend, "stack": "astro"}}})
    )
    result = export.main(["--root", str(root)])
    assert sentinel.read_bytes() == b"external sentinel\n"
    assert result == ExitCode.CONFIG
    assert not (root / "frontend/astro/public/llms.txt").exists()


def test_explicit_out_outside_root_is_unchanged(tmp_path):
    root = tmp_path / "project"
    _project(root)
    outside = tmp_path / "outside"
    assert export.main(["--root", str(root), "--out-dir", str(outside)]) == ExitCode.OK
    assert "api/overview.json" in _written(outside)


def test_relative_out_escape(tmp_path):
    root = tmp_path / "project"
    _project(root)
    sentinel = tmp_path / "outside/api/overview.json"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_bytes(b"external sentinel\n")
    result = export.main(["--root", str(root), "--out-dir", "../outside"])
    assert sentinel.read_bytes() == b"external sentinel\n"
    assert result == ExitCode.USAGE


def test_relative_root_and_out_escape(tmp_path, monkeypatch):
    root = tmp_path / "project"
    _project(root)
    sentinel = tmp_path / "outside/api/overview.json"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_bytes(b"external sentinel\n")
    (root / "site").symlink_to(sentinel.parents[1], target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    result = export.main(["--root", "project", "--out-dir", "site"])
    assert sentinel.read_bytes() == b"external sentinel\n"
    assert result == ExitCode.USAGE


@pytest.mark.parametrize("linked", [False, True])
def test_missing_target_created(tmp_path, linked):
    _project(tmp_path)
    (tmp_path / "actual").mkdir()
    if linked:
        (tmp_path / "site").symlink_to("actual", target_is_directory=True)
    out = "site/nested"
    assert export.main(["--root", str(tmp_path), "--out-dir", out]) == ExitCode.OK
    assert "api/overview.json" in _written(tmp_path / out)


def test_export_uses_resolved_destinations(tmp_path, monkeypatch):
    _project(tmp_path)
    out = tmp_path / "site"
    out.mkdir()
    real, outside = out / "real", tmp_path / "outside"
    real.mkdir()
    outside.mkdir()
    link = out / "api"
    link.symlink_to(real, target_is_directory=True)
    sentinel = outside / "overview.json"
    sentinel.write_bytes(b"external sentinel")
    original = export.confined_entry

    def checked(boundary, path, **kwargs):
        result = original(boundary, path, **kwargs)
        if path.endswith("llms-full.txt"):
            link.unlink()
            link.symlink_to(outside, target_is_directory=True)
        return result

    monkeypatch.setattr(export, "confined_entry", checked)
    assert export.main(["--root", str(tmp_path), "--out-dir", str(out)]) == ExitCode.OK
    assert sentinel.read_bytes() == b"external sentinel"
    assert (real / "overview.json").is_file()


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
    rc = export.main(["--root", str(tmp_path), "--out-dir", str(tmp_path / "site")])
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
    rc = export.main(["--root", str(tmp_path), "--out-dir", str(tmp_path / "site")])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "backend/__init__.py:2" in err and "skipped" not in err, err


def test_a_plain_backend_module_is_a_failure(own_backend, capsys):
    (own_backend / "backend.py").write_text("")
    out = own_backend / "site"
    rc = export.main(["--root", str(own_backend), "--out-dir", str(out)])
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
    rc = export.main(["--root", str(tmp_path), "--out-dir", str(tmp_path / "site")])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "load_showcase" in err and "skipped" not in err, err
    assert re.search(r"export_showcase_static\.py:\d+", err), err


def test_a_project_without_the_showcase_domain_skips_and_says_so(own_backend, capsys):
    package = own_backend / "backend"
    package.mkdir()
    (package / "__init__.py").write_text("")
    rc = export.main(
        ["--root", str(own_backend), "--out-dir", str(own_backend / "site")]
    )
    assert rc is ExitCode.OK
    err = capsys.readouterr().err
    assert "skipped" in err and "backend.showcase" in err, err


@pytest.mark.parametrize("name", ["api/overview.json", "llms.txt"])
def test_a_write_that_fails_leaves_the_earlier_output_whole(
    tmp_path, monkeypatch, name
):
    _project(tmp_path)
    assert export.main(["--root", str(tmp_path), "--out-dir", "site"]) == ExitCode.OK
    earlier = tmp_path / "site" / name
    earlier.write_bytes(b"the earlier output\n")

    def full(_fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="No space left on device"):
        export.main(["--root", str(tmp_path), "--out-dir", "site"])
    assert earlier.read_bytes() == b"the earlier output\n"
    assert not list((tmp_path / "site").rglob(".*.tmp"))


def test_an_output_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path,
):
    _project(tmp_path)
    kept = tmp_path / "kept.json"
    kept.write_bytes(b"a file of the project that a link names")
    (tmp_path / "site" / "api").mkdir(parents=True)
    (tmp_path / "site" / "api" / "overview.json").symlink_to("../../kept.json")
    result = export.main(["--root", str(tmp_path), "--out-dir", "site"])
    assert kept.read_bytes() == b"a file of the project that a link names"
    assert result == ExitCode.USAGE


@pytest.mark.parametrize("payload", [None, b"{broken", b"[]", b"\xff"])
def test_unusable_corpus_preserves_existing_snapshot(tmp_path, capsys, payload):
    _project(tmp_path)
    corpus = tmp_path / "wiki/corpus.json"
    if payload is None:
        corpus.unlink()
    else:
        corpus.write_bytes(payload)
    out = tmp_path / "site"
    out.mkdir()
    sentinel = out / "llms.txt"
    sentinel.write_bytes(b"earlier snapshot")
    result = export.main(["--root", str(tmp_path), "--out-dir", "site"])
    assert result in (ExitCode.USAGE, ExitCode.CONFIG)
    assert "corpus" in capsys.readouterr().err
    assert list(out.iterdir()) == [sentinel]
    assert sentinel.read_bytes() == b"earlier snapshot"
