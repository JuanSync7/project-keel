"""
title: Model failures at agent entry points
summary: Every way a model call can fail ends an agent's command line in one exit line with the reason, never a traceback or a successful skip.
"""

import importlib
import io
import json
import os

import pytest
from agents.triage import triage
from agents.wiki_navigator import synthesize
from models import IncompleteReply, get_model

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


_CLIS = [
    ("scripts.doc_review", ["--max-chunks", "1"]),
    ("scripts.refactor_practice", ["p", "--max-nodes", "1"]),
    ("scripts.hooks.on_stop_doc_review", ["--max-chunks", "1"]),
    ("scripts.hooks.on_stop_triage", ["payload"]),
]


@pytest.mark.parametrize("model", ["no-such-model", "openai-compatible"])
@pytest.mark.parametrize("module,args", _CLIS)
def test_a_model_that_cannot_be_built_is_refused_before_the_agent_runs(
    monkeypatch, capsys, module, args, model
):
    # The shipped `models.allowed_hosts` is empty, so openai-compatible is a ValueError.
    cli = importlib.import_module(module)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(cli.model_budget, "cap", lambda root: 1)
    assert cli.main([*args, "--execute", "--model", model]) == 2
    err = capsys.readouterr().err
    assert "the model cannot be used" in err and "Traceback" not in err
    assert ("unknown model" if model == "no-such-model" else "allowed_hosts") in err


@pytest.mark.parametrize(
    "script",
    ["echo boom >&2; exit 3", "exec sleep 30", "head -c 3000 /dev/zero", "echo ' '"],
    ids=["exit", "timeout", "flood", "blank"],
)
def test_the_triage_hook_reports_each_way_the_model_process_fails(
    monkeypatch, capsys, tmp_path, request, script
):
    cli = importlib.import_module("scripts.hooks.on_stop_triage")
    adapter = importlib.import_module("models.claude_code_headless")
    binary = tmp_path / "claude"
    binary.write_text("#!/bin/sh\ncat >/dev/null\n%s\n" % script, encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (tmp_path, os.environ["PATH"]))
    monkeypatch.setattr(adapter, "timeout_seconds", lambda name: 1.0)
    monkeypatch.setattr(adapter, "max_reply_bytes", lambda: 2000)
    monkeypatch.setattr(cli.model_budget, "cap", lambda root: 1)
    assert cli.main(["payload", "--execute", "--model", "claude-code-headless"]) == 1
    captured = capsys.readouterr()
    said = {
        "timeout": "the model call was ended at its limit",
        "flood": "the model call was ended at its limit",
    }
    case = request.node.callspec.id
    assert "on_stop_triage: " + said.get(case, "model call failed") in captured.err
    assert not captured.out


@pytest.mark.parametrize("reply", ["", " \n\t"])
def test_a_blank_reply_is_no_answer(reply):
    blank = get_model("fake", reply=reply)
    node = {"node_id": "docs/a.md", "path": "docs/a.md", "visibility": "public"}
    with pytest.raises(IncompleteReply, match="blank"):
        triage("payload", execute=True, backend=blank)
    with pytest.raises(IncompleteReply, match="blank"):
        synthesize("q", [node], backend=blank, served=("public",))


def test_an_unknown_runtime_is_a_usage_error(capsys):
    from scripts import refactor_practice

    with pytest.raises(SystemExit) as ended:
        refactor_practice.main(["p", "--runtime", "no-such-engine"])
    assert ended.value.code == 2
    assert "no-such-engine" in capsys.readouterr().err
