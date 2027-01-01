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

`--check` asks that tool's own functions what drifted, and git which bytecode it tracks.
It compares the copies with the lock, so it cannot see a copy and a lock edited together.
With no ITEM the copies are compared with agent-kit itself: 4 a newer version is out, 5
the fetch failed, and only then 5. Bytecode that a page's own script leaves is no
finding, and is removed before the tool runs; bytecode git tracks is one, because Python
can run it in place of the page's script. No pinned item is OK.

Every path reads this repository's lock through `_rows`, which refuses a row this script would not
have written, before a name in it reaches a file or a command.
"""

import argparse
import hashlib
import os
import runpy
import string
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import config_loader
import git_tree
from child_env import ChildEnvError, build_child_env
from exit_codes import ExitCode, finish, passthrough, report

ROOT = os.path.dirname(_SCRIPTS)
# Taken together from one commit of https://github.com/JuanSync7/agent-kit.
TOOL_COMMIT = "170ba963aa3d472b2440e7a74f0368049ffdedc6"
TOOL_SHA256 = "9fbf747408c1e50faaa9fed148ae20e40043366a96abc7192026703e3923dd2c"
TOOL = ".agents/agent-kit-sync"
# Where agent tools look for a skill, and where AGENTS.md sends a reader.
SKILLS = ".agents/skills"
LOCK = ".agent-kit-lock.json"
# Declared for scripts/jobs/conflict_guard.py: a copier job reaches this module
# through changed_cache, and refuses when an update leaves one of these conflicted.
PROJECT_READS = (".agent-kit-lock.json", ".agents/agent-kit-sync")
PROJECT_PATHS_NOT_READ = (
    ("scripts/agent_kit.py", "this program's own name in its usage line, never opened"),
)
# The most a comparison waits for a source that hangs; its CI job allows 10 minutes.
FETCH_SECONDS = 300
_CACHE = "__pycache__"
_BYTECODE = ".pyc"
_ID = frozenset(string.ascii_letters + string.digits + "_.-")
_DIGITS = frozenset(string.digits + ".")
_LONGEST = 100


class LockFault(Exception):
    """The lock is not one this script wrote, so nothing it names is used."""


def _parse(argv: Optional[List[str]]) -> argparse.Namespace:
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


def _tool_fault(root: Union[str, Path]) -> str:
    """Why the tool may not run, or an empty string."""
    try:
        data = (Path(root) / TOOL).read_bytes()
    except OSError as exc:
        return "cannot be read (%s)" % (exc.strerror or type(exc).__name__)
    if hashlib.sha256(data).hexdigest() != TOOL_SHA256:
        return "is not the released file: its sha256 differs from TOOL_SHA256"
    return ""


def _load(root: Path) -> Dict[str, Any]:
    # Its entry block does not run under this name.
    return runpy.run_path(str(Path(root) / TOOL), run_name="agent_kit_sync")


def _is_id(text: object) -> bool:
    return (
        isinstance(text, str)
        and 0 < len(text) <= _LONGEST
        and text[0].isalnum()
        and _ID.issuperset(text)
    )


def _is_version(tool: Dict[str, Any], text: object) -> bool:
    # The length first: Python refuses to read a number of thousands of digits.
    return (
        isinstance(text, str)
        and len(text) <= _LONGEST
        and _DIGITS.issuperset(text)
        and tool["version_key"](text) is not None
    )


def _row_fault(tool: Dict[str, Any], row: Dict[str, Any], seen: Set[str]) -> str:
    """Why *row*, which the tool's own reader accepts, is refused, or an empty
    string. *seen* holds the ids of the rows above it."""
    name = row["id"]
    if not _is_id(name):
        return "the id %r is not a plain name" % name[:_LONGEST]
    if name in seen:
        return "%s has two rows" % name
    if not _is_version(tool, row["version"]):
        return "%s has a version that is not numbers and dots" % name
    if row["into"] != "%s/%s" % (SKILLS, name):
        return "%s is not placed at %s/%s" % (name, SKILLS, name)
    texts = [row[key] for key in ("tag", "commit", "source", "tag_prefix")]
    if not all(text.isprintable() for text in [*texts, *row["files"]]):
        return "%s holds text that cannot be printed" % name
    if any(file.endswith(_BYTECODE) for file in row["files"]):
        return "%s lists bytecode as a file of the page" % name
    return ""


def _rows(root: Path, tool: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The rows of the lock, each safe to use, or LockFault. Every path of this
    script reads the lock here."""
    if (Path(root) / LOCK).is_symlink():
        raise LockFault("%s is a symbolic link" % LOCK)
    try:
        rows: List[Dict[str, Any]] = tool["read_lock"](str(root))["items"]
    except (tool["Cannot"], OSError) as exc:
        raise LockFault(str(exc)) from exc
    except (ValueError, RecursionError) as exc:
        raise LockFault("%s cannot be read (%s)" % (LOCK, type(exc).__name__)) from exc
    seen: Set[str] = set()
    for row in rows:
        fault = _row_fault(tool, row, seen)
        if fault:
            raise LockFault("%s: %s" % (LOCK, fault))
        seen.add(row["id"])
    return rows


def _under(folder: Path) -> Tuple[List[Path], List[Path]]:
    """(links, caches) at or under *folder*, as absolute paths: each symbolic link,
    never entered, and each file Python itself wrote beside a page's script."""
    links = [folder] if folder.is_symlink() else []
    caches = []
    if not links:
        for here, dirs, files in os.walk(str(folder)):
            links += [Path(here) / name for name in dirs + files]
            if os.path.basename(here) == _CACHE:
                caches += [Path(here) / n for n in files if n.endswith(_BYTECODE)]
    links = [path for path in links if path.is_symlink()]
    return links, [path for path in caches if path not in links]


def _links(root: Path, items: List[Dict[str, Any]]) -> List[str]:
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


def _drift(root: Path, tool: Dict[str, Any], item: Dict[str, Any]) -> List[str]:
    """The tool's own findings on one locked copy, less the bytecode that running a
    page's script leaves: the tool counts it as a file added."""
    folder = Path(root) / item["into"]
    ignored = {
        "%s: %s/%s was added; the copy holds only the item's files"
        % (item["id"], item["into"], path.relative_to(folder).as_posix())
        for path in _under(folder)[1]
    }
    return [line for line in tool["drift"](str(root), item) if line not in ignored]


def _tracked_bytecode(
    root: Path, items: List[Dict[str, Any]]
) -> Tuple[List[str], bool]:
    """(findings, answered): each bytecode file git tracks under a locked folder, on
    disk or not. Python can run one in place of the script beside it, and no hash
    covers it. Where git does not answer, what a person committed cannot be told from
    what Python left, so each file on disk is a finding."""
    try:
        held = git_tree.tracked_files(str(root), [item["into"] for item in items])
    except (git_tree.NoGitError, git_tree.GitFailedError):
        caches = [p for item in items for p in _under(Path(root) / item["into"])[1]]
        return [
            "%s is bytecode, and git did not say whether it is committed; remove it"
            % path.relative_to(root).as_posix()
            for path in sorted(caches)
        ], False
    return [
        "%s is bytecode that git tracks" % name
        for name in held
        if name.endswith(_BYTECODE)
    ], True


def _clear_caches(root: Path, items: List[Dict[str, Any]]) -> None:
    """Remove the bytecode running a page's script left, and a folder it leaves empty,
    so that the tool, which refuses a copy with a file added, can run. The caller has
    refused links and bytecode git tracks."""
    for item in items:
        for path in _under(Path(root) / item["into"])[1]:
            path.unlink()
            if not any(path.parent.iterdir()):
                path.parent.rmdir()


def _findings(
    root: Path, tool: Dict[str, Any], items: List[Dict[str, Any]]
) -> List[str]:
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


def intact_folders(root: Union[str, Path]) -> Tuple[str, ...]:
    """The absolute folder of each item under `.agents/skills/` that is as the lock
    of *root* records it: scripts/changed_cache.py `left_out_trees` leaves these out
    of every walk, because nobody may edit a page to meet a rule of this project.

    A folder with any finding is not in the answer, so each gate judges it. An
    altered tool or an unreadable lock gives none, and `--check` says why.
    """
    root = Path(os.path.realpath(str(root)))
    if not os.path.lexists(str(root / LOCK)) or _tool_fault(root):
        return ()
    tool = _load(root)
    try:
        items = _rows(root, tool)
        return tuple(
            sorted(
                str(root / item["into"])
                for item in items
                if not _links(root, [item])
                and not _drift(root, tool, item)
                # git is asked only where there is bytecode a walk could meet.
                and not (
                    _under(root / item["into"])[1]
                    and _tracked_bytecode(root, [item])[0]
                )
            )
        )
    except (LockFault, ChildEnvError, OSError):  # noqa: DROP001 -- no folder is left out, the strict answer
        return ()


def _judge(
    root: Path,
) -> Tuple[Optional[Tuple[str, str]], Any, List[Dict[str, Any]], bool]:
    """(problem, tool, items, answered) of the kept tool, the lock and the copies:
    *problem* is None, or what is wrong and the words for it, for `_say`; *answered*
    is whether git said what it tracks."""
    fault = _tool_fault(root)
    if fault:
        return ("tool", fault), None, [], False
    tool = _load(root)
    try:
        items = _rows(root, tool)
    except LockFault as exc:
        return ("lock", str(exc)), tool, [], False
    found, answered = _tracked_bytecode(root, items)
    found = _findings(root, tool, items) + found
    return ("copies", "; ".join(found)) if found else None, tool, items, answered


def _say(problem: Tuple[str, str]) -> ExitCode:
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


def _check(root: Path) -> ExitCode:
    problem, _tool, items, answered = _judge(root)
    if problem:
        return _say(problem)
    print(
        "agent_kit: %d pinned item(s), each as the lock records%s"
        % (len(items), "" if answered else " (git did not answer; no bytecode is here)")
    )
    return ExitCode.OK


def _refused(exc: ChildEnvError) -> ExitCode:
    conflict = config_loader.is_conflict(exc.__cause__ or exc)
    return report(
        ExitCode.USAGE if conflict else ExitCode.CONFIG,
        "agent_kit: the tool was not run, its environment is refused",
        str(exc),
        "correct what the line names, then run it again",
    )


def _copy(root: Path, item: str) -> ExitCode:
    """Copy *item* into its folder: the tool's status."""
    env = build_child_env()
    problem, tool, items, _answered = _judge(root)
    if problem:
        return _say(problem)
    name, _at, version = item.partition("@")
    if not _is_id(name) or not _is_version(tool, version):
        return report(
            ExitCode.USAGE,
            "agent_kit: the item is not <id>@<version>",
            repr(item),
            "take both from agent-kit's README, such as coding@1.2.0",
        )
    _clear_caches(root, items)
    command = [sys.executable, str(root / TOOL), "sync", item, str(root)]
    # The tool keeps a locked item where it is, so only a first copy is placed.
    if name not in {row["id"] for row in items}:
        command += ["--into", "%s/%s" % (SKILLS, name)]
    # The tool bounds each git command it starts: its --timeout, 300 seconds.
    return passthrough(subprocess.run(command, env=env).returncode)


def _fetch(source: str, kit: str) -> bool:
    """Whether *source* was fetched into *kit*. One fetch serves every item, so one
    limit bounds the whole wait."""
    command = ["git", "clone", "--quiet", "--bare", "--", source, kit]
    env = build_child_env()
    try:
        return subprocess.run(command, env=env, timeout=FETCH_SECONDS).returncode == 0
    except subprocess.TimeoutExpired:
        print("agent_kit: no answer in %d seconds" % FETCH_SECONDS)
        return False


def _again(
    root: Path, tool: Dict[str, Any], item: Dict[str, Any], kit: str, fresh: str
) -> str:
    """Why *item* is not what the fetched *kit* releases, or an empty string: it is
    copied again into the empty folder *fresh*, and the lock rows are compared."""
    wanted = "%s@%s" % (item["id"], item["version"])
    command = [sys.executable, str(root / TOOL), "sync", wanted, fresh]
    command += ["--from", kit, "--into", item["into"]]
    os.mkdir(fresh)
    env = build_child_env()
    done = subprocess.run(
        command,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode:
        why = (done.stderr.splitlines() or ["no reason given"])[0]
        return "%s is not a release of agent-kit (%s)" % (wanted, why)
    # The tool wrote this lock a moment ago, and it is only compared.
    [row] = tool["read_lock"](fresh)["items"]
    if dict(row, source=tool["DEFAULT_SOURCE"]) != item:
        return "%s: its row in %s is not the release's" % (wanted, LOCK)
    return ""


def _online(root: Path) -> ExitCode:
    """Compare the copies with agent-kit itself, then ask for newer versions.

    The lock is a file of this repository, so an edited copy beside an edited lock
    passes the offline check. Here each item is copied again from agent-kit into an
    empty folder, and its new lock row must be the row this repository holds. Only a
    failed fetch is "could not be reached": once agent-kit is here, a version it does
    not hold is a finding, and the other items are still compared.
    """
    env = build_child_env()
    problem, tool, items, _answered = _judge(root)
    if problem:
        return _say(problem)
    if not items:
        print("agent_kit: no pinned item, so nothing to compare")
        return ExitCode.OK
    _clear_caches(root, items)
    address = tool["DEFAULT_SOURCE"]
    with tempfile.TemporaryDirectory(
        prefix="agent-kit.",
        ignore_cleanup_errors=True,  # noqa: DROP003 -- a stopped fetch can still write here; the answer is already known
    ) as scratch:
        kit = os.path.join(scratch, "kit.git")
        fetched = _fetch(address, kit)
        found = []
        if fetched:
            for number, item in enumerate(items):
                fresh = os.path.join(scratch, str(number))
                found.append(_again(root, tool, item, kit, fresh))
        found = [line for line in found if line]
        if found:
            return _say(("copies", "; ".join(found)))
        # With nothing fetched the tool finds no source there and says so: status 5.
        where = kit if fetched else os.path.join(scratch, "absent")
        command = [sys.executable, str(root / TOOL), "sync", "--check", str(root)]
        asked = subprocess.run(
            [*command, "--from", where],
            env=env,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
        # The tool names the folder it read; a reader needs the address.
        print(asked.stdout.replace(where, address), end="")
    if fetched and asked.returncode not in (tool["OK"], tool["NEWER"]):
        return _say(("copies", "agent-kit's own check says so above"))
    return passthrough(asked.returncode)


def main(
    argv: Optional[List[str]] = None, root: Optional[Union[str, Path]] = None
) -> ExitCode:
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
    try:
        if args.check:
            return _check(root)
        return _copy(root, args.item) if args.item else _online(root)
    except ChildEnvError as exc:
        return _refused(exc)
    except OSError as exc:
        return report(
            ExitCode.USAGE,
            "agent_kit: a file or a program cannot be used",
            str(exc),
            "correct what the line names, then run it again",
        )


if __name__ == "__main__":
    finish(main())
