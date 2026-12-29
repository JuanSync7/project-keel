"""
title: REST API schemas
layer: backend
public_api: no
summary: Pydantic HTTP DTOs. They mirror the domain `Thing` of src/backend/example_feature, `value` held to the 32 bits every transport carries.
"""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

__all__ = ["ThingIn", "ThingOut"]


def _encodable(text: str) -> str:
    """*text*, unless it holds half a surrogate pair: JSON can carry one in as
    an escape and no UTF-8 answer can carry it out."""
    text.encode("utf-8")  # UnicodeEncodeError is a ValueError, so a 422
    return text


Text = Annotated[str, AfterValidator(_encodable)]
# What every transport carries: `int32` in api/grpc/proto/thing.proto, and exact
# as a JavaScript number.
Value = Annotated[int, Field(ge=-(2**31), le=2**31 - 1)]


class ThingIn(BaseModel):
    """Request body for creating a Thing."""

    name: Text
    value: Value = 0


class ThingOut(BaseModel):
    """Response body for a created Thing."""

    name: str
    value: int
