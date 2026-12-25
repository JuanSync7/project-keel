#!/usr/bin/env python3
"""
title: Rebuild index job
kind: script
layer: n/a
summary: Deterministic job — regenerates a doc index with the shared sorted walk. Unreadable sources exit USAGE and failed publication FAILED, naming the path. An explicit absolute output file authorizes its parent directory; relative outputs stay under the project root. Escapes exit USAGE before writing. Internal parent links are allowed and a link as the output itself is refused (USAGE); checks judge paths at call time. The index is published through scripts/atomic_write.py, so a failed write leaves the earlier file whole.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_idempotence.py
"""

from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import changed_cache  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
from atomic_write import write_if_changed  # noqa: E402
from exit_codes import ExitCode, finish, path_argument, report  # noqa: E402
from git_tree import PathEscape, confined_entry  # noqa: E402
from module_identity import register_module  # noqa: E402


def _title_of(md_path: str, root: str = ROOT) -> str:
    """Read the frontmatter title, falling back to the path under root."""
    try:
        with open(md_path, encoding="utf-8-sig") as fh:
            fields = corpus_level.frontmatter_keys(fh.read())
    except (OSError, ValueError) as exc:
        raise ValueError(
            "%s: cannot read README as UTF-8 (%s)" % (md_path, exc)
        ) from exc
    title = fields.get("title", "") if fields else ""
    if len(title) >= 2 and title[0] in "\"'" and title[-1] == title[0]:
        title = title[1:-1]
    return title or os.path.relpath(md_path, root)


def build_index(root: str, output_dir: str | None = None) -> str:
    """Index READMEs under `root`, linking from `output_dir` or the root for stdout."""
    root = os.path.realpath(root)
    output_dir = os.path.realpath(output_dir) if output_dir is not None else root
    rows = []
    # The trees the checkout declares left out hold no document of this project.
    left_out = changed_cache.left_out_trees(root).dirs
    for dirpath, dirnames, filenames in corpus_level.sorted_tree(root, left_out):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        if "README.md" in filenames:
            p = os.path.join(dirpath, "README.md")
            rows.append(
                "- [%s](%s) — %s"
                % (
                    os.path.relpath(dirpath, root) or ".",
                    os.path.relpath(p, output_dir),
                    _title_of(p, root),
                )
            )
    rows.sort()
    return "# Doc index\n\n" + "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Regenerate a Markdown document index from the project tree."
    )
    ap.add_argument("--root", default=ROOT, help="tree to index (default: repo root)")
    ap.add_argument(
        "--out",
        type=path_argument,
        default="-",
        help="output file, or '-' for stdout",
    )
    ap.add_argument(
        "--link-base",
        type=path_argument,
        default=None,
        help="folder links are relative to (default: output folder, or root for stdout)",
    )
    args = ap.parse_args(argv)
    if not os.path.isdir(args.root):
        return report(
            ExitCode.USAGE,
            "rebuild_index: --root is not a directory",
            config_loader.checkout_name(args.root),
            "pass an existing project root",
        )
    try:
        out = None
        if args.out != "-":
            boundary = (
                os.path.dirname(args.out) if os.path.isabs(args.out) else args.root
            )
            out = confined_entry(boundary, args.out, refuse_link=True)
        link_base = args.link_base
        if link_base is not None and not os.path.isabs(link_base):
            link_base = os.path.join(args.root, link_base)
        if link_base is None and out is not None:
            link_base = os.path.dirname(out)
        index = build_index(args.root, link_base)
    except PathEscape as exc:
        return report(
            ExitCode.USAGE,
            "rebuild_index: output escapes its root",
            str(exc),
            "keep relative --out inside --root or choose an explicit absolute output",
        )
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "rebuild_index: refused before any file was indexed",
            str(exc),
            "correct the config file it names, then run it again",
        )
    except (OSError, ValueError) as exc:
        return report(
            ExitCode.USAGE,
            "rebuild_index: the index source cannot be read",
            str(exc),
            "repair the named README or directory, then rerun",
        )
    if out is None:
        sys.stdout.write(index)
    else:
        try:
            write_if_changed(out, index)
        except OSError as exc:
            return report(
                ExitCode.FAILED,
                "rebuild_index: the index could not be published",
                "%s (%s)" % (args.out, exc),
                "restore output directory access and free space, then rerun",
            )
        print("wrote %s" % args.out)
    return ExitCode.OK


register_module(__name__, __file__)

if __name__ == "__main__":
    finish(main())
