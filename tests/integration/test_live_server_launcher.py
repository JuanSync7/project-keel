"""
title: Integration — the live-server launcher starts its child as python -m would
kind: tests
layer: n/a
summary: The e2e harness launcher (tests/live_server.py), driven with a stub `uvicorn` module in a temporary project instead of a real server, so no case is end-to-end evidence. The child stays alive and answers after the thread that launched it has ended, a SIGTERM or an interrupt at an awkward point still stops and reaps the server, and the child sees the module search path, arguments and imported modules that `python -m uvicorn` gives it. tests/e2e/test_server_shutdown.py drives it with real servers.
"""

import json
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT))

from scripts.child_env import build_child_env  # noqa: E402

import live_server  # noqa: E402
import process_state  # noqa: E402

pytestmark = pytest.mark.integration


def test_a_child_outlives_its_launching_thread(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    ready, request, answer = (
        tmp_path / name for name in ("ready", "request", "answer")
    )
    (tmp_path / "uvicorn.py").write_text(
        "import os, time\nwith open(%r, 'w'): pass\n"
        "while not os.path.exists(%r): time.sleep(0.01)\n"
        "with open(%r, 'w'): pass\ntime.sleep(60)\n"
        % (str(ready), str(request), str(answer)),
        encoding="utf-8",
    )
    config = live_server.load_server_config(str(_ROOT))

    def wait_ready(proc, *args):
        deadline = time.monotonic() + config["ready_timeout_s"]
        while not ready.exists():
            assert proc.poll() is None
            assert time.monotonic() < deadline
            time.sleep(config["probe_interval_s"])

    monkeypatch.setattr(live_server, "free_port", lambda host: 0)
    monkeypatch.setattr(live_server, "_wait_ready", wait_ready)
    context = live_server.live_server(str(tmp_path), str(tmp_path))
    with ThreadPoolExecutor(max_workers=1) as pool:
        server = pool.submit(context.__enter__).result(
            timeout=config["ready_timeout_s"]
        )
    try:
        # Executor shutdown joins the OS thread; ask for a reply afterwards,
        # so a signal pending delivery cannot look like a surviving server.
        request.touch()
        deadline = time.monotonic() + config["ready_timeout_s"]
        while not answer.exists():
            assert process_state.alive(server.pid)
            assert time.monotonic() < deadline
            time.sleep(config["probe_interval_s"])
    finally:
        context.__exit__(None, None, None)


def test_the_termination_guard_still_holds_during_teardown(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    (tmp_path / "uvicorn.py").write_text(
        "import time\ntime.sleep(60)\n", encoding="utf-8"
    )
    stop_group, during_stop = live_server._stop_group, []

    def stop(proc, timeout_s):
        during_stop.append(signal.getsignal(signal.SIGTERM))
        stop_group(proc, timeout_s)

    monkeypatch.setattr(live_server, "free_port", lambda host: 0)
    monkeypatch.setattr(live_server, "_wait_ready", lambda *args: None)
    monkeypatch.setattr(live_server, "_stop_group", stop)
    before = signal.getsignal(signal.SIGTERM)
    with live_server.live_server(str(tmp_path), str(tmp_path)):
        guard = signal.getsignal(signal.SIGTERM)
    assert guard != before
    assert during_stop == [guard]
    assert signal.getsignal(signal.SIGTERM) == before


def test_the_termination_guard_leaves_an_ignored_signal_ignored():
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        with live_server._termination_deferred():
            assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
            assert signal.getsignal(signal.SIGTERM) != signal.SIG_IGN
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    finally:
        signal.signal(signal.SIGHUP, before)


# Runs in its own interpreter: each case signals the process it runs in.
_SIGNALLED = """
import os, signal, subprocess, sys
sys.path.insert(0, {tests!r})
import live_server
signal.signal(signal.SIGTERM, signal.SIG_DFL)
live_server.free_port = lambda host: 0
stop_group = live_server._stop_group
def stop(proc, timeout_s):
    stop_group(proc, timeout_s)
    with open({stopped!r}, "a") as fh:
        fh.write("%s\\n" % proc.returncode)
live_server._stop_group = stop
pending = [True]
def signalling(real):
    def call(*args):
        if pending:
            pending.clear()
            os.kill(os.getpid(), signal.SIGTERM)
        return real(*args)
    return call
{setup}
with live_server.live_server({project!r}, {project!r}):
    {body}
"""
_NO_PROBE = "live_server._wait_ready = lambda *args: None"
_RAN = "print('the scenario ran', flush=True)"
# A scenario interrupted by one signal is left to clean up despite a second.
_CLEANUP = """try:
        os.kill(os.getpid(), signal.SIGTERM)
    finally:
        os.kill(os.getpid(), signal.SIGTERM)
        print("cleaned up", flush=True)"""
# The signal lands while the server is being spawned, before there is anything
# to interrupt: the scenario must not start.
_IN_SPAWN = """
def spawned(init):
    send = signalling(lambda: None)
    def call(*args, **kwargs):
        init(*args, **kwargs)
        send()
    return call
subprocess.Popen.__init__ = spawned(subprocess.Popen.__init__)
"""
_IN_WAIT = "subprocess.Popen._try_wait = signalling(subprocess.Popen._try_wait)"
# The signal lands inside the readiness wait's read of the server's exit, which
# is outside the interruptible part: the read returns before anything is raised.
_IN_STATUS_READ = """
real_waitid = os.waitid
def waitid(*args):
    if not pending:
        return real_waitid(*args)
    info = signalling(real_waitid)(*args)
    print("status read", flush=True)
    return info
os.waitid = waitid
"""


@pytest.mark.parametrize(
    "setup, body, printed",
    [
        (_NO_PROBE, _IN_WAIT, ""),
        (_NO_PROBE, _IN_WAIT + "; os.kill(os.getpid(), signal.SIGTERM); " + _RAN, ""),
        (_IN_STATUS_READ, _RAN, "status read\n"),
        (_NO_PROBE + _IN_SPAWN, _RAN, ""),
        (_NO_PROBE, _CLEANUP, "cleaned up\n"),
    ],
    ids=[
        "in-the-stop's-wait",
        "again-during-the-stop",
        "in-the-readiness-status-read",
        "in-the-spawn",
        "again-during-the-scenario's-cleanup",
    ],
)
def test_a_signal_inside_a_wait_stops_the_server_once(tmp_path, setup, body, printed):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    (tmp_path / "uvicorn.py").write_text(
        "import time\ntime.sleep(60)\n", encoding="utf-8"
    )
    stopped = tmp_path / "stopped"
    script = _SIGNALLED.format(
        tests=str(_ROOT / "tests"),
        project=str(tmp_path),
        stopped=str(stopped),
        setup=setup,
        body=body,
    )
    config = live_server.load_server_config(str(_ROOT))
    # The timeout is the failure mode under test: a handler that waits on the
    # process it interrupted never returns.
    run = subprocess.run(
        [sys.executable, "-c", script],
        env=build_child_env(root=str(_ROOT)),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=config["ready_timeout_s"] + config["stop_timeout_s"],
    )
    assert run.returncode == -signal.SIGTERM, run.stderr
    assert run.stdout == printed
    (status,) = stopped.read_text(encoding="utf-8").split()
    assert status != "None"  # stopped once, and reaped before the runner ended


# The e2e gate holds one server in a session-scoped fixture, so the guard is
# entered in one frame and the signal lands in another: a test's body.
_CONFTEST = """
import sys
sys.path.insert(0, {tests!r})
import pytest
import live_server
live_server.free_port = lambda host: 0
live_server._wait_ready = lambda *args: None
@pytest.fixture(scope="session")
def server():
    with live_server.live_server({project!r}, {project!r}) as served:
        yield served
"""
_TWO_TESTS = """
import os, signal
def test_signalled(server):
    os.kill(os.getpid(), signal.SIGTERM)
def test_later(server):
    print("the scenario ran", flush=True)
"""


def test_a_signal_ends_a_pytest_run_holding_a_session_server(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    (tmp_path / "uvicorn.py").write_text(
        "import time\ntime.sleep(60)\n", encoding="utf-8"
    )
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text(
        _CONFTEST.format(tests=str(_ROOT / "tests"), project=str(tmp_path)),
        encoding="utf-8",
    )
    (tmp_path / "test_two.py").write_text(_TWO_TESTS, encoding="utf-8")
    config = live_server.load_server_config(str(_ROOT))
    run = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-s", "-q", "-p", "no:cacheprovider"],
        cwd=str(tmp_path),
        env=build_child_env(root=str(_ROOT)),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=config["ready_timeout_s"] + config["stop_timeout_s"],
    )
    assert run.returncode == -signal.SIGTERM, run.stdout + run.stderr
    assert "the scenario ran" not in run.stdout


def test_an_interrupt_just_after_the_spawn_reaps_the_server(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    (tmp_path / "uvicorn.py").write_text(
        "import time\ntime.sleep(60)\n", encoding="utf-8"
    )
    spawned, pending, close = [], [], os.close

    class Recorded(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            spawned.append(self)
            pending.append(True)

    def interrupted_close(fd):
        close(fd)
        if pending:
            pending.clear()
            raise KeyboardInterrupt

    monkeypatch.setattr(live_server, "free_port", lambda host: 0)
    monkeypatch.setattr(live_server.subprocess, "Popen", Recorded)
    monkeypatch.setattr(live_server.os, "close", interrupted_close)
    context = live_server.live_server(str(tmp_path), str(tmp_path))
    with pytest.raises(KeyboardInterrupt):
        context.__enter__()
    (proc,) = spawned
    assert proc.returncode is not None


def test_the_launcher_preserves_module_search_and_import_state(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    record = tmp_path / "imports.json"
    (tmp_path / "uvicorn.py").write_text(
        "import sys, json\n"
        "with open(%r, 'w') as stream:\n"
        "    json.dump({'path': sys.path, 'argv': sys.argv, 'modules': {name: getattr(module, '__file__', None) "
        "for name, module in sys.modules.copy().items()}}, stream)\n" % str(record),
        encoding="utf-8",
    )
    config = live_server.load_server_config(str(_ROOT))
    timeout = config["ready_timeout_s"]
    args = [
        "unused:app",
        "--app-dir",
        str(tmp_path),
        "--host",
        config["host"],
        "--port",
        "0",
    ]
    subprocess.run(
        [sys.executable, "-m", "uvicorn", *args],
        cwd=str(tmp_path),
        env=build_child_env(root=str(_ROOT)),
        check=True,
        timeout=timeout,
    )
    expected = json.loads(record.read_text(encoding="utf-8"))
    record.write_text("null", encoding="utf-8")

    def wait_ready(proc, *args):
        assert proc.wait(timeout=timeout) == 0

    monkeypatch.setattr(live_server, "free_port", lambda host: 0)
    monkeypatch.setattr(live_server, "_wait_ready", wait_ready)
    with live_server.live_server(str(tmp_path), str(tmp_path), app="unused:app"):
        actual = json.loads(record.read_text(encoding="utf-8"))
    assert actual["path"] == expected["path"]
    assert actual["argv"] == expected["argv"]
    assert actual["modules"] == expected["modules"], {
        "extra": sorted(set(actual["modules"]) - set(expected["modules"])),
        "missing": sorted(set(expected["modules"]) - set(actual["modules"])),
        "different": sorted(
            name
            for name in set(actual["modules"]) & set(expected["modules"])
            if actual["modules"][name] != expected["modules"][name]
        ),
    }


# A leader that exits at once and leaves a child in its group.
_LEAVES_A_CHILD = (
    "import subprocess, sys\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],"
    " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
    "open(sys.argv[1], 'w').write(str(child.pid))\n"
)


def _signals_to_a_reaped_leader(monkeypatch):
    """The group ids signalled after their leader, a child of this process,
    was reaped: the id is then free to pass to an unrelated process."""
    late, send = [], os.killpg

    def recording(pgid, sig):
        try:
            os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except ChildProcessError:
            late.append((pgid, sig))
        send(pgid, sig)

    monkeypatch.setattr(os, "killpg", recording)
    return late


def _gone(pid, timeout_s=10):
    deadline = time.monotonic() + timeout_s
    while process_state.alive(pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)
    return True


@pytest.mark.skipif(not hasattr(os, "waitid"), reason="needs os.waitid")
def test_a_server_that_exited_stays_unreaped_until_its_group_is_stopped(
    tmp_path, monkeypatch
):
    late = _signals_to_a_reaped_leader(monkeypatch)
    child = tmp_path / "child"
    with open(tmp_path / "log", "w+b") as log:
        proc = subprocess.Popen(
            [sys.executable, "-c", _LEAVES_A_CHILD, str(child)],
            env=build_child_env(root=str(_ROOT)),
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
        try:
            with pytest.raises(live_server.LiveServerError, match="with code 0"):
                live_server._wait_ready(
                    proc,
                    log,
                    "http://127.0.0.1:9/",
                    {"probe_interval_s": 0.05},
                    60,
                    nullcontext,
                )
            assert proc.returncode is None, "the readiness wait reaped the leader"
        finally:
            live_server._stop_group(proc, 5)
    assert proc.returncode == 0
    assert _gone(int(child.read_text(encoding="utf-8")))
    assert late == []


@pytest.mark.skipif(not hasattr(os, "waitid"), reason="needs os.waitid")
def test_an_mcp_exchange_signals_no_reaped_server(tmp_path, monkeypatch):
    late = _signals_to_a_reaped_leader(monkeypatch)
    child = tmp_path / "child"
    server = tmp_path / "server.py"
    server.write_text(
        "import sys\nsys.argv.append(%r)\n" % str(child)
        + _LEAVES_A_CHILD
        + "print('{}')\n",
        encoding="utf-8",
    )
    assert live_server.mcp_exchange(str(_ROOT), server, [], 30) == [{}]
    assert _gone(int(child.read_text(encoding="utf-8")))
    assert late == []
