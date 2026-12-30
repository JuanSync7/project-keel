"""
title: Unit tests - service settings
kind: tests
layer: backend
summary: Checks that read_settings types each field from its variable, keeps a default, names every fault at once without a value in it, and that a Secret shows its value only through reveal.
"""

import json
import traceback
from dataclasses import asdict, dataclass, field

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


def test_a_declaration_that_cannot_be_read_is_one_more_fault(environment):
    @dataclass
    class Wrong:
        hosts: list = None
        api_token: Secret = "sentinel-5b1f"
        made_token: Secret = field(default_factory=lambda: "sentinel-5b1f")
        page: int = 1
        PAGE: int = 2
        made: str = field(init=False, default="")

    class Plain:
        pass

    with pytest.raises(SettingsError) as refused:
        read_settings(Wrong)
    assert str(refused.value) == (
        "Wrong.hosts is not str, int, float, bool or Secret; the default of "
        "Wrong.api_token is not a Secret; the default of Wrong.made_token is not a "
        "Secret; PAGE is read by two fields of Wrong"
    )
    with pytest.raises(SettingsError, match="Plain is not a dataclass"):
        read_settings(Plain)


def test_blanks_around_a_number_or_a_flag_are_dropped_and_text_is_kept(environment):
    environment("API_TOKEN", " t\n")
    environment("DATABASE", " x ")
    environment("PAGE_SIZE", " 7\n")
    environment("DEBUG", " true\n")
    got = read_settings(Settings)
    assert (got.page_size, got.debug, got.database) == (7, True, " x ")
    assert got.api_token.reveal() == " t\n"


def test_a_value_the_dataclass_refuses_is_a_fault_without_the_value(environment):
    @dataclass
    class Picky:
        database: str

        def __post_init__(self):
            raise ValueError(self.database)

    environment("DATABASE", _VALUE)
    with pytest.raises(SettingsError, match="Picky refuses its values") as refused:
        read_settings(Picky)
    assert _VALUE not in "".join(traceback.format_exception(refused.value))
