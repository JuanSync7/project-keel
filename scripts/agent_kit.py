#!/usr/bin/env python3
"""
title: agent_kit — the pinned agent-kit pages: take one at a version, check that none was edited
kind: script
layer: n/a
summary: `make agent-kit ITEM=<id>@<version>` copies one playbook, rule package or standard of the public repository agent-kit into `.agents/skills/<id>/`. `make check-agent-kit`, part of `make verify`, fails when a copy was edited. It needs no network.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/unit/scripts/test_agent_kit.py

The write is in the child process it starts.

That child is agent-kit's own tool, `.agents/agent-kit-sync`. It does the copying and
is the only reader of `.agent-kit-lock.json`. It is third-party code, kept as released: this script runs it
only when its sha256 is the one below, taken from the commit beside it.

`--check` asks that tool's own functions what drifted, and starts no git, so it answers
the same offline. A copy whose lock row is gone is a finding too. No pinned item is OK.
With no ITEM the tool also asks the source for a newer version, and its status is this
script's: 4 a newer version is out, 5 the source could not be reached.
"""

import argparse
import hashlib
import os
import runpy
import subprocess
import sys
from pathlib import Path

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import config_loader  # noqa: E402
from child_env import ChildEnvError, build_child_env  # noqa: E402
from exit_codes import ExitCode, finish, passthrough, report  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)
# Taken together from one commit of https://github.com/JuanSync7/agent-kit.
TOOL_COMMIT = "170ba963aa3d472b2440e7a74f0368049ffdedc6"
TOOL_SHA256 = "9fbf747408c1e50faaa9fed148ae20e40043366a96abc7192026703e3923dd2c"
TOOL = ".agents/agent-kit-sync"
# Where agent tools look for a skill, and where AGENTS.md sends a reader.
SKILLS = ".agents/skills"


def _parse(argv):
    parser = argparse.ArgumentParser(
        prog="scripts/agent_kit.py",
        description="Take an item of agent-kit at a version, or check the copies.",
    )
    parser.add_argument(
        "item",
        nargs="?",
        default="",
        help="<id>@<version> to copy; leave it out to check the copies and ask "
        "agent-kit for newer versions",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail on an edited, missing, added or unrecorded copy; no network",
    )
    return parser.parse_args(argv)


def _tool_fault(root):
    """Why the tool may not run, or an empty string."""
    try:
        data = (Path(root) / TOOL).read_bytes()
    except OSError as exc:
        return "cannot be read (%s)" % (exc.strerror or type(exc).__name__)
    if hashlib.sha256(data).hexdigest() != TOOL_SHA256:
        return "is not the released file: its sha256 differs from TOOL_SHA256"
    return ""


def _findings(root, tool):
    """What differs between the copies and the lock, in the tool's own words,
    then each copy that no lock row names. Also the number of locked items."""
    items = tool["read_lock"](str(root))["items"]
    found = [line for item in items for line in tool["drift"](str(root), item)]
    locked = {item["into"] for item in items}
    for stamp in sorted((Path(root) / SKILLS).glob("*/" + tool["STAMP"])):
        into = stamp.parent.relative_to(root).as_posix()
        if into not in locked:
            found.append("%s: a copy that %s does not list" % (into, tool["LOCK"]))
    return found, len(items)


def _load(root):
    # Its entry block does not run under this name.
    return runpy.run_path(str(Path(root) / TOOL), run_name="agent_kit_sync")


def pinned_files(root):
    """The paths under `.agents/skills/` that the lock of *root* records, relative to
    it. A gate about keel's own style leaves out these and no other file.

    An altered tool or an unreadable lock gives none, so each copy is judged;
    `--check` says why. A row that points outside `.agents/skills/` excuses nothing.
    """
    if _tool_fault(root):
        return frozenset()
    tool = _load(root)
    try:
        items = tool["read_lock"](str(root))["items"]
    except tool["Cannot"]:  # noqa: DROP001 -- no file is excused, the strict answer
        return frozenset()
    return frozenset(
        "%s/%s" % (item["into"], name)
        for item in items
        if item["into"].startswith(SKILLS + "/")
        for name in item["files"]
    )


def _unreadable(exc):
    return report(
        ExitCode.USAGE,
        "agent_kit: the pinned copies cannot be judged",
        str(exc),
        "restore the lock and the copies with git, then run it again",
    )


def _not_run(fault):
    return report(
        ExitCode.FAILED,
        "agent_kit: the tool was not run",
        "%s %s" % (TOOL, fault),
        "restore it with git; it is agent-kit's tools/agent-kit-sync at commit "
        + TOOL_COMMIT,
    )


def _check(root):
    fault = _tool_fault(root)
    if fault:
        return _not_run(fault)
    tool = _load(root)
    try:
        found, count = _findings(root, tool)
    except (tool["Cannot"], OSError) as exc:
        return _unreadable(exc)
    if found:
        return report(
            ExitCode.FAILED,
            "agent_kit: a pinned copy is not the released one",
            "; ".join(found),
            "restore it with git; to change a page, open an issue on agent-kit",
        )
    print("agent_kit: %d pinned item(s), each as released" % count)
    return ExitCode.OK


def _run(root, item):
    try:
        env = build_child_env()
    except ChildEnvError as exc:
        conflict = config_loader.is_conflict(exc.__cause__ or exc)
        return report(
            ExitCode.USAGE if conflict else ExitCode.CONFIG,
            "agent_kit: the tool was not run, its environment is refused",
            str(exc),
            "correct what the line names, then run it again",
        )
    fault = _tool_fault(root)
    if fault:
        return _not_run(fault)
    command = [sys.executable, str(root / TOOL), "sync"]
    if not item:
        command += ["--check", str(root)]
    else:
        tool = _load(root)
        try:
            locked = {row["id"] for row in tool["read_lock"](str(root))["items"]}
        except tool["Cannot"] as exc:
            return _unreadable(exc)
        command += [item, str(root)]
        name = item.split("@")[0]
        # The tool keeps a locked item where it is, so only a first copy is placed.
        if name not in locked:
            command += ["--into", "%s/%s" % (SKILLS, name)]
    # The tool bounds each git command it starts: its --timeout, 300 seconds.
    done = subprocess.run(command, env=env)
    return passthrough(done.returncode)


def main(argv=None, root=None):
    """Copy an item, ask for newer versions, or with --check judge the copies."""
    args = _parse(argv)
    if args.check and args.item:
        return report(
            ExitCode.USAGE,
            "agent_kit: --check takes no item",
            args.item,
            "give one or the other",
        )
    root = Path(ROOT if root is None else root).resolve()
    return _check(root) if args.check else _run(root, args.item)


if __name__ == "__main__":
    finish(main())
