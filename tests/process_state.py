"""
title: Process state — whether a pid a test started still runs
summary: Says whether a process that a test started is still running, after the test tried to stop it. Every test uses `alive` rather than its own check, because a process that has just ended can look alive in several ways.

A zombie or dying task counts as gone: it runs nothing, and who reaps it is not the
test's to decide. A process reaped while /proc is being read is gone too. Any other
failure to read /proc counts as running, so a test that cannot tell fails rather than
passes.
"""

import os
import time

import pytest

# The /proc/<pid>/stat states of a task that runs nothing more.
_GONE_STATES = ("Z", "X")

# What reading /proc raises for a process that has been reaped.
_REAPED = (FileNotFoundError, ProcessLookupError)

# Without /proc `alive` says every process is gone, and git_tree cannot name what
# git started.
needs_proc = pytest.mark.skipif(
    not os.path.isdir("/proc"), reason="git's helpers are found through /proc"
)


def alive(pid):
    """True while *pid* runs: it exists, and /proc does not show it a zombie
    or dying."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:  # noqa: DROP001 -- a pid that does not exist is not alive
        return False
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8") as fh:
            stat = fh.read()
    except _REAPED:  # noqa: DROP001 -- reaped after signal 0 found it, so it is not alive
        # Reaped after signal 0 found it: before the open (a verify at load
        # average 9 hit this) or between the open and the read.
        return False
    except OSError:  # noqa: DROP001 -- a stat it may not read belongs to a live process
        return True
    # The command name in parentheses may hold spaces or `)`; the state is
    # the first field after the last `)`.
    return stat.rsplit(")", 1)[1].split()[0] not in _GONE_STATES


def still_running(pids: list[int]) -> list[int]:
    """Those of *pids* that still run once they have had 10 seconds to go."""
    deadline = time.monotonic() + 10  # init reaps them in its own time
    while any(map(alive, pids)) and time.monotonic() < deadline:
        time.sleep(0.05)
    return [pid for pid in pids if alive(pid)]
