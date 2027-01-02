"""
title: Time limits, unreadable project metadata and one-line shell failures
summary: Every time-limit key stops at a bound that every kind of wait takes, the version guard refuses a pyproject.toml it cannot read, and the shell exit_fail prints the one line the Python report prints.
"""

import asyncio
import io
import json
import math
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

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
_UNITS = {"ms": 0.001, "minutes": 60, "hours": 3600, "days": 86400}

# The numeric keys nothing waits on, so none needs the bound of a time limit. A
# number that is in no group here and takes more than a wait can fails the walk.
_NOT_A_WAIT = {
    "a count of things": (
        "agents.max_model_calls",
        "agents.max_session_model_calls",
        "audit.max_judged_trees",
        "canary.workers",
        "evals.live.max_calls",
        "runtimes.max_steps",
        "test_quality.assertions.helper_depth",
        "tests.cache_max_entries",
        "tests.durations",
        "tests.workers",
        "transports.grpc.maximum_concurrent_rpcs",
        "transports.grpc.workers",
    ),
    "a size in bytes, mebibytes or characters": (
        "agents.tool_max_output_bytes",
        "dependency_audit.max_shown_chars",
        "layers.frontend.browser_probe.stderr_max_chars",
        "models.max_reply_bytes",
        "secrets.scanner.download_max_bytes",
        "tests.memory_scratch_min_free_mb",
        "transports.mcp.max_request_bytes",
        "transports.rest.max_request_bytes",
        "transports.serve.memory_cap_mb",
    ),
    "a number that names one document or release": (
        "adr.template_contract_from",
        "toolchain.node_major",
    ),
    "days compared with the days to a date": ("dependency_audit.max_review_days",),
}


def _accepts(row: config_loader.Key, value: float) -> bool:
    """Whether *row* accepts *value*, in a table as its one entry."""
    shaped = {"a": value} if row.type == "object" else value
    return row.accepts is None or bool(row.accepts[0](shaped))


def _numeric(row: config_loader.Key) -> bool:
    """A number, or a table whose every entry must be one."""
    if row.type == "object":
        return row.accepts is not None and (
            _accepts(row, 1) and not row.accepts[0]({"a": "x"})
        )
    return row.type.startswith(("int", "number"))


def _past_every_wait(rows: Iterable[config_loader.Key]) -> set[str]:
    """The numeric keys of *rows* that accept a time no pipe wait takes, read in
    the unit the name ends with, else in seconds."""
    return {
        ".".join(row.path)
        for row in rows
        if _numeric(row)
        and _accepts(
            row,
            math.ceil(_PAST_POLL / _UNITS.get(row.path[-1].rsplit("_", 1)[-1], 1)),
        )
    }


def test_every_number_a_wait_cannot_take_is_named_as_no_wait() -> None:
    listed = [key for keys in _NOT_A_WAIT.values() for key in keys]
    assert len(listed) == len(set(listed))
    assert _past_every_wait(config_loader.KEYS) == set(listed), (
        "give a time limit the bound MOST_SECONDS; list another number in "
        "_NOT_A_WAIT, and drop a listed key that has gone or has a bound"
    )


@pytest.mark.parametrize(
    "name, most",
    [
        ("grace", None),
        ("poll_interval", None),
        ("deadline", 10**9),
        ("wait_ms", 2147484000),
        ("step_minutes", config_loader.MOST_SECONDS),
        ("lease_hours", 597),
        ("lease_days", 25),
    ],
)
def test_the_walk_catches_a_time_limit_whatever_its_name(
    name: str, most: int | None
) -> None:
    (row,) = config_loader.rows(("canary", "workers"))
    accepts = (lambda value: most is None or value <= most, "planted")
    planted = row._replace(path=("x", name), meaning="how long", accepts=accepts)
    assert _past_every_wait([planted]) == {"x." + name}


_BOUNDED = [
    row
    for row in config_loader.KEYS
    if _numeric(row) and ".".join(row.path) not in sum(_NOT_A_WAIT.values(), ())
]


@pytest.mark.parametrize("row", _BOUNDED, ids=[".".join(r.path) for r in _BOUNDED])
def test_the_settings_row_states_the_largest_value_its_key_accepts(
    row: config_loader.Key,
) -> None:
    low = next(value for value in range(1, 10) if _accepts(row, value))
    high = 10**12
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (middle, high) if _accepts(row, middle) else (low, middle)
    key = ".".join(row.path)
    parts = _ROOT / "docs" / "reference" / "settings.d" / "01-config-project-json"
    stated = [
        line.split(" | ")[3]
        for part in sorted(parts.glob("*.part"))
        for line in part.read_text(encoding="utf-8").splitlines()
        if line.startswith(("| `%s`" % key, "| `%s.<" % key))
    ]
    assert len(stated) == 1, stated
    assert str(low) in [word.strip("`:;,") for word in stated[0].split()], stated[0]


_JOURNEYS = sorted((_ROOT / "src" / "frontend").glob("*/playwright.config.ts"))
_MOST_MS = config_loader.MOST_SECONDS * 1000


def test_each_journey_config_spells_the_shared_bound() -> None:
    assert len(_JOURNEYS) == 2, _JOURNEYS
    for config in _JOURNEYS:
        line = "const MAX_WAIT_MS = %s\n" % format(_MOST_MS, "_")
        assert line in config.read_text(encoding="utf-8"), config


@pytest.mark.parametrize("milliseconds", [_MOST_MS, _MOST_MS + 1])
@pytest.mark.parametrize("config", _JOURNEYS, ids=lambda path: path.parent.name)
def test_a_journey_wait_past_the_shared_bound_is_refused_by_its_key(
    tmp_path: Path, config: Path, milliseconds: int
) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on PATH")
    runner = tmp_path / "node_modules" / "@playwright" / "test"
    runner.mkdir(parents=True)
    (runner / "package.json").write_text(
        '{"type": "module", "exports": "./index.js"}', encoding="utf-8"
    )
    (runner / "index.js").write_text(
        "export const defineConfig = (c) => c\nexport const devices = {}\n",
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    (tmp_path / "astro.config.mjs").write_text("export default {}", encoding="utf-8")
    shutil.copy(config, tmp_path)
    manifest = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    manifest["layers"]["frontend"]["journey"]["server_timeout_ms"] = milliseconds
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    # Node runs TypeScript by leaving its types out; the flag asks an older one to.
    done = subprocess.run(
        [node, "--experimental-strip-types", config.name],
        cwd=tmp_path,
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if milliseconds == _MOST_MS:
        assert done.returncode == 0, done.stderr
    else:
        assert done.returncode != 0
        assert "layers.frontend.journey.server_timeout_ms must be" in done.stderr
        assert str(_MOST_MS) in done.stderr


def test_the_canary_step_bound_is_in_minutes() -> None:
    (row,) = config_loader.rows(("canary", "step_timeout_minutes"))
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


# Each wait below says whether what it waited for came: a limit that wraps round
# to a short one ends the wait first, and a limit too large raises.


def _wait_pipes(seconds: float) -> bool:
    done = subprocess.run(
        [sys.executable, "-c", "print(1)"],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=build_child_env(),
        timeout=seconds,
    )
    return done.stdout.split() == [b"1"]


def _wait_exit(seconds: float) -> bool:
    done = subprocess.run(
        [sys.executable, "-c", "raise SystemExit(7)"],
        check=False,
        env=build_child_env(),
        timeout=seconds,
    )
    return done.returncode == 7


def _wait_poll(seconds: float) -> bool:
    near, far = socket.socketpair()
    with near, far:
        poller = select.poll()
        poller.register(near, select.POLLIN)
        # Late, so a limit that is cut short is caught.
        late = threading.Timer(0.2, far.send, (b"x",))
        late.start()
        try:
            return bool(poller.poll(math.ceil(seconds * 1000)))
        finally:
            late.join()


def _wait_socket(seconds: float) -> bool:
    near, far = socket.socketpair()
    with near, far:
        near.settimeout(seconds)
        # Late, so a limit that wraps round to a short one is caught.
        late = threading.Timer(1, far.send, (b"x",))
        late.start()
        try:
            return near.recv(1) == b"x"
        finally:
            late.join()


def _wait_thread(seconds: float) -> bool:
    done = threading.Event()
    late = threading.Timer(0.05, done.set)
    late.start()
    came = done.wait(seconds)
    late.join(seconds)
    return came and not late.is_alive()


def _wait_asyncio(seconds: float) -> bool:
    async def wait() -> bool:
        task = asyncio.ensure_future(asyncio.sleep(0.05))
        done, _pending = await asyncio.wait([task], timeout=seconds)
        return done == {task}

    return asyncio.run(wait())


def _wait_sleep(seconds: float) -> bool:
    class Woken(Exception):
        pass

    def wake(_signum: int, _frame: object) -> None:
        raise Woken

    before = signal.signal(signal.SIGALRM, wake)
    try:
        try:
            # Inside, so an alarm that comes before the sleep is caught too.
            signal.setitimer(signal.ITIMER_REAL, 0.05)
            time.sleep(seconds)
            signal.setitimer(signal.ITIMER_REAL, 0)
        except Woken:  # noqa: DROP001 -- the alarm is what this sleep waits for
            return True
        return False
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
    wait: Callable[[float], bool],
) -> None:
    assert wait(config_loader.MOST_SECONDS), "the time limit ended the wait first"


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
