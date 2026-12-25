"""
title: Unit — practice refactor execution verdict
summary: A mocked agent report proves execute refuses a red baseline or nothing judged in text and JSON modes, while previews still succeed without executing a gate or model.
"""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import refactor_practice as rp
from exit_codes import ExitCode

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "baseline,candidates,refactored,skipped,expected",
    [
        (False, ("node",), (), (), ExitCode.FAILED),
        (False, (), (), (), ExitCode.FAILED),
        (True, (), (), (), ExitCode.NOTHING_JUDGED),
        (True, ("node",), (), (), ExitCode.OK),
        (True, (), ("done",), (), ExitCode.OK),
        (True, (), (), ("left",), ExitCode.OK),
    ],
)
@pytest.mark.parametrize("execute", [False, True])
@pytest.mark.parametrize("json_output", [False, True])
def test_execution_verdict_matches_work_judged(
    tmp_path,
    monkeypatch,
    capsys,
    baseline,
    candidates,
    refactored,
    skipped,
    expected,
    execute,
    json_output,
):
    result = SimpleNamespace(
        practice="practice",
        baseline_green=baseline,
        candidates=candidates,
        refactored=refactored,
        skipped=skipped,
        declined=(),
        dry_run=not execute,
    )
    monkeypatch.setattr(rp, "refactor", lambda *args, **kwargs: result)
    monkeypatch.setattr(rp.model_budget, "cap", lambda root: 8)
    monkeypatch.setattr(rp.model_budget, "announce", lambda *args: None)
    args = ["practice", "--root", str(tmp_path)]
    if execute:
        args.append("--execute")
    if json_output:
        args.append("--json")
    assert rp.main(args) == (expected if execute else ExitCode.OK)
    output = capsys.readouterr()
    if execute and expected != ExitCode.OK:
        assert "baseline" in output.err if not baseline else "candidates" in output.err
