"""
title: AAD FastAPI router
layer: backend
public_api: yes
summary: Mount any AgentSurface as an AAD-discoverable agent (descriptor + ask + health).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import AfterValidator, BaseModel

from .descriptor import AadAuthKind, card_to_aad

if TYPE_CHECKING:
    from collections.abc import Callable

    from backend.agent_surface import AgentSurface

__all__ = ["build_aad_router"]


def _encodable(text: str) -> str:
    """*text*, unless no UTF-8 answer can carry it, as ../schemas.py `Text`; stated
    here too, since this package is also imported without that module beside it."""
    text.encode("utf-8")  # UnicodeEncodeError is a ValueError, so a 422
    return text


class _AskBody(BaseModel):
    """Request body for the AAD ask endpoint (the `io.question` field)."""

    question: Annotated[str, AfterValidator(_encodable)]


class _JsonRefusals(APIRoute):
    """A route whose 422 can always be written as JSON, on any app the router is
    mounted on: FastAPI's own repeats the refused value, and one JSON cannot hold
    (NaN, half a surrogate pair) made the answer a 500."""

    def get_route_handler(self) -> Callable[..., Any]:
        handle = super().get_route_handler()

        async def handler(request: Any) -> Any:
            try:
                return await handle(request)
            except RequestValidationError as exc:
                try:
                    JSONResponse(jsonable_encoder(exc.errors()))
                except ValueError:
                    raise RequestValidationError(
                        [
                            {k: e[k] for k in ("type", "loc", "msg")}
                            for e in exc.errors()
                        ]
                    ) from None
                raise

        return handler


def build_aad_router(
    surface: AgentSurface,
    *,
    ask_path: str = "/ask",
    health_path: str = "/health",
    auth_kind: str = "none",
    auth_dependency: Callable[..., object] | None = None,
) -> APIRouter:
    """Return a FastAPI router that exposes ``surface`` over the AAD wire contract.

    Wires the four AAD endpoints by adapting the neutral ``AgentSurface``:
    the well-known descriptor (+ the dot-less ``/aion-agent.json`` fallback for
    servers that can't serve a dot-directory), ``POST`` ask, and ``GET`` health.
    ``/openapi.json`` is emitted by FastAPI itself, so the descriptor's ``ask``
    operationId resolves against the app's own generated spec — no hand-written
    OpenAPI. Mount with ``app.include_router(build_aad_router(MySurface()))``.

    The descriptor points consumers at ``health_path``. On an app that already
    serves that path, pass another one: the route registered first answers, so
    the surface's own health would never be read.

    The vendor (AAD) shape is confined to this adapter; the surface stays
    neutral, so a second dialect is a sibling router, not a change here.

    ``auth_kind`` accepts ``none``, ``api_key`` or ``bearer``. The latter two
    require a caller-supplied ``auth_dependency`` that enforces credentials
    before ask runs; this adapter supplies no credential checker. ``none``
    refuses a dependency so the descriptor matches the route. Invalid
    combinations raise ``ValueError`` naming the argument.
    """
    try:
        kind = AadAuthKind(auth_kind)
    except ValueError as exc:
        raise ValueError(
            "auth_kind is not a supported AAD authentication kind"
        ) from exc
    if kind is AadAuthKind.NONE and auth_dependency is not None:
        raise ValueError("auth_kind='none' refuses auth_dependency")
    if kind is not AadAuthKind.NONE and auth_dependency is None:
        raise ValueError("auth_dependency is required when auth_kind is not 'none'")

    router = APIRouter(route_class=_JsonRefusals)
    descriptor = card_to_aad(
        surface.card(),
        ask_operation_id="ask",
        health_path=health_path,
        auth_kind=auth_kind,
    )

    @router.get("/.well-known/aion-agent.json")
    def aad_descriptor() -> JSONResponse:
        return JSONResponse(descriptor)

    # RFC 8615 dot-directory fallback: some servers (e.g. Astro file-routing)
    # cannot serve `/.well-known/...`; the consumer tries this path next.
    @router.get("/aion-agent.json")
    def aad_descriptor_fallback() -> JSONResponse:
        return JSONResponse(descriptor)

    @router.post(
        ask_path,
        operation_id="ask",
        dependencies=[Depends(auth_dependency)] if auth_dependency is not None else [],
    )
    def ask(body: _AskBody) -> dict[str, Any]:
        reply = surface.ask(body.question)
        return {
            "answer": reply.answer,
            "meta": reply.meta,
            "html": reply.html,
            "error": reply.error,
        }

    @router.get(health_path)
    def health() -> dict[str, Any]:
        return surface.health()

    return router
