"""
title: REST API schemas
layer: backend
public_api: no
summary: Pydantic HTTP DTOs. Mirror the src/shared contract — one source of truth.
"""

from typing import Annotated

from pydantic import AfterValidator, BaseModel

__all__ = ["ThingIn", "ThingOut"]


def _encodable(text: str) -> str:
    """*text*, unless it holds half a surrogate pair: JSON can carry one in as
    an escape and no UTF-8 answer can carry it out."""
    text.encode("utf-8")  # UnicodeEncodeError is a ValueError, so a 422
    return text


Text = Annotated[str, AfterValidator(_encodable)]


class ThingIn(BaseModel):
    """Request body for creating a Thing (mirrors src/shared)."""

    name: Text
    value: int = 0


class ThingOut(BaseModel):
    """Response body for a created Thing (mirrors src/shared)."""

    name: str
    value: int
