#!/usr/bin/env python3
"""
title: Build llms.txt job
kind: script
layer: n/a
summary: Deterministically write wiki/llms.txt + wiki/llms-full.txt from the corpus, each published atomically through a sibling temporary file; a refused manifest writes neither, exiting 2 for a hunk and 14 otherwise. An explicit absolute --out-dir authorizes that directory; relative outputs are confined to --root. Escapes exit USAGE before either file is written. A present corpus that cannot be read as a JSON object with a usable node list, including string or null paths, exits CONFIG before replacing either export. An unlistable visibility-chain directory exits CONFIG naming that directory before replacing either export. Internal links and missing targets are allowed; checks judge paths at call time.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_idempotence.py
"""

from __future__ import annotations

import argparse
import os
import runpy
import sys
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(_HERE))
WHO = "build_llms_txt"
# The rendering logic lives in the domain (src/backend/showcase), reused by both
# the API (live) and this job (static files) — one source of truth.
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Write the agent-facing llms.txt + llms-full.txt from the corpus "
        "(llms.txt convention). Run after build_corpus + link_corpus."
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
        default=os.path.join("wiki"),
        help="output directory (default: wiki/)",
    )
    ap.add_argument(
        "--base-url",
        default="",
        help="absolute site base for links (default: relative)",
    )
    args = ap.parse_args(argv)
    args.root = os.path.abspath(args.root)

    if not os.path.isdir(args.root):
        return report(
            ExitCode.USAGE,
            "build_llms_txt: the root is not an existing directory",
            config_loader.checkout_name(args.root),
            "pass --root a checkout directory that exists, then rerun",
        )
    try:
        with project_imports(ROOT):
            from backend.showcase import load_showcase
    except ImportError as exc:
        if optional_import.absent_module(exc, _SHOWCASE_MODULES) is None:
            return report(
                ExitCode.FAILED,
                "build_llms_txt: the showcase domain failed to import",
                "%s: %s (raised at %s)"
                % (
                    type(exc).__name__,
                    exc,
                    optional_import.failure_site(exc, args.root),
                ),
                "fix that file; the job skips only when backend.showcase is absent",
            )
        # Without the domain there is nothing to render. Skip gracefully (like the
        # optional contract checks) rather than fail.
        sys.stderr.write(
            "build_llms_txt skipped (backend.showcase unavailable: %s)\n" % exc
        )
        return ExitCode.OK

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
    out_dir = (
        args.out_dir
        if os.path.isabs(args.out_dir)
        else os.path.join(args.root, args.out_dir)
    )
    boundary = out_dir if os.path.isabs(args.out_dir) else args.root
    try:
        outputs = [
            confined_entry(boundary, os.path.join(out_dir, name), refuse_link=True)
            for name in ("llms.txt", "llms-full.txt")
        ]
    except PathEscape as exc:
        return report(
            ExitCode.USAGE,
            "build_llms_txt: output escapes its root",
            config_loader.shown(str(exc), bare=True),
            "keep relative outputs inside --root or choose an explicit absolute --out-dir",
        )
    for path in outputs:
        os.makedirs(os.path.dirname(path), exist_ok=True)

    index = sc.llms_index(args.base_url)
    full = sc.llms_full(args.base_url)
    for path, text in zip(outputs, (index, full), strict=True):
        write_if_changed(path, text.encode("utf-8"))
    rel = os.path.relpath(out_dir, args.root)
    print(
        "wrote %s/llms.txt (%d bytes) + %s/llms-full.txt (%d bytes)"
        % (rel, len(index), rel, len(full))
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
