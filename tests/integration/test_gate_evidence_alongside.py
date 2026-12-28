"""
title: Integration — a gate that runs a goal beside the others
kind: tests
layer: n/a
summary: Runs the evidence writer with `--alongside`, which lets one goal of a gate run beside the others. The record must be the one the same goals give in turn, a failure or a stop signal must leave no goal running, and output must not mix.
@covers scripts/gate_evidence.py

The goals wait for each other's files, never for a length of time, so a test that needs
two goals at once can only pass when they do run at once.
"""

import fcntl
import json
import os
import pty
import shutil
import signal
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests" / "integration"))

import test_gate_evidence_record as gate_record  # noqa: E402

import process_state  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.name != "posix", reason="goals run in turn off POSIX"),
]

# Where a goal's script and the files it leaves live: inside the evidence
# directory, which git ignores.
_NOTES = ".evidence/notes"
# Stands in for make: runs the script named after the goal, so a goal's own exit
# code reaches the writer (make turns every one into 2).
_FAKE_MAKE = (
    """#!/bin/sh
for word; do case "$word" in -*|*=*) ;; *) goal=$word ;; esac; done
cd "$(dirname "$0")/%s" && exec sh "./$goal.sh"
"""
    % _NOTES
)
# `wait_for NAME`: until another goal has left the file, or fail loudly.
_PRELUDE = """wait_for() {
    n=0
    while [ ! -e "$1" ]; do
        n=$((n + 1)); [ "$n" -lt 1200 ] || { echo "no $1" >&2; exit 99; }
        sleep 0.05
    done
}
"""
# A goal with a child of its own; both leave their ids, then run until stopped.
_LASTING = "sleep 300 & echo $! > side.child; echo $$ > side.pid; touch side.up; wait\n"
# The writer without its structure checks, which take most of a run's time and
# judge nothing here; the last test runs the whole writer.
_WRITER = """import sys
sys.path.insert(0, "scripts")
import gate_evidence
gate_evidence.check_structure.run_checks = lambda root: []
gate_evidence.finish(gate_evidence.main())
"""
# A writer that waits for a goal it did not end fails its test, not the session.
_HANG_S = 90
_STUBBORN = "trap '' TERM\n" + _LASTING


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    repo, env = gate_record._build(tmp_path_factory.mktemp("alongside"))
    fake = repo / "fake-make"
    fake.write_text(_FAKE_MAKE, encoding="utf-8")
    fake.chmod(0o755)
    (repo / "Makefile").write_text(
        "first fast side: ; @cd %s && sh ./$@.sh\n.PHONY: first fast side\n" % _NOTES,
        encoding="utf-8",
    )
    for argv in (("add", "-A"), ("commit", "-q", "-m", "goals")):
        assert gate_record._run(repo, env, "git", *argv).returncode == 0
    return repo, env


def _script(repo, **goals):
    """Fresh notes, and each goal's script: `true` when it is not given."""
    notes = repo / _NOTES
    if notes.exists():
        shutil.rmtree(notes)
    notes.mkdir(parents=True)
    for goal in ("first", "fast", "side"):
        (notes / (goal + ".sh")).write_text(
            _PRELUDE + "touch %s.ran\n" % goal + goals.get(goal, "true\n"),
            encoding="utf-8",
        )
    return notes


def _argv(alongside, goals, make="./fake-make"):
    return [
        sys.executable,
        "-c",
        _WRITER,
        "--gate",
        "verify",
        "--alongside",
        alongside,
        "--",
        make,
        *goals,
    ]


def _gate(made, alongside="side", goals=("first", "fast", "side"), makeflags=None):
    """(the finished run, stdout and stderr apart, and the record's bytes)."""
    repo, env = made
    env = dict(env) if makeflags is None else dict(env, MAKEFLAGS=makeflags)
    out = subprocess.run(
        _argv(alongside, goals),
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=_HANG_S,
    )
    path = gate_record._record_path(repo)
    return out, path.read_bytes() if path.exists() else None


def _results(record):
    return [
        (t["name"], t["result"], t["returncode"])
        for t in json.loads(record.decode("utf-8"))["targets"]
    ]


def _ids(notes, *names):
    ids = [int((notes / name).read_text("utf-8")) for name in names]
    assert ids
    return ids


def test_the_goals_overlap_and_their_output_does_not(made):
    notes = _script(
        made[0],
        fast="echo fast-1; wait_for side.up; echo fast-2; touch fast.done\n",
        side="echo side-1; touch side.up; wait_for fast.done; echo side-2 >&2\n",
    )
    out, record = _gate(made)
    # Every goal passed and none left a test report: a red record.
    assert out.returncode == 10, out.stdout + out.stderr
    assert (notes / "side.ran").exists()
    assert out.stdout.split() == ["fast-1", "fast-2", "side-1", "side-2"], out.stdout
    assert out.stderr.index("runs beside") < out.stderr.index("which ran beside")
    assert [r for _n, r, _c in _results(record)] == ["pass", "pass", "pass"]


def test_a_failing_first_goal_starts_nothing_else(made):
    notes = _script(made[0], first="exit 3\n")
    out, record = _gate(made)
    assert out.returncode == 3, out.stderr
    assert _results(record) == [
        ("first", "fail", 3),
        ("fast", "not-run", None),
        ("side", "not-run", None),
    ]
    assert not (notes / "side.ran").exists() and not (notes / "fast.ran").exists()


@pytest.mark.parametrize("side", [_LASTING, _STUBBORN], ids=["plain", "ignores-term"])
def test_a_failing_goal_ends_the_one_beside_it_and_all_it_started(made, side):
    notes = _script(made[0], fast="wait_for side.up; exit 4\n", side=side)
    out, record = _gate(made)
    assert out.returncode == 4, out.stderr
    assert [
        i for i in _ids(notes, "side.pid", "side.child") if process_state.alive(i)
    ] == []
    assert _results(record)[1:] == [("fast", "fail", 4), ("side", "not-run", None)]
    assert "`side` was stopped: `fast` failed" in out.stderr


def test_a_goal_that_fails_beside_the_others_fails_the_gate(made):
    _script(made[0], fast="wait_for side.up\n", side="touch side.up; exit 5\n")
    out, record = _gate(made)
    assert out.returncode == 5, out.stderr
    assert _results(record)[1:] == [("fast", "pass", 0), ("side", "fail", 5)]


def test_keep_going_runs_every_goal_and_exits_as_the_first_failure_in_order(made):
    """`side` has failed before `fast` does, and `fast` still decides."""
    notes = _script(
        made[0],
        fast="wait_for side.up; exit 4\n",
        side="touch side.up; wait_for fast.ran; exit 5\n",
    )
    out, record = _gate(made, makeflags="k")
    assert out.returncode == 4, out.stderr
    assert _results(record)[1:] == [("fast", "fail", 4), ("side", "fail", 5)]
    assert (notes / "side.ran").exists()


@pytest.mark.parametrize(
    "goals", [("first", "fast", "side"), ("first", "side", "fast")]
)
@pytest.mark.parametrize("fast", [0, 4])
@pytest.mark.parametrize("side", [0, 5])
def test_the_record_and_the_exit_are_those_of_the_goals_run_in_turn(
    made, goals, fast, side
):
    """Whatever fails and whichever goal is quicker. In the run beside each
    other, each goal ends only once the other has started or, for `side`,
    failed; in turn, neither waits."""
    exits = {"fast": "exit %d\n" % fast, "side": "exit %d\n" % side}
    _script(made[0], **exits)
    turn, turn_record = _gate(made, "", goals)
    _script(
        made[0],
        fast="wait_for side.over\n" + exits["fast"],
        side="touch side.over\n" + exits["side"],
    )
    beside, beside_record = _gate(made, "side", goals)
    assert "no side.over" not in beside.stderr
    assert (beside.returncode, beside_record) == (turn.returncode, turn_record)
    failed = [g for g in goals if {"fast": fast, "side": side}.get(g)]
    if failed:
        assert beside.returncode == {"fast": fast, "side": side}[failed[0]]


@pytest.mark.parametrize(
    "number, status",
    [
        (signal.SIGINT, 130),
        (signal.SIGTERM, -signal.SIGTERM),
        (signal.SIGHUP, -signal.SIGHUP),
        (signal.SIGQUIT, -signal.SIGQUIT),
    ],
)
@pytest.mark.parametrize("alongside", ["side", ""])
def test_a_stop_signal_ends_every_goal_and_leaves_a_red_record(
    made, number, status, alongside
):
    """Under the real make, and in turn as well: the goal in front is stopped
    through its make."""
    repo, env = made
    lasting = _LASTING.replace("side", "fast")
    if alongside:
        lasting = "wait_for side.up\n" + lasting
    notes = _script(repo, fast=lasting, side=_LASTING)
    proc = subprocess.Popen(
        _argv(alongside, ("first", "fast", "side"), "make"),
        cwd=str(repo),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 60
        while not (notes / "fast.up").exists():
            assert proc.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        proc.send_signal(number)
        text = proc.communicate(timeout=60)[0]
    finally:
        proc.kill()
        proc.wait()
    assert proc.returncode == status, text
    names = ["fast.pid", "fast.child"]
    names += ["side.pid", "side.child"] if alongside else []
    assert [i for i in _ids(notes, *names) if process_state.alive(i)] == [], text
    record = json.loads(gate_record._record_path(repo).read_text("utf-8"))
    assert record["reasons"] == ["incomplete"], record
    assert {t["result"] for t in record["targets"]} == {"not-run"}


def _gone(pid):
    deadline = time.monotonic() + _HANG_S
    while process_state.alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    return not process_state.alive(pid)


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="reads /proc")
def test_what_a_goal_beside_the_others_leaves_running_is_ended_and_fails_it(made):
    notes = _script(made[0], side="sleep 300 >/dev/null 2>&1 & echo $! > side.child\n")
    out, record = _gate(made)
    assert out.returncode == 1 and "`side` left processes running" in out.stderr
    assert _results(record)[1:] == [("fast", "pass", 0), ("side", "fail", 1)]
    assert _gone(*_ids(notes, "side.child"))


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGKILL])
def test_an_interrupt_reaches_every_goal_and_a_killed_writer_leaves_none(made, number):
    """An interrupt arrives as one, so a goal can clean up after it."""
    repo, env = made
    trap = "trap 'touch %s.cleaned; exit 1' INT\n"
    lasting = "sleep 300 & echo $$ > %s.pid; touch %s.up; wait\n"
    notes = _script(
        repo,
        fast=trap % "fast" + "wait_for side.up\n" + lasting % ("fast", "fast"),
        side=trap % "side" + lasting % ("side", "side"),
    )
    proc = subprocess.Popen(
        _argv("side", ("first", "fast", "side")),
        cwd=str(repo),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + _HANG_S
        while not (notes / "fast.up").exists():
            assert proc.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        proc.send_signal(number)
        proc.wait(timeout=_HANG_S)
    finally:
        proc.kill()
        proc.wait()
    assert all(_gone(pid) for pid in _ids(notes, "fast.pid", "side.pid"))
    cleaned = [(notes / (g + ".cleaned")).exists() for g in ("fast", "side")]
    assert cleaned == [number == signal.SIGINT] * 2
    record = json.loads(gate_record._record_path(repo).read_text("utf-8"))
    assert record["reasons"] == ["incomplete"], record


def _on_a_terminal(made, alongside):
    """The writer in the foreground of a terminal of its own, and that terminal."""
    repo, env = made
    master, slave = pty.openpty()
    try:
        proc = subprocess.Popen(
            _argv(alongside, ("first", "fast", "side")),
            cwd=str(repo),
            env=dict(env, TERM="xterm"),
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
        )
    finally:
        os.close(slave)
    return proc, master


def _read_out(proc, master):
    """What was written to the terminal until its last writer closed it. The writer
    is killed after _HANG_S, which ends the read as well."""
    text = b""
    watchdog = threading.Timer(_HANG_S, proc.kill)
    watchdog.start()
    try:
        while True:
            try:
                data = os.read(master, 65536)
            except OSError:  # noqa: DROP001 -- Linux: every writer has closed it
                break
            if not data:
                break
            text += data
    finally:
        watchdog.cancel()
        os.close(master)
        proc.wait()
    return text.decode("utf-8", "replace")


@pytest.mark.parametrize("alongside", ["side", ""])
@pytest.mark.parametrize("terminal", [True, False])
def test_goals_page_through_cat_only_when_the_writer_has_a_terminal(
    made, terminal, alongside
):
    """A pager that found the terminal through stderr would wait for a key."""
    repo, env = made
    _script(repo, side='echo "pagers=$GIT_PAGER,$PAGER"\n')
    if terminal:
        text = _read_out(*_on_a_terminal(made, alongside))
    else:
        text = subprocess.run(
            _argv(alongside, ("first", "fast", "side")),
            cwd=str(repo),
            env=env,
            capture_output=True,
            text=True,
            start_new_session=True,
            timeout=_HANG_S,
        ).stdout
    assert ("pagers=cat,cat" if terminal else "pagers=,") in text


@pytest.mark.parametrize("alongside", ["side", ""])
@pytest.mark.parametrize(
    "use",
    [
        "read key </dev/tty",
        "stty -echo </dev/tty",
        "bash -ic true",
        "git --paginate log --format=the-log",
    ],
    ids=["reads", "sets", "interactive-shell", "pager"],
)
def test_a_goal_that_uses_the_terminal_does_not_stop_the_gate(made, use, alongside):
    """The kernel stops a background group that touches its session's terminal,
    and nothing would continue it."""
    notes = _script(made[0], side=use + "\necho goal-over; touch side.over\n")
    text = _read_out(*_on_a_terminal(made, alongside))
    assert (notes / "side.over").exists(), text
    assert "goal-over" in text
    assert ("the-log" in text) == ("the-log" in use), text


def test_a_paused_gate_pauses_its_goals_and_continues_them(made):
    """Ctrl-Z reaches the writer's group alone; each goal is in one of its own."""
    repo, env = made
    tick = "while :; do echo >> %s.ticks; sleep 0.05; done\n"
    notes = _script(repo, fast=tick % "fast", side=tick % "side")
    ticks = [notes / "fast.ticks", notes / "side.ticks"]
    proc = subprocess.Popen(
        _argv("side", ("first", "fast", "side")),
        cwd=str(repo),
        env=env,
        # A group whose parent is in its session: no other can be paused.
        preexec_fn=os.setpgrp,
    )

    def sizes():
        return [t.stat().st_size if t.exists() else 0 for t in ticks]

    def wait_for_more(than):
        deadline = time.monotonic() + 60
        while not all(now > was for now, was in zip(sizes(), than, strict=True)):
            assert proc.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)

    try:
        wait_for_more([0, 0])
        proc.send_signal(signal.SIGTSTP)
        os.waitid(os.P_PID, proc.pid, os.WSTOPPED)
        paused = sizes()
        time.sleep(0.5)
        assert sizes() == paused
        proc.send_signal(signal.SIGCONT)
        wait_for_more(paused)
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=60) == 130
    finally:
        proc.send_signal(signal.SIGCONT)
        proc.terminate()
        proc.wait()


@pytest.mark.parametrize("named", ["sidle", "first"])
def test_a_name_that_is_no_later_goal_is_refused_before_any_goal(made, named):
    notes = _script(made[0])
    out, _record = _gate(made, named)
    assert out.returncode == 2 and repr(named) in out.stderr, out.stderr
    assert not (notes / "first.ran").exists()


def test_a_dry_run_runs_the_goals_in_turn(made):
    """`side` would wait for ever for a file only a goal after it leaves."""
    notes = _script(made[0], side="[ ! -e fast.ran ] && echo alone\n")
    out, _record = _gate(made, goals=("first", "side", "fast"), makeflags="n")
    assert (out.returncode, out.stdout) == (0, "alone\n"), out.stderr
    assert (notes / "fast.ran").exists()


def test_a_parallel_make_runs_the_gate_without_a_jobserver_warning(tmp_path):
    repo, env = gate_record._build(tmp_path)
    out = gate_record._verify(repo, env, "-j4")
    assert out.returncode == 0, out.stdout
    assert "`test` runs beside the goals below" in out.stdout, out.stdout
    assert "jobserver" not in out.stdout, out.stdout
