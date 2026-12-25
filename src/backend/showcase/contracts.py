"""
title: Showcase contracts
layer: backend
public_api: yes
summary: The two sets of project rules a caller of `load_showcase` passes in, as Protocols: `ConfigRules` (scripts/config_loader.py) and `LevelRules` (scripts/corpus_level.py). The showcase names what it uses and imports neither, so it loads with only src/ on the path and a rule still has one copy.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from typing import Any, Protocol

__all__ = ["ConfigRules", "LevelRules"]


class ConfigRules(Protocol):
    """What the showcase asks of the config loader; scripts/config_loader.py,
    the module itself, satisfies it."""

    @property
    def CONFIG_FILE(self) -> str: ...
    @property
    def ConfigUnreadable(self) -> Callable[[str, list[str]], Exception]: ...
    def rows(self, *paths: tuple[str, ...]) -> Any: ...
    def resolve(self, loaded: Mapping[str, Any], rows: Any, where: str) -> object: ...
    def is_served(self, node: Mapping[str, Any], served: Collection[str]) -> bool: ...
    def is_served_now(
        self,
        node: Mapping[str, Any],
        served: Collection[str],
        stated_now: Iterable[str | None] | None,
    ) -> bool: ...
    def cut_hidden(
        self, node: Mapping[str, Any], shown: Collection[str]
    ) -> dict[str, Any]: ...


class LevelRules(Protocol):
    """What the showcase asks of the reader of a file's level on disk;
    scripts/corpus_level.py, the module itself, satisfies it."""

    @property
    def CONTENT_READ(self) -> str: ...
    @property
    def CONTENT_ABSENT(self) -> str: ...

    # Any: the exception carries a `directory` no built-in type has.
    @property
    def ChainWalkRefused(self) -> Any: ...
    def opens_frontmatter(self, text: str) -> bool: ...
    def shape_fault(self, corpus: object) -> str: ...
    def content_state(self, path: str) -> tuple[str, str]: ...
    def content_state_of(self, data: bytes) -> tuple[str, str]: ...
    def decode_text(self, data: bytes) -> str: ...
    def leave_out_from_record(self, root: str, record: object) -> tuple[str, ...]: ...
    def chain_walk(
        self, root: str, leave_out: Collection[str]
    ) -> dict[str, list[str]]: ...
    def served_chain(
        self, path: str, root: str, walked: dict[str, list[str]]
    ) -> list[str]: ...
    def stated_in(
        self,
        root: str,
        relpath: str | None,
        data: bytes,
        walked: dict[str, list[str]] | None,
    ) -> list[str | None] | None: ...
