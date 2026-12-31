"""
title: REST API (FastAPI)
layer: backend
public_api: no
summary: Thin FastAPI transport over the backend domain; auto OpenAPI. A page on another origin may read GET answers only when config/project.json `transports.rest.cors_origins` lists that origin; empty adds no CORS header. A request body past `transports.rest.max_request_bytes` is answered 413.

GET /ready runs the checks project_api.py lists and names each that did not pass.
"""

from __future__ import annotations

import asyncio
import json
import logging
import runpy
from collections.abc import Callable
from concurrent.futures import Future
from inspect import isawaitable, iscoroutinefunction
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException, Request, Response, routing
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

_ROOT = Path(__file__).resolve().parents[2]
_imports = runpy.run_path(str(_ROOT / "scripts" / "import_paths.py"))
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


_READY_SECONDS = config_loader.ready_seconds(str(_ROOT))
# Each check's last run in a thread, by the id of the check.
_threads: dict[int, Future[Any]] = {}


def _threaded(check: Callable[[FastAPI], Any]) -> Future[Any]:
    """*check* in a thread of its own, or its last run when that has not ended: one
    that hangs holds one thread however often it is asked, never one of a request."""
    last = _threads.get(id(check))
    if last is not None and not last.done():
        return last
    run: Future[Any] = Future()
    run.set_running_or_notify_cancel()

    def call() -> None:
        try:
            run.set_result(check(app))
        except BaseException as exc:  # noqa: BLE001 — _passes judges it; unset, the check would seem to hang
            run.set_exception(exc)

    # A daemon, so a check that hangs cannot keep the server from stopping.
    Thread(target=call, daemon=True).start()
    _threads[id(check)] = run
    return run


async def _passes(check: Callable[[FastAPI], Any]) -> None:
    try:
        if iscoroutinefunction(check):
            result = check(app)
        else:
            result = await asyncio.wrap_future(_threaded(check))
        if isawaitable(result):
            result = await result
    except (KeyboardInterrupt, SystemExit) as exc:
        # In the event loop either one would stop the server.
        raise RuntimeError(repr(exc)) from None
    if result is not None and not result:
        raise RuntimeError("it returned %r" % (result,))


async def ready(response: Response) -> dict[str, str | list[str]]:
    """200 when every check passes, else 503 with the name of each that did not. The
    log says why: an exception's text can hold an address or a credential."""
    runs = {
        asyncio.ensure_future(_passes(check)): getattr(
            check, "__name__", type(check).__name__
        )
        for check in getattr(own, "ready_checks", ())
    }
    if runs:
        await asyncio.wait(runs, timeout=_READY_SECONDS)
    failed = []
    for run, name in runs.items():
        why: Any = "no answer in %g s" % _READY_SECONDS
        if run.done() and not run.cancelled():
            why = run.exception()
        run.cancel()
        if why is not None:
            failed.append(name)
            logging.getLogger(__name__).warning("not ready: %s: %r", name, why)
    if failed:
        response.status_code = 503
        return {"status": "not ready", "failed": failed}
    return {"status": "ready"}


@app.get("/health")
async def health() -> dict[str, str]:
    """The process is up. Never a plain `def`: that waits for a free worker thread."""
    return {"status": "ok"}
    # Above the project's mount, which could hide it. This line lets an update merge.


# The project's own routes and startup. The template updates this file and ships no
# project_api.py, so a route written there never meets an update (README.md).
own: Any = None
if (Path(__file__).resolve().parent / "project_api.py").is_file():
    with _imports["project_imports"](str(_ROOT)):
        own = load_module(
            str(Path(__file__).with_name("project_api.py")),
            "api.rest_fastapi.project_api",
        )
# A newer FastAPI nests an included router, an older one copies its routes in.
_flat = getattr(routing, "iter_route_contexts", list)
_own_gets = [
    getattr(route, "path", "")
    for route in (_flat(own.router.routes) if own else ())
    if "GET" in (getattr(route, "methods", None) or ["GET"])
]
if "/ready" not in _own_gets:
    answers: Any = {503: {"model": dict[str, str | list[str]]}}
    app.add_api_route("/ready", ready, responses=answers)
if own is not None:
    app.include_router(own.router)


@app.post("/things", response_model=ThingOut)
def create_thing(body: ThingIn) -> ThingOut:
    thing = do_thing(body.name, body.value)  # delegate to the domain
    return ThingOut(name=thing.name, value=thing.value)
