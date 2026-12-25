"""
title: Unit — long_scripts (which recorded runs say a script is long and unlisted)
kind: tests
layer: n/a
summary: The search script's judgement as a pure function over an injected config and durations dict, with no disk, process or network. A key is proposed only when its last measured run took longer than the threshold and launcher.long_scripts does not list it, whatever the run's outcome, because the duration is the fact. A run with no duration, an incomplete or no-capacity entry and a malformed entry are unjudged and count neither way, so a file holding only those, or nothing, is the verdict "nothing judged", which is distinct from "none is long".
"""

import copy
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import launch  # noqa: E402
import long_scripts  # noqa: E402

pytestmark = pytest.mark.unit


def test_empty_root_is_refused_before_reading_the_default(monkeypatch, capsys):
    def unexpected(*args):
        pytest.fail("an empty root selected the default checkout")

    monkeypatch.setattr(long_scripts.config_loader, "read", unexpected)
    assert long_scripts.main(["--root", ""]) == long_scripts.ExitCode.USAGE
    assert "root" in capsys.readouterr().err


def _cfg():
    manifest = json.loads(
        (_ROOT / "config" / "project.json").read_text(encoding="utf-8")
    )
    return launch.load_launcher_config(copy.deepcopy(manifest))


def _record(outcome, seconds, status=0):
    return {
        "outcome": outcome,
        "seconds": seconds,
        "status": status,
        "where": "shared-host",
    }


def test_missing_git_inside_repository_refuses_before_judging(
    tmp_path, monkeypatch, capsys
):
    from exit_codes import ExitCode

    cfg = _cfg()
    (tmp_path / ".git").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        (_ROOT / "config/project.json").read_text(encoding="utf-8")
    )
    empty_path = tmp_path / "bin"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    assert long_scripts.main(["--root", str(tmp_path)]) == ExitCode.USAGE
    err = capsys.readouterr().err
    assert "git" in err and "not installed" in err and "install git" in err
    assert not (tmp_path / cfg.durations_file).exists()


def test_missing_git_outside_repository_keeps_nothing_judged(
    tmp_path, monkeypatch, capsys
):
    from exit_codes import ExitCode

    cfg = _cfg()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        (_ROOT / "config/project.json").read_text(encoding="utf-8")
    )
    empty_path = tmp_path / "bin"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    assert long_scripts.main(["--root", str(tmp_path)]) == ExitCode.NOTHING_JUDGED
    assert capsys.readouterr().err == (
        "long_scripts: no recorded runs, so nothing was judged: %s; "
        "run a long script through scripts/launch.py, then run this again\n"
        % cfg.durations_file
    )


def test_proposals_are_unlisted_keys_over_the_threshold_and_zero_records_is_not_nothing_long():
    cfg = _cfg()
    over = cfg.long_after_seconds + 1
    listed = sorted(cfg.long_scripts)
    assert listed, "the shipped config lists no long script -- zero items"
    assert len(set(long_scripts.VERDICTS)) == len(long_scripts.VERDICTS) == 3

    empty = long_scripts.judge(cfg, {})
    assert (empty.verdict, empty.judged, empty.proposals) == ("nothing-judged", 0, ())

    short = long_scripts.judge(cfg, {"make lint": _record("succeeded", 30)})
    assert (short.verdict, short.judged, short.proposals) == ("none", 1, ())

    found = long_scripts.judge(
        cfg,
        {
            "make x": _record("succeeded", over),
            listed[0]: _record("succeeded", over * 10),
            "make lint": _record("succeeded", 30),
            "make y": _record("failed", over, status=3),
        },
    )
    assert found.verdict == "proposals" and found.judged == 4, found
    # Sorted by key; a failed run over the threshold is proposed too.
    assert found.proposals == (
        ("make x", over, "succeeded"),
        ("make y", over, "failed"),
    ), found.proposals

    unmeasured = {
        "make a": _record("incomplete", None, status=None),
        "make b": _record("no-capacity", None, status=None),
        "make c": {"outcome": "succeeded"},
    }
    nothing = long_scripts.judge(cfg, unmeasured)
    assert nothing.verdict == "nothing-judged" and nothing.judged == 0, nothing
    assert [k for k, _why in nothing.unjudged] == ["make a", "make b", "make c"]
    assert all(why for _k, why in nothing.unjudged)

    mixed = long_scripts.judge(
        cfg, dict(unmeasured, **{"make lint": _record("succeeded", 1)})
    )
    assert (mixed.verdict, mixed.judged, len(mixed.unjudged)) == ("none", 1, 3)


@pytest.mark.parametrize("outcome", ["succeeded", "failed", "interrupted"])
def test_a_run_with_no_measured_duration_is_not_called_malformed(outcome):
    ((_key, why),) = long_scripts.judge(
        _cfg(), {"make x": _record(outcome, None)}
    ).unjudged
    assert outcome in why and "no measured duration" in why, why
    # A broken entry that also lacks a duration keeps the malformed reason.
    ((_key, why),) = long_scripts.judge(
        _cfg(), {"make x": {"outcome": outcome, "seconds": None}}
    ).unjudged
    assert why == "not a well-formed run record"


@pytest.mark.parametrize("extra", [0, 1])
def test_long_scripts_json_depth_boundary(tmp_path, monkeypatch, capsys, extra):
    from exit_codes import ExitCode

    cfg = _cfg()
    monkeypatch.setattr(long_scripts.config_loader, "read", lambda *args: {})
    monkeypatch.setattr(long_scripts, "load_launcher_config", lambda *args: cfg)
    monkeypatch.setattr(long_scripts, "_unsafe", lambda *args: None)
    path = tmp_path / cfg.durations_file
    path.parent.mkdir(parents=True, exist_ok=True)
    pad = 0
    for _ in range(launch.config_loader.JSON_MAX_DEPTH - 1 + extra):
        pad = [pad]
    path.write_text(json.dumps({"probe": _record("succeeded", 1), "pad": pad}))
    status = long_scripts.main(["--root", str(tmp_path)])
    err = capsys.readouterr().err
    if extra:
        assert status == ExitCode.USAGE
        assert (
            err
            == "long_scripts: refused before judging: the durations file %s is unreadable or not JSON (RecursionError); delete it; scripts/launch.py writes a new one on its next run\n"
            % cfg.durations_file
        )
    else:
        assert status == ExitCode.OK
        assert err == ""
