"""
title: Service settings
layer: backend
public_api: no
summary: read_settings fills a dataclass from the environment, one variable for each field, and raises SettingsError naming every missing or wrong variable at once. A Secret field hides its value.
"""

from __future__ import annotations

import math
import os
from dataclasses import MISSING, fields
from typing import Any, Callable, TypeVar, get_type_hints

T = TypeVar("T")


class SettingsError(Exception):
    """The environment cannot fill the settings. The text names each variable and
    never a value, so it is safe to log."""


class Secret:
    """A string that only `reveal` shows. Slots, so nothing finds it with vars()."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        """The value, for the one call that needs it."""
        return self._value

    def __repr__(self) -> str:
        return "Secret(<hidden>)"


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError
    return value


def _flag(text: str) -> bool:
    return {"true": True, "1": True, "false": False, "0": False}[text.lower()]


_TYPES: dict[Any, tuple[Callable[[str], Any], str]] = {
    str: (str, "text"),
    int: (int, "a whole number"),
    float: (_finite, "a finite number"),
    bool: (_flag, "true or false"),
    Secret: (Secret, "text"),
}


def read_settings(cls: type[T]) -> T:
    """An instance of the dataclass *cls*, each field read from the variable of its
    upper-case name. An unset or blank one takes the field's default; with no
    default it is a fault. Raises SettingsError for every fault together, TypeError
    for a field whose type is not one of the five."""
    schema: Any = cls
    hints = get_type_hints(schema)
    given: dict[str, Any] = {}
    faults: list[str] = []
    for field in fields(schema):
        if hints[field.name] not in _TYPES:
            raise TypeError(
                "%s.%s: a setting is str, int, float, bool or Secret"
                % (cls.__name__, field.name)
            )
        parse, meaning = _TYPES[hints[field.name]]
        name = field.name.upper()
        text = os.environ.get(name, "")
        if text.strip():
            try:
                given[field.name] = parse(text)
            except (KeyError, ValueError):
                faults.append("%s is not %s" % (name, meaning))
        elif field.default is MISSING and field.default_factory is MISSING:
            faults.append("%s is not set" % name)
    if faults:
        raise SettingsError("; ".join(faults))
    return cls(**given)
