"""
title: Unit — on_stop_triage hook doer (the model-absent path)
kind: tests
layer: n/a
summary: The event-hook doer over agents.triage. A hook fires where it fires — a laptop without Claude Code, a CI runner with no key — so an unavailable model is a stated skip at exit 0, never a failed event; a model that runs and fails still raises. Dry-run (the default) never touches a model at all.
"""

import io
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "hooks"))
sys.path.insert(0, str(_ROOT / "scripts"))

import model_budget  # noqa: E402
import on_stop_doc_review as doc_review_hook  # noqa: E402
import on_stop_triage as hook  # noqa: E402
from agents.triage import Triage  # noqa: E402
from models import ModelUnavailable  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _approved(monkeypatch):
    # These cases are about the model-absent path, so the run is approved;
    # tests/integration/test_agent_spend_cap_gate.py holds the cap itself.
    monkeypatch.setattr(model_budget, "cap", lambda root: 1)


def test_an_unavailable_model_is_a_stated_skip_at_exit_zero(monkeypatch, capsys):
    def no_model(payload, execute, model, max_model_calls):
        raise ModelUnavailable("claude binary 'claude' is not on PATH")

    monkeypatch.setattr(hook, "triage", no_model)
    assert hook.main(["a failing job", "--execute"]) == 0
    out = capsys.readouterr().out
    assert "skipping" in out and "not on PATH" in out


def test_a_model_that_runs_and_fails_still_raises(monkeypatch):
    def broken(payload, execute, model, max_model_calls):
        raise RuntimeError("claude headless failed: boom")

    monkeypatch.setattr(hook, "triage", broken)
    with pytest.raises(RuntimeError):
        hook.main(["a failing job", "--execute"])


def test_dry_run_prints_the_preview_and_needs_no_model(monkeypatch, capsys):
    monkeypatch.setattr(
        hook,
        "triage",
        lambda payload, execute, model, max_model_calls: Triage(
            text="PREVIEW %s %s" % (payload, execute), dry_run=True
        ),
    )
    assert hook.main(["payload"]) == 0
    assert capsys.readouterr().out == (
        "[dry-run] would run on a model:\nPREVIEW payload False\n"
    )


def test_a_models_answer_is_printed_with_no_dry_run_line(monkeypatch, capsys):
    answer = Triage(text="the disk is full", dry_run=False)
    monkeypatch.setattr(hook, "triage", lambda *a, **k: answer)
    assert hook.main(["a failing job", "--execute"]) == 0
    assert capsys.readouterr().out == "the disk is full\n"


@pytest.mark.parametrize("doer, agent", [(hook, "triage"), (doc_review_hook, "review")])
@pytest.mark.parametrize("stdin", [b"caf\xe9 \x00", None], ids=["not-utf-8", "closed"])
def test_a_dry_run_takes_any_payload_the_trigger_gives(monkeypatch, doer, agent, stdin):
    """A dry run never blocks its event, and what the trigger writes is not the
    hook's to choose: a byte that is not UTF-8 and a closed stdin are payloads."""
    given = stdin and io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", given)

    def reached(*_args, **_kwargs):
        raise ModelUnavailable("reached the agent")

    monkeypatch.setattr(doer, agent, reached)
    assert doer.main([]) == 0


def test_a_reply_utf_8_cannot_hold_is_printed_not_lost(monkeypatch):
    """The model was paid for the reply; half a surrogate pair in it, which a
    JSON escape can carry, must not cost the whole text."""
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    monkeypatch.setattr(sys, "stdout", out)
    answer = Triage(text="cause \ud800 found", dry_run=False)
    monkeypatch.setattr(hook, "triage", lambda *a, **k: answer)
    assert hook.main(["a failing job", "--execute"]) == 0
    out.flush()
    assert out.buffer.getvalue() == b"cause \\ud800 found\n"
