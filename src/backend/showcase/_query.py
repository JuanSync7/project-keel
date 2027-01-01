"""
title: Showcase corpus queries
layer: backend
public_api: no
summary: Pure, disk-free navigation and search over an in-memory corpus dict.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection
from typing import Any

from ._models import DocGroup, NodeDetail, NodeRef, SearchHit
from .contracts import ConfigRules

# A corpus is {"schema_version": int, "nodes": [<node>, ...]}; a node is a flat
# dict of string-keyed fields (heterogeneous values), so Any is honest here.
_Corpus = dict[str, Any]
_Node = dict[str, Any]

_ACRONYM_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,})\b")
# The words scripts/query_corpus.py `_WORD_RE` reads.
_WORD_RE = re.compile(
    r"[^\W\d_][\w\u0300-\u036f\u0591-\u05bd\u05bf-\u05c2\u064b-\u065f\u0900-\u0963\u0966-\u109f]{1,}"
)


def _ref(node: _Node) -> NodeRef:
    return NodeRef(
        node_id=node.get("node_id", ""),
        kind=node.get("kind", ""),
        title=node.get("title", ""),
        path=node.get("path", ""),
        summary=node.get("summary", ""),
    )


def _index(corpus: _Corpus) -> dict[str, _Node]:
    """node_id -> node, for O(1) neighbour resolution."""
    return {n["node_id"]: n for n in corpus.get("nodes", [])}


def keep(
    corpus: _Corpus, is_kept: Callable[[_Node], bool], config: ConfigRules
) -> _Corpus:
    """Return *corpus* holding only the nodes *is_kept* accepts, each with its
    links, children and parent cut to the kept ids, so no kept node names a
    dropped one and every query over the result is blind to the rest. The one
    cut every accessor of a Showcase reads through, whether it is made once at
    load or on every request; the cut of a node's refs is
    scripts/config_loader.py's, the one copy every corpus reader shares."""
    kept = [n for n in corpus.get("nodes", []) if is_kept(n)]
    shown = {n.get("node_id") for n in kept}
    return {**corpus, "nodes": [config.cut_hidden(n, shown) for n in kept]}


def around(corpus: _Corpus, idx: dict[str, _Node], node_id: str) -> _Corpus:
    """Return *corpus*, whose nodes *idx* holds by id, with only node *node_id*
    and the nodes it names as parent, child or link target, so a reader that
    must judge each node it returns pays for one node's neighbourhood and not
    for the corpus. Empty when *node_id* is unknown. The refs of a kept node still name only the
    nodes kept, once `keep` has cut them."""
    n = idx.get(node_id)
    if n is None:
        return {**corpus, "nodes": []}
    wanted = [node_id, n.get("parent"), *(n.get("children") or [])]
    wanted += [
        ln["to"] for ln in n.get("links") or [] if isinstance(ln, dict) and "to" in ln
    ]
    seen: set[str] = set()
    nodes = []
    for w in wanted:
        if isinstance(w, str) and w in idx and w not in seen:
            seen.add(w)
            nodes.append(idx[w])
    return {**corpus, "nodes": nodes}


def served(
    corpus: _Corpus, visibilities: Collection[str], config: ConfigRules
) -> _Corpus:
    """Return *corpus* holding only the nodes whose `visibility` is one of
    *visibilities*, so every query over the result is blind to the rest.

    A node with no level, or one outside the vocabulary such as the corpus's
    `unreadable-readme` marker, is in no allowlist the config loader accepts,
    so it is dropped too: absent, never redacted. The decision is
    scripts/config_loader.py's, the one copy every corpus reader shares.
    """
    return keep(corpus, lambda n: config.is_served(n, visibilities), config)


def count_kinds(corpus: _Corpus) -> dict[str, int]:
    """Return {kind: count} across the corpus (doc/section/module/symbol)."""
    out: dict[str, int] = {}
    for n in corpus.get("nodes", []):
        out[n.get("kind", "")] = out.get(n.get("kind", ""), 0) + 1
    return out


def doc_tree(corpus: _Corpus) -> tuple[DocGroup, ...]:
    """Group `doc` nodes by their top-level directory, for the wiki sidebar."""
    groups: dict[str, list[NodeRef]] = {}
    for n in corpus.get("nodes", []):
        if n.get("kind") != "doc":
            continue
        path = n.get("path", "") or ""
        top = path.split("/")[0] if "/" in path else "."  # root-level docs -> "."
        groups.setdefault(top, []).append(_ref(n))
    out = []
    for directory in sorted(groups):
        docs = tuple(sorted(groups[directory], key=lambda r: r.path))
        out.append(DocGroup(directory=directory, docs=docs))
    return tuple(out)


def node_detail(corpus: _Corpus, node_id: str) -> NodeDetail | None:
    """Resolve a node plus its parent, children, and keyword-linked neighbours."""
    idx = _index(corpus)
    n = idx.get(node_id)
    if n is None:
        return None
    parent_id = n.get("parent")
    parent = _ref(idx[parent_id]) if parent_id and parent_id in idx else None
    children = tuple(_ref(idx[c]) for c in n.get("children", []) if c in idx)
    related = tuple(
        _ref(idx[ln["to"]])
        for ln in n.get("links", []) or []
        if isinstance(ln, dict) and ln.get("to") in idx
    )
    return NodeDetail(
        node_id=n.get("node_id", ""),
        kind=n.get("kind", ""),
        title=n.get("title", ""),
        path=n.get("path", ""),
        summary=n.get("summary", ""),
        excerpt=n.get("text_excerpt", ""),
        owner=n.get("owner", ""),
        # No source on the row (a corpus built before the field existed) is
        # unknown, None, and never `none`, which claims nothing owns the node.
        owner_source=n.get("owner_source") or None,
        tags=tuple(n.get("tags", []) or ()),
        anchor=n.get("anchor") or "",
        lineno=n.get("lineno") or 0,
        parent=parent,
        children=children,
        related=related,
    )


def _tokens(text: str) -> set[str]:
    toks = set(_ACRONYM_RE.findall(text or ""))
    toks |= {w.lower() for w in _WORD_RE.findall((text or "").lower())}
    return toks


def has_terms(query: str) -> bool:
    """True when *query* holds a term the ranker can match; a query that holds
    none matches no node, whatever the corpus is."""
    return bool(_tokens(query))


def search(corpus: _Corpus, query: str, limit: int = 10) -> tuple[SearchHit, ...]:
    """Rank nodes by token overlap of the query against tags/title/summary."""
    q = _tokens(query)
    if not q:
        return ()
    hits = []
    for n in corpus.get("nodes", []):
        hay = {t.lower() for t in n.get("tags", []) or []}
        hay |= _tokens(n.get("title", ""))
        hay |= _tokens(n.get("summary", ""))
        overlap = q & hay
        if not overlap:
            continue
        score = len(overlap) / float(len(q))
        hits.append(SearchHit(node=_ref(n), score=round(score, 4)))
    # strongest first, then stable by node_id
    hits.sort(key=lambda h: (-h.score, h.node.node_id))
    return tuple(hits[:limit])


__all__ = [
    "around",
    "count_kinds",
    "doc_tree",
    "has_terms",
    "keep",
    "node_detail",
    "search",
    "served",
]
