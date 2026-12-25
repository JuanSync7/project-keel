"""
title: Integration — showcase loads the live repo
kind: tests
layer: backend
summary: load_showcase reads config/project.json + wiki/corpus.json from the real tree.
"""

import os
import sys

import pytest
from scripts import config_loader, corpus_level

from backend.showcase import load_showcase

# The showcase read model reads wiki/corpus.json, a GENERATED view that a
# fresh clone and a freshly generated project do not have. Declared as a
# fixture rather than assumed: these tests used to fail on arrival in a new
# project (9 of them) while its README said to run `make verify`.
pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("real_corpus")]

_RULES = {"config": config_loader, "levels": corpus_level}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_load_showcase_reads_real_repo():
    sc = load_showcase(
        ROOT, served_visibilities=config_loader.served_visibilities(ROOT), **_RULES
    )
    ov = sc.overview()
    assert ov.name  # from config/project.json
    # The repo has docs and at least the backend layer.
    assert ov.stats.docs > 0
    assert any(layer.name == "backend" for layer in ov.layers)
    # Every catalogued check script actually exists in this repo.
    assert all(c.present for c in sc.checks()), [
        c.slug for c in sc.checks() if not c.present
    ]


def test_known_doc_node_resolves():
    sc = load_showcase(
        ROOT, served_visibilities=config_loader.served_visibilities(ROOT), **_RULES
    )
    # The conventions doc is a stable corpus node id.
    detail = sc.node("conventions")
    assert detail is not None, "the corpus is missing the conventions node"
    assert detail.title
    assert detail.path.endswith("CONVENTIONS.md")


def test_a_missing_known_doc_node_fails_the_repo_check(monkeypatch):
    class MissingNode:
        def node(self, node_id):
            assert node_id == "conventions"

    monkeypatch.setattr(
        sys.modules[__name__], "load_showcase", lambda *args, **kwargs: MissingNode()
    )
    with pytest.raises(AssertionError):
        test_known_doc_node_resolves()


def test_search_finds_something():
    sc = load_showcase(
        ROOT, served_visibilities=config_loader.served_visibilities(ROOT), **_RULES
    )
    assert sc.doc_tree(), "the built corpus holds no document"
    assert sc.search("conventions frontmatter", limit=5)


def test_markdown_body_is_real_markdown():
    sc = load_showcase(
        ROOT, served_visibilities=config_loader.served_visibilities(ROOT), **_RULES
    )
    md = sc.markdown("conventions")
    assert "## " in md  # real markdown headings
    assert not md.startswith("---")  # frontmatter stripped
    assert "frontmatter" in md.lower()
    # unknown node -> empty, never raises
    assert sc.markdown("definitely-not-a-node") == ""


def test_code_node_markdown_is_not_a_fenced_block():
    """Module/symbol docstrings render AS markdown (so `backtick` terms become
    code), not wrapped in a verbatim ``` fence that would show backticks."""
    sc = load_showcase(
        ROOT, served_visibilities=config_loader.served_visibilities(ROOT), **_RULES
    )
    # find any module/symbol node id from the corpus via search
    hits = sc.search("showcase repository facade", limit=10)
    code = [h.node for h in hits if h.node.kind in ("module", "symbol")]
    assert code, "the search found no module or symbol to render"
    md = sc.markdown(code[0].node_id)
    assert md.strip(), "%s renders no markdown" % code[0].node_id
    assert not md.lstrip().startswith("```")  # not fenced verbatim
