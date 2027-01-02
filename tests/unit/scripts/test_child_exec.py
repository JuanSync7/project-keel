"""
title: Unit — child_exec (a shell script re-runs itself under the child environment allowlist)
kind: tests
layer: n/a
summary: Tests the small program that restarts a shell script with only the allowed environment variables, so an undeclared secret never reaches it. The script's body must run exactly once.
@covers scripts/child_exec.py

The file is started by its path, never by a search of PATH, under the interpreter its
first line names, so the execute bit does not matter. A marker exported by the parent
does not skip the restart. A broken allowlist is CONFIG; a missing or unreadable program
is USAGE. `--module` starts a Python module the same way, for a make recipe that runs a
Python tool.
"""

import errno
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import child_env
import child_exec
from exit_codes import ExitCode

pytestmark = pytest.mark.unit

# A variable no child_env allowlist source admits.
_OUTSIDE = "KEEL_TEST_NOT_ALLOWLISTED"


class _Execed(Exception):
    """The captured exec: like the real one, it never returns."""


@pytest.fixture
def execed(monkeypatch):
    """Capture the exec child_exec would make, instead of making it."""
    calls = []

    def fake(program, argv, env):
        calls.append((program, list(argv), dict(env)))
        raise _Execed

    monkeypatch.setattr(child_exec.os, "execve", fake)
    return calls


def _file(tmp_path, first_line, name="script.sh"):
    path = tmp_path / name
    path.write_text(first_line + "echo body\n", encoding="utf-8")
    return str(path)


def test_the_program_runs_under_the_allowlist_with_the_marker_set_to_this_pid(
    execed, monkeypatch, tmp_path
):
    monkeypatch.setenv(_OUTSIDE, "1")
    monkeypatch.setenv("PATH", os.environ.get("PATH", "/usr/bin"))
    script = _file(tmp_path, "#!/bin/sh\n")
    with pytest.raises(_Execed):
        child_exec.main([script, "a b", "c"])
    [(program, argv, env)] = execed
    assert program == "/bin/sh"
    assert argv == ["/bin/sh", script, "a b", "c"]
    assert _OUTSIDE not in env
    assert env["PATH"] == os.environ["PATH"]
    assert env[child_exec.MARKER] == str(os.getpid())


@pytest.mark.parametrize(
    "first_line, start",
    [
        ("#!/bin/sh\n", ["/bin/sh"]),
        ("#! /bin/bash\n", ["/bin/bash"]),
        ("#!/usr/bin/env bash\n", ["/usr/bin/env", "bash"]),
        ("#!/usr/bin/env bash -e -u \n", ["/usr/bin/env", "bash -e -u"]),
        ("echo no shebang\n", ["/bin/sh"]),
        ("#!\n", ["/bin/sh"]),
    ],
    ids=[
        "sh",
        "a space after #!",
        "env",
        "one argument, as Linux reads it",
        "no #! line",
        "an empty #! line",
    ],
)
def test_the_file_starts_by_its_path_under_its_shebang_interpreter(
    tmp_path, first_line, start
):
    script = _file(tmp_path, first_line)
    assert child_exec.start_argv(script) == start + [script]


def test_a_bare_name_is_the_file_here_never_a_path_search(tmp_path, monkeypatch):
    _file(tmp_path, "#!/bin/sh\n", name="probe.sh")
    monkeypatch.chdir(tmp_path)
    assert child_exec.start_argv("probe.sh") == ["/bin/sh", "./probe.sh"]


@pytest.mark.parametrize("name", ["-e/probe.sh", "--help/probe.sh", "-probe.sh"])
def test_a_relative_script_starting_with_dash_is_an_operand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    script = tmp_path / name
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("#!/bin/sh\necho body\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert child_exec.start_argv(name) == ["/bin/sh", "./" + name]


def test_no_program_is_usage(execed, capsys):
    assert child_exec.main([]) is ExitCode.USAGE
    assert execed == []
    assert "child_exec" in capsys.readouterr().err


def test_an_allowlist_that_cannot_be_built_is_config_naming_the_program(
    execed, monkeypatch, capsys, tmp_path
):
    def broken(**_kwargs):
        raise child_env.ChildEnvError("config/project.json: child_env is broken")

    monkeypatch.setattr(child_exec.child_env, "build_child_env", broken)
    script = _file(tmp_path, "#!/bin/sh\n")
    assert child_exec.main([script]) is ExitCode.CONFIG
    assert execed == []
    err = capsys.readouterr().err
    assert script in err and "child_env is broken" in err


@pytest.mark.parametrize(
    "make",
    [
        lambda path: None,
        lambda path: path.mkdir(),
        lambda path: path.write_text("#!/no/such/shell\n", encoding="utf-8"),
    ],
    ids=["absent", "a directory", "an interpreter that does not exist"],
)
def test_a_program_that_cannot_be_started_is_usage_naming_it(
    capsys, monkeypatch, tmp_path, make
):
    def guarded(program, argv, env):
        # A real exec here would replace pytest itself, so only the kernel's
        # refusal of an absent interpreter is reproduced.
        if not os.path.exists(program):
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT))
        raise _Execed

    monkeypatch.setattr(child_exec.os, "execve", guarded)
    script = tmp_path / "s.sh"
    make(script)
    assert child_exec.main([str(script)]) is ExitCode.USAGE
    err = capsys.readouterr().err
    assert str(script) in err and "#!" in err


@pytest.mark.parametrize(
    "pattern",
    [
        "(" * (2 * sys.getrecursionlimit())
        + "S4_PRIVATE_FRAGMENT"
        + ")" * (2 * sys.getrecursionlimit()),
        "x{4294967296}",
        "S4_PRIVATE_FRAGMENT[",
    ],
    ids=["recursive", "overflow", "syntax-control"],
)
def test_pattern_fault_is_config_and_no_script_body_runs(
    pattern, execed, monkeypatch, capsys, tmp_path
):
    manifest = child_exec.config_loader.read(str(_ROOT))
    manifest["child_env"]["credential_value_patterns"] = {"compile-fault": pattern}
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    build = child_env.build_child_env

    def configured(**kwargs):
        return build(root=str(tmp_path), **kwargs)

    monkeypatch.setattr(child_exec.child_env, "build_child_env", configured)
    script = _file(tmp_path, "#!/bin/sh\n")
    assert child_exec.main([script]) is ExitCode.CONFIG
    assert execed == []
    captured = capsys.readouterr()
    assert captured.out == ""
    assert script in captured.err
    assert "child_env.credential_value_patterns" in captured.err
    assert '"compile-fault"' in captured.err
    assert "Traceback" not in captured.err
    assert "S4_PRIVATE_FRAGMENT" not in captured.err
    assert pattern not in captured.err


def _script(tmp_path, body):
    script = tmp_path / "s.sh"
    script.write_text(
        "#!/bin/sh\n"
        + child_exec.REEXEC_LINE.replace(
            '"$(dirname "$0")/child_exec.py"',
            '"%s"' % (_ROOT / "scripts" / "child_exec.py"),
        )
        + "\n"
        + body,
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def _run(command, extra, cwd=None, path=None):
    # The parent environment is built here, not inherited, so the variable the
    # allowlist must drop is the only thing under test.
    env = {"PATH": path or os.environ["PATH"], "HOME": os.environ.get("HOME", "/")}
    env.update(extra)
    return subprocess.run(
        [str(word) for word in command],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_script_runs_its_body_once_under_the_allowlist(tmp_path):
    script = _script(tmp_path, 'echo "ran outside=${%s-unset} pid=$$"\n' % _OUTSIDE)
    r = _run([script], {_OUTSIDE: "leaked"})
    assert r.returncode == 0, r.stderr
    [line] = r.stdout.splitlines()
    assert line.startswith("ran outside=unset pid=")


def test_a_marker_the_parent_exported_does_not_skip_the_rerun(tmp_path):
    script = _script(tmp_path, 'echo "outside=${%s-unset}"\n' % _OUTSIDE)
    r = _run([script], {_OUTSIDE: "leaked", child_exec.MARKER: "1"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["outside=unset"]


def test_a_script_handed_to_a_shell_by_bare_name_reruns_itself_not_a_namesake(
    tmp_path,
):
    """`sh probe.sh` ran the file here, so its re-run must too, whatever PATH holds."""
    here = tmp_path / "here"
    here.mkdir()
    _script(here, 'echo "body outside=${%s-unset}"\n' % _OUTSIDE).rename(
        here / "probe.sh"
    )
    namesake = tmp_path / "bin"
    namesake.mkdir()
    (namesake / "probe.sh").write_text("#!/bin/sh\necho NAMESAKE\n", encoding="utf-8")
    (namesake / "probe.sh").chmod(0o755)
    r = _run(
        ["sh", "probe.sh"],
        {_OUTSIDE: "leaked"},
        cwd=str(here),
        path="%s:%s" % (namesake, os.environ["PATH"]),
    )
    assert (r.returncode, r.stdout) == (0, "body outside=unset\n"), r.stderr


def test_a_script_without_the_execute_bit_reruns_when_handed_to_a_shell(tmp_path):
    script = _script(tmp_path, 'echo "body outside=${%s-unset}"\n' % _OUTSIDE)
    script.chmod(0o644)
    r = _run(["sh", script], {_OUTSIDE: "leaked"})
    assert (r.returncode, r.stdout) == (0, "body outside=unset\n"), r.stderr


def test_a_module_runs_under_this_interpreter_and_the_allowlist(
    execed: list[tuple[str, list[str], dict[str, str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(_OUTSIDE, "1")
    with pytest.raises(_Execed):
        child_exec.main([child_exec.MODULE_FLAG, "tool", "copy", "a b", "--flag"])
    [(program, argv, env)] = execed
    assert program == sys.executable
    assert argv == [sys.executable, "-m", "tool", "copy", "a b", "--flag"]
    assert _OUTSIDE not in env and env["PATH"] == os.environ["PATH"]


@pytest.mark.parametrize("name", [None, "", "-c", "--version"])
def test_a_module_flag_without_a_module_name_is_usage(
    execed: list[object], capsys: pytest.CaptureFixture[str], name: str | None
) -> None:
    args = [child_exec.MODULE_FLAG] + ([] if name is None else [name])
    assert child_exec.main(args) is ExitCode.USAGE
    assert execed == []
    assert child_exec.MODULE_FLAG in capsys.readouterr().err


def test_a_module_whose_interpreter_cannot_start_is_usage_naming_both(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def gone(program: str, argv: list[str], env: dict[str, str]) -> None:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT))

    monkeypatch.setattr(child_exec.os, "execve", gone)
    assert child_exec.main([child_exec.MODULE_FLAG, "tool"]) is ExitCode.USAGE
    err = capsys.readouterr().err
    assert sys.executable in err and "tool" in err


def test_a_module_gets_its_arguments_and_gives_back_its_own_status(
    tmp_path: Path,
) -> None:
    (tmp_path / "probe_tool.py").write_text(
        "import os, sys\n"
        "print(sys.argv[1:], os.environ.get(%r, 'unset'))\n"
        "sys.exit(7)\n" % _OUTSIDE,
        encoding="utf-8",
    )
    r = _run(
        [
            sys.executable,
            _ROOT / "scripts" / "child_exec.py",
            child_exec.MODULE_FLAG,
            "probe_tool",
            "a b",
        ],
        {_OUTSIDE: "leaked"},
        cwd=str(tmp_path),
    )
    assert (r.returncode, r.stdout) == (7, "['a b'] unset\n"), r.stderr
