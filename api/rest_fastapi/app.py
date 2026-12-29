"""
title: REST API (FastAPI)
layer: backend
public_api: no
summary: Thin FastAPI transport over the backend domain; auto OpenAPI. A page on another origin may read GET answers only when config/project.json `transports.rest.cors_origins` lists that origin; empty adds no CORS header. A request body past `transports.rest.max_request_bytes` is answered 413.
"""

from __future__ import annotations

import json
import runpy
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

_ROOT = Path(__file__).resolve().parents[2]
_imports = runpy.run_path(str(_ROOT / "scripts" / "import_paths.py"))
# The private names this module registers in sys.modules. A load that fails puts
# each back as it was, so a later load from another root never meets this one's.
_PRIVATE_NAMES = ("_keel_rest_schemas", "_keel_rest_showcase")
_before = {name: sys.modules[name] for name in _PRIVATE_NAMES if name in sys.modules}
try:
    with _imports["project_imports"](str(_ROOT)):
        from scripts import config_loader
        from scripts.import_paths import load_module

        if TYPE_CHECKING:
            from api.rest_fastapi.schemas import ThingIn, ThingOut
        else:
            schemas = load_module(
                str(Path(__file__).with_name("schemas.py")), "_keel_rest_schemas"
            )
            ThingIn, ThingOut = schemas.ThingIn, schemas.ThingOut
        from backend import do_thing
        from backend.shared import project_identity

    # Titled after THIS project, read from config/project.json (the manifest check_H
    # already keeps true). Not a copier answer: an answer is fixed at generation and
    # goes stale on the first rename, and a literal here means every generated project
    # serves the template's name — which is what it did.
    _NAME, _TITLE = project_identity(str(_ROOT))
    app = FastAPI(title="%s API" % _TITLE, version="0.0.0")

    def body_limit(app: Any, limit: int) -> Any:
        """ASGI middleware that answers 413 for a body of more than *limit* bytes: at
        once when its Content-Length says so, else when the bytes counted pass it."""
        text = "the request body is over %d bytes" % limit
        refusal = JSONResponse({"detail": text}, 413)

        async def limited(scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] != "http":
                return await app(scope, receive, send)
            length = dict(scope["headers"]).get(b"content-length", b"")
            if length.isdigit() and int(length) > limit:
                return await refusal(scope, receive, send)
            seen, started, refused = 0, False, False

            async def counted() -> Any:
                nonlocal seen, started, refused
                message = await receive()
                seen += len(message.get("body", b""))
                if seen > limit:
                    if not started:
                        started = refused = True
                        await refusal(scope, receive, send)
                    raise HTTPException(413, text)  # a route that is reading stops
                return message

            async def answer(message: Any) -> None:
                nonlocal started
                if not refused:  # one answer to a request: the 413 is out
                    started = True
                    await send(message)

            try:
                await app(scope, counted, answer)
            except Exception:
                if not refused:
                    raise

        return limited

    # Before CORS here, so it runs inside CORS and its 413 carries those headers. A
    # middleware of the project's own that reads bodies goes above this line.
    app.add_middleware(body_limit, limit=config_loader.max_request_bytes(str(_ROOT)))

    # A frontend that proxies /api is on this origin and needs no entry; one that
    # calls the API across origins does. GET only: a listed page reads, never writes.
    _ORIGINS = config_loader.cors_origins(str(_ROOT))
    if _ORIGINS:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=_ORIGINS,
            allow_methods=["GET"],
            allow_headers=["*"],
        )

    @app.exception_handler(RequestValidationError)
    async def refuse_request(request: Request, exc: RequestValidationError) -> Response:
        """FastAPI's 422, which repeats the refused value; where no JSON answer can
        hold that value (NaN, half a surrogate pair), the same 422 without it."""
        try:
            return await request_validation_exception_handler(request, exc)
        except ValueError:
            detail = [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]
            return Response(
                json.dumps({"detail": detail}), 422, media_type="application/json"
            )

    # Mount the read-only showcase API (overview/features/checks/wiki/search) when this
    # project kept the showcase. `copier.yml`'s `showcase` answer prunes the read model
    # and this router together, so decide on the FILE's presence rather than catching
    # ImportError: a showcase that is present but broken must still fail loudly instead
    # of the app quietly starting with fewer routes than it should have.
    if (Path(__file__).resolve().parent / "showcase_api.py").is_file():
        with _imports["project_imports"](str(_ROOT)):
            showcase = load_module(
                str(Path(__file__).with_name("showcase_api.py")), "_keel_rest_showcase"
            )
            app.include_router(showcase.build_showcase_router(str(_ROOT)))

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/things", response_model=ThingOut)
    def create_thing(body: ThingIn) -> ThingOut:
        thing = do_thing(body.name, body.value)  # delegate to the domain
        return ThingOut(name=thing.name, value=thing.value)
except BaseException:
    for _name in _PRIVATE_NAMES:
        sys.modules.pop(_name, None)
    sys.modules.update(_before)
    raise
