"""
title: Unit — exit_codes (the closed list of exit codes and the one place a process ends)
kind: tests
layer: n/a
summary: ExitCode is a closed, alias-free enum whose every member carries its value, a meaning and what to do, and compares equal to its int. NOTHING_JUDGED is 13 and CONFIG, the config loader's refusal, is 14, each non-zero and outside the bands other programs use, the launcher's reserved statuses and every farm status config/project.json configures. Called where no process ends, as here, report writes exactly one `<what>: <on>; <next>` line to the stream it is given (stderr by default, never stdout) and returns the member; in a program that ends through finish that text waits and is written once, as the meaning on the last line, below anything the program wrote after it, and a report another ending replaced is written above that line. it refuses a blank or non-string part by name, a bare int and OK, and writes nothing when it refuses. passthrough wraps a wrapped tool's status, spells a signal death the way the shell does and refuses anything but an int. finish exits with a member's or a passed-through value after the exit line (tests/exit_line.py), and exits USAGE with one line naming the value when it is handed a bare int, a bool or None. fail puts its text on that line. As a child process, every ending prints one exit line, on stderr alone and last also where both streams go to one file: a success, a failure, a wrapped status, argparse's usage exit and --help, and an uncaught exception; a stdout or stderr that is closed or full changes no status silently, and a program that only imports the helper prints none. The module parses on the oldest interpreter a hook runs it under, and runs there when the host has one.
"""

import ast
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "tests" / "integration"))

import exit_codes  # noqa: E402
import launch  # noqa: E402
import test_gate_scope as gate_scope  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import (  # noqa: E402
    BlankMessagePart,
    ExitCode,
    PassedThrough,
    fail,
    finish,
    passthrough,
    report,
)

import exit_line  # noqa: E402

pytestmark = pytest.mark.unit

_HELPER = _ROOT / "scripts" / "exit_codes.py"
_PARTS = ("what", "on", "next_step")


@pytest.mark.parametrize("part", _PARTS)
@pytest.mark.parametrize(
    "separator", ["\n", "\r", "\r\n", "\v", "\f", "\x85", "\u2028", "\u2029"]
)
def test_multiline_parts_still_write_one_failure_line(part, separator):
    parts = dict.fromkeys(_PARTS, "detail")
    parts[part] = "first" + separator + "second"
    stream = io.StringIO()
    assert report(ExitCode.USAGE, **parts, stream=stream) is ExitCode.USAGE
    assert stream.getvalue().splitlines() == [
        "first second: detail; detail"
        if part == "what"
        else "detail: first second; detail"
        if part == "on"
        else "detail: detail; first second"
    ]


# Statuses another program already gives a meaning, as inclusive (first, last)
# bands; a member a script chooses for a fact of its own stays outside them, so
# a caller that reads the number alone cannot take one for the other.
_TAKEN_BANDS = (
    # 0 and 1 are the shell's, 2 is argparse's and make's, 1 to 5 are pytest's.
    (0, 5),
    # sysexits.h.
    (64, 78),
    # timeout(1), `git bisect` skip, not executable, not found, then 128+signal.
    (124, 165),
    # What a shell reports for an exit status out of range.
    (255, 255),
)
# The two facts one number used to carry, and the member that no longer exists.
_SPLIT_MEMBERS = ("RED_RECORD", "BACKEND_ABSENT")
_RETIRED_MEMBER = "UNAVAILABLE"


def test_the_enum_is_closed_unique_and_every_member_says_what_it_means_and_what_to_do():
    members = list(ExitCode)
    assert members, "no member -- zero items"
    # __members__ lists an alias under its own name; a closed list has none.
    assert len(ExitCode.__members__) == len(members)
    assert len({int(m) for m in members}) == len(members)
    for member in members:
        assert isinstance(member, int) and member == member.value
        for text in (member.meaning, member.action):
            assert isinstance(text, str) and text.strip(), member
    assert ExitCode.OK == 0
    assert ExitCode(1) is ExitCode.FAILED and ExitCode(2) is ExitCode.USAGE
    with pytest.raises(ValueError):
        ExitCode(4)
    assert sorted(exit_codes.__all__) == sorted(
        ["BlankMessagePart", "ExitCode", "PassedThrough", "fail", "finish"]
        + ["passthrough", "path_argument", "report"]
    )


def test_the_red_record_and_the_absent_backend_are_two_members_with_their_own_value_meaning_and_action():
    """One number carries one fact: a red evidence record and a backend that
    did not answer each have a member, and neither value is one a shell,
    argparse, make, pytest, sysexits.h or a signal already uses."""
    names = set(ExitCode.__members__)
    assert _RETIRED_MEMBER not in names
    assert set(_SPLIT_MEMBERS) <= names, sorted(names)
    red, absent = (ExitCode[name] for name in _SPLIT_MEMBERS)
    assert int(red) != int(absent)
    others = [m for m in ExitCode if m not in (red, absent)]
    assert others, "no other member -- zero items"
    for member in (red, absent):
        assert all(int(member) != int(other) for other in others), member
        taken = [band for band in _TAKEN_BANDS if band[0] <= int(member) <= band[1]]
        assert taken == [], (member, taken)
        assert member.meaning.strip() and member.action.strip(), member
    assert red.meaning != absent.meaning
    assert red.action != absent.action


def test_no_capacity_is_its_own_member_outside_the_taken_bands():
    """A launch that did not run because the farm did not start it within the
    wait and this host had no spare compute is a fact of its own: neither a
    failure of the command nor a backend that did not answer."""
    assert "NO_CAPACITY" in ExitCode.__members__, sorted(ExitCode.__members__)
    member = ExitCode.NO_CAPACITY
    others = [m for m in ExitCode if m is not member]
    assert others, "no other member -- zero items"
    assert all(int(member) != int(other) for other in others), member
    taken = [band for band in _TAKEN_BANDS if band[0] <= int(member) <= band[1]]
    assert taken == [], (member, taken)
    assert member.meaning.strip() and member.action.strip(), member
    assert member.meaning != ExitCode.BACKEND_ABSENT.meaning
    assert member.action != ExitCode.BACKEND_ABSENT.action


def _farm_statuses():
    """Every status a configured farm adapter reserves, read from
    config/project.json `launcher.farm.adapters`: a member equal to one would be
    a farm's verdict the caller could not tell from the script's own."""
    with open(str(_ROOT / "config" / "project.json"), encoding="utf-8") as fh:
        adapters = json.load(fh)["launcher"]["farm"]["adapters"]
    return {
        value
        for adapter in adapters.values()
        for key, value in adapter.items()
        if key.endswith("_status")
    }


def test_nothing_judged_is_thirteen_and_free():
    """A run that found no item to judge cannot answer yes, and it is not the
    answer no either: its own non-zero member, at a value no shell, tool, signal,
    launcher-reserved or farm-reserved status already means."""
    assert "NOTHING_JUDGED" in ExitCode.__members__, sorted(ExitCode.__members__)
    member = ExitCode.NOTHING_JUDGED
    assert member == 13 and member != ExitCode.OK
    others = [m for m in ExitCode if m is not member]
    assert all(int(member) != int(other) for other in others), member
    taken = [band for band in _TAKEN_BANDS if band[0] <= int(member) <= band[1]]
    assert taken == [], (member, taken)
    assert int(member) not in launch._STATUS_TAKEN
    farm = _farm_statuses()
    assert farm, "no farm status configured -- zero items"
    assert int(member) not in farm, sorted(farm)
    assert member.meaning != ExitCode.FAILED.meaning
    assert member.action != ExitCode.FAILED.action


def test_config_is_the_loader_refusal_code():
    """A configured value missing or wrong is refused before anything is judged,
    by scripts/config_loader.py: its own non-zero member, at a value no shell,
    tool, signal, launcher-reserved or farm-reserved status already means, so a
    caller can tell a config refusal from wrong usage by the number alone."""
    assert "CONFIG" in ExitCode.__members__, sorted(ExitCode.__members__)
    member = ExitCode.CONFIG
    assert member == 14
    others = [m for m in ExitCode if m is not member]
    assert all(int(member) != int(other) for other in others), member
    taken = [band for band in _TAKEN_BANDS if band[0] <= int(member) <= band[1]]
    assert taken == [], (member, taken)
    assert int(member) not in launch._STATUS_TAKEN
    farm = _farm_statuses()
    assert farm, "no farm status configured -- zero items"
    assert int(member) not in farm, sorted(farm)
    assert "config" in member.meaning and member.meaning != ExitCode.USAGE.meaning
    assert member.action != ExitCode.USAGE.action


def test_report_writes_one_line_and_returns_the_member(capsys):
    buf = io.StringIO()
    assert report(ExitCode.FAILED, "a", "b", "c", stream=buf) is ExitCode.FAILED
    assert buf.getvalue() == "a: b; c\n"
    assert capsys.readouterr() == ("", "")
    assert report(ExitCode.USAGE, "x", "y", "z") is ExitCode.USAGE
    assert capsys.readouterr() == ("", "x: y; z\n")


@pytest.mark.parametrize("part", _PARTS)
@pytest.mark.parametrize("blank", ["", "   ", "\n", None, 3])
def test_report_refuses_a_blank_part_and_names_it(part, blank):
    parts = dict.fromkeys(_PARTS, "said")
    parts[part] = blank
    buf = io.StringIO()
    with pytest.raises(BlankMessagePart) as refused:
        report(ExitCode.FAILED, stream=buf, **parts)
    assert part in str(refused.value)
    assert buf.getvalue() == ""
    assert issubclass(BlankMessagePart, ValueError)


@pytest.mark.parametrize("code", [1, 0, True, None, "FAILED", ExitCode.OK])
def test_report_refuses_a_non_member_and_success(code):
    buf = io.StringIO()
    with pytest.raises((TypeError, ValueError)):
        report(code, "a", "b", "c", stream=buf)
    assert buf.getvalue() == ""


def test_passthrough_keeps_a_status_and_spells_a_signal_as_the_shell_does():
    assert passthrough(7) == 7 and isinstance(passthrough(7), PassedThrough)
    assert passthrough(0) == 0
    assert passthrough(-2) == 130 and passthrough(-9) == 137
    # A status above one byte is the caller's to see, never clamped here.
    assert passthrough(300) == 300
    for bad in (None, "2", True, 1.0):
        with pytest.raises(TypeError):
            passthrough(bad)


def _exit_of(call):
    with pytest.raises(SystemExit) as stop:
        call()
    return stop.value.code


def test_finish_exits_with_the_member_value_and_refuses_a_bare_int(capsys):
    wrapped = exit_codes.WRAPPED[0]
    for result, status, name in (
        (ExitCode.USAGE, 2, "USAGE"),
        (ExitCode.OK, 0, "OK"),
        (passthrough(0), 0, "OK"),
        (passthrough(7), 7, wrapped),
        (passthrough(2), 2, wrapped),
        (passthrough(-2), 130, wrapped),
    ):
        assert _exit_of(lambda result=result: finish(result)) == status
        out, err = capsys.readouterr()
        ending = exit_line.read(err)
        assert (out, ending.before) == ("", ""), err
        assert (ending.code, ending.name) == (status, name), err
    for bad in (1, 0, None, True, "1"):
        assert _exit_of(lambda bad=bad: finish(bad)) == ExitCode.USAGE
        out, err = capsys.readouterr()
        assert out == "" and err.count("\n") == 1, err
        assert repr(bad) in exit_line.read(err).meaning, err


def test_fail_writes_the_line_and_exits_with_the_member(capsys):
    assert _exit_of(lambda: fail(ExitCode.FAILED, "a", "b", "c")) == 1
    out, err = capsys.readouterr()
    ending = exit_line.read(err)
    assert (out, ending.before, ending.name, ending.meaning) == (
        "",
        "",
        "FAILED",
        "a: b; c",
    )
    with pytest.raises(BlankMessagePart):
        fail(ExitCode.FAILED, "a", " ", "c")


# A program whose one argument is the ending it takes; {scripts} holds the helper.
_PROGRAM = """\
import argparse
import sys

sys.path.insert(0, {scripts!r})
import exit_codes as e


def main():
    how = sys.argv[1]
    print("out")
    if how == "ok":
        return e.ExitCode.OK
    if how == "report":
        code = e.report(e.ExitCode.FAILED, "a", "b\\nb", "c")
        sys.stderr.write("said later\\n")
        return code
    if how == "replaced":
        e.report(e.ExitCode.USAGE, "a", "b", "c")
        return e.ExitCode.OK
    if how == "fail":
        e.fail(e.ExitCode.CONFIG, "a", "b", "c")
    if how == "wrapped":
        return e.passthrough(7)
    if how == "crash":
        raise KeyError("k")
    if how == "caught":
        try:
            sys.exit(5)
        except SystemExit:
            return e.ExitCode.OK
    argparse.ArgumentParser().parse_args()


if __name__ == "__main__":
    e.finish(main())
"""
_CRASHED = "it stopped on an error it does not handle: KeyError"
# ending: (status, name, the meaning's start, the last text above the line)
_ENDINGS = {
    "ok": (0, "OK", ExitCode.OK.meaning, ""),
    "report": (1, "FAILED", "a: b b; c", "said later\n"),
    "replaced": (0, "OK", ExitCode.OK.meaning, "a: b; c\n"),
    "fail": (14, "CONFIG", "a: b; c", ""),
    "wrapped": (7, "PASSED_THROUGH", exit_codes.WRAPPED[1], ""),
    "crash": (1, "FAILED", _CRASHED, "KeyError: 'k'\n"),
    "caught": (0, "OK", ExitCode.OK.meaning, ""),
    "--help": (0, "OK", ExitCode.OK.meaning, ""),
    "--unknown": (2, "USAGE", ExitCode.USAGE.meaning, "arguments: --unknown\n"),
}


def _end(tmp_path, how, scripts=_HELPER.parent, **streams):
    program = tmp_path / "program.py"
    program.write_text(_PROGRAM.format(scripts=str(scripts)), encoding="utf-8")
    streams.setdefault("stdout", subprocess.PIPE)
    streams.setdefault("stderr", subprocess.PIPE)
    return subprocess.run(
        [sys.executable, str(program), how],
        env=build_child_env(root=str(_ROOT)),
        universal_newlines=True,
        **streams,
    )


@pytest.mark.parametrize("how", sorted(_ENDINGS))
def test_every_ending_of_a_program_names_itself_on_the_last_stderr_line(tmp_path, how):
    status, name, meaning, above = _ENDINGS[how]
    done = _end(tmp_path, how)
    ending = exit_line.read(done.stderr)
    assert done.returncode == ending.code == status, done.stderr
    assert (ending.prog, ending.name) == ("program.py", name)
    assert ending.meaning.startswith(meaning), done.stderr
    assert ending.before.endswith(above), done.stderr
    assert done.stderr.count(": exit ") == 1, done.stderr
    # A caller that reads stdout reads the program's own output.
    assert done.stdout.startswith("out\n") and ": exit " not in done.stdout
    # Last also where both streams go to one place.
    merged = _end(tmp_path, how, stderr=subprocess.STDOUT).stdout
    assert exit_line.read(merged).name == name, merged


@pytest.mark.parametrize(
    "step, dropped, unseen",
    [
        ("_write_stderr(_EXIT_LINE", "str(_EXIT_LINE", sorted(_ENDINGS)),
        ("atexit.register(_at_exit)", "", ["--help", "--unknown", "crash"]),
        ("sys.exit = _note_exit", "", ["--help", "--unknown"]),
    ],
)
def test_a_helper_that_stops_saying_an_ending_is_seen(tmp_path, step, dropped, unseen):
    """Fault injection: a copy of the helper with one step dropped."""
    text = _HELPER.read_text(encoding="utf-8")
    assert text.count(step) == 1, step
    planted = text.replace(step, dropped)
    (tmp_path / _HELPER.name).write_text(planted, encoding="utf-8")

    def silent(how):
        try:
            exit_line.read(_end(tmp_path, how, scripts=tmp_path).stderr)
        except AssertionError:  # noqa: DROP001 -- the silence the test counts
            return True
        return False

    assert [how for how in sorted(_ENDINGS) if silent(how)] == unseen


def test_a_lost_stream_never_hides_the_status(tmp_path):
    """No stderr: the status stands. A stdout that cannot be written ends the
    interpreter with 120, and the line says that number, not the program's."""
    closed = "import os, sys; os.close(2); os.execv(sys.executable, [sys.executable] + sys.argv[1:])"
    _end(tmp_path, "ok")
    program = str(tmp_path / "program.py")
    env = build_child_env(root=str(_ROOT))
    for how in ("ok", "wrapped"):
        done = subprocess.run([sys.executable, "-c", closed, program, how], env=env)
        assert done.returncode == _ENDINGS[how][0]
    env.pop("PYTHONUNBUFFERED", None)
    reader, writer = os.pipe()
    os.close(reader)
    try:
        done = subprocess.run(
            [sys.executable, program, "ok"],
            env=env,
            stdout=writer,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
    finally:
        os.close(writer)
    assert done.returncode == 120
    assert "program.py: exit 120 UNLISTED: its stdout could not" in done.stderr


def test_a_program_that_only_imports_the_helper_prints_no_line(tmp_path):
    """A server or a test runner that loads a module using the helper is not a
    program that ends through it."""
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, %r); from exit_codes import ExitCode; "
            "sys.exit(3)" % str(_HELPER.parent),
        ],
        env=build_child_env(root=str(_ROOT)),
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert (done.returncode, done.stderr) == (3, "")


def test_the_helper_parses_on_the_oldest_supported_python_and_imports_only_the_stdlib():
    """The pre-commit hooks and copier's own interpreter run scripts that import
    this module; test_gate_scope holds the same rule for every hook entry."""
    assert gate_scope._too_new_syntax(_HELPER) == []
    assert gate_scope._old_python_safe(_HELPER)
    tree = ast.parse(_HELPER.read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)]


def test_the_helper_runs_on_an_old_host_interpreter_when_there_is_one():
    """Opportunistic, which is why the syntax test above never depends on it."""
    old = gate_scope._old_python3()
    if old is None:
        pytest.skip("no python3 below requires-python on this host")
    # The highest status a script chooses for a fact of its own: one a bare
    # interpreter never exits with by itself.
    member = max(m for m in ExitCode if m is not ExitCode.INTERRUPTED)
    code = (
        "import sys; sys.path.insert(0, %r); import exit_codes as e; "
        "e.finish(e.report(e.ExitCode.%s, 'a', 'b', 'c'))"
        % (os.path.join(str(_ROOT), "scripts"), member.name)
    )
    done = subprocess.run(
        [old, "-c", code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=build_child_env(),
    )
    assert done.returncode == member, done.stderr
    ending = exit_line.read(done.stderr.decode("utf-8"))
    assert (ending.before, ending.meaning) == ("", "a: b; c") and done.stdout == b""
