"""
title: Unit — credential redaction at the model adapter boundary
kind: tests
layer: backend
summary: Mirrors models/redaction.py. `redact` replaces every occurrence of each secret with `<hidden>`, longest first so one value inside another leaves no remainder, ignores an empty secret, and returns text with no secret in it unchanged; `declared_secrets` is the value of each variable config/project.json `models.credential_env` declares for an adapter, read through scripts/config_loader.py `env`, and nothing for an adapter that declares none or a variable that is unset.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from models import HIDDEN, declared_secrets, redact  # noqa: E402

pytestmark = pytest.mark.unit


def test_every_occurrence_of_every_secret_is_replaced():
    assert redact("a sk-1 b sk-1 c tok-2", ("sk-1", "tok-2")) == (
        "a %s b %s c %s" % (HIDDEN, HIDDEN, HIDDEN)
    )


def test_the_longest_secret_goes_first_so_no_remainder_survives():
    assert redact("key-long-tail", ("key-long", "key-long-tail")) == HIDDEN


def test_an_empty_secret_and_a_text_without_one_change_nothing():
    assert redact("plain text", ("", "absent-value")) == "plain text"
    assert redact("plain text", ()) == "plain text"


def test_declared_secrets_are_the_values_the_manifest_names_for_the_adapter(
    monkeypatch,
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-declared-value")
    monkeypatch.setenv("KEEL_UNDECLARED_SECRET", "undeclared-value")
    assert declared_secrets("openai-compatible") == ("sk-declared-value",)
    monkeypatch.delenv("OPENAI_API_KEY")
    assert declared_secrets("openai-compatible") == ()
    assert declared_secrets("no-such-adapter") == ()
