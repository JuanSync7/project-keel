"""
title: Service settings
layer: backend
public_api: no
summary: read_settings fills a dataclass from the environment, one variable for each field, and raises SettingsError naming every missing or wrong variable at once. A Secret field hides its value.
"""

from __future__ import annotations

import math
import os
from dataclasses import MISSING, fields, is_dataclass
from typing import Any, Callable, TypeVar, get_type_hints

T = TypeVar("T")


class SettingsError(Exception):
    """The settings cannot be read. The text names each fault and never a value, so
    it is safe to log."""


class Secret:
    """A string that only `reveal` shows: not repr, str, format, vars or json. A
    pickle does hold it. Two are equal only when they are one object."""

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
    return {"true": True, "1": True, "false": False, "0": False}[text.strip().lower()]


_TYPES: dict[Any, tuple[Callable[[str], Any], str]] = {
    str: (str, "text"),
    int: (int, "a whole number"),
    float: (_finite, "a finite number"),
    bool: (_flag, "true or false"),
    Secret: (Secret, "text"),
}

# Named, so the except clause reads the same under every ruff target: from py314 on
# ruff drops the parentheses of a tuple written there.
_UNPARSEABLE = (KeyError, ValueError)


def read_settings(cls: type[T]) -> T:
    """An instance of the dataclass *cls*, each field read from the variable of its
    upper-case name. An unset or blank one takes the field's default; with no
    default it is a fault. Blanks around a number or a flag are dropped; a str and a
    Secret keep theirs. Raises SettingsError for every fault together."""
    schema: Any = cls
    if not is_dataclass(schema):
        raise SettingsError("%s is not a dataclass" % cls.__name__)
    hints = get_type_hints(schema)
    given: dict[str, Any] = {}
    faults: list[str] = []
    seen: set[str] = set()
    for field in fields(schema):
        if not field.init:
            continue
        name, kind, default = field.name.upper(), hints[field.name], field.default
        where, made = "%s.%s" % (cls.__name__, field.name), default
        if kind is Secret and field.default_factory is not MISSING:
            made = field.default_factory()
        text = os.environ.get(name, "")
        if kind not in _TYPES:
            faults.append("%s is not str, int, float, bool or Secret" % where)
        elif name in seen:
            faults.append("%s is read by two fields of %s" % (name, cls.__name__))
        elif kind is Secret and not (made is MISSING or isinstance(made, Secret)):
            faults.append("the default of %s is not a Secret" % where)
        elif text.strip():
            parse, meaning = _TYPES[kind]
            try:
                given[field.name] = parse(text)
            except _UNPARSEABLE:
                faults.append("%s is not %s" % (name, meaning))
        elif default is MISSING and field.default_factory is MISSING:
            faults.append("%s is not set" % name)
        seen.add(name)
    if faults:
        raise SettingsError("; ".join(faults))
    try:
        return cls(**given)
    except ValueError:
        # Its text can hold a value; a SettingsError raised there passes as it is.
        refusal = "%s refuses its values" % cls.__name__
    raise SettingsError(refusal)
