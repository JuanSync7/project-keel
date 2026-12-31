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
is the only reader of `.agent-kit-lock.json`. It is third-party code, kept as released:
this script runs it only when its sha256 is the one below, taken from the commit beside
it.

`--check` asks that tool's own functions what drifted and starts no process. It compares
the copies with the lock, so it cannot see a copy and a lock edited together. With no
ITEM the copies are compared with agent-kit itself, and the tool's status is this
script's: 4 a newer version is out, 5 the source could not be reached. Bytecode that a
page's own script leaves is no finding, and is removed before the tool runs. No pinned
item is OK.
"""

import argparse
import hashlib
import os
import posixpath
import runpy
import subprocess
import sys
import tempfile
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
LOCK = ".agent-kit-lock.json"
# The most the weekly canary waits for a source that hangs; its job allows 10 minutes.
FETCH_SECONDS = 300
_CACHE = "__pycache__"


def _parse(argv):
    parser = argparse.ArgumentParser(
        prog="scripts/agent_kit.py",
        description="Take an item of agent-kit at a version, or check the copies.",
    )
    parser.add_argument(
        "item",
        nargs="?",
        default="",
        help="<id>@<version> to copy; leave it out to compare the copies with "
        "agent-kit and ask for newer versions",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail on a copy that is not as the lock records; no network",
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


def _load(root):
    # Its entry block does not run under this name.
    return runpy.run_path(str(Path(root) / TOOL), run_name="agent_kit_sync")


def _under(folder):
    """(links, caches) at or under *folder*, as absolute paths: each symbolic link,
    never entered, and each file Python itself wrote beside a page's script."""
    links = [folder] if folder.is_symlink() else []
    caches = []
    if not links:
        for here, dirs, files in os.walk(str(folder)):
            for name in dirs + files:
                path = Path(here) / name
                if path.is_symlink():
                    links.append(path)
                elif path.parent.name == _CACHE and name.endswith(".pyc"):
                    caches.append(path)
    return links, caches


def _links(root, items):
    """One line for each symbolic link at, above or under a locked folder: what it
    holds is somewhere else, so no hash here says anything about it."""
    found = [Path(root) / part for part in (".agents", SKILLS)]
    links = [path for path in found if path.is_symlink()]
    for item in items:
        links += _under(Path(root) / item["into"])[0]
    return [
        "%s is a symbolic link" % path.relative_to(root).as_posix()
        for path in sorted(set(links))
    ]


def _drift(root, tool, item):
    """The tool's own findings on one locked copy, less the bytecode that running a
    page's script leaves: the tool counts it as a file added."""
    folder = Path(root) / item["into"]
    caches = {path.relative_to(folder).as_posix() for path in _under(folder)[1]} - set(
        item["files"]
    )
    ignored = {
        "%s: %s/%s was added; the copy holds only the item's files"
        % (item["id"], item["into"], name)
        for name in caches
    }
    return [line for line in tool["drift"](str(root), item) if line not in ignored]


def _clear_caches(root, items):
    """Remove that bytecode, and a folder it leaves empty, so that the tool, which
    refuses a copy with a file added, can run. The caller has refused links."""
    for item in items:
        for path in _under(Path(root) / item["into"])[1]:
            if path.relative_to(Path(root) / item["into"]).as_posix() in item["files"]:
                continue
            path.unlink()
            if not any(path.parent.iterdir()):
                path.parent.rmdir()


def _findings(root, tool, items):
    """What differs between the copies and the lock, in the tool's own words, then
    each link, and each copy that no lock row names."""
    found = [line for item in items for line in _drift(root, tool, item)]
    found += _links(root, items)
    locked = {item["into"] for item in items}
    for stamp in sorted((Path(root) / SKILLS).glob("*/" + tool["STAMP"])):
        into = stamp.parent.relative_to(root).as_posix()
        if into not in locked:
            found.append("%s: a copy that %s does not list" % (into, tool["LOCK"]))
    return found


def intact_folders(root):
    """The absolute folder of each item under `.agents/skills/` that is as the lock
    of *root* records it: scripts/changed_cache.py `left_out_trees` leaves these out
    of every walk, because nobody may edit a page to meet a rule of this project.

    A folder with any finding is not in the answer, so each gate judges it. An
    altered tool or an unreadable lock gives none, and `--check` says why.
    """
    root = Path(os.path.realpath(str(root)))
    if not (root / LOCK).is_file() or _tool_fault(root):
        return ()
    tool = _load(root)
    try:
        items = tool["read_lock"](str(root))["items"]
    except tool["Cannot"]:  # noqa: DROP001 -- no folder is left out, the strict answer
        return ()
    return tuple(
        sorted(
            str(root / item["into"])
            for item in items
            if posixpath.dirname(item["into"]) == SKILLS
            and not _links(root, [item])
            and not _drift(root, tool, item)
        )
    )


def _judge(root):
    """(problem, tool, items) of the kept tool, the lock and the copies: *problem* is
    None, or what is wrong and the words for it, for `_say`."""
    fault = _tool_fault(root)
    if fault:
        return ("tool", fault), None, []
    tool = _load(root)
    try:
        items = tool["read_lock"](str(root))["items"]
        found = _findings(root, tool, items)
    except (tool["Cannot"], OSError) as exc:
        return ("lock", str(exc)), tool, []
    return ("copies", "; ".join(found)) if found else None, tool, items


def _say(problem):
    kind, words = problem
    if kind == "tool":
        return report(
            ExitCode.FAILED,
            "agent_kit: the tool was not run",
            "%s %s" % (TOOL, words),
            "restore it with git; it is agent-kit's tools/agent-kit-sync at commit "
            + TOOL_COMMIT,
        )
    if kind == "lock":
        return report(
            ExitCode.USAGE,
            "agent_kit: the pinned copies cannot be judged",
            words,
            "restore the lock and the copies with git, then run it again",
        )
    return report(
        ExitCode.FAILED,
        "agent_kit: a pinned copy is not the released one",
        words,
        "restore it with git, or remove what was added; to change a page, open an "
        "issue on agent-kit",
    )


def _check(root):
    problem, _tool, items = _judge(root)
    if problem:
        return _say(problem)
    print("agent_kit: %d pinned item(s), each as the lock records" % len(items))
    return ExitCode.OK


def _refused(exc):
    conflict = config_loader.is_conflict(exc.__cause__ or exc)
    return report(
        ExitCode.USAGE if conflict else ExitCode.CONFIG,
        "agent_kit: the tool was not run, its environment is refused",
        str(exc),
        "correct what the line names, then run it again",
    )


def _copy(root, item):
    """Copy *item* into its folder: the tool's status."""
    try:
        env = build_child_env()
    except ChildEnvError as exc:
        return _refused(exc)
    problem, _tool, items = _judge(root)
    if problem:
        return _say(problem)
    _clear_caches(root, items)
    command = [sys.executable, str(root / TOOL), "sync", item, str(root)]
    name = item.split("@")[0]
    # The tool keeps a locked item where it is, so only a first copy is placed.
    if name not in {row["id"] for row in items}:
        command += ["--into", "%s/%s" % (SKILLS, name)]
    # The tool bounds each git command it starts: its --timeout, 300 seconds.
    return passthrough(subprocess.run(command, env=env).returncode)


def _online(root):
    """Compare the copies with agent-kit itself, then ask for newer versions.

    The lock is a file of this repository, so an edited copy beside an edited lock
    passes the offline check. Here each item is copied again from agent-kit into an
    empty folder, and its new lock row must be the row this repository holds.
    """
    try:
        env = build_child_env()
    except ChildEnvError as exc:
        return _refused(exc)
    problem, tool, items = _judge(root)
    if problem:
        return _say(problem)
    if not items:
        print("agent_kit: no pinned item, so nothing to compare")
        return ExitCode.OK
    _clear_caches(root, items)
    with tempfile.TemporaryDirectory(prefix="agent-kit.") as scratch:
        kit = os.path.join(scratch, "kit.git")
        # One fetch serves every item, so one limit bounds the whole wait.
        fetch = ["git", "clone", "--quiet", "--bare", "--", tool["DEFAULT_SOURCE"], kit]
        try:
            fetched = subprocess.run(fetch, env=env, timeout=FETCH_SECONDS).returncode
        except subprocess.TimeoutExpired:
            print("agent_kit: no answer in %d seconds" % FETCH_SECONDS)
            fetched = None
        # With nothing fetched the tool finds no source there and says so: status 5.
        source = kit if fetched == 0 else os.path.join(scratch, "absent")
        run = [sys.executable, str(root / TOOL), "sync"]
        asked = subprocess.run([*run, "--check", str(root), "--from", source], env=env)
        if fetched != 0 or asked.returncode not in (tool["OK"], tool["NEWER"]):
            return passthrough(asked.returncode)
        found = []
        for item in items:
            fresh = os.path.join(scratch, item["id"])
            os.mkdir(fresh)
            wanted = "%s@%s" % (item["id"], item["version"])
            again = [*run, wanted, fresh, "--from", source, "--into", item["into"]]
            done = subprocess.run(again, env=env, stdout=subprocess.DEVNULL)
            if done.returncode:
                return passthrough(done.returncode)
            [row] = tool["read_lock"](fresh)["items"]
            if dict(row, source=tool["DEFAULT_SOURCE"]) != item:
                found.append("%s: its row in %s is not the release's" % (wanted, LOCK))
    if found:
        return _say(("copies", "; ".join(found)))
    return passthrough(asked.returncode)


def main(argv=None, root=None):
    """Copy an item, compare the copies with agent-kit, or with --check judge them
    offline."""
    args = _parse(argv)
    if args.check and args.item:
        return report(
            ExitCode.USAGE,
            "agent_kit: --check takes no item",
            args.item,
            "give one or the other",
        )
    root = Path(ROOT if root is None else root).resolve()
    if args.check:
        return _check(root)
    return _copy(root, args.item) if args.item else _online(root)


if __name__ == "__main__":
    finish(main())
