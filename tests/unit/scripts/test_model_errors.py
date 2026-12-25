"""
title: Model failures at agent entry points
summary: Named incomplete replies and child start failures produce a failed exit report with the reason, rather than a traceback or a successful unavailable-model skip.
"""

import importlib
import io
import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def caller_reply_cap(tmp_path):
    from models import using_root

    root = tmp_path / "caller"
    (root / "config").mkdir(parents=True)
    (root / "config/project.json").write_text(
        json.dumps({"models": {"max_reply_bytes": 53}}), encoding="utf-8"
    )
    with using_root(str(root)):
        yield 53


def test_eval_cli_limits_follow_the_requested_root(
    monkeypatch, tmp_path, caller_reply_cap
):
    from models import limits

    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps(
            {
                "models": {
                    "timeout_seconds": {"openai-compatible": 2.5},
                    "max_reply_bytes": 9,
                }
            }
        ),
        encoding="utf-8",
    )
    cli = importlib.import_module("scripts.run_evals")
    observed = []

    def run(root, cfg, mode):
        observed.append(
            (limits.timeout_seconds("openai-compatible"), limits.max_reply_bytes())
        )
        return 0

    monkeypatch.setattr(cli, "load_config", lambda root: object())
    monkeypatch.setattr(cli, "_run", run)
    assert cli.main(["--mode", "live", "--root", str(tmp_path)]) == 0
    assert observed == [(2.5, 9)]
    assert limits.max_reply_bytes() == caller_reply_cap


@pytest.mark.parametrize(
    "timeout,reply_cap,expected_code",
    [(2.5, 9, 1), (0, 9, 14), (2.5, 0, 14)],
)
@pytest.mark.parametrize(
    "module,agent,args",
    [
        ("scripts.doc_review", "review", []),
        ("scripts.refactor_practice", "refactor", ["p"]),
    ],
)
def test_model_limits_follow_the_requested_cli_root(
    monkeypatch,
    tmp_path,
    module,
    agent,
    args,
    timeout,
    reply_cap,
    expected_code,
    caller_reply_cap,
):
    from models import IncompleteReply, limits

    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps(
            {
                "models": {
                    "timeout_seconds": {"openai-compatible": timeout},
                    "max_reply_bytes": reply_cap,
                }
            }
        ),
        encoding="utf-8",
    )
    cli = importlib.import_module(module)
    observed = []

    def call_model(*args, **kwargs):
        observed.append(
            (limits.timeout_seconds("openai-compatible"), limits.max_reply_bytes())
        )
        raise IncompleteReply("stop after reading limits")

    monkeypatch.setattr(cli, agent, call_model)
    assert cli.main([*args, "--root", str(tmp_path)]) == expected_code
    assert observed == ([(timeout, reply_cap)] if expected_code == 1 else [])
    assert limits.max_reply_bytes() == caller_reply_cap


@pytest.mark.parametrize(
    "error_name",
    [
        "ModelError",
        "IncompleteReply",
        "ModelStartError",
        "ChildTimedOut",
        "ChildOutputTooLarge",
    ],
)
@pytest.mark.parametrize(
    "module,agent,args",
    [
        ("scripts.doc_review", "review", []),
        ("scripts.refactor_practice", "refactor", ["p"]),
        ("scripts.hooks.on_stop_doc_review", "review", []),
        ("scripts.hooks.on_stop_triage", "triage", ["payload"]),
    ],
)
def test_named_model_errors_are_reported(
    monkeypatch, capsys, tmp_path, module, agent, args, error_name
):
    import models
    from scripts import resource_limits

    cli = importlib.import_module(module)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    # claude-code-headless ends its CLI at a configured limit with the Child* two.
    home = resource_limits if error_name.startswith("Child") else models
    error = getattr(home, error_name)

    def broken(*args, **kwargs):
        raise error("model failure reason")

    monkeypatch.setattr(cli, agent, broken)
    if module in ("scripts.doc_review", "scripts.refactor_practice"):
        args = [*args, "--root", str(tmp_path)]
    assert cli.main(args) == 1
    captured = capsys.readouterr()
    assert "model failure reason" in captured.err
    assert "Traceback" not in captured.err and "skipping" not in captured.out
