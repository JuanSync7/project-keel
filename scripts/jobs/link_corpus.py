#!/usr/bin/env python3
"""
title: Link corpus job
kind: script
layer: n/a
summary: Negative limits and unreadable or malformed inputs exit USAGE before publication; a failed publication exits FAILED. Deterministic: add keyword/entity link edges to wiki/corpus.json, published atomically through a sibling temporary file so readers see only complete JSON. An explicit absolute output file authorizes its parent directory; relative outputs stay under the project root. Escapes exit USAGE before writing. Internal links are allowed; checks judge paths at call time.
effect: writes
rerun: fixed-point
rerun_proof: make:check-corpus
"""

from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from atomic_write import write_if_changed  # noqa: E402
from corpus_level import shape_fault  # noqa: E402
from exit_codes import ExitCode, finish, path_argument, report  # noqa: E402
from git_tree import PathEscape, confined_entry  # noqa: E402

DEFAULT_MAX_LINKS = 8
DEFAULT_CORPUS = os.path.join("wiki", "corpus.json")


def link_corpus(
    corpus: dict, max_links: int = DEFAULT_MAX_LINKS, min_score: float = 0.12
) -> dict:
    """Add deterministic keyword/entity link edges (returns the same corpus).

    Two nodes link when they share tags/entities (e.g. both mention "AXI").
    Edges carry the shared token in `via` and a Jaccard `score`, with
    source="deterministic" so an LLM-added semantic edge stays distinguishable.
    Idempotent: the KEYWORD edges are recomputed from scratch each run; the
    authored reference edges build_corpus wrote (kind link / citation /
    mention) are kept as they are — this job owns one kind of edge, not the
    list.
    """
    if max_links < 0:
        raise ValueError("max_links must be nonnegative")
    fault = shape_fault(corpus)
    if fault:
        raise ValueError(fault)
    nodes = corpus["nodes"]
    tagsets = {n["node_id"]: set(n.get("tags", [])) for n in nodes}
    # invert: tag -> node_ids that carry it
    by_tag = {}
    for nid, tags in tagsets.items():
        for t in tags:
            by_tag.setdefault(t, set()).add(nid)
    for n in nodes:
        nid = n["node_id"]
        kept = [e for e in n.get("links", []) or [] if e.get("kind") != "keyword"]
        mine = tagsets[nid]
        if not mine:
            n["links"] = kept
            continue
        candidates = set()
        for t in mine:
            candidates |= by_tag.get(t, set())
        candidates.discard(nid)
        scored = []
        for other in candidates:
            theirs = tagsets[other]
            shared = mine & theirs
            if not shared:
                continue
            score = len(shared) / float(len(mine | theirs))
            if score < min_score:
                continue
            via = sorted(shared)[0]
            scored.append((round(score, 4), via, other))
        # strongest first, then stable by (via, node_id)
        scored.sort(key=lambda s: (-s[0], s[1], s[2]))
        n["links"] = kept + [
            {
                "to": other,
                "via": via,
                "score": score,
                "kind": "keyword",
                "source": "deterministic",
            }
            for (score, via, other) in scored[:max_links]
        ]
    return corpus


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Add link edges to wiki/corpus.json (deterministic, atomic replacement)."
    )
    ap.add_argument(
        "--corpus",
        type=path_argument,
        default=DEFAULT_CORPUS,
        help="corpus path (default: wiki/corpus.json)",
    )
    ap.add_argument(
        "--max-links",
        type=int,
        default=DEFAULT_MAX_LINKS,
        help="max edges per node (nonnegative)",
    )
    args = ap.parse_args(argv)
    if args.max_links < 0:
        return report(
            ExitCode.USAGE,
            "link_corpus: --max-links is negative",
            "--max-links",
            "pass a nonnegative integer",
        )
    path = (
        args.corpus if os.path.isabs(args.corpus) else os.path.join(ROOT, args.corpus)
    )
    try:
        boundary = os.path.dirname(path) if os.path.isabs(args.corpus) else ROOT
        path = confined_entry(boundary, path, refuse_link=True)
    except PathEscape as exc:
        return report(
            ExitCode.USAGE,
            "link_corpus: corpus escapes its root",
            str(exc),
            "keep relative --corpus inside the project or choose an explicit absolute corpus",
        )
    try:
        with open(path, encoding="utf-8-sig") as fh:
            corpus = json.load(fh)
        link_corpus(corpus, max_links=args.max_links)
    except FileNotFoundError:
        print("no corpus at %s; run build_corpus.py first (skipping)." % args.corpus)
        return ExitCode.OK
    except (OSError, ValueError, RecursionError) as exc:
        return report(
            ExitCode.USAGE,
            "link_corpus: corpus could not be read or linked",
            "%s (%s)" % (args.corpus, exc),
            "repair the corpus or rebuild it with scripts/jobs/build_corpus.py",
        )
    try:
        write_if_changed(
            path, (json.dumps(corpus, indent=2, sort_keys=True) + "\n").encode("utf-8")
        )
    except OSError as exc:
        return report(
            ExitCode.FAILED,
            "link_corpus: the corpus could not be published",
            "%s (%s)" % (args.corpus, exc),
            "restore output directory access and free space, then rerun",
        )
    edges = sum(len(n.get("links", [])) for n in corpus.get("nodes", []))
    print(
        "linked %s: %d edges across %d nodes"
        % (args.corpus, edges, len(corpus.get("nodes", [])))
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
