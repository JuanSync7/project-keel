#!/usr/bin/env python3
"""
title: check_toolchain — the configured Node major, and the versions CI installs
kind: script
layer: n/a
summary: Checks that the installed Node has the major version config/project.json `toolchain` asks for, before npm installs anything. The mode `versions` prints the Node and Python versions for CI to install, and `python_next` when `toolchain.python_next` is set.

A wrong, absent or unreadable Node is FAILED, a refused setting is CONFIG and an
unknown mode is USAGE. The CI step appends the printed lines to `$GITHUB_OUTPUT`, so
a workflow never holds a version of its own. 3.6-safe, because `make fe-install` may
run it under an old interpreter.
"""

import argparse
import os
import re
import subprocess
import sys

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import check_python_version  # noqa: E402
import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402
from child_env_entry import child_env_errors  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)
_KEYS = (
    ("toolchain", "node_major"),
    ("toolchain", "python"),
    ("toolchain", "python_next"),
)
_NEWEST = ("canary", "python_newest")
_NODE = ["node", "--version"]
# `node --version` prints `v<major>.<minor>.<patch>`, a pre-release or build
# suffix after it (Node's documented release format). 3.6 has no stdlib version
# class, and only the major is compared, so the grammar is anchored whole.
_NODE_VERSION = re.compile(r"\Av(\d+)\.(\d+)\.(\d+)([-+][0-9A-Za-z.+-]*)?\Z")


def _run(argv):
    """(exit status, stdout) of *argv*; FileNotFoundError when it is absent."""
    done = subprocess.run(
        argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=build_child_env()
    )
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _parse(argv):
    parser = argparse.ArgumentParser(
        prog="scripts/check_toolchain.py",
        description="Check the Node on PATH against config/project.json "
        "toolchain.node_major, or print the configured versions for CI.",
    )
    parser.add_argument(
        "mode",
        choices=("node", "versions"),
        help="node: refuse a Node whose major is not toolchain.node_major; "
        "versions: print node=<major>, python=<version>, and python_next=<version> when set for $GITHUB_OUTPUT.",
    )
    parser.add_argument(
        "--python",
        choices=("configured", "floor", "newest"),
        default="configured",
        help="which Python `versions` prints: toolchain.python, the "
        "requires-python floor or canary.python_newest.",
    )
    return parser.parse_args(argv)


def _node(major, runner):
    where = "`node --version` on PATH"
    fix = (
        "install Node %d, or change config/project.json toolchain.node_major "
        "and the lockfiles with it" % major
    )
    try:
        status, text = runner(list(_NODE))
    except OSError as exc:
        return report(ExitCode.FAILED, "node cannot be run (%s)" % exc, where, fix)
    if status != 0:
        return report(ExitCode.FAILED, "node --version exited %d" % status, where, fix)
    found = _NODE_VERSION.match(text.strip())
    if found is None:
        return report(
            ExitCode.FAILED,
            "node --version printed %r, which is not v<major>.<minor>.<patch>"
            % text.strip(),
            where,
            fix,
        )
    have = int(found.group(1))
    if have != major:
        return report(
            ExitCode.FAILED,
            "node major is %d, and config/project.json toolchain.node_major is %d"
            % (have, major),
            where,
            fix,
        )
    sys.stdout.write("check_toolchain: node %s is major %d\n" % (text.strip(), major))
    return ExitCode.OK


@child_env_errors
def main(argv=None, runner=None, loaded=None):
    try:
        args = _parse(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        # argparse ends the process itself: status 0 after --help, and a usage
        # error it has already written to stderr otherwise.
        if not exc.code:
            return ExitCode.OK
        return report(
            ExitCode.USAGE,
            "argparse refused the arguments above",
            "the command line",
            "call it as `check_toolchain.py node` or `check_toolchain.py versions`",
        )
    try:
        if loaded is None:
            loaded = config_loader.read(ROOT)
        keys = _KEYS + ((_NEWEST,) if args.python == "newest" else ())
        values = config_loader.resolve(
            loaded, config_loader.rows(*keys), config_loader.CONFIG_FILE
        )
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the toolchain settings are refused",
            "; ".join(exc.lines),
            "fix the toolchain block of config/project.json, then rerun",
        )
    major, python = values[_KEYS[0]], values[_KEYS[1]]
    if args.python == "newest":
        python = values[_NEWEST]
    elif args.python == "floor":
        python = "%d.%d" % check_python_version.required_min(ROOT)
    if args.mode == "versions":
        sys.stdout.write("node=%d\npython=%s\n" % (major, python))
        if values[_KEYS[2]] is not None:
            sys.stdout.write("python_next=%s\n" % values[_KEYS[2]])
        return ExitCode.OK
    return _node(major, _run if runner is None else runner)


if __name__ == "__main__":
    finish(main())
