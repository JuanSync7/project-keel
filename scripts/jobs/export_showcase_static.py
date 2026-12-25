#!/usr/bin/env python3
"""
title: Export showcase static job
kind: script
layer: n/a
summary: Deterministic: snapshot the showcase API + agent front door to static files so the frontend runs with no backend (static hosting, e.g. GitHub Pages). Before any mutation, confined_entry checks every output: configured outputs must resolve inside --root (CONFIG on refusal), as must relative --out-dir paths (USAGE on refusal); an explicit absolute --out-dir authorizes its own output root. Internal parent links and missing targets remain usable; a link as an output itself is refused with the same exit. Each output is published through scripts/atomic_write.py, so a failed write leaves the earlier file whole. A link swapped after a check is not caught.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_idempotence.py
"""

from __future__ import annotations

import argparse
import json
import os
import runpy
import sys
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(_HERE))
WHO = "export_showcase_static"
# The read model lives in the domain (src/backend/showcase), reused by the live
# API (api/rest_fastapi/showcase_api.py) and this static export — one source of
# truth, so the snapshot matches the live JSON byte-for-byte in shape.
_imports = runpy.run_path(str(Path(ROOT) / "scripts" / "import_paths.py"))
project_imports = _imports["project_imports"]
with project_imports(str(ROOT)):
    import config_loader
    import corpus_level
    import optional_import
    from atomic_write import write_if_changed
    from exit_codes import ExitCode, finish, path_argument, report
    from git_tree import PathEscape, confined_entry

# The showcase domain is product-specific: a project that left it out (or has no
# backend package) lacks exactly these modules. An ImportError raised by anything
# else, the domain's own files included, is a failure, not an absence.
_SHOWCASE_MODULES = ("backend.showcase", "backend")


def _declared_frontend_public(root: str) -> str | None:
    """`<layers.frontend.root>/<stack>/public`, or None if no frontend is declared.

    Derived, never hardcoded: copier prunes the un-chosen stack, so the single
    stack directory this used to name literally did not exist in most generated
    projects — and because the exporter CREATES its output dir, running it there
    silently resurrected a stack the user had declined (check_structure then
    reports it as an undeclared stack).
    """
    try:
        manifest = config_loader.read(root)
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- an absent manifest declares no frontend to export
        return None
    values = config_loader.resolve(
        manifest,
        config_loader.rows(
            ("layers", "frontend", "stack"), ("layers", "frontend", "root")
        ),
        config_loader.CONFIG_FILE,
    )
    stack = values[("layers", "frontend", "stack")]
    if not stack:
        return None
    return os.path.join(values[("layers", "frontend", "root")], stack, "public")


def _write_json(path: str, obj: object) -> None:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    write_if_changed(path, text)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Snapshot the showcase read model to static JSON + llms.txt so the "
        "frontend can run with no backend (static hosting, e.g. GitHub "
        "Pages). Run after build_corpus + link_corpus."
    )
    ap.add_argument(
        "--root",
        type=path_argument,
        default=ROOT,
        help="repo root (default: this repo)",
    )
    ap.add_argument(
        "--out-dir",
        type=path_argument,
        default=None,
        help="output dir = the frontend's static assets (default: the "
        "public/ dir of the frontend declared in "
        "config/project.json layers.frontend)",
    )
    ap.add_argument(
        "--base-url",
        default="",
        help="site base for wiki and llms.txt links (e.g. /my-project); default: site root",
    )
    args = ap.parse_args(argv)
    args.root = os.path.abspath(args.root)

    if not os.path.isdir(args.root):
        return report(
            ExitCode.USAGE,
            "export_showcase_static: the root is not an existing directory",
            config_loader.checkout_name(args.root),
            "pass --root a checkout directory that exists, then rerun",
        )
    try:
        with project_imports(ROOT):
            from backend.showcase import load_showcase, to_jsonable
    except ImportError as exc:
        if optional_import.absent_module(exc, _SHOWCASE_MODULES) is None:
            return report(
                ExitCode.FAILED,
                "export_showcase_static: the showcase domain failed to import",
                "%s: %s (raised at %s)"
                % (
                    type(exc).__name__,
                    exc,
                    optional_import.failure_site(exc, args.root),
                ),
                "fix that file; the job skips only when backend.showcase is absent",
            )
        # Without the domain there is nothing to snapshot. Skip gracefully (like the
        # optional contract checks) rather than fail.
        sys.stderr.write(
            "export_showcase_static skipped (backend.showcase unavailable: %s)\n" % exc
        )
        return ExitCode.OK

    try:
        declared_out = _declared_frontend_public(args.root)
        out_dir = args.out_dir or declared_out
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "%s: the manifest cannot be used" % WHO,
            "; ".join(exc.lines),
            "repair config/project.json, resolving any hunk, then rerun",
        )
    if out_dir is None:
        # Backend-only project (frontend_stack: none). Nothing to snapshot FOR;
        # skip like the absent-showcase branch above rather than inventing a path.
        sys.stderr.write(
            "export_showcase_static skipped "
            "(no frontend declared in config/project.json)\n"
        )
        return ExitCode.OK

    out = out_dir if os.path.isabs(out_dir) else os.path.join(args.root, out_dir)
    api = os.path.join(out, "api")
    # An explicit absolute output authorizes that directory; project-relative
    # spellings and manifest paths must stay under the project root.
    boundary = out if args.out_dir and os.path.isabs(args.out_dir) else args.root
    outputs = [
        os.path.join(api, name + ".json")
        for name in (
            "overview",
            "features",
            "principles",
            "models",
            "practices",
            "profiles",
            "checks",
            "setup",
            "wiki/tree",
            "wiki/nodes",
        )
    ] + [os.path.join(out, name) for name in ("llms.txt", "llms-full.txt")]
    try:
        destinations = {
            path: confined_entry(boundary, path, refuse_link=True) for path in outputs
        }
    except PathEscape as exc:
        return report(
            ExitCode.USAGE if args.out_dir else ExitCode.CONFIG,
            "%s: an output is not confined (%s)"
            % (WHO, config_loader.shown(str(exc), bare=True)),
            "--out-dir" if args.out_dir else "config/project.json layers.frontend",
            "keep project-relative outputs inside the project without escaping "
            "links, or supply an explicit absolute --out-dir",
        )

    try:
        served = config_loader.served_visibilities(args.root)
    except config_loader.ConfigError as exc:
        # resolve has already written a refused value's own line; a file that
        # cannot be read is named here. Nothing is written either way.
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "%s: the levels a served node may carry cannot be read" % WHO,
            "; ".join(exc.lines)
            or "corpus.served_visibilities in %s"
            % (exc.path or config_loader.CONFIG_FILE),
            "set corpus.served_visibilities to members of %s, then rerun; nothing was written"
            % ", ".join(config_loader.VISIBILITY_ORDER),
        )
    try:
        sc = load_showcase(
            args.root,
            served_visibilities=served,
            config=config_loader,
            levels=corpus_level,
        )
    except config_loader.ConfigError as exc:
        # An unreadable or unusable corpus, or one with no record of what its
        # build left out, cannot be judged: nothing is written.
        return report(
            ExitCode.CONFIG,
            "%s: the corpus cannot be judged" % WHO,
            "; ".join(exc.lines) or exc.path,
            "rebuild the corpus with scripts/jobs/build_corpus.py, then rerun; nothing was written",
        )

    # The read model permits an absent corpus for a live empty view; a snapshot
    # needs its node list before publishing any endpoint.
    try:
        with open(
            os.path.join(args.root, "wiki", "corpus.json"), encoding="utf-8-sig"
        ) as fh:
            corpus = json.load(fh)
    except (OSError, ValueError, RecursionError) as exc:
        return report(
            ExitCode.USAGE,
            "%s: the corpus cannot be read" % WHO,
            "wiki/corpus.json (%s)" % exc,
            "run scripts/jobs/build_corpus.py and scripts/jobs/link_corpus.py, then rerun",
        )

    def write_json(path: str, obj: object) -> None:
        """Write to the destination returned by the batch preflight."""
        _write_json(destinations[path], obj)

    with sc.reading():
        # 1) Single object/list endpoints — mirror showcase_api.py exactly.
        write_json(os.path.join(api, "overview.json"), to_jsonable(sc.overview()))
        write_json(os.path.join(api, "features.json"), to_jsonable(list(sc.features())))
        write_json(
            os.path.join(api, "principles.json"), to_jsonable(list(sc.principles()))
        )
        write_json(
            os.path.join(api, "models.json"), to_jsonable(list(sc.model_adapters()))
        )
        write_json(
            os.path.join(api, "practices.json"), to_jsonable(list(sc.practice_items()))
        )
        write_json(
            os.path.join(api, "profiles.json"), to_jsonable(list(sc.domain_profiles()))
        )
        write_json(os.path.join(api, "checks.json"), to_jsonable(list(sc.checks())))
        write_json(os.path.join(api, "setup.json"), to_jsonable(list(sc.setup_steps())))
        write_json(
            os.path.join(api, "wiki", "tree.json"), to_jsonable(list(sc.doc_tree()))
        )

        # 2) Per-node detail (incl. rendered markdown) for every corpus node, as one
        #    map the client fetches once. This replaces the dynamic /api/wiki/node?id=
        #    and powers client-side search — there is no server to query on static hosting.
        #    Tradeoff: one file holds the whole corpus (grows linearly; ~1MB for a few
        #    hundred nodes), fetched on the first wiki/search interaction and cached.
        #    Fine while the corpus is repo-bounded; if it ever matters, shard into
        #    per-node files (mirroring /api/wiki/node) + a small separate search index.
        nodes: dict = {}
        for n in corpus.get("nodes", []):
            nid = n.get("node_id")
            detail = sc.node(nid)
            # None for a node outside corpus.served_visibilities too: the read
            # model never holds one, so a hidden node is absent from the
            # snapshot.
            if detail is None:
                continue
            payload = to_jsonable(detail)
            payload["markdown"] = sc.markdown(nid, base_url=args.base_url)
            nodes[nid] = payload
        write_json(os.path.join(api, "wiki", "nodes.json"), nodes)

        # 3) Agent front door, colocated with the deployed site so it resolves under
        #    the static base (e.g. /my-project/llms.txt).
        # The corpus-graph link must point at the snapshot file, not the live route.
        for name, text in (
            ("llms.txt", sc.llms_index(args.base_url, tree_url="/api/wiki/tree.json")),
            ("llms-full.txt", sc.llms_full(args.base_url)),
        ):
            p = destinations[os.path.join(out, name)]
            write_if_changed(p, text)

    rel = os.path.relpath(out, args.root)
    print(
        "wrote static showcase -> %s/ (overview/features/principles/models/practices/profiles/checks/setup/tree + "
        "%d nodes in wiki/nodes.json + llms.txt/llms-full.txt)" % (rel, len(nodes))
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
