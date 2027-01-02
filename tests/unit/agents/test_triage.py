"""
title: Unit — the triage doer runs on an injected backend
kind: tests
layer: n/a
summary: Tests the agent that triages an event, with an injected model: a dry run returns the prompt and calls nothing, and a real run on a named model needs an approved number of calls and stops at it.

Evals drive the shipped prompt through `backend=`. Passing both `model=` and `backend=`
is a ValueError.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from agents.triage import Triage, triage
from models import (
    CallCapReached,
    IncompleteReply,
    ModelBackend,
    get_model,
    registry,
)

pytestmark = pytest.mark.unit


class _Seen(ModelBackend):
    name = "seen"

    def __init__(self, reply="x", *, fail=False):
        self.reply = reply
        self.fail = fail
        self.prompts = []

    def run(self, prompt, **opts):
        if self.fail:
            raise AssertionError("the dry run called the backend")
        self.prompts.append(prompt)
        return self.reply


@pytest.mark.parametrize("reply", ["", " ", "\t\r\n", "\u2003\u00a0"])
def test_blank_reply_is_an_incomplete_answer(reply):
    seen = _Seen(reply=reply)
    with pytest.raises(IncompleteReply, match="triage reply is blank"):
        triage("disk full on /var", execute=True, backend=seen)
    assert len(seen.prompts) == 1


def test_nonblank_reply_keeps_its_original_bytes():
    reply = " \n summary\t\n"
    answered = triage("payload", execute=True, backend=_Seen(reply=reply))
    assert answered == Triage(text=reply, dry_run=False)


def test_recorded_prompt_bytes_are_preserved():
    seen = _Seen()
    triage("disk full on /var\nusage: 100%", execute=True, backend=seen)
    assert seen.prompts == [
        "You are a triage assistant. Given the event payload below, produce a 3-line\n"
        "summary: (1) what happened, (2) likely cause, (3) suggested next action.\n"
        "\n"
        "--- payload ---\n"
        "disk full on /var\nusage: 100%\n"
    ]


def test_triage_runs_on_an_injected_backend():
    seen = _Seen(reply="x")
    assert triage("disk full on /var", execute=True, backend=seen).text == "x"
    (prompt,) = seen.prompts
    assert "disk full on /var" in prompt
    assert "You are a triage assistant" in prompt
    dry = triage("disk full on /var")
    assert dry == Triage(text=prompt, dry_run=True)

    fake = get_model("fake", reply="y")
    assert triage("p", execute=True, backend=fake).text == "y"

    with pytest.raises(ValueError):
        triage("p", execute=True, model="fake", backend=_Seen())

    out = triage("p", backend=_Seen(fail=True))
    assert out.dry_run


def test_a_payload_is_never_read_as_part_of_the_template() -> None:
    payload = "{payload} {0} {{x}} %s"
    prompt = triage(payload).text
    assert prompt.endswith("--- payload ---\n" + payload + "\n")


@pytest.mark.parametrize("text", ["", "no slot\n", "{payload}\n{payload}\n"])
def test_a_prompt_file_without_exactly_one_slot_is_refused(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    monkeypatch.setattr("agents.triage._brain._system_prompt", lambda: text)
    seen = _Seen()
    with pytest.raises(ValueError, match="prompt.md"):
        triage("disk full", execute=True, backend=seen)
    assert seen.prompts == []


def test_an_execute_run_on_a_model_is_held_to_its_approved_count(monkeypatch):
    built = []

    class _Fake(_Seen):
        def __init__(self, **kwargs):
            super().__init__()
            built.append(self)

    monkeypatch.setitem(registry._REGISTRY, "fake", _Fake)
    with pytest.raises(ValueError, match="max_model_calls"):
        triage("p", execute=True, model="fake")
    with pytest.raises(CallCapReached):
        triage("p", execute=True, model="fake", max_model_calls=0)
    assert triage("p", execute=True, model="fake", max_model_calls=1).text == "x"
    assert [len(b.prompts) for b in built] == [0, 1]
