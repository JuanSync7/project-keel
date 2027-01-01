"""
title: Time limits, unreadable project metadata and one-line shell failures
summary: Every time-limit key stops at a bound that every kind of wait takes, the version guard refuses a pyproject.toml it cannot read, and the shell exit_fail prints the one line the Python report prints.
"""

import asyncio
import io
import math
import select
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_python_version
import config_loader
from child_env import build_child_env
from exit_codes import ExitCode, report

pytestmark = pytest.mark.unit

# A wait on a pipe or a socket hands poll its time in milliseconds as a C int,
# so this many seconds is the first that no such wait takes.
_PAST_POLL = 2147484
_UNITS = {"minutes": 60}


def _in_unit(row: config_loader.Key, seconds: float) -> Any:
    """*seconds* in the unit and shape *row* holds: a table gets one entry."""
    value = seconds / _UNITS.get(row.path[-1].rsplit("_", 1)[-1], 1)
    whole = math.ceil(value) if row.type != "number" else value
    return {"a": whole} if row.type == "object" else whole


_TIMED = [
    row
    for row in config_loader.KEYS
    if any(word in row.path[-1] for word in ("timeout", "seconds", "minutes"))
    or "the seconds" in row.meaning
    or "the minutes" in row.meaning
]


def test_the_walk_finds_the_time_limit_keys() -> None:
    names = {".".join(row.path) for row in _TIMED}
    assert "canary.step_timeout_minutes" in names
    assert "secrets.scanner.download_timeout_seconds" in names
    assert "models.timeout_seconds" in names
    assert "make_targets.effect_proof_timeouts" in names


@pytest.mark.parametrize("row", _TIMED, ids=[".".join(r.path) for r in _TIMED])
def test_a_time_limit_past_what_a_wait_takes_is_refused(row: config_loader.Key) -> None:
    assert row.accepts is not None
    accepts = row.accepts[0]
    assert accepts(_in_unit(row, 60)), "the walk asks in the wrong unit or shape"
    assert not accepts(_in_unit(row, _PAST_POLL))
    assert not accepts(_in_unit(row, 10**12))


def test_the_canary_step_bound_is_in_minutes() -> None:
    (row,) = [r for r in _TIMED if r.path[-1] == "step_timeout_minutes"]
    assert row.accepts is not None
    most = config_loader.MOST_SECONDS // 60
    assert row.accepts[0](most)
    assert not row.accepts[0](most + 1)


def test_the_longest_gate_leaves_a_tool_limit_to_accept() -> None:
    # agents.tool_timeout_seconds must cover the gate limit, its grace twice and
    # the margin, so the shared bound has to sit above the largest such sum.
    keys = {row.path: row for row in config_loader.KEYS}
    gate = keys[("make_targets", "gate_timeout_seconds")]
    grace = keys[("make_targets", "gate_stop_grace_seconds")]
    assert gate.accepts is not None and grace.accepts is not None
    assert gate.accepts[0](604800) and not gate.accepts[0](604801)
    assert grace.accepts[0](3600) and not grace.accepts[0](3601)
    margin = keys[("agents", "tool_gate_margin_seconds")].default
    assert 604800 + 2 * 3600 + margin <= config_loader.MOST_SECONDS


def _wait_pipes(seconds: float) -> None:
    subprocess.run(
        [sys.executable, "-c", "print(1)"],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=build_child_env(),
        timeout=seconds,
    )


def _wait_exit(seconds: float) -> None:
    subprocess.run(
        [sys.executable, "-c", ""], check=True, env=build_child_env(), timeout=seconds
    )


def _wait_poll(seconds: float) -> None:
    near, far = socket.socketpair()
    with near, far:
        far.send(b"x")
        poller = select.poll()
        poller.register(near, select.POLLIN)
        assert poller.poll(math.ceil(seconds * 1000))


def _wait_socket(seconds: float) -> None:
    near, far = socket.socketpair()
    with near, far:
        near.settimeout(seconds)
        # Late, so a limit that wraps round to a short one is caught.
        late = threading.Timer(1, far.send, (b"x",))
        late.start()
        try:
            assert near.recv(1) == b"x"
        finally:
            late.join()


def _wait_thread(seconds: float) -> None:
    done = threading.Event()
    late = threading.Timer(0.05, done.set)
    late.start()
    assert done.wait(seconds)
    late.join(seconds)


def _wait_asyncio(seconds: float) -> None:
    async def wait() -> None:
        task = asyncio.ensure_future(asyncio.sleep(0.05))
        done, _pending = await asyncio.wait([task], timeout=seconds)
        assert done == {task}

    asyncio.run(wait())


def _wait_sleep(seconds: float) -> None:
    class Woken(Exception):
        pass

    def wake(_signum: int, _frame: object) -> None:
        raise Woken

    before = signal.signal(signal.SIGALRM, wake)
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.05)
        with pytest.raises(Woken):
            time.sleep(seconds)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


@pytest.mark.parametrize(
    "wait",
    [
        _wait_pipes,
        _wait_exit,
        _wait_poll,
        _wait_socket,
        _wait_thread,
        _wait_asyncio,
        _wait_sleep,
    ],
    ids=lambda wait: wait.__name__[len("_wait_") :],
)
def test_every_kind_of_wait_takes_the_largest_time_limit(
    wait: Callable[[float], None],
) -> None:
    wait(config_loader.MOST_SECONDS)


def _guard_at(monkeypatch, root):
    monkeypatch.setattr(
        check_python_version, "__file__", str(root / "scripts" / "guard.py")
    )


@pytest.mark.parametrize("fault", ["directory", "not-utf-8"])
def test_an_unreadable_pyproject_is_not_an_absent_one(
    tmp_path, monkeypatch, capsys, fault
):
    if fault == "directory":
        (tmp_path / "pyproject.toml").mkdir()
    else:
        (tmp_path / "pyproject.toml").write_bytes(b"# \xff\n")
    _guard_at(monkeypatch, tmp_path)
    assert check_python_version.main() == ExitCode.USAGE
    said = capsys.readouterr()
    assert "pyproject.toml" in said.err
    assert "satisfies" not in said.out


def test_an_absent_pyproject_keeps_the_template_floor(tmp_path, monkeypatch, capsys):
    _guard_at(monkeypatch, tmp_path)
    assert check_python_version.main() == ExitCode.OK
    assert ">=3.10" in capsys.readouterr().out


_PARTS = [
    "one\ntwo",
    "one\r\ntwo",
    "one\rtwo",
    "trailing\n",
    "gap\n\nhere",
    "ends\n\n",
    "\nleads",
    "v\vf\fend",
    "plain * [a] \\n %s",
]


@pytest.mark.parametrize("part", _PARTS, ids=[repr(p) for p in _PARTS])
@pytest.mark.parametrize("place", [0, 1, 2], ids=["what", "on", "next"])
def test_exit_fail_prints_the_line_report_prints(tmp_path, part, place):
    parts = ["w", "o", "n"]
    parts[place] = part
    wanted = io.StringIO()
    what, on, next_step = parts
    report(ExitCode.FAILED, what, on, next_step, stream=wanted)
    proc = subprocess.run(
        [
            "sh",
            "-euc",
            '. "$1"; shift; exit_fail "$EXIT_FAILED" "$@"',
            "sh",
            str(_ROOT / "scripts" / "exit_codes.sh"),
            *parts,
        ],
        cwd=str(tmp_path),
        capture_output=True,
        timeout=60,
        env=build_child_env(root=str(_ROOT)),
    )
    assert proc.returncode == ExitCode.FAILED
    # The shell helper says the message in the script's one exit line.
    lead = f"sh: exit {int(ExitCode.FAILED)} {ExitCode.FAILED.name}: "
    assert proc.stderr.decode() == lead + wanted.getvalue()
