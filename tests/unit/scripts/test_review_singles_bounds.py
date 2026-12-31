"""
title: Time limits, unreadable project metadata and one-line shell failures
summary: Every numeric time-limit key has an upper bound, the version guard refuses a pyproject.toml it cannot read, and the shell exit_fail prints the one line the Python report prints.
"""

import io
import subprocess
import sys
import threading
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_python_version  # noqa: E402
import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode, report  # noqa: E402

pytestmark = pytest.mark.unit

_TIMED = [
    row
    for row in config_loader.KEYS
    if row.type in ("int", "float", "number")
    and any(word in row.path[-1] for word in ("timeout", "seconds", "minutes"))
]


def test_the_walk_finds_the_time_limit_keys():
    names = {".".join(row.path) for row in _TIMED}
    assert "canary.step_timeout_minutes" in names
    assert "secrets.scanner.download_timeout_seconds" in names


@pytest.mark.parametrize("row", _TIMED, ids=[".".join(r.path) for r in _TIMED])
def test_a_time_limit_past_what_a_wait_takes_is_refused(row):
    assert row.accepts is not None
    assert not row.accepts[0](10**400)
    assert not row.accepts[0](10**12)


def test_the_canary_step_bound_is_in_minutes():
    (row,) = [r for r in _TIMED if r.path[-1] == "step_timeout_minutes"]
    most = int(threading.TIMEOUT_MAX // 60)
    assert row.accepts[0](most)
    assert not row.accepts[0](most + 1)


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
