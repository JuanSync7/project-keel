"""
title: Unit — backend.showcase
kind: tests
layer: backend
summary: Tests the code behind the showcase site through its public functions, with an in-memory corpus. Two tests read real documents: the checks and the features it shows must match their catalogues.
"""

import ast
import json
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import Any
from urllib.parse import urljoin

import pytest
from scripts import config_loader, corpus_level
from scripts.child_env import build_child_env

from backend.showcase import CHECKS, FEATURES, Showcase, to_jsonable
from backend.util import JSON_MAX_DEPTH

_Trace = Callable[[FrameType, str, object], "_Trace | None"]
_ROOT = Path(__file__).resolve().parents[3]
# The modules every caller passes in; their attributes are read at each call, so
# a test that patches one patches the showcase.
_RULES = {"config": config_loader, "levels": corpus_level}


def test_the_showcase_imports_with_only_src_on_the_path(tmp_path):
    """What an installed project has: src/ is packaged and scripts/ is not."""
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import backend.showcase; "
        "print(backend.showcase.__file__)"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code, str(_ROOT / "src")],
        cwd=tmp_path,
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert Path(done.stdout.strip()).is_relative_to(_ROOT / "src"), done.stdout


@pytest.mark.parametrize("given", [(), ("config",), ("levels",)])
def test_a_call_without_the_rules_is_told_what_to_pass(tmp_path, given):
    from backend.showcase import load_showcase

    rules = {name: _RULES[name] for name in given}
    for call in (
        lambda: load_showcase(str(tmp_path), served_visibilities=_SERVED, **rules),
        lambda: Showcase(
            name="x", project={}, corpus={}, served_visibilities=_SERVED, **rules
        ),
    ):
        with pytest.raises(TypeError) as caught:
            call()
        assert "config=config_loader and levels=corpus_level" in str(caught.value)


def test_loaded_model_keeps_a_walk_refusal_across_nodes_and_readings(
    tmp_path, monkeypatch, caplog
):
    from scripts import corpus_level

    from backend.showcase import load_showcase

    (tmp_path / "wiki").mkdir()
    (tmp_path / "docs").mkdir()
    for rel in ("README.md", "docs/guide.md"):
        (tmp_path / rel).write_text("---\nvisibility: internal\n---\nbody\n", "utf-8")
    (tmp_path / "wiki/corpus.json").write_text(json.dumps(_corpus()), "utf-8")
    model = load_showcase(str(tmp_path), served_visibilities=_SERVED, **_RULES)
    calls = []

    def refused(root, leave_out):
        calls.append(root)
        raise corpus_level.ChainWalkRefused("blocked")

    with monkeypatch.context() as patch:
        patch.setattr(corpus_level, "chain_walk", refused)
        with model.reading():
            assert model.node("readme") is None
            assert model.node("guide") is None
        assert model.node("guide") is None
        assert model.node("readme") is None
    assert calls == [str(tmp_path)]
    assert sum("visibility chain" in record.message for record in caplog.records) == 1
    assert "blocked" in caplog.text
    assert model.node("readme") is None
    fresh = load_showcase(str(tmp_path), served_visibilities=_SERVED, **_RULES)
    assert fresh.node("readme") is not None


@pytest.mark.parametrize("fence", ["```python", "~~~~python", "   ```python"])
def test_section_keeps_headings_inside_fences(tmp_path, fence):
    body = (
        "# Setup\n\n"
        + fence
        + "\n# comment\nprint(1)\n"
        + fence.strip().rstrip("python")
        + "\n\nafter\n# Next\nother"
    )
    (tmp_path / "README.md").write_text(
        "---\nvisibility: internal\n---\n" + body, "utf-8"
    )
    corpus = _corpus()
    corpus["nodes"][1]["lineno"] = 1
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme#setup") == body.split("\n# Next")[0]


@pytest.mark.parametrize(
    "first, following",
    [
        ("## Setup", "  ## Next"),
        ("## Setup", "   # Next"),
        ("## Setup", "Next\n======"),
        ("## Setup", "Next\n---"),
        ("Setup\n======", "# Next"),
        ("Setup\n---", "Next\n======"),
        ("## Setup", "\nfoo\nbar\n==="),
        ("## Setup", "\nfoo\nbar\n---"),
        ("## Setup", "[ref]: target.md trailing\n---"),
        ("## Setup", "foo\\|bar\n|-|-|\n---"),
        ("## Setup", "-item\n---"),
    ],
)
def test_section_ends_at_normalized_markdown_headings(
    tmp_path: Path, first: str, following: str
) -> None:
    wanted = first + "\ntext"
    (tmp_path / "README.md").write_text(
        "---\nvisibility: internal\n---\n" + wanted + "\n\n" + following + "\nother",
        encoding="utf-8",
    )
    corpus = _corpus()
    corpus["nodes"][1]["lineno"] = 1
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme#setup") == wanted


@pytest.mark.parametrize(
    "content",
    [
        "|a|\n|-|\n|b|\n---",
        "- item\n---",
        "> quoted\n---",
        "```\ncode\n```\n---",
        "    code\n---",
        "<div>\nhtml\n</div>\n\n---",
        "[ref]: target.md\n---",
        "- item\n  ## Nested\n  text",
        "- item\n  Nested\n  ===",
        "> ## Nested\n> text",
        "\ntext\n==== extra",
        "\ntext\n-- --",
        "\ntext\n    ===",
        "\ntext\n=-=",
    ],
)
def test_section_keeps_nonheading_blocks(tmp_path: Path, content: str) -> None:
    body = "## Setup\n" + content + "\nmore"
    (tmp_path / "README.md").write_text(
        "---\nvisibility: internal\n---\n" + body, encoding="utf-8"
    )
    corpus = _corpus()
    corpus["nodes"][1]["lineno"] = 1
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme#setup") == body


@pytest.mark.parametrize("definition", ["[r]: /u", "[r]:\n/u"])
def test_section_starts_after_complete_reference_definitions(
    tmp_path: Path, definition: str
) -> None:
    wanted = "## Setup\ntext\n\n" + definition
    (tmp_path / "README.md").write_text(
        "---\nvisibility: internal\n---\n" + wanted + "\nSecond\n===\nother",
        encoding="utf-8",
    )
    corpus = _corpus()
    corpus["nodes"][1]["lineno"] = 1
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme#setup") == wanted


@pytest.mark.parametrize("separator", ["\f", "\u2028"])
def test_section_preserves_non_newline_separators(tmp_path, separator):
    body = "# Setup\ntext" + separator + "# still text\nend\n# Next\nother"
    (tmp_path / "README.md").write_text(
        "---\nvisibility: internal\n---\n" + body, "utf-8"
    )
    corpus = _corpus()
    corpus["nodes"][1]["lineno"] = 1
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme#setup") == body.split("\n# Next")[0]


@pytest.mark.parametrize("definition", ["def", "async def"])
@pytest.mark.parametrize("documented", [True, False])
def test_symbol_uses_last_definition_docstring(tmp_path, definition, documented):
    text = '"""visibility: internal"""\nfrom typing import overload\n'
    for doc in ("first stub", "second stub", "implementation"):
        text += "@overload\n" if doc != "implementation" else ""
        text += definition + " run(value):\n"
        if doc != "implementation" or documented:
            text += '    """' + doc + '"""\n'
        text += "    ...\n"
    (tmp_path / "sample.py").write_text(text, "utf-8")
    corpus = {
        "leave_out": [],
        "nodes": [
            {
                "node_id": "run",
                "kind": "symbol",
                "path": "sample.py",
                "anchor": "run",
                "visibility": "internal",
            }
        ],
    }
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("run") == ("implementation" if documented else "second stub")


@pytest.mark.parametrize("fields", [{}, {"title": None}])
def test_a_symbol_with_no_name_shows_no_docstring(tmp_path, fields):
    """The module's own docstring is another node's."""
    (tmp_path / "m.py").write_text('"""\nvisibility: internal\n"""\n', "utf-8")
    node = {"node_id": "s", "kind": "symbol", "path": "m.py", "visibility": "internal"}
    model = Showcase(
        name="sample",
        project={},
        corpus={"leave_out": [], "nodes": [{**node, **fields}]},
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("s") == ""


def test_one_reading_works_a_file_out_once_for_all_its_nodes(tmp_path):
    """The export asks for every section of a document and every symbol of a
    module inside one reading: a scan or a parse for each one made its cost grow
    with the square of the file."""
    front = "---\nvisibility: internal\n---\n"
    parts = ["## part %d\n\nbody %d\n" % (n, n) for n in range(5)]
    (tmp_path / "README.md").write_text(front + "".join(parts), "utf-8")
    (tmp_path / "m.py").write_text(
        '"""\ntitle: m\nsummary: s\nvisibility: internal\n"""\n'
        + "".join('def f%d():\n    """doc %d"""\n' % (n, n) for n in range(5)),
        "utf-8",
    )
    sections = {
        "README.md#%d" % n: ("section", "README.md", 1 + 3 * n) for n in range(5)
    }
    symbols = {"f%d" % n: ("symbol", "m.py", 0) for n in range(5)}
    model = Showcase(
        name="sample",
        project={},
        corpus={
            "leave_out": [],
            "nodes": [
                {
                    "node_id": node,
                    "kind": kind,
                    "path": path,
                    "anchor": node,
                    "lineno": line,
                    "visibility": "internal",
                }
                for node, (kind, path, line) in {**sections, **symbols}.items()
            ],
        },
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    worked: list[str] = []
    indexed: list[int] = []

    def count(frame: FrameType, event: str, _arg: object) -> None:
        if event == "call":
            if frame.f_code.co_name == "_index":
                indexed.append(len(frame.f_locals["corpus"]["nodes"]))
            code = frame.f_code
            if code.co_name == "parse" and code.co_filename == ast.__file__:
                worked.append("parse")
            if frame.f_locals.get("heading_levels") is not None:
                worked.append("scan")

    with model.reading():
        # Judging m.py parses it too, for the level its header states.
        assert model.markdown("f0") == "doc 0"
        previous = sys.getprofile()
        sys.setprofile(count)
        try:
            texts = [model.markdown(node) for node in [*sections, *symbols]]
            assert all(model.node(node) for node in sections)
        finally:
            sys.setprofile(previous)
    assert texts == [part.strip() for part in parts] + ["doc %d" % n for n in range(5)]
    assert worked == ["scan"]
    # A node with no neighbour is looked up among itself, not the whole corpus.
    assert indexed == [1] * len(sections)


@pytest.mark.parametrize("accessor", ["features", "principles", "llms_index"])
def test_curated_accessor_walks_once(tmp_path, monkeypatch, accessor):
    from scripts import corpus_level

    (tmp_path / "README.md").write_text("---\nvisibility: internal\n---\nbody", "utf-8")
    from backend.showcase import PRINCIPLES

    entries = FEATURES if accessor == "features" else PRINCIPLES
    ids = {link.href for entry in entries for link in entry.links}
    corpus = {
        "leave_out": [],
        "nodes": [
            {
                "node_id": nid,
                "kind": "doc",
                "path": "README.md",
                "visibility": "internal",
            }
            for nid in ids
        ],
    }
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    walks = []
    real = corpus_level.chain_walk

    def counted(*args, **kwargs):
        walks.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(corpus_level, "chain_walk", counted)
    assert getattr(model, accessor)()
    assert len(walks) == 1


@pytest.mark.parametrize("path", [5, True, [], {}])
def test_load_refuses_malformed_node_path_before_serving(tmp_path, path):
    from scripts import config_loader

    from backend.showcase import load_showcase

    (tmp_path / "wiki").mkdir()
    corpus = _corpus()
    corpus["nodes"][0]["path"] = path
    (tmp_path / "wiki/corpus.json").write_text(json.dumps(corpus), encoding="utf-8")
    with pytest.raises(config_loader.ConfigUnreadable, match=r"corpus.json.*path"):
        load_showcase(str(tmp_path), served_visibilities=_SERVED, **_RULES)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can list chmod 000 directories")
def test_load_refuses_unlistable_directory(tmp_path):
    from scripts import config_loader

    from backend.showcase import load_showcase

    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki/corpus.json").write_text(json.dumps(_corpus()), encoding="utf-8")
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    blocked.chmod(0)
    try:
        with pytest.raises(config_loader.ConfigUnreadable, match="blocked"):
            load_showcase(str(tmp_path), served_visibilities=_SERVED, **_RULES)
    finally:
        blocked.chmod(0o700)


def test_showcase_decode_refusal_names_file_and_repair(tmp_path):
    from scripts import config_loader

    from backend.showcase import load_showcase

    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / "corpus.json").write_text(
        "[" * (JSON_MAX_DEPTH + 1) + "0" + "]" * (JSON_MAX_DEPTH + 1),
        encoding="utf-8",
    )
    with pytest.raises(config_loader.ConfigUnreadable, match=r"corpus.json.*rebuild"):
        load_showcase(str(tmp_path), served_visibilities={"internal"}, **_RULES)


pytestmark = pytest.mark.unit

# config/project.json `corpus.served_visibilities` as keel ships it.
_SERVED = frozenset({"public", "internal"})


def _corpus() -> dict[str, Any]:
    """A tiny in-memory corpus: one doc with two sections + one module/symbol."""
    return {
        "schema_version": 1,
        "leave_out": [],
        "nodes": [
            {
                "node_id": "readme",
                "kind": "doc",
                "title": "Readme",
                "path": "README.md",
                "summary": "the root readme",
                "text_excerpt": "body",
                "owner": "alice",
                "tags": ["template", "axi"],
                "anchor": None,
                "lineno": None,
                "parent": None,
                "children": ["readme#setup"],
                "links": [{"to": "guide"}],
                "visibility": "internal",
            },
            {
                "node_id": "readme#setup",
                "kind": "section",
                "title": "Setup",
                "path": "README.md",
                "summary": "how to set up",
                "text_excerpt": "",
                "owner": "alice",
                "tags": ["setup"],
                "anchor": "setup",
                "lineno": 5,
                "parent": "readme",
                "children": [],
                "links": [],
                "visibility": "internal",
            },
            {
                "node_id": "guide",
                "kind": "doc",
                "title": "Guide",
                "path": "docs/guide.md",
                "summary": "a guide about AXI",
                "text_excerpt": "",
                "owner": "",
                "tags": ["axi", "guide"],
                "anchor": None,
                "lineno": None,
                "parent": None,
                "children": [],
                "links": [{"to": "readme"}],
                "visibility": "public",
            },
            {
                "node_id": "mod-py",
                "kind": "module",
                "title": "mod.py",
                "path": "src/mod.py",
                "summary": "a module",
                "text_excerpt": "",
                "owner": "bob",
                "owner_source": "default",
                "tags": ["mod"],
                "anchor": None,
                "lineno": 1,
                "parent": None,
                "children": ["mod-py::fn"],
                "links": [],
                "visibility": "internal",
            },
            {
                "node_id": "mod-py::fn",
                "kind": "symbol",
                "title": "fn",
                "path": "src/mod.py",
                "summary": "a function",
                "text_excerpt": "",
                "owner": "bob",
                "tags": ["fn"],
                "anchor": "fn",
                "lineno": 3,
                "parent": "mod-py",
                "children": [],
                "links": [],
                "visibility": "internal",
            },
        ],
    }


def _project():
    return {
        "name": "demoproj",
        "layers": {
            "frontend": {
                "language": "typescript",
                "root": "src/frontend",
                "stack": "astro",
                "available": ["react-vite", "astro"],
            },
            "backend": {"language": "python", "path": "src/backend"},
        },
        "transports": {
            "enabled": ["rest"],
            "available": {"rest": "api/rest_fastapi", "mcp": "mcp"},
        },
    }


def _sc(present=frozenset()):
    return Showcase(
        name="demoproj",
        project=_project(),
        corpus=_corpus(),
        present_scripts=present,
        served_visibilities=_SERVED,
        **_RULES,
    )


def test_overview_counts_and_layers():
    ov = _sc().overview()
    assert ov.name == "demoproj"
    assert ov.stats.docs == 2 and ov.stats.sections == 1
    assert ov.stats.modules == 1 and ov.stats.symbols == 1
    assert ov.stats.directories == 2  # README.md -> ".", docs/guide.md -> "docs"
    assert ov.stats.checks >= 5
    names = {layer.name for layer in ov.layers}
    assert names == {"frontend", "backend"}
    rest = next(t for t in ov.transports if t.name == "rest")
    assert rest.enabled and rest.directory == "api/rest_fastapi"
    assert next(t for t in ov.transports if t.name == "mcp").enabled is False


def test_checks_mirror_the_catalogue_row_for_row():
    """The showcase's Checks page and docs/guides/deterministic-checks.md must
    describe one gate. check_R holds the catalogue to the Makefile; this holds
    the mirror to the catalogue, with the same table reader, so a row added to
    either without the other fails here rather than shipping two truths."""
    import sys as _sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    _sys.path.insert(0, str(root / "scripts"))
    import check_structure as cs  # noqa: PLC0415 — the reader is the gate's own

    catalogue = root / "docs" / "guides" / "deterministic-checks.md"
    header, rows = cs._pipe_table(
        catalogue.read_text(encoding="utf-8"), ("Script", "Gate?")
    )
    col = header.index("script")
    scripts = [cs._BACKTICKED.search(row[col]) for row in rows]
    assert all(scripts), "a catalogue row names no script: %s" % rows
    catalogued = {script.group(1).split()[0] for script in scripts}
    assert {c.script for c in CHECKS} == catalogued


# The feature catalogue's pillar table: the columns it carries, read by the
# gate's own table reader, and the cell a row key opens.
_PILLAR_COLUMNS = ("Pillar slug", "Title", "Rows")


def _pillar_findings(text, features, table):
    """Each FEATURES entry is one pillar row with its slug and title, every
    pillar row is a FEATURES entry, and each key its Rows cell names opens a
    row of the catalogue."""
    import check_structure as cs  # noqa: PLC0415 -- the reader is the gate's own

    header, rows = table
    at = [header.index(c.lower()) for c in _PILLAR_COLUMNS]
    pillars = {}
    findings = []
    for raw in rows:
        cells = [raw[i] if i < len(raw) else "" for i in at]
        slug = cs._BACKTICKED.search(cells[0])
        if slug is None:
            findings.append("a pillar row names no slug: %r" % cells[0])
            continue
        pillars[slug.group(1)] = cells
    curated = {f.slug: f for f in features}
    for slug in sorted(set(curated) | set(pillars)):
        if slug not in pillars:
            findings.append("FEATURES `%s` has no pillar row" % slug)
            continue
        if slug not in curated:
            findings.append("pillar `%s` is no FEATURES entry" % slug)
            continue
        if pillars[slug][1] != curated[slug].title:
            findings.append(
                "pillar `%s` is titled %r; FEATURES says %r"
                % (slug, pillars[slug][1], curated[slug].title)
            )
        keys = cs._BACKTICKED.findall(pillars[slug][2])
        if not keys:
            findings.append("pillar `%s` names no catalogue row" % slug)
        findings.extend(
            "pillar `%s` names `%s`, which opens no row" % (slug, key)
            for key in keys
            if not re.search(r"^\|\s*`%s`" % re.escape(key), text, re.MULTILINE)
        )
    return findings


def test_features_mirror_the_catalogue_pillars():
    """The showcase home page's feature cards and the feature catalogue must
    describe one product: each card is a pillar row with its title, and each
    pillar names the catalogue rows that deliver it. A pillar dropped from
    either side is one finding."""
    import json
    import sys as _sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    _sys.path.insert(0, str(root / "scripts"))
    import check_structure as cs  # noqa: PLC0415 -- the reader is the gate's own

    manifest = json.loads(
        (root / "config" / "project.json").read_text(encoding="utf-8")
    )
    rel = manifest["doc_drift"]["features_reference"]
    text = (root / rel).read_text(encoding="utf-8")
    table = cs._pipe_table(text, _PILLAR_COLUMNS)
    assert table is not None, "%s holds no pillar table" % rel
    assert FEATURES, "FEATURES is empty -- zero items"
    findings = _pillar_findings(text, FEATURES, table)
    assert not findings, "\n".join(findings)
    header, rows = table
    assert len(_pillar_findings(text, FEATURES, (header, rows[1:]))) == 1
    assert len(_pillar_findings(text, FEATURES[1:], table)) == 1


def test_checks_present_flag_reflects_disk():
    present = frozenset({"scripts/check_structure.py"})
    checks = {c.slug: c for c in _sc(present).checks()}
    assert checks["structure"].present is True
    assert checks["corpus"].present is False
    assert checks["structure"].gate == "error"


def test_features_are_nonempty_and_curated():
    feats = _sc().features()
    assert any(f.slug == "deterministic-checks" for f in feats)
    assert all(f.title and f.summary for f in feats)


def _linked_sc():
    """A Showcase whose corpus holds a public doc for every id the curated
    features and principles link to, so each link has a node to point at."""
    from backend.showcase import FEATURES, PRINCIPLES

    hrefs = sorted({ln.href for f in (*FEATURES, *PRINCIPLES) for ln in f.links})
    nodes = [
        {
            "node_id": h,
            "kind": "doc",
            "title": h,
            "path": "docs/%s.md" % i,
            "summary": "",
            "visibility": "public",
            "children": [],
            "links": [],
            "parent": None,
        }
        for i, h in enumerate(hrefs)
    ]
    return Showcase(
        name="demoproj",
        project=_project(),
        corpus={"schema_version": 1, "nodes": nodes},
        served_visibilities=_SERVED,
        **_RULES,
    )


def test_principles_cover_the_agent_rules_gap_and_link_out():
    principles = _linked_sc().principles()
    slugs = [p.slug for p in principles]
    # The biggest documented gap — the AGENTS.md/CLAUDE.md mechanism — is covered.
    assert "agent-rules" in slugs
    # Every principle is well-formed and points at its source section to read.
    assert all(p.title and p.essence and p.detail and p.links for p in principles)
    # Slugs are unique (stable anchors the conventions page renders).
    assert len(set(slugs)) == len(slugs)


def test_edge_adapters_feature_links_to_the_new_capabilities():
    """The MCP/model/scheduled additions are surfaced as a curated feature that
    points at their corpus docs (link integrity is asserted live in integration)."""
    feats = {f.slug: f for f in _linked_sc().features()}
    assert "edge-adapters" in feats
    hrefs = {ln.href for ln in feats["edge-adapters"].links}
    assert {"mcp-readme", "models-readme"} <= hrefs


def test_coding_practices_feature_links_to_the_guide():
    """The coding-practices work is surfaced as a curated feature pointing at its
    guide (link integrity is asserted live against the corpus in e2e)."""
    feats = {f.slug: f for f in _linked_sc().features()}
    assert "coding-practices" in feats
    hrefs = {ln.href for ln in feats["coding-practices"].links}
    assert "docs-guides-coding-practices" in hrefs


def _project_with_models():
    p = _project()
    p["models"] = {
        "default": "claude-code-headless",
        "available": {
            "claude-code-headless": "models",
            "openai-compatible": "models",
            "fake": "models",
        },
    }
    return p


def test_model_adapters_projected_from_the_manifest():
    sc = Showcase(
        name="demoproj",
        project=_project_with_models(),
        corpus=_corpus(),
        present_scripts=frozenset(),
        served_visibilities=_SERVED,
        **_RULES,
    )
    adapters = sc.model_adapters()
    names = [m.name for m in adapters]
    assert names == sorted(names)  # stable order
    assert set(names) == {"claude-code-headless", "openai-compatible", "fake"}
    assert [m.name for m in adapters if m.default] == ["claude-code-headless"]
    assert all(m.directory == "models" for m in adapters)


def test_model_adapters_absent_block_is_graceful_empty():
    # An older manifest with no 'models' block stays valid — empty, not an error.
    assert _sc().model_adapters() == ()


def _practices():
    """A minimal practices registry matching config/practices.json's shape."""
    return {
        "schema_version": 1,
        "practices": [
            {
                "id": "narrow-optional",
                "row": 7,
                "scope": "universal",
                "tier": "gate",
                "status": "on",
                "title": "No implicit Optional",
                "mechanism": "mypy no_implicit_optional",
            },
            {
                "id": "precise-container-types",
                "row": 2,
                "scope": "universal",
                "tier": "gate",
                "status": "on",
                "title": "Declare element types",
                "mechanism": "mypy disallow_any_generics",
            },
            {
                "id": "shape-typed-tensors",
                "row": 1,
                "scope": "domain",
                "tier": "gate",
                "status": "deferred:slice-4",
                "title": "Shape-typed tensors",
                "mechanism": "check_L",
            },
        ],
    }


def test_practice_items_projected_and_sorted_by_row():
    sc = Showcase(
        name="demoproj",
        project=_project(),
        corpus=_corpus(),
        practices=_practices(),
        present_scripts=frozenset(),
        served_visibilities=_SERVED,
        **_RULES,
    )
    items = sc.practice_items()
    assert [p.id for p in items] == [
        "shape-typed-tensors",
        "precise-container-types",
        "narrow-optional",
    ]  # by row
    assert [p.row for p in items] == [1, 2, 7]
    assert {p.tier for p in items} == {"gate"}
    assert {p.scope for p in items} == {"universal", "domain"}  # both scopes surfaced


def test_practice_items_absent_registry_is_graceful_empty():
    # An older repo with no practices.json stays valid — empty, not an error.
    assert _sc().practice_items() == ()


def _with_practice(practice):
    return Showcase(
        name="test",
        project={},
        corpus={},
        practices={"practices": [practice]},
        served_visibilities=_SERVED,
        **_RULES,
    )


@pytest.mark.parametrize(
    "row",
    [None, [], {}, True, False, 1.5, 1.0, "2", "private@invalid", "9" * 5000],
    ids=[
        "null",
        "list",
        "object",
        "true",
        "false",
        "float",
        "whole-float",
        "numeric-text",
        "text",
        "long-text",
    ],
)
def test_practice_row_refuses_non_integer_without_echo(row, capsys):
    from scripts import config_loader

    with pytest.raises(config_loader.ConfigUnreadable) as caught:
        _with_practice({"row": row}).practice_items()
    assert caught.value.path == "config/practices.json"
    assert caught.value.lines == [
        "config/practices.json: invalid practice row; repair it with an integer"
    ]
    assert "private@invalid" not in str(caught.value)
    assert "private@invalid" not in capsys.readouterr().err


@pytest.mark.parametrize("row", [0, -1, 7, 9999])
def test_practice_row_keeps_integers(row):
    assert _with_practice({"row": row}).practice_items()[0].row == row


def test_practice_row_missing_takes_row_9999():
    sc = Showcase(
        name="test",
        project={},
        corpus={},
        practices={"practices": [{"id": "unnumbered"}, {"id": "last", "row": 9998}]},
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert [p.id for p in sc.practice_items()] == ["last", "unnumbered"]


def _project_with_profiles():
    p = _project()
    p["practices"] = {"profiles": {"cuda": True, "ai": False, "langgraph": False}}
    return p


def _profiles_registry():
    return {
        "schema_version": 1,
        "profiles": {
            "_comment": "definitions only; enable flags live in project.json",
            "ai": {"tags": ["ai", "llm"], "activates": ["dependency-injection"]},
            "cuda": {"tags": ["cuda", "gpu"], "activates": ["shape-typed-tensors"]},
            "langgraph": {"tags": ["langgraph"], "activates": ["typed-graph-state"]},
        },
    }


def test_domain_profiles_join_definitions_with_enable_flags():
    sc = Showcase(
        name="demoproj",
        project=_project_with_profiles(),
        corpus=_corpus(),
        practices=_profiles_registry(),
        present_scripts=frozenset(),
        served_visibilities=_SERVED,
        **_RULES,
    )
    profs = sc.domain_profiles()
    assert [p.name for p in profs] == [
        "ai",
        "cuda",
        "langgraph",
    ]  # sorted, _comment skipped
    by = {p.name: p for p in profs}
    assert by["cuda"].enabled is True  # from project.json
    assert by["ai"].enabled is False and by["langgraph"].enabled is False
    assert by["cuda"].tags == ("cuda", "gpu")  # from practices.json
    assert by["cuda"].activates == ("shape-typed-tensors",)


def test_domain_profiles_absent_registry_is_graceful_empty():
    # No practices registry (and no practices.profiles block) -> empty, not error.
    assert _sc().domain_profiles() == ()


def test_doc_tree_groups_by_top_dir():
    groups = {g.directory: g for g in _sc().doc_tree()}
    assert set(groups) == {".", "docs"}
    assert groups["."].docs[0].node_id == "readme"


def test_node_resolves_neighbours():
    detail = _sc().node("readme")
    assert detail is not None
    assert detail.parent is None
    assert [c.node_id for c in detail.children] == ["readme#setup"]
    assert [r.node_id for r in detail.related] == ["guide"]  # link resolved
    assert _sc().node("missing") is None


def test_node_carries_how_its_owner_was_resolved():
    """The wiki page marks a default owner as a placeholder, so the detail
    carries owner_source; a corpus node without one reads as unknown (None),
    never as `none`, the claim that nothing owns it."""
    assert _sc().node("mod-py").owner_source == "default"
    assert _sc().node("guide").owner_source is None


def test_search_and_the_corpus_read_words_of_any_script(monkeypatch):
    """tests/unit/scripts/test_query_corpus.py reads the same text."""
    # build_corpus imports its siblings by bare name, as a script does.
    monkeypatch.syspath_prepend(str(_ROOT / "scripts" / "jobs"))
    from scripts.jobs import build_corpus

    shown = "résumé Документация दस्तावेज़ snake_case a1b 2nd"
    words = ["résumé", "документация", "दस्तावेज़", "snake_case", "a1b", "nd"]
    assert build_corpus._keywords(shown) == words[:-1]
    corpus = _corpus()
    corpus["nodes"] = [dict(corpus["nodes"][0], tags=[], title="", summary=shown)]
    showcase = Showcase(
        name="demoproj",
        project=_project(),
        corpus=corpus,
        served_visibilities=_SERVED,
        **_RULES,
    )
    # A part of a word finds nothing, so each word was read whole.
    parts = ["sum", "sumé", "окумент", "दस", "case", "md"]
    found = [q for q in words + parts if showcase.search(q)]
    assert found == words


_SEARCH = json.loads((_ROOT / "tests/fixtures/showcase-search.json").read_text("utf-8"))


@pytest.mark.parametrize("case", _SEARCH["cases"], ids=lambda c: c["query"][:20])
def test_search_agrees_with_the_static_sites(case):
    """The static site ranks in the browser: src/frontend/astro/src/lib/search.ts
    must give these same hits, which its own test reads from the same file."""
    nodes = [{**node, "visibility": "internal"} for node in _SEARCH["nodes"]]
    showcase = Showcase(
        name="demoproj",
        project=_project(),
        corpus={"nodes": nodes},
        served_visibilities=_SERVED,
        **_RULES,
    )
    hits = showcase.search(case["query"], case["limit"])
    assert [[h.node.node_id, h.score] for h in hits] == case["hits"]


def test_search_ranks_by_overlap():
    hits = _sc().search("AXI", limit=5)
    ids = [h.node.node_id for h in hits]
    assert "guide" in ids and "readme" in ids
    assert all(h.score > 0 for h in hits)
    assert _sc().search("") == ()


def test_llms_index_follows_the_convention():
    txt = _sc().llms_index("https://example.test")
    lines = txt.splitlines()
    assert lines[0].startswith("# ")  # single H1
    assert any(ln.startswith("> ") for ln in lines)  # blockquote summary
    assert "## Root" in txt and "## docs" in txt  # per-directory sections
    # link list items point at the wiki with the node id
    assert "- [Readme](https://example.test/wiki?id=readme): the root readme" in txt
    assert "## Optional" in txt
    assert "/llms-full.txt" in txt and "/api/wiki/tree" in txt
    # relative base by default
    assert "(/wiki?id=readme)" in _sc().llms_index()


def test_to_jsonable_roundtrips_overview():
    payload = to_jsonable(_sc().overview())
    assert isinstance(payload, dict)
    assert payload["stats"]["docs"] == 2
    assert isinstance(payload["layers"], list)
    import json

    json.dumps(payload)  # must be JSON-serialisable


# ---- visibility: a node outside the served levels is absent, not redacted ----
_CODEWORD = "CODEWORD-ZEBRA"


def _hidden_corpus():
    """_corpus() plus a confidential doc with a section, a restricted module, a
    node at the corpus's unreadable-readme marker and one with no level; the
    readme names the confidential doc as a child and a link."""
    corpus = _corpus()
    readme = corpus["nodes"][0]
    readme["children"] = ["readme#setup", "secret"]
    readme["links"] = [{"to": "guide"}, {"to": "secret"}]

    def node(node_id, kind, path, visibility, **extra):
        out = {
            "node_id": node_id,
            "kind": kind,
            "title": "Zebra %s" % node_id,
            "path": path,
            "summary": "zebra %s" % _CODEWORD,
            "text_excerpt": _CODEWORD,
            "owner": "carol",
            "tags": ["zebra", "axi"],
            "anchor": None,
            "lineno": None,
            "parent": None,
            "children": [],
            "links": [{"to": "guide"}],
            "visibility": visibility,
        }
        out.update(extra)
        return out

    corpus["nodes"] += [
        node(
            "secret",
            "doc",
            "docs/secret/README.md",
            "confidential",
            parent="readme",
            children=["secret#plan"],
        ),
        node(
            "secret#plan",
            "section",
            "docs/secret/README.md",
            "confidential",
            parent="secret",
            anchor="plan",
            lineno=3,
        ),
        node("vault-py", "module", "src/vault.py", "restricted"),
        node("broken", "doc", "hidden/README.md", "unreadable-readme"),
        node("unstated", "doc", "old/README.md", None),
    ]
    del corpus["nodes"][-1]["visibility"]
    return corpus


_HIDDEN = ("secret", "secret#plan", "vault-py", "broken", "unstated")


def _hidden_sc(tmp_path, served=_SERVED):
    (tmp_path / "docs" / "secret").mkdir(parents=True)
    (tmp_path / "docs" / "secret" / "README.md").write_text(
        "---\nvisibility: confidential\n---\n# Secret\n\n## Plan\n%s\n" % _CODEWORD,
        "utf-8",
    )
    # Each served file states its level on disk too, as a body read from disk
    # is served only on the strictest of the corpus's level and the file's now.
    (tmp_path / "README.md").write_text(
        "---\ntitle: Readme\n---\n# Readme\nbody\n", "utf-8"
    )
    (tmp_path / "docs" / "guide.md").write_text(
        "---\ntitle: Guide\nvisibility: public\n---\n# Guide\n", "utf-8"
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "mod.py").write_text('"""\ntitle: Mod\n"""\n', "utf-8")
    return Showcase(
        name="demoproj",
        project=_project(),
        corpus=_hidden_corpus(),
        present_scripts=frozenset(),
        root=str(tmp_path),
        served_visibilities=served,
        **_RULES,
    )


@pytest.mark.parametrize("node_id", _HIDDEN)
def test_a_hidden_node_answers_as_an_unknown_node(tmp_path, node_id):
    sc = _hidden_sc(tmp_path)
    assert sc.node(node_id) is None
    assert sc.markdown(node_id) == ""


def test_no_listing_count_or_link_names_a_hidden_node(tmp_path):
    sc = _hidden_sc(tmp_path)
    ids = {r.node_id for g in sc.doc_tree() for r in g.docs}
    assert ids == {"readme", "guide"}
    assert {g.directory for g in sc.doc_tree()} == {".", "docs"}
    stats = sc.overview().stats
    assert (stats.docs, stats.sections, stats.modules) == (2, 1, 1)
    readme = sc.node("readme")
    assert [c.node_id for c in readme.children] == ["readme#setup"]
    assert [r.node_id for r in readme.related] == ["guide"]
    assert sc.node("readme#setup").parent.node_id == "readme"
    assert [h.node.node_id for h in sc.search("zebra axi", limit=50)] == [
        "guide",
        "readme",
    ]


def test_no_llms_text_carries_a_hidden_node(tmp_path):
    sc = _hidden_sc(tmp_path)
    full, index = sc.llms_full(), sc.llms_index()
    for text in (full, index):
        assert _CODEWORD not in text and "Zebra" not in text
    assert "# Readme" in full


def test_the_served_levels_are_the_configured_ones(tmp_path):
    """The allowlist is what the caller read from config, not a literal: with
    only `public` served, the internal readme is gone too."""
    sc = _hidden_sc(tmp_path, served=frozenset({"public"}))
    assert sc.node("readme") is None and sc.node("guide") is not None
    assert [r.node_id for g in sc.doc_tree() for r in g.docs] == ["guide"]
    assert sc.node("guide").related == ()


def test_a_showcase_needs_its_served_levels():
    with pytest.raises(TypeError, match="served_visibilities"):
        Showcase(name="x", project={}, corpus=_corpus(), **_RULES)  # type: ignore[call-arg]


def _two_public_docs(tmp_path: Path) -> Showcase:
    """A scratch root of two public docs, the first linking to the second."""
    nodes = []
    for node_id, other in (("a", "b"), ("b", "a")):
        (tmp_path / (node_id + ".md")).write_text(
            "---\ntitle: %s\nvisibility: public\n---\n# %s\n" % (node_id, node_id),
            encoding="utf-8",
        )
        nodes.append(
            {
                "node_id": node_id,
                "kind": "doc",
                "title": node_id.upper(),
                "path": node_id + ".md",
                "summary": "About %s." % node_id,
                "visibility": "public",
                "children": [],
                "links": [{"to": other}],
            }
        )
    return Showcase(
        name="x",
        project={},
        corpus={"leave_out": [], "nodes": nodes},
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )


@pytest.mark.parametrize("kind", ["doc", "section"])
@pytest.mark.parametrize(
    "source,expected",
    [
        ("[next](b.md#part)", "[next](/wiki?id=b#part)"),
        ("[next](./b.md)", "[next](/wiki?id=b)"),
        ("[next](sub/../b.md)", "[next](/wiki?id=b)"),
        ('[next](<b.md#part> "title")', '[next](</wiki?id=b#part> "title")'),
        (
            "[next][dest]\n\n[dest]: b.md#part",
            "[next][dest]\n\n[dest]: /wiki?id=b#part",
        ),
        ("`[next](b.md)`", "`[next](b.md)`"),
        ("``[next](b.md)`text``", "``[next](b.md)`text``"),
        ("`span\n[next](b.md)\nend`", "`span\n[next](b.md)\nend`"),
        ("```md\n[next](b.md)\n```", "```md\n[next](b.md)\n```"),
        ("~~~\n[next](b.md)\n~~~", "~~~\n[next](b.md)\n~~~"),
        ("    [next](b.md)", "    [next](b.md)"),
        ("![image](b.md)", "![image](b.md)"),
        ("[next](missing.md#part)", "[next](missing.md#part)"),
        ("[next](https://example.test/b.md)", "[next](https://example.test/b.md)"),
        ("[next](mailto:reader)", "[next](mailto:reader)"),
        ("[next](/b.md)", "[next](/b.md)"),
        ("[next](#part)", "[next](#part)"),
        ("- item\n    [next](b.md)", "- item\n    [next](/wiki?id=b)"),
        (
            "text <!-- [next](b.md) --> [next](b.md)",
            "text <!-- [next](b.md) --> [next](/wiki?id=b)",
        ),
        (
            "[next](b.md) <!-- [next](b.md) -->",
            "[next](/wiki?id=b) <!-- [next](b.md) -->",
        ),
        ("\\[next](b.md)", "\\[next](b.md)"),
        ("[next](b.md#p%20art)", "[next](/wiki?id=b#p%20art)"),
        ("[outer [inner]](b.md)", "[outer [inner]](/wiki?id=b)"),
        ("[label\nover lines](b.md)", "[label\nover lines](/wiki?id=b)"),
    ],
    ids=[str(i) for i in range(24)],
)
def test_document_links_use_the_served_corpus(
    tmp_path: Path, kind: str, source: str, expected: str
) -> None:
    sc = _two_public_docs(tmp_path)
    sc._by_id["a"]["kind"] = kind
    sc._by_id["a"]["lineno"] = 1
    (tmp_path / "a.md").write_text(
        "---\nvisibility: public\n---\n## Start\n\n" + source, encoding="utf-8"
    )
    assert sc.markdown("a") == "## Start\n\n" + expected


@pytest.mark.parametrize("level", ["confidential", "public"])
def test_document_links_never_route_to_an_unserved_target(
    tmp_path: Path, level: str
) -> None:
    sc = _two_public_docs(tmp_path)
    if level == "public":
        sc._by_id["b"]["visibility"] = "confidential"
    (tmp_path / "b.md").write_text(
        "---\nvisibility: " + level + "\n---\n# b", encoding="utf-8"
    )
    (tmp_path / "a.md").write_text(
        "---\nvisibility: public\n---\n[next](b.md#part)", encoding="utf-8"
    )
    assert sc.markdown("a") == "[next](b.md#part)"


def test_relative_document_links_follow_paths_and_encode_ids(tmp_path: Path) -> None:
    sc = _two_public_docs(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/a.md").write_text(
        "---\nvisibility: public\n---\n[parent](../b.md#part)", encoding="utf-8"
    )
    sc._by_id["a"]["path"] = "docs/a.md"
    sc._by_id["b"]["node_id"] = "doc & other"
    assert sc.markdown("a") == "[parent](/wiki?id=doc%20%26%20other#part)"


@pytest.mark.parametrize(
    "source,expected",
    [
        pytest.param(
            "# stray `\n`[x](b.md)`",
            "# stray `\n`[x](b.md)`",
            id="CommonMark-6.1-heading-ends-inline-scope",
        ),
        pytest.param(
            "- stray `\n- `[x](b.md)`",
            "- stray `\n- `[x](b.md)`",
            id="CommonMark-6.1-list-items-have-separate-inline-scope",
        ),
        pytest.param(
            "stray `\n# `[x](b.md)`",
            "stray `\n# `[x](b.md)`",
            id="CommonMark-4.2-heading-interrupts-paragraph",
        ),
        pytest.param(
            "| stray ` | `[x](b.md)` |\n| --- | --- |",
            "| stray ` | `[x](b.md)` |\n| --- | --- |",
            id="GFM-4.10-table-header-cells-have-separate-inline-scope",
        ),
        pytest.param(
            "| a | b |\n| --- | --- |\n| stray ` | `[x](b.md)` |",
            "| a | b |\n| --- | --- |\n| stray ` | `[x](b.md)` |",
            id="GFM-4.10-table-body-cells-have-separate-inline-scope",
        ),
        pytest.param(
            "- `lazy\n[x](b.md)`",
            "- `lazy\n[x](b.md)`",
            id="CommonMark-5.2-lazy-list-paragraph-stays-in-inline-scope",
        ),
        pytest.param(
            "> `lazy\n[x](b.md)`",
            "> `lazy\n[x](b.md)`",
            id="CommonMark-5.1-lazy-quote-paragraph-stays-in-inline-scope",
        ),
        pytest.param(
            "[Note]: b.md explains this",
            "[Note]: b.md explains this",
            id="CommonMark-4.7-definition-trailing-prose-is-not-a-title",
        ),
        pytest.param(
            "[^1]: b.md covers it",
            "[^1]: b.md covers it",
            id="CommonMark-4.7-invalid-title-and-footnote-label-left-authored",
        ),
        pytest.param(
            "[^1]: b.md",
            "[^1]: b.md",
            id="GFM-footnote-looking-label-left-authored-conservatively",
        ),
        pytest.param(
            "prose\n[x]: b.md",
            "prose\n[x]: b.md",
            id="CommonMark-4.7-definition-cannot-interrupt-paragraph",
        ),
        pytest.param(
            "> [x]: b.md#part\n>\n> [x]",
            "> [x]: /wiki?id=b#part\n>\n> [x]",
            id="CommonMark-5.1-definition-in-blockquote",
        ),
        pytest.param(
            "[x]:\n  b.md#part\n\n[x]",
            "[x]:\n  /wiki?id=b#part\n\n[x]",
            id="CommonMark-4.7-destination-on-next-line",
        ),
        pytest.param(
            "> [x]:\n>   <b.md> 'title'\n>\n> [x]",
            "> [x]:\n>   </wiki?id=b> 'title'\n>\n> [x]",
            id="CommonMark-4.7-next-line-destination-in-blockquote",
        ),
        pytest.param(
            '[x]: b.md "title" trailing',
            '[x]: b.md "title" trailing',
            id="CommonMark-4.7-title-must-end-definition-line",
        ),
        pytest.param(
            '[x]: b.md "title"\n[y]: b.md (other)\n\n[x] [y]',
            '[x]: /wiki?id=b "title"\n[y]: /wiki?id=b (other)\n\n[x] [y]',
            id="CommonMark-4.7-consecutive-definitions-at-block-start",
        ),
        pytest.param(
            "[a [b](b.md) c](b.md)",
            "[a [b](/wiki?id=b) c](b.md)",
            id="CommonMark-6.3-links-cannot-contain-links",
        ),
        pytest.param(
            "plain | `span\n[x](b.md)`",
            "plain | `span\n[x](b.md)`",
            id="CommonMark-6.1-paragraph-pipe-keeps-inline-scope",
        ),
        pytest.param(
            "> | stray ` | `[x](b.md)` |\n> | --- | --- |",
            "> | stray ` | `[x](b.md)` |\n> | --- | --- |",
            id="GFM-4.10-quoted-table-cells-have-separate-inline-scope",
        ),
        pytest.param(
            "[x]: b.md <!-- trailing comment -->",
            "[x]: b.md <!-- trailing comment -->",
            id="CommonMark-4.7-inline-comment-is-not-a-definition-title",
        ),
        pytest.param(
            "> [x]:\nb.md",
            "> [x]:\nb.md",
            id="CommonMark-5.1-definition-destination-cannot-be-lazy-quote-text",
        ),
        pytest.param(
            "[ ]: b.md",
            "[ ]: b.md",
            id="CommonMark-4.7-definition-label-needs-non-whitespace",
        ),
        pytest.param(
            "[x]:\n  b.md explains this",
            "[x]:\n  b.md explains this",
            id="CommonMark-4.7-next-line-destination-also-rejects-trailing-prose",
        ),
        pytest.param(
            "[stray`]: b.md\n`[x](b.md)`",
            "[stray`]: /wiki?id=b\n`[x](b.md)`",
            id="CommonMark-4.7-definition-label-is-not-inline-code",
        ),
        pytest.param(
            '- [x]: b.md "title"\n\n  [x]',
            '- [x]: /wiki?id=b "title"\n\n  [x]',
            id="CommonMark-5.2-definition-at-list-item-block-start",
        ),
        pytest.param(
            "[x]:\n    b.md\n\n[x]",
            "[x]:\n    /wiki?id=b\n\n[x]",
            id="CommonMark-4.7-next-line-destination-can-be-indented",
        ),
        pytest.param(
            '[x]: b.md "title"\r\n\r\n[x]',
            '[x]: /wiki?id=b "title"\n\n[x]',
            id="CommonMark-2.1-CRLF-normalized-by-source-loader",
        ),
        pytest.param(
            "Open with `<!--`, close with --> as in `[x](b.md)`.",
            "Open with `<!--`, close with --> as in `[x](b.md)`.",
            id="inline-code-hides-comment-opener",
        ),
        *[
            pytest.param(
                "Text " + wrapper.format(opener) + " as in `[x](b.md)`. [real](b.md)",
                "Text "
                + wrapper.format(opener)
                + " as in `[x](b.md)`. [real](/wiki?id=b)",
                id="first-opener-" + outer + "-holding-" + inner,
            )
            for outer, wrapper in (
                ("code", "`` {} ``"),
                ("comment", "<!-- {} -->"),
                ("autolink", "<urn:example{}>"),
                ("tag", "<a title='{}'>"),
            )
            for inner, opener in (
                ("code", "`"),
                ("comment", "<!--"),
                ("autolink", "<urn:example"),
                ("tag", '<a title="'),
            )
        ],
        *[
            pytest.param(source, source, id="links-stay-in-block-" + str(index))
            for index, source in enumerate(
                ("[open\n\nclose](b.md)", "- [one\n- two](b.md)", "[x](\n\nb.md)")
            )
        ],
        *[
            pytest.param(
                "Text " + opener + " as in `[x](b.md)`. [real](b.md)",
                "Text " + opener + " as in `[x](b.md)`. [real](/wiki?id=b)",
                id="unclosed-inline-opener-" + str(index),
            )
            for index, opener in enumerate(("``", "<!--", "<urn:example", "<a title='"))
        ],
        pytest.param(
            r"\\[x](b.md) \\[y](b.md)",
            r"\\[x](/wiki?id=b) \\[y](/wiki?id=b)",
            id="even-backslash-run-keeps-label-openers",
        ),
    ],
)
def test_link_rewriting_respects_markdown_blocks(
    tmp_path: Path, source: str, expected: str
) -> None:
    """No installed frontend marked is available; case ids name grammar rules."""
    sc = _two_public_docs(tmp_path)
    (tmp_path / "a.md").write_text(
        "---\nvisibility: public\n---\n" + source, encoding="utf-8"
    )
    assert sc.markdown("a") == expected


@pytest.mark.parametrize("continuation", ["    [y](b.md)", "<span>\n[y](b.md)"])
def test_reference_definition_keeps_link_paragraph_boundaries(
    tmp_path: Path, continuation: str
) -> None:
    sc = _two_public_docs(tmp_path)
    source = "[r]: b.md\n" + continuation
    (tmp_path / "a.md").write_text(
        "---\nvisibility: public\n---\n" + source, encoding="utf-8"
    )
    assert sc.markdown("a") == source.replace("b.md", "/wiki?id=b")


@pytest.mark.parametrize("slashes", range(5))
def test_image_marker_escape_state_controls_link_rewriting(
    tmp_path: Path, slashes: int
) -> None:
    sc = _two_public_docs(tmp_path)
    prefix = "\\" * slashes + "!"
    source = prefix + "[next](b.md)"
    (tmp_path / "a.md").write_text(
        "---\nvisibility: public\n---\n" + source, encoding="utf-8"
    )
    expected = prefix + "[next](/wiki?id=b)" if slashes % 2 else source
    assert sc.markdown("a") == expected


@pytest.mark.parametrize("kind", ["comments", "links", "definitions"])
def test_link_rewriter_string_work_is_linear(tmp_path: Path, kind: str) -> None:
    sc = _two_public_docs(tmp_path)

    def work(size: int) -> int:
        source = {
            "comments": "text " + "<!-- " * size,
            "links": "[x](b.md) " * size,
            "definitions": "".join(f"[r{i}]: b.md\n" for i in range(size)),
        }[kind]
        (tmp_path / "a.md").write_text(
            "---\nvisibility: public\n---\n" + source, encoding="utf-8"
        )
        units = 0
        previous_strings: dict[str, str] = {}

        def count(frame: FrameType, event: str, arg: object) -> _Trace | None:
            nonlocal units
            if frame.f_code.co_filename.endswith("/showcase/_content.py"):
                if (
                    event == "c_call"
                    and frame.f_code.co_name == "_inline_prose"
                    and getattr(arg, "__name__", None) == "find"
                ):
                    units += len(getattr(arg, "__self__", ""))
                if event == "line" and frame.f_code.co_name == "rewrite_links":
                    for name in ("body", "prose"):
                        value = frame.f_locals.get(name)
                        if (
                            isinstance(value, str)
                            and previous_strings.get(name) is not value
                        ):
                            units += len(value)
                            previous_strings[name] = value
            return count

        trace, profile = sys.gettrace(), sys.getprofile()
        sys.settrace(count)
        sys.setprofile(count)
        try:
            result = sc.markdown("a")
        finally:
            sys.settrace(trace)
            sys.setprofile(profile)
        assert result == source.replace("b.md", "/wiki?id=b")
        return units

    small, large = work(80), work(160)
    assert small > 0
    assert large <= small * 2.5, (small, large)


@pytest.mark.parametrize("unit", ["x](b.md) ", "[a](("])
def test_link_scanner_work_grows_linearly(tmp_path: Path, unit: str) -> None:
    """Count Python line visits, including label searches, rather than elapsed time."""
    sc = _two_public_docs(tmp_path)

    def work(repetitions: int) -> int:
        (tmp_path / "a.md").write_text(
            "---\nvisibility: public\n---\n" + unit * repetitions,
            encoding="utf-8",
        )
        visits = 0

        def count(frame: FrameType, event: str, arg: object) -> _Trace | None:
            nonlocal visits
            if event == "line" and frame.f_code.co_filename.endswith(
                "/showcase/_content.py"
            ):
                visits += 1
            return count

        previous = sys.gettrace()
        sys.settrace(count)
        try:
            assert sc.markdown("a") == unit * repetitions
        finally:
            sys.settrace(previous)
        return visits

    small, large = work(100), work(200)
    assert small > 0
    assert large <= small * 2.5, (small, large)


@pytest.mark.parametrize("base", ["", "/project", "/project/"])
@pytest.mark.parametrize("trailing", ["", "/"])
def test_document_links_work_from_both_wiki_url_spellings(
    tmp_path: Path, base: str, trailing: str
) -> None:
    sc = _two_public_docs(tmp_path)
    (tmp_path / "a.md").write_text(
        "---\nvisibility: public\n---\n[next](b.md#part)", encoding="utf-8"
    )
    markdown = sc.markdown("a", base_url=base)
    target = markdown.partition("](")[2][:-1]
    assert urljoin(base.rstrip("/") + "/wiki" + trailing, target) == (
        base.rstrip("/") + "/wiki?id=b#part"
    )


def test_a_document_without_a_source_path_still_serves_its_excerpt() -> None:
    model = Showcase(
        name="sample",
        project={},
        corpus={
            "nodes": [
                {
                    "node_id": "pathless",
                    "kind": "doc",
                    "visibility": "public",
                    "text_excerpt": "excerpt",
                }
            ]
        },
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("pathless") == "excerpt"


def test_a_neighbour_reclassified_since_the_build_is_not_a_ref(tmp_path):
    """Both docs are public in the corpus; `b` then states `confidential`.
    `a` is still served and names no `b` in its refs, search or tree, and `b`
    answers as unknown, though the model was built before the change."""
    sc = _two_public_docs(tmp_path)
    assert [r.node_id for r in sc.node("a").related] == ["b"]
    (tmp_path / "b.md").write_text(
        "---\ntitle: b\nvisibility: confidential\n---\n# b\n", encoding="utf-8"
    )
    assert sc.node("a").related == ()
    assert sc.node("b") is None
    assert [h.node.node_id for h in sc.search("About")] == ["a"]
    assert [r.node_id for g in sc.doc_tree() for r in g.docs] == ["a"]
    assert sc.overview().stats.docs == 1


def test_a_level_that_cannot_be_read_serves_nothing(tmp_path):
    """A file deleted since the build states no level: it is absent from every
    accessor, not served at the level the corpus recorded."""
    sc = _two_public_docs(tmp_path)
    (tmp_path / "a.md").unlink()
    assert sc.node("a") is None
    assert [h.node.node_id for h in sc.search("About")] == ["b"]
    assert sc.node("b").related == ()


def test_no_showcase_module_lists_a_public_name_twice():
    """The corpus build makes one symbol node per name in a module's
    `__all__`, and two nodes with one node_id stop the build; a name listed
    twice did that to this repo's own corpus."""
    import importlib

    for name in ("_content", "_llms", "_models", "_query", "_repo"):
        module = importlib.import_module("backend.showcase.%s" % name)
        listed = list(getattr(module, "__all__", ()))
        assert len(listed) == len(set(listed)), (name, listed)


def test_a_curated_link_whose_target_is_not_served_is_dropped_and_its_entry_stays():
    """The features and principles are curated prose that links to corpus nodes
    by id. A link to a node the view does not serve (absent from the corpus,
    or at a level outside the served ones) is dropped, never returned
    unfiltered; the entry and its text stay."""
    from backend.showcase import FEATURES, PRINCIPLES

    full = _linked_sc()
    assert all(f.links for f in full.features() if f.slug == "edge-adapters")
    hidden = Showcase(
        name="demoproj",
        project=_project(),
        corpus={
            "schema_version": 1,
            "nodes": [
                {**n, "visibility": "confidential"}
                for n in _linked_sc()._corpus["nodes"]
            ],
        },
        served_visibilities=_SERVED,
        **_RULES,
    )
    for sc in (hidden, _sc()):
        feats, principles = sc.features(), sc.principles()
        assert [f.slug for f in feats] == [f.slug for f in FEATURES]
        assert [p.slug for p in principles] == [p.slug for p in PRINCIPLES]
        assert not [ln for f in (*feats, *principles) for ln in f.links]
        assert all(f.title and f.summary for f in feats)


@pytest.mark.parametrize(
    "path", ["config/project.json", "wiki/corpus.json", "config/practices.json"]
)
@pytest.mark.parametrize("depth", [JSON_MAX_DEPTH, JSON_MAX_DEPTH + 1])
def test_showcase_json_depth_boundary(tmp_path, path, depth):
    from scripts import config_loader

    from backend.showcase import load_showcase

    target = tmp_path / path
    target.parent.mkdir(parents=True)
    target.write_text(
        '{"nodes": [], "extra": ' + "[" * (depth - 1) + "0" + "]" * (depth - 1) + "}",
        encoding="utf-8",
    )
    if depth > JSON_MAX_DEPTH:
        with pytest.raises(config_loader.ConfigUnreadable, match="nested too deeply"):
            load_showcase(str(tmp_path), served_visibilities={"internal"}, **_RULES)
    else:
        assert load_showcase(
            str(tmp_path), served_visibilities={"internal"}, **_RULES
        ).overview()


@pytest.mark.parametrize(
    "middle",
    [
        "- ```sh\n  x\n  ```",
        "1. ```sh\n   x\n   ```",
        "<!--\n```sh\n-->",
        "- ```sh\n  x",
        "<!--\n## h\n-->",
    ],
)
def test_section_stops_after_list_fences_and_html(tmp_path, middle):
    body = "## A\n\n" + middle + "\n\n## B\nb"
    (tmp_path / "README.md").write_text("---\nvisibility: internal\n---\n" + body)
    corpus = _corpus()
    corpus["nodes"][1]["lineno"] = 1
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme#setup") == body.split("\n## B")[0].strip("\n")


@pytest.mark.parametrize("separator", [0x0C, 0x85, 0x2028], ids=["ff", "nel", "ls"])
def test_a_section_after_an_unusual_separator_is_the_one_served(tmp_path, separator):
    body = "# Intro\none" + chr(separator) + "two\n## Setup\nwanted\n## Next\nother"
    (tmp_path / "README.md").write_text(
        "---\nvisibility: internal\n---\n" + body, "utf-8"
    )
    corpus = _corpus()
    corpus["nodes"][1]["lineno"] = body.splitlines().index("## Setup") + 1
    model = Showcase(
        name="sample",
        project={},
        corpus=corpus,
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme#setup") == "## Setup\nwanted"


def test_a_null_layer_and_a_comment_are_no_layers():
    model = Showcase(
        name="sample",
        project={
            "layers": {
                "_comment": "what the layers are",
                "app": None,
                "backend": {"language": "python", "path": "src/backend"},
            }
        },
        corpus={},
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert [layer.name for layer in model.overview().layers] == ["backend"]


@pytest.mark.parametrize(
    "layers",
    [
        [1],
        {"frontend": "astro"},
        {"frontend": {"stack": 7}},
        {"frontend": {"stack": "astro", "root": 7}},
        {"frontend": {"stack": "astro", "available": 5}},
    ],
)
def test_a_malformed_frontend_block_is_refused_before_an_overview(layers):
    from scripts import config_loader

    with pytest.raises(config_loader.ConfigError, match="layers"):
        Showcase(
            name="sample",
            project={"layers": layers},
            corpus={},
            served_visibilities=["internal"],
            **_RULES,
        ).overview()


def test_setup_steps_persist_optional_surface_choices() -> None:
    from backend.showcase import SETUP_STEPS

    step = next(step for step in SETUP_STEPS if step.title == "Make it yours")
    assert "optional_surfaces" in step.body
    assert "copier update" in step.body
    assert "delete any optional dirs" not in step.body


@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"])
def test_markdown_frontmatter_closer_is_not_indented(tmp_path, eol):
    body = "# Setup\n\nBody\n"
    (tmp_path / "README.md").write_text(
        "--- \n  ---\nvisibility: internal\n--- \n".replace("\n", eol) + body,
        encoding="utf-8",
    )
    model = Showcase(
        name="sample",
        project={},
        corpus=_corpus(),
        root=str(tmp_path),
        served_visibilities=_SERVED,
        **_RULES,
    )
    assert model.markdown("readme") == body


_READ_MODEL_FILES = ["config/project.json", "wiki/corpus.json", "config/practices.json"]


@pytest.mark.parametrize("path", _READ_MODEL_FILES)
@pytest.mark.parametrize(
    "content", [b"{", b"", b"[]", b"\xff{}"], ids=["cut", "empty", "list", "not utf-8"]
)
def test_a_malformed_file_is_refused_naming_it_never_an_empty_showcase(
    tmp_path, path, content
):
    from scripts import config_loader

    from backend.showcase import load_showcase

    target = tmp_path / path
    target.parent.mkdir(parents=True)
    target.write_bytes(content)
    with pytest.raises(config_loader.ConfigUnreadable) as caught:
        load_showcase(str(tmp_path), served_visibilities={"internal"}, **_RULES)
    (line,) = caught.value.lines
    assert path in line and "repair" in line, line


@pytest.mark.parametrize("path", _READ_MODEL_FILES)
def test_a_file_that_is_there_and_cannot_be_opened_is_refused(tmp_path, path):
    """A directory stands for every state that is not an absence; it fails to
    open for root too, which a mode of 0 does not."""
    from scripts import config_loader

    from backend.showcase import load_showcase

    (tmp_path / path).mkdir(parents=True)
    with pytest.raises(config_loader.ConfigUnreadable, match="repair"):
        load_showcase(str(tmp_path), served_visibilities={"internal"}, **_RULES)


def test_missing_files_are_an_empty_showcase(tmp_path):
    from backend.showcase import load_showcase

    sc = load_showcase(str(tmp_path), served_visibilities={"internal"}, **_RULES)
    assert sc.overview().name == tmp_path.name
    assert sc.overview().stats.docs == 0 and not sc.practice_items()


def test_two_threads_never_read_the_tree_at_once():
    """A reading is thousands of short system calls, each handing the
    interpreter to another thread: two at once took over twice the time of one
    after the other, so concurrent requests slowed the server down together."""
    model = _sc()
    inside = threading.Event()

    def read():
        with model.reading():
            inside.set()

    other = threading.Thread(target=read)
    with model.reading():
        other.start()
        assert not inside.wait(0.2)
        with model.reading():  # the holder's own nested accessor never waits
            pass
    other.join(10)
    assert inside.is_set()
