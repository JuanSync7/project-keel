"""
title: Unit tests - service settings
kind: tests
layer: backend
summary: Checks that read_settings types each field from its variable, keeps a default, names every fault at once without a value in it, and that a Secret shows its value only through reveal.
"""

import json
import traceback
from dataclasses import asdict, dataclass

import pytest

from backend.util import Secret, SettingsError, read_settings

pytestmark = pytest.mark.unit

_VALUE = "sentinel-5b1f"


@dataclass(frozen=True)
class Settings:
    api_token: Secret
    database: str
    page_size: int = 20
    ratio: float = 0.5
    debug: bool = False


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    for name in ("API_TOKEN", "DATABASE", "PAGE_SIZE", "RATIO", "DEBUG"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch.setenv


def test_a_variable_wins_over_the_default_and_takes_the_fields_type(environment):
    environment("API_TOKEN", _VALUE)
    environment("DATABASE", "notes.db")
    got = read_settings(Settings)
    assert got.api_token.reveal() == _VALUE
    assert (got.database, got.page_size, got.ratio, got.debug) == (
        "notes.db",
        20,
        0.5,
        False,
    )
    environment("PAGE_SIZE", "7")
    environment("RATIO", "1e-3")
    for text, value in (("TRUE", True), ("1", True), ("false", False), ("0", False)):
        environment("DEBUG", text)
        got = read_settings(Settings)
        assert (got.page_size, got.ratio, got.debug) == (7, 0.001, value)


def test_every_fault_is_named_at_once_and_no_value_is_shown(environment):
    environment("API_TOKEN", "  ")
    for name in ("PAGE_SIZE", "RATIO", "DEBUG"):
        environment(name, _VALUE)
    with pytest.raises(SettingsError) as refused:
        read_settings(Settings)
    assert str(refused.value) == (
        "API_TOKEN is not set; DATABASE is not set; PAGE_SIZE is not a whole number; "
        "RATIO is not a finite number; DEBUG is not true or false"
    )
    assert _VALUE not in "".join(traceback.format_exception(refused.value))


@pytest.mark.parametrize("text", ["nan", "inf", "-Infinity"])
def test_a_number_that_is_not_finite_is_refused(environment, text):
    environment("API_TOKEN", _VALUE)
    environment("DATABASE", "x")
    environment("RATIO", text)
    with pytest.raises(SettingsError, match="RATIO"):
        read_settings(Settings)


def test_a_secret_shows_its_value_only_when_asked(environment):
    environment("API_TOKEN", _VALUE)
    environment("DATABASE", "x")
    got = read_settings(Settings)
    shown = (repr(got), str(got.api_token), "%s" % got.api_token, repr(asdict(got)))
    assert not [text for text in shown if _VALUE in text], shown
    with pytest.raises(TypeError) as refused:
        json.dumps(got.api_token)
    assert _VALUE not in str(refused.value)


def test_a_field_of_another_type_is_refused_before_its_variable_is_set(environment):
    @dataclass
    class Wrong:
        hosts: list = None

    with pytest.raises(TypeError, match=r"Wrong\.hosts"):
        read_settings(Wrong)
