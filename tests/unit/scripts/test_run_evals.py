"""
title: Unit — eval report publication
kind: tests
layer: n/a
summary: Eval reports and candidate files publish without touching a fixed temporary sibling; identical reruns preserve the published file.
"""

import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import run_evals  # noqa: E402
from evals import ConfigError, DatasetError, load_config, load_suites  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def test_explicit_empty_root_is_refused_before_loading_or_removing_reports(
    monkeypatch, capsys
):
    calls = []
    monkeypatch.setattr(run_evals, "load_config", lambda root: calls.append(root))
    monkeypatch.setattr(run_evals, "_remove_stale", lambda *args: calls.append(args))
    with pytest.raises(SystemExit) as refused:
        run_evals.main(["--root", ""])
    assert refused.value.code == ExitCode.USAGE
    assert calls == []
    assert "--root" in capsys.readouterr().err


@pytest.mark.parametrize("mode", ["replay", "live"])
@pytest.mark.parametrize("refused_config", [False, True])
def test_missing_git_inside_a_repository_preserves_previous_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    *,
    refused_config: bool,
) -> None:
    (tmp_path / ".git").mkdir()
    cfg = replace(load_config(str(_ROOT)), report_dir="reports")
    report = tmp_path / "reports" / (mode + ".json")
    candidate = tmp_path / "reports/live-candidates/suite.jsonl"
    candidate.parent.mkdir(parents=True)
    report.write_text('{"result":"pass"}\n', encoding="utf-8")
    candidate.write_text("previous candidates\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in (report, candidate)}

    def config(_root: str):
        if refused_config:
            raise ConfigError(
                "invalid eval config", report_dir=cfg.report_dir, in_config=True
            )
        return cfg

    monkeypatch.setattr(run_evals, "load_config", config)
    monkeypatch.setenv("PATH", str(tmp_path / "no-git"))

    code = run_evals.main(["--root", str(tmp_path), "--mode", mode])

    assert code == (ExitCode.CONFIG if refused_config else ExitCode.USAGE)
    assert all(path.exists() for path in before)
    assert {path: path.read_bytes() for path in before} == before
    assert "git is not installed" in capsys.readouterr().err
    assert set((tmp_path / "reports").rglob("*")) == {
        report,
        candidate.parent,
        candidate,
    }


def test_missing_git_outside_a_repository_still_writes_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = replace(load_config(str(_ROOT)), report_dir="reports")
    suites = load_suites(cfg, str(_ROOT))
    monkeypatch.setattr(run_evals, "load_config", lambda _root: cfg)
    monkeypatch.setattr(run_evals, "load_suites", lambda *_args: suites)
    monkeypatch.setenv("PATH", str(tmp_path / "no-git"))

    assert run_evals.main(["--root", str(tmp_path)]) == ExitCode.OK
    assert (
        json.loads((tmp_path / "reports/replay.json").read_bytes())["result"] == "pass"
    )


def test_help_describes_the_command_without_module_metadata(capsys) -> None:
    with pytest.raises(SystemExit) as raised:
        run_evals.main(["--help"])
    assert raised.value.code == 0
    help_text = capsys.readouterr().out
    assert "replay" in help_text.lower() and "live" in help_text.lower()
    for key in ("title:", "kind:", "layer:", "summary:", "effect:", "rerun:"):
        assert key not in help_text


@pytest.fixture
def replay_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cfg = replace(load_config(str(_ROOT)), report_dir="reports")
    suites = load_suites(cfg, str(_ROOT))
    monkeypatch.setattr(run_evals, "load_config", lambda _root: cfg)
    monkeypatch.setattr(run_evals, "load_suites", lambda *_args: suites)
    monkeypatch.setattr(run_evals, "_unignored", lambda *_args: [])
    return tmp_path


def test_a_fixed_temp_symlink_does_not_refuse_the_run(replay_project: Path) -> None:
    report = replay_project / "reports/replay.json"
    report.parent.mkdir()
    unrelated = replay_project / "unrelated"
    unrelated.write_text("unrelated contents\n", encoding="utf-8")
    sibling = report.with_name(report.name + ".tmp")
    sibling.symlink_to(unrelated)

    assert run_evals.main(["--root", str(replay_project)]) == ExitCode.OK

    assert report.is_file()
    assert sibling.is_symlink()
    assert unrelated.read_text(encoding="utf-8") == "unrelated contents\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a mode-0200 file")
def test_a_red_run_replaces_an_unreadable_green_report(
    replay_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = replay_project / "reports/replay.json"
    assert run_evals.main(["--root", str(replay_project)]) == ExitCode.OK
    assert json.loads(report.read_bytes())["result"] == "pass"

    def unreadable_dataset(*_args: object) -> None:
        raise DatasetError("dataset input cannot be read")

    monkeypatch.setattr(run_evals, "load_suites", unreadable_dataset)
    report.chmod(0o200)
    try:
        assert run_evals.main(["--root", str(replay_project)]) == ExitCode.USAGE
        assert report.stat().st_mode & 0o7777 == 0o200
    finally:
        report.chmod(0o600)

    assert json.loads(report.read_bytes())["result"] == "refused"
    assert set(report.parent.iterdir()) == {report}


@pytest.mark.parametrize("rel", ["replay.json", "live-candidates/suite.jsonl"])
@pytest.mark.parametrize("linked", [False, True])
def test_publication_leaves_a_fixed_temp_sibling_untouched(
    tmp_path: Path, rel: str, *, linked: bool
) -> None:
    target = tmp_path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    sibling = target.with_name(target.name + ".tmp")
    unrelated = target.parent / "unrelated"
    unrelated.write_text("unrelated contents\n", encoding="utf-8")
    if linked:
        sibling.symlink_to(unrelated)
    else:
        sibling.write_text("unrelated contents\n", encoding="utf-8")
    text = '{"result":"fail","detail":"☃"}\n'

    run_evals._write(str(tmp_path), rel, text)

    assert sibling.read_text(encoding="utf-8") == "unrelated contents\n"
    assert unrelated.read_text(encoding="utf-8") == "unrelated contents\n"
    assert sibling.is_symlink() is linked
    assert target.read_bytes() == text.encode("utf-8")
    before = target.stat()
    run_evals._write(str(tmp_path), rel, text)
    after = target.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert set(target.parent.iterdir()) == {target, sibling, unrelated}


def test_failed_initial_publication_invalidates_the_previous_green(
    replay_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv = ["--root", str(replay_project)]
    assert run_evals.main(argv) == ExitCode.OK

    def full(*args: object) -> None:
        raise OSError(28, "disk full")

    monkeypatch.setattr(run_evals, "_write", full)
    assert run_evals.main(argv) == ExitCode.USAGE
    assert not (replay_project / "reports/replay.json").exists()
