"""
title: Unit — update migrations use the bounded child supervisor
summary: Mocks the child runner to verify migration limits, output forwarding and timeout diagnostics without starting a process.
kind: tests
layer: n/a
"""

import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "jobs"))
import finish_update as job

pytestmark = pytest.mark.unit


def test_migration_steps_use_the_bounded_runner(monkeypatch, capsys):
    calls = []

    def bounded(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(
            returncode=0, stdout="step output\n", stderr="step diagnostic\n"
        )

    monkeypatch.setattr(job.resource_limits, "run_tool", bounded)
    job.run_steps("project", ["echo example", ["program", "argument"]])
    assert calls == [
        ([job.SHELL, "-c", "echo example"], {"cwd": "project"}),
        (["program", "argument"], {"cwd": "project"}),
    ]
    output = capsys.readouterr()
    assert output.out == "step output\n" * 2
    assert output.err == "step diagnostic\n" * 2


def test_step_output_the_stream_cannot_encode_is_escaped(monkeypatch):
    def bounded(argv, **kwargs):
        return SimpleNamespace(
            returncode=0,
            stdout="out %s\n" % chr(0xE9),
            stderr="err %s\n" % chr(0xFC),
        )

    raw = {}
    for name in ("stdout", "stderr"):
        raw[name] = io.BytesIO()
        stream = io.TextIOWrapper(raw[name], encoding="ascii", newline="")
        monkeypatch.setattr(job.sys, name, stream)
    monkeypatch.setattr(job.resource_limits, "run_tool", bounded)
    job.run_steps("project", [["step"]])
    job.sys.stdout.flush()
    job.sys.stderr.flush()
    for name, start, code in (("stdout", b"out ", b"xe9"), ("stderr", b"err ", b"xfc")):
        assert raw[name].getvalue() == start + bytes([92]) + code + b"\n"


def test_timed_out_step_stops_later_steps(monkeypatch):
    calls = []

    def timeout(argv, **kwargs):
        calls.append(argv)
        raise job.resource_limits.ChildTimedOut("configured timeout")

    monkeypatch.setattr(job.resource_limits, "run_tool", timeout)
    with pytest.raises(job.FinishError, match="step 1 of 2.*configured timeout") as e:
        job.run_steps("project", [["first"], ["second"]])
    assert "its output was not kept" in str(e.value)
    assert "exit status" not in str(e.value)
    assert calls == [["first"]]


def test_an_overflowed_step_says_what_was_lost(monkeypatch):
    def overflow(argv, **kwargs):
        raise job.resource_limits.ChildOutputTooLarge("configured cap")

    monkeypatch.setattr(job.resource_limits, "run_tool", overflow)
    with pytest.raises(job.FinishError, match="configured cap") as e:
        job.run_steps("project", [["first"]])
    assert "its output and exit status were not kept" in str(e.value)


def _absent():
    return job.config_loader.ConfigAbsent(
        "config/project.json", ["config/project.json: does not exist"]
    )


def _from_a_step(monkeypatch):
    def missing(argv, **kwargs):
        raise _absent()

    monkeypatch.setattr(job.resource_limits, "run_tool", missing)
    job.run_steps("project", [["step"]])


def _from_the_child_environment(monkeypatch):
    try:
        raise job.child_env.ChildEnvError("refused") from _absent()
    except job.child_env.ChildEnvError as exc:
        raise job.FinishError("git status: refused") from exc


@pytest.mark.parametrize("fail", [_from_a_step, _from_the_child_environment])
def test_a_manifest_gone_missing_ends_as_a_config_report(monkeypatch, capsys, fail):
    monkeypatch.setattr(job, "finish", lambda *args, **kwargs: fail(monkeypatch))
    assert job.main([]) == job.exit_codes.ExitCode.CONFIG
    assert "config/project.json: does not exist" in capsys.readouterr().err
