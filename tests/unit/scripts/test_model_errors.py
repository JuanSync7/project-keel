"""
title: Model failures at agent entry points
summary: Every way a model call can fail ends an agent's command line in one exit line with the reason, never a traceback or a successful skip.
"""

import importlib
import io
import os

import pytest
from agents.triage import triage
from agents.wiki_navigator import synthesize
from models import IncompleteReply, get_model

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "error_name", ["IncompleteReply", "ModelStartError", "ModelFailed"]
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

    cli = importlib.import_module(module)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    error = getattr(models, error_name)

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
    monkeypatch, capsys, tmp_path, script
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
    assert "on_stop_triage: model call failed" in captured.err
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
