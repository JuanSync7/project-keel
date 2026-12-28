#!/usr/bin/env python3
"""
title: Gate evidence — run a gate's goals and write its evidence record
kind: script
layer: n/a
summary: Runs the goals of a gate such as `make verify` in order and writes one JSON record of the result: each goal's exit code, the test counts and every structure finding. A run that proves nothing, such as one with zero tests, is recorded red.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/integration/test_gate_evidence_record.py

`gate_evidence.py --gate <token> -- <make> <goal>...` writes
`<evidence.dir>/<gate>.json`, shaped by the schema config/project.json
`evidence.schema` names. It holds no clock, duration, host, user or absolute path,
so a rerun on the same tree writes the same bytes. No history is kept.

It fails closed. A red placeholder is written before the first goal, so an
interrupted run never leaves an earlier green record. A failing goal's own exit code
passes through. No test report, a failed test under a goal that exited 0 (`make
-i`), a tree changed during the run and a crash of the writer are RED_RECORD.

Refused before any goal runs: a setting or schema it cannot use (CONFIG), and a
conflict hunk, zero goals, a bad run date, or a record path that is a symlink or
that git does not ignore (exit 2). An interrupt exits 130.

It stops at the first failing goal unless make was given `-k`. Under `make -n`, `-q`
or `-t` it passes the flag on and writes nothing.

`--rebuild` names a goal that runs before all others and may change the tree: the
record describes the tree it left. `--alongside` names goals that may run beside the
others (config: the Makefile's GATE_ALONGSIDE) once the first of them has passed. The
record is the one the same goals give one after another: a goal after the first failing
one, in the order given, is not-run, even when it had started. SIGTERM, SIGHUP and
SIGQUIT end every goal that is running, then this process.
"""

# NB: stdlib only, no `from __future__ import annotations`, no f-strings, no walrus,
# no evaluated `list[str]` or `X | None` annotations, and only bare scripts/
# siblings that keep the same rule (check_structure, child_env, git_tree, run_date).
# A `make
# verify` whose PY is older than requires-python must still run this writer, so
# the record it leaves is red rather than an earlier green one
# (tests/integration/test_gate_scope.py `_old_python_safe`).

import argparse
import contextlib
import datetime
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import atomic_write  # exclusive sibling publication shared by tree writers
import check_structure  # the one owner of the check list
import child_env  # the environment every goal inherits
import config_loader  # the one reader of config/project.json
import git_tree  # the one definition of what git lists
import run_date  # the one date a whole run calls today
from child_env_entry import child_env_errors
from exit_codes import ExitCode, finish, passthrough, report

_MANIFEST = os.path.join("config", "project.json")
# The gate names the record's file, so it may never climb out of evidence.dir.
_GATE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# A goal names its junit file and reaches make as an argv word: a plain make
# target token, the same shape scripts/run_make_target.py accepts.
_GOAL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
# The closed vocabulary of why a record is red; the schema's `reason` enum
# mirrors it (tests/unit/scripts/test_gate_evidence.py holds them equal).
REASONS = (
    "checks-unavailable",
    "incomplete",
    "no-test-report",
    "target-failed",
    "tests-failed",
    "tree-changed",
    "writer-error",
    "zero-targets",
    "zero-tests",
)
# MAKEFLAGS' single-letter word: n, q and t make a run that must not write; k
# keeps going after a failing goal.
_DRY_LETTERS = "nqt"
# The jobserver's descriptors name pipes this process does not pass on; a
# sub-make handed them would warn and run serially anyway.
_JOBSERVER = ("--jobserver-auth=", "--jobserver-fds=")
# How long a stopped goal gets between SIGTERM and SIGKILL. Below the 15 s
# scripts/run_make_target.py gives this process, so the goals are ended first.
_STOP_GRACE_S = 5
_POLL_S = 0.05
_STOP_SIGNALS = tuple(
    getattr(signal, n) for n in ("SIGTERM", "SIGHUP", "SIGQUIT") if hasattr(signal, n)
)


class EvidenceConfigError(Exception):
    """A config/project.json value `evidence` reads cannot be used: the
    manifest itself, `evidence.dir`, `evidence.schema` or the run date block.
    An edit to config/project.json clears it; *remedy* is that edit when the
    reader that refused the value names one."""

    def __init__(self, message, remedy=None):
        Exception.__init__(self, message)
        self.remedy = remedy


class EvidenceSchemaError(Exception):
    """The JSON Schema `evidence.schema` names cannot be read, or has no
    integer `properties.schema_version.const`. The schema file, not a config
    value, is at fault."""


_PATHS = (("evidence", "dir"), ("evidence", "schema"))


def load_policy(root):
    """{dir, schema, schema_version, run_date} from config/project.json
    `evidence`, read through scripts/config_loader.py, the version read from
    the schema's `properties.schema_version.const`, its only owner, and
    run_date the scripts/run_date.py policy or None when the block has no
    `run_date`. Raises EvidenceConfigError carrying the loader's lines for a
    config value, and EvidenceSchemaError for the schema file."""
    try:
        manifest = config_loader.read(root)
        declared = config_loader.resolve(
            manifest, config_loader.rows(*_PATHS), _MANIFEST
        )
    except config_loader.ConfigError as exc:
        raise EvidenceConfigError("; ".join(exc.lines)) from exc
    schema_rel = declared[("evidence", "schema")]
    try:
        schema = config_loader.read(root, schema_rel)
    except config_loader.ConfigUnreadable as exc:
        raise EvidenceConfigError("; ".join(exc.lines)) from exc
    except config_loader.ConfigAbsent as exc:
        raise EvidenceSchemaError("evidence.schema: " + "; ".join(exc.lines)) from exc
    try:
        version = schema["properties"]["schema_version"]["const"]
    except (KeyError, TypeError):  # noqa: DROP001 -- a schema with no integer version raises EvidenceSchemaError below
        version = None
    if type(version) is not int:
        raise EvidenceSchemaError(
            "%s: has no integer properties.schema_version.const, the record "
            "version's only owner" % _shown(schema_rel)
        )
    try:
        date_policy = run_date.policy(manifest)
    except run_date.RunDateError as exc:
        raise EvidenceConfigError(str(exc), getattr(exc, "remedy", None)) from exc
    return {
        "run_date": date_policy,
        "dir": declared[("evidence", "dir")].replace("\\", "/").rstrip("/"),
        "schema": schema_rel,
        "schema_version": version,
    }


def _words(makeflags):
    """MAKEFLAGS split on unescaped whitespace, each `\\x` unescaped to `x`."""
    words, word, escaped, started = [], [], False, False
    for ch in makeflags:
        if escaped:
            word.append(ch)
            escaped = False
        elif ch == "\\":
            escaped, started = True, True
        elif ch.isspace():
            if started:
                words.append("".join(word))
            word, started = [], False
        else:
            word.append(ch)
            started = True
    if started:
        words.append("".join(word))
    return words


def _flag_word(makeflags):
    """MAKEFLAGS' single-letter word, or "" when it has none (it then opens
    with a space, a long option or the `--` before the variables)."""
    stripped = makeflags.split(None, 1)
    if not makeflags or makeflags[0].isspace() or not stripped:
        return ""
    first = stripped[0]
    return "" if first.startswith("-") else first


def make_mode(makeflags):
    """(dry_run, keep_going) from the single-letter word of *makeflags*: a
    variable named n after `--` is not the flag."""
    letters = _flag_word(makeflags)
    return (
        any(c in letters for c in _DRY_LETTERS),
        "k" in letters,
    )


def make_args(makeflags):
    """What the outer make put in *makeflags*, as argv for a sub-make started
    without it: the single-letter word as one option, every long option except
    the jobserver's, then the command-line variables in the order given (make
    lists them last first)."""
    words = _words(makeflags)
    if "--" in words:
        cut = words.index("--")
        options, variables = words[:cut], words[cut + 1 :]
    else:
        options, variables = words, []
    out = []
    letters = _flag_word(makeflags)
    if letters:
        out.append("-" + letters)
        options = options[1:]
    out.extend(w for w in options if not w.startswith(_JOBSERVER))
    out.extend(reversed(variables))
    return out


def junit_counts(path):
    """{passed, failed, skipped, errors} from the junit report at *path*, each
    testcase counted once (error, else failure, else skipped, else passed), or
    None when there is no report. An unreadable or malformed report counts as
    one error. The suite attributes are never read:
    they count a test that fails and then errors in teardown twice."""
    # The stdlib parser, not defusedxml: the gate must stay stdlib at the old
    # floor, and the report is the file this run's own pytest just wrote inside
    # the repository, trusted as much as the tests that produced it.
    try:
        tree = ET.parse(path)  # noqa: S314
    except FileNotFoundError:  # noqa: DROP001 -- only an absent report means no report
        return None
    except (OSError, ET.ParseError):  # noqa: DROP001 -- counted as one error, which turns the record red
        return {"passed": 0, "failed": 0, "skipped": 0, "errors": 1}
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for case in tree.getroot().iter("testcase"):
        tags = {child.tag for child in case}
        if "error" in tags:
            counts["errors"] += 1
        elif "failure" in tags:
            counts["failed"] += 1
        elif "skipped" in tags:
            counts["skipped"] += 1
        else:
            counts["passed"] += 1
    return counts


def _junit_path(junit_dir, goal):
    return junit_dir + "/" + goal + ".xml"


class _Stopped(BaseException):
    """A stop signal arrived; its number is the one argument."""


def _stopped_by(number, handler):
    """Take signal *number* under *handler*, the one it had before the goals."""
    signal.signal(number, handler or signal.SIG_DFL)
    os.kill(os.getpid(), number)
    # Only a caller's own handler gets here: the run is still interrupted.
    raise KeyboardInterrupt


@contextlib.contextmanager
def _stop_signals(running):
    """While inside, each of _STOP_SIGNALS raises _Stopped, so the goals are ended;
    the signal is then sent again under the handler it had, and this process
    ends as it would have. An ignored signal (nohup) stays ignored. SIGTSTP
    (Ctrl-Z), which a terminal sends to this process's group alone, pauses the
    goals in *running* until this process is continued."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def stop(number, _frame):
        raise _Stopped(number)

    def pause(number, _frame):
        for proc in list(running):
            _signal_goal(proc, signal.SIGSTOP)
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)  # returns once this process is continued
        signal.signal(number, pause)
        for proc in list(running):
            _signal_goal(proc, signal.SIGCONT)

    previous = {
        n: signal.signal(n, stop)
        for n in _STOP_SIGNALS
        if signal.getsignal(n) is not signal.SIG_IGN
    }
    tstp = getattr(signal, "SIGTSTP", None)
    if tstp and signal.getsignal(tstp) is signal.SIG_DFL:
        previous[tstp] = signal.signal(tstp, pause)
    try:
        yield
    except _Stopped as exc:
        _stopped_by(exc.args[0], previous[exc.args[0]])
    finally:
        for n, handler in previous.items():
            signal.signal(n, handler or signal.SIG_DFL)


def _has_terminal():
    try:
        os.close(os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY))
    except OSError:  # noqa: DROP001 -- the session has no terminal
        return False
    return True


def _start(argv, root, added, running, log=None):
    """Start *argv* with the allowlisted environment plus *added* and no input,
    and add it to *running*. It gets a process group of its own, so that ending
    the goal ends what its recipes started. With *log*, its output goes there.

    With a terminal it gets a session of its own too: only the group in front may
    use a session's terminal, and the kernel stops any other for good. Without
    one it stays in this session, whose rest scripts/run_make_target.py ends."""
    held, child, own = None, None, os.setpgrp if os.name == "posix" else None
    if own and _has_terminal():
        own = os.setsid
        # A pager would wait for a key.
        added = {"extra": dict(added.get("extra", {}), GIT_PAGER="cat", PAGER="cat")}
    if own:
        # Blocked until *running* names the child: a stop that lands between the
        # fork and that line would leave a goal nobody ends.
        held = signal.pthread_sigmask(
            signal.SIG_BLOCK, set(_STOP_SIGNALS) | {signal.SIGINT}
        )

        def child():
            own()
            signal.pthread_sigmask(signal.SIG_SETMASK, held)

    try:
        proc = subprocess.Popen(  # noqa: S603 — argv list, never a shell string
            argv,
            cwd=root,
            env=child_env.build_child_env(**added),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=None if log is None else subprocess.STDOUT,
            # Safe before exec: this process has one thread.
            preexec_fn=child,
        )
        running.append(proc)
    finally:
        if held is not None:
            signal.pthread_sigmask(signal.SIG_SETMASK, held)
    return proc


def _signal_goal(proc, number):
    """Send *number* to a goal's group; False when nothing is left to signal.
    0 only asks."""
    done = proc.poll() is not None  # reaped here, or its zombie holds the group
    if os.name != "posix":
        if not done:
            proc.terminate()
        return False
    try:
        os.killpg(proc.pid, number)
    except (ProcessLookupError, PermissionError):  # noqa: DROP001 -- the group is empty, or holds only zombies (macOS)
        return False
    return True


def _end_all(running, number):
    """Send *number* to every goal in *running*, then SIGKILL what is left of each
    after _STOP_GRACE_S. A second interrupt cuts the grace short and still
    reaches every SIGKILL."""
    try:
        for proc in running:
            _signal_goal(proc, number)
    finally:
        _reap_all(running, time.monotonic() + _STOP_GRACE_S)


def _reap_all(running, deadline):
    if not running:
        return
    proc = running.pop()
    try:
        while _signal_goal(proc, 0) and time.monotonic() < deadline:
            time.sleep(_POLL_S)
    finally:
        if _signal_goal(proc, 0):
            _signal_goal(proc, getattr(signal, "SIGKILL", 0))
        proc.wait()
        _reap_all(running, deadline)


def _say(text):
    sys.stderr.write("gate_evidence: %s\n" % text)
    sys.stderr.flush()


def _follow(proc, log):
    """Copy *log* to stdout from its start until *proc* has exited; its status."""
    sys.stdout.flush()
    at = 0
    while True:
        code = proc.poll()  # before the read, so the last read misses nothing
        data = os.pread(log.fileno(), 65536, at)
        while data:
            at += len(data)
            sys.stdout.buffer.write(data)
            data = os.pread(log.fileno(), 65536, at)
        sys.stdout.buffer.flush()
        if code is not None:
            return code
        time.sleep(_POLL_S)


def run_goals(
    make,
    goals,
    root,
    junit_dir,
    keep_going,
    forward=(),
    runner=None,
    *,
    dry_run=False,
    extra=None,
    alongside=(),
):
    """[{name, result, returncode, tests: None}] for each goal, run in order as
    `make <forward> <goal> JUNIT_XML=<junit_dir>/<goal>.xml` in *root* with the
    allowlisted environment plus *extra* (the run's date, under the name config
    gives it). A stale report is deleted before its goal, so a
    goal that never reaches pytest is never credited with old counts; a
    *dry_run* deletes nothing. Output streams through. After the first failure
    the rest are not-run, unless *keep_going*.

    The goals in *alongside* start once the first goal has passed and run beside
    the rest; the output of each is shown whole, after the others. They run in
    turn like the rest with a *runner* and off POSIX. A failing goal ends each
    one that comes after it."""
    results = [_not_run(goal) for goal in goals]
    side = {}
    if runner is None and os.name == "posix":
        side = {i: None for i, g in enumerate(goals) if i and g in alongside}
    # No `extra=` at all when there is nothing to add: the helper then states,
    # at this call, that the child gets the allowlist and nothing else.
    added = {"extra": extra} if extra else {}
    running = []

    def argv_of(goal):
        junit = _junit_path(junit_dir, goal)
        stale = os.path.join(root, junit)
        if not dry_run and os.path.lexists(stale):
            os.remove(stale)
        # JUNIT_XML last, so a forwarded variable of the same name loses.
        return [make] + list(forward) + [goal, "JUNIT_XML=" + junit]

    def judged(i, code):
        """Record goal *i*'s status; True when the run stops here."""
        results[i]["result"] = "pass" if code == 0 else "fail"
        results[i]["returncode"] = code
        return code != 0 and not keep_going

    first_bad = len(goals)
    with _stop_signals(running), contextlib.ExitStack() as logs:
        try:
            for i, goal in enumerate(goals):
                if i in side:
                    continue
                argv = argv_of(goal)
                if runner is None:
                    proc = _start(argv, root, added, running)
                    code = proc.wait()
                    running.remove(proc)
                else:
                    env = child_env.build_child_env(**added)
                    code = runner(argv, cwd=root, env=env).returncode
                if judged(i, code):
                    first_bad = i
                    break
                if i == 0:
                    for j in side:
                        log = logs.enter_context(tempfile.TemporaryFile())
                        argv = argv_of(goals[j])
                        side[j] = (_start(argv, root, added, running, log), log)
                        _say(
                            "`%s` runs beside the goals below; its output follows them"
                            % goals[j]
                        )
            for i, started in side.items():
                if started is None or i > first_bad:
                    continue
                _say("`%s`, which ran beside the goals above:" % goals[i])
                code = _follow(*started)
                running.remove(started[0])
                if judged(i, code):
                    first_bad = i
        finally:
            # Ctrl-C reaches a goal as the SIGINT a terminal would send it, which
            # pytest cleans up after.
            stopped_by = sys.exc_info()[0]
            _end_all(
                running,
                signal.SIGINT if stopped_by is KeyboardInterrupt else signal.SIGTERM,
            )
    # What ran past the first failure is recorded as a run in turn records it,
    # so the record does not depend on which goal was quicker.
    for i in range(first_bad + 1, len(goals)):
        if i in side and side[i] is not None:
            _say("`%s` was stopped: `%s` failed" % (goals[i], goals[first_bad]))
        results[i] = _not_run(goals[i])
    return results


def _not_run(goal):
    return {"name": goal, "result": "not-run", "returncode": None, "tests": None}


def _relative(message, prefixes):
    for prefix in prefixes:
        message = message.replace(prefix + os.sep, "")
    for prefix in prefixes:
        message = message.replace(prefix, ".")
    return message


def check_findings(root):
    """{letter: {errors, warnings}} for every letter in check_structure.CHECKS
    and each project:<stem> that reported, by check_structure.run_checks in this
    process, each list sorted and each message stripped of the absolute root
    (both its spelling and its real path: an automount path is not its real
    path)."""
    found = check_structure.run_checks(root)
    prefixes = sorted(
        {root, os.path.abspath(root), os.path.realpath(root)},
        key=len,
        reverse=True,
    )
    out = {}
    for letter, _check in check_structure.CHECKS:
        out[letter] = {"errors": [], "warnings": []}
    for letter, tier, message in found:
        slot = out.setdefault(letter, {"errors": [], "warnings": []})
        slot["errors" if tier == "error" else "warnings"].append(
            _relative(message, prefixes)
        )
    for slot in out.values():
        slot["errors"].sort()
        slot["warnings"].sort()
    return out


def overall(targets, tests, tree_changed, checks_ok):
    """(result, sorted reasons). Red for a failing goal, zero goals, no test
    report, zero tests (nothing passed, failed or errored, an all-skipped suite
    included), a failed or errored test (a goal that exited 0 anyway, as under
    `make -i`, included), a tree that changed (None, unknown without git, is
    not a change) and checks that could not run."""
    reasons = set()
    if not targets:
        reasons.add("zero-targets")
    if any(t["result"] == "fail" for t in targets):
        reasons.add("target-failed")
    if tests is None:
        reasons.add("no-test-report")
    elif tests["passed"] + tests["failed"] + tests["errors"] == 0:
        reasons.add("zero-tests")
    elif tests["failed"] + tests["errors"] > 0:
        # The goal's exit is not the only judge: `make -i`, a `-` recipe line or
        # `|| true` can exit 0 over a report that counts failures.
        reasons.add("tests-failed")
    if tree_changed is True:
        reasons.add("tree-changed")
    if not checks_ok:
        reasons.add("checks-unavailable")
    return ("fail" if reasons else "pass", sorted(reasons))


def render(record):
    """The record's canonical text: sorted keys, two-space indent, one newline."""
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def write_record(root: str, rel: str, text: str) -> None:
    """Publish *text* through an exclusive sibling; leave identical bytes untouched."""
    atomic_write.write_if_changed(os.path.join(root, rel), text)


def _sum_counts(targets):
    reported = [t["tests"] for t in targets if t["tests"] is not None]
    if not reported:
        return None
    return {
        key: sum(c[key] for c in reported)
        for key in ("passed", "failed", "skipped", "errors")
    }


def _exit_code(targets, result, where):
    """The status the run ends with: the first failing goal's own, else
    OK for a green record, else RED_RECORD, with *where* naming the
    record that is red."""
    for target in targets or ():
        if target["result"] == "fail":
            return passthrough(target["returncode"])
    if result == "pass":
        return ExitCode.OK
    return report(
        ExitCode.RED_RECORD,
        "gate_evidence: the evidence record is red though no goal failed",
        where,
        "read the record's `reasons`, fix what they name and run the gate again",
    )


def _source(root):
    """(snapshot or None, source block before the goals run)."""
    try:
        snap = git_tree.tree_snapshot(root)
    except git_tree.NoGitError:  # noqa: DROP001 -- no git records the unknowns as null, which the evidence schema allows
        return None, {
            "commit": None,
            "dirty": None,
            "tree_changed": None,
            "tree_digest": None,
        }
    commit = git_tree.head_commit(root)
    return snap, {
        "commit": commit,
        # No commit yet: everything in the tree is uncommitted.
        "dirty": bool(git_tree.changed_paths(snap)) or commit is None,
        "tree_changed": None,
        "tree_digest": git_tree.snapshot_digest(snap),
    }


def _changed(root, before):
    if before is None:
        return None
    try:
        return git_tree.tree_snapshot(root) != before
    except (git_tree.NoGitError, git_tree.GitFailedError):  # noqa: DROP001 -- fails closed: a tree it cannot read after the goals counts as changed
        # Readable before and not after, whether the repository is gone or git
        # now fails on it: what the goals did cannot be shown harmless, so it
        # counts as a change.
        return True


def _unignored(root, paths):
    """The paths git would list, or None when there is no git or no repository
    (nothing is listed there, so nothing needs ignoring). A git that ran and
    failed raises git_tree.GitFailedError: it has not said the paths are safe."""
    try:
        return [p for p in paths if not git_tree.is_ignored(root, p)]
    except git_tree.NoGitError:  # noqa: DROP001 -- None when there is no git or repository, as documented
        return None


def _parse(argv):
    argv = list(argv)
    command = []
    if "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1 :]
    ap = argparse.ArgumentParser(
        prog="gate_evidence.py",
        description=(
            "Run a gate's make goals in order and write its evidence record to "
            "config/project.json evidence.dir as <gate>.json. Usage: "
            "gate_evidence.py --gate <token> [--rebuild <goal>] [--alongside <goals>] -- <make> <goal>..."
        ),
    )
    ap.add_argument(
        "--gate",
        required=True,
        help="the gate's name: the record's file name and its `gate` field "
        "(lower-case letters, digits and '-')",
    )
    ap.add_argument(
        "--rebuild", help="a goal that runs before the others and may change the tree"
    )
    ap.add_argument(
        "--alongside",
        default="",
        help="goals, separated by spaces, that may run beside the others once the "
        "first goal has passed; empty runs every goal in turn",
    )
    return ap.parse_args(argv), command


def _shown(text):
    """A configured path or variable name, or an error's text that may quote
    one, as a message shows it: hidden when it holds an `@`
    (scripts/config_loader.py `shown`)."""
    return config_loader.shown(text, bare=True)


def _refuse(message, next_step):
    return report(
        ExitCode.USAGE, "gate_evidence: refused before any goal ran", message, next_step
    )


def _git_refusal(policy, exc):
    return _refuse(
        "git could not say whether config/project.json evidence.dir %s is ignored "
        "or what the tree holds, and a failure is not an answer (%s)"
        % (config_loader.quoted(policy["dir"]), _shown(str(exc))),
        "repair the repository git reads here and run the gate again",
    )


@child_env_errors
def main(argv=None, runner=None, clock=None):
    """Run the gate and write its record; the exit status, which the record's
    `result` always agrees with. *runner* stands in for subprocess.run and
    *clock* for datetime.date.today."""
    usage = "call it as `gate_evidence.py --gate <token> -- <make> <goal>...`"
    try:
        args, command = _parse(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        # argparse ends the process itself: status 0 after --help, and a
        # usage error it has already written to stderr otherwise.
        if not exc.code:
            return ExitCode.OK
        return _refuse("argparse refused the arguments above", usage)
    root = os.getcwd()
    if not _GATE.fullmatch(args.gate):
        return _refuse(
            "--gate %r is not a gate token ([a-z0-9][a-z0-9-]*)" % args.gate, usage
        )
    make, goals = (command[0], command[1:]) if command else (None, [])
    opening = [args.rebuild] if args.rebuild and goals else []
    bad = [g for g in opening + goals if not _GOAL.fullmatch(g)]
    if bad:
        return _refuse("goal(s) %s are not make target tokens" % ", ".join(bad), usage)
    alongside = args.alongside.split()
    unknown = [g for g in alongside if g not in goals[1:]]
    if unknown:
        return _refuse(
            "--alongside names %s, and only a goal of this gate after the first can "
            "run beside the others" % ", ".join(repr(g) for g in unknown),
            "name goals of the gate, or nothing to run them all in turn (make "
            "verify reads them from GATE_ALONGSIDE)",
        )
    try:
        policy = load_policy(root)
    except EvidenceConfigError as exc:
        return report(
            ExitCode.USAGE
            if config_loader.is_conflict(exc.__cause__ or exc)
            else ExitCode.CONFIG,
            "gate_evidence: refused before any goal ran",
            str(exc),
            exc.remedy
            or (
                "correct config/project.json `evidence`"
                if isinstance(
                    config_loader.refusal_cause(exc), config_loader.ConfigAbsent
                )
                else "correct config/project.json `evidence` or the schema it "
                "names; resolve any hunk"
            ),
        )
    except EvidenceSchemaError as exc:
        return _refuse(str(exc), "correct the schema config/project.json names")
    rel = policy["dir"] + "/" + args.gate + ".json"
    junit_dir = policy["dir"] + "/junit"
    # The record's path as a message names it: the configured dir hidden when
    # it holds an `@`, the gate token (checked above) as written.
    said = "%s/%s.json" % (_shown(policy["dir"]), args.gate)
    makeflags = os.environ.get("MAKEFLAGS", "")
    dry_run, keep_going = make_mode(makeflags)
    forward = make_args(makeflags)
    dated = None
    if policy["run_date"] is not None:
        # Read here, before the dry-run branch and before any goal: one answer
        # for the whole run, a dry run's goals included.
        try:
            name, value = run_date.for_run(
                policy=policy["run_date"], clock=clock or datetime.date.today, root=root
            )
        except run_date.RunDateConfigError as exc:
            return report(
                ExitCode.CONFIG,
                "gate_evidence: refused before any goal ran",
                str(exc),
                exc.remedy,
            )
        except run_date.RunDateError as exc:
            return _refuse(
                str(exc),
                "unset %s, or set it to the date this run began"
                % _shown(policy["run_date"].env),
            )
        dated = {name: value}
    if dry_run:
        # make -n/-q/-t still runs a `$(MAKE)` recipe line: run each goal under
        # the same flag, so it only prints, and write nothing.
        if not goals:
            return _refuse("no goal to run after `-- <make>`", usage)
        done = run_goals(
            make,
            opening + goals,
            root,
            junit_dir,
            keep_going,
            forward,
            runner,
            dry_run=True,
            extra=dated,
        )
        return _exit_code(done, "pass", said)
    # Check the persistent entries before touching any of them; the publication
    # helper exclusively creates its own temporary file in the record's parent.
    guarded = [rel] + [_junit_path(junit_dir, g) for g in opening + goals]
    # Before the ignore rule, which like the config check judges the path as
    # text: a symlinked component leads somewhere neither of them looked.
    linked = git_tree.through_symlink(root, guarded)
    if linked:
        return _refuse(
            "config/project.json evidence.dir %s reaches %s through a symlink, "
            "and a record written or a report removed there could land outside "
            "the project, so nothing was written or removed and an earlier "
            "record may still stand"
            % (config_loader.quoted(policy["dir"]), config_loader.joined(linked)),
            "replace the symlink with a real directory inside the project, or "
            "point config/project.json evidence.dir at one",
        )
    try:
        listed = _unignored(root, guarded)
    except git_tree.GitFailedError as exc:
        return _git_refusal(policy, exc)
    if listed:
        return _refuse(
            "git would list %s" % config_loader.joined(listed),
            "add config/project.json evidence.dir (%s) to .gitignore, so a gate "
            "run never changes what git lists" % _shown(policy["dir"]),
        )
    source = dict.fromkeys(("commit", "dirty", "tree_changed", "tree_digest"))

    def record(targets, tests, checks, result, reasons):
        return {
            "checks": checks,
            "gate": args.gate,
            "reasons": reasons,
            "result": result,
            "schema": policy["schema"],
            "schema_version": policy["schema_version"],
            "source": source,
            "targets": targets,
            "tests": tests,
        }

    targets = None
    red_written = False
    try:
        placeholder = [_not_run(g) for g in opening + goals]
        write_record(
            root,
            rel,
            render(
                record(
                    placeholder,
                    None,
                    None,
                    "fail",
                    ["incomplete"] if goals else ["zero-targets"],
                )
            ),
        )
        red_written = True
        if not goals:
            return _refuse("no goal to run after `-- <make>`: the record is red", usage)
        # Asked only now: a run killed while git works must not leave an older green.
        try:
            before, source = _source(root)
        except git_tree.GitFailedError as exc:
            return _git_refusal(policy, exc)
        how = (root, junit_dir, keep_going, forward, runner)
        targets = run_goals(make, opening, *how, extra=dated)
        if keep_going or all(target["result"] == "pass" for target in targets):
            before, source = _source(root) if opening else (before, source)
            targets += run_goals(make, goals, *how, extra=dated, alongside=alongside)
        else:
            targets += [_not_run(g) for g in goals]
        for target in targets:
            if target["result"] != "not-run":
                target["tests"] = junit_counts(
                    os.path.join(root, _junit_path(junit_dir, target["name"]))
                )
        tests = _sum_counts(targets)
        try:
            checks, checks_ok = check_findings(root), True
        except Exception:  # noqa: BLE001 — any failure of a check is "unavailable"
            traceback.print_exc()
            checks, checks_ok = None, False
        source["tree_changed"] = _changed(root, before)
        result, reasons = overall(targets, tests, source["tree_changed"], checks_ok)
        write_record(root, rel, render(record(targets, tests, checks, result, reasons)))
        if reasons:
            sys.stderr.write(
                "gate_evidence: %s is red: %s\n" % (said, ", ".join(reasons))
            )
        return _exit_code(targets, result, "%s (%s)" % (said, ", ".join(reasons)))
    except KeyboardInterrupt:
        if not red_written:
            try:
                os.unlink(os.path.join(root, rel))
            except FileNotFoundError:  # noqa: DROP001 -- no earlier record remains to invalidate
                pass
            except OSError:
                traceback.print_exc()
        return report(
            ExitCode.INTERRUPTED,
            "gate_evidence: interrupted",
            "%s stays red (incomplete)" % said
            if red_written
            else "%s publication was interrupted; check for an earlier record" % said,
            "run the gate again",
        )
    except Exception:  # noqa: BLE001 — the writer failing must never read as a pass
        traceback.print_exc()
        if not red_written:
            # Atomic publication can fail before replacing an earlier green.
            # Invalidate that record before attempting another publication.
            try:
                os.unlink(os.path.join(root, rel))
            except FileNotFoundError:  # noqa: DROP001 -- no previous record remains to invalidate
                pass
            except OSError:
                traceback.print_exc()
        done = targets or [_not_run(g) for g in opening + goals]
        # json.dumps, not render: render may be the very thing that failed.
        try:
            write_record(
                root,
                rel,
                json.dumps(
                    record(done, None, None, "fail", ["writer-error"]),
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
            )
            red_written = True
        except Exception:  # noqa: BLE001 — the run fails even when no record can be published
            traceback.print_exc()
        if not red_written:
            return report(
                ExitCode.FAILED,
                "gate_evidence: the evidence record could not be published",
                said,
                "check for an earlier record, repair the writer and run the gate again",
            )
        return _exit_code(targets, "fail", "%s (writer-error)" % said)


if __name__ == "__main__":
    finish(main())
