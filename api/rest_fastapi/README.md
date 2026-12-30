---
schema: keel-doc/1
title: API — REST (FastAPI)
kind: api
layer: backend
status: template
owner: TBD
public_api: api/rest_fastapi/openapi.json
tags: []
summary: Thin FastAPI REST transport; auto-generates the OpenAPI contract.
id: api-rest-fastapi-readme
created: 2026-06-17
updated: 2026-12-30
visibility: internal
canonical: true
---

# API — REST (FastAPI)

Thin FastAPI REST transport; auto-generates the OpenAPI contract.

A FastAPI app that exposes the domain over REST and auto-generates
the OpenAPI document. For a direct install, run `pip install -r requirements.txt`
from `api/rest_fastapi/`. From the project root, read the configured port and serve:

```bash
port="$(python3 scripts/config_get.py transports.rest.port)" || exit "$?"
python3 api/rest_fastapi/serve.py --port "$port" --reload
```

From the project root, `make run-api` reads
`config/project.json` `transports.rest.port` through `scripts/config_get.py`
and passes it to `serve.py --port` with `--reload`; the shipped default is 8000.
The API docs are at `/docs`. In a checkout, the project's
`transport` extra holds the same packages and `pip install -e ".[dev]"` brings
it; `make check-venv` fails a venv without them, and
tests/integration/test_transport_requirements_gate.py holds the extra and `requirements.txt`
equal.

- `app.py` — the template's routes; each calls `backend.do_thing` (thin). A page on another
  origin may read GET answers only when config/project.json
  `transports.rest.cors_origins` lists that origin. A request body over
  `transports.rest.max_request_bytes` (1 MiB) is answered 413, as at the nginx edge.
- `schemas.py` — Pydantic HTTP DTOs of the domain's `Thing`; `value` is held to the 32
  bits gRPC's `int32` carries, and one past them is a 422.
- `openapi.json` — checked-in contract snapshot.
- `export_openapi.py` — regenerates `openapi.json` from the app.
- `serve.py` — the server entry: caps the process's memory and owns its stop
  signals through `scripts/resource_limits.py`, so SIGTERM drains the calls in
  flight for config/project.json `transports.serve.shutdown_grace_seconds` and
  exits 0.
- `aad/` — optional **agent-surface adapter**: exposes a neutral
  `AgentSurface` (`src/backend/agent_surface/`) as a discoverable agent over
  the AAD wire format (one dialect; see `docs/guides/agent-surface.md`).

## Your own routes and startup

Write them in `project_api.py`, beside `app.py`, which mounts its `router`. The
template ships no file of that name, so `copier update` never touches yours. The
router's `lifespan` runs when the server starts, and an error in it stops the start.

```python
"""
title: This service's own routes
layer: backend
public_api: no
summary: The routes, settings and readiness checks of this service.
"""

from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import APIRouter, Request

from backend.util import Secret, read_settings


@dataclass(frozen=True)
class Settings:
    api_token: Secret  # no default, so API_TOKEN must be set
    greeting: str = "hello"  # GREETING overrides it


@asynccontextmanager
async def startup(app):
    app.state.settings = read_settings(Settings)
    yield  # the server runs here; below, close what you opened


router = APIRouter(lifespan=startup)


@router.get("/greeting")
def greeting(request: Request):
    return {"greeting": request.app.state.settings.greeting}


def greeting_is_set(app):  # raise, or return False, when the server cannot answer
    return app.state.settings.greeting != ""


ready_checks = [greeting_is_set]
```

- `Settings` holds one field for each setting (CONVENTIONS §8). `serve.py` reads it
  before anything starts: a missing or wrong variable is exit 14, all named in one line.
- Read a setting in the startup, not at import: `make check-openapi` imports this
  file with none set. Read a secret with `settings.api_token.reveal()`.
- Name what a test server needs in config/project.json `e2e.server.env`, or
  `e2e.server.secret_env` for a secret.
- Declare each status a GET route answers, such as `responses={401: {}}`.
- `GET /ready` runs each function in `ready_checks` with the app: 200 when all pass,
  else 503 naming those that did not, and the log says why. It answers within two
  seconds. Write a check that blocks as a plain `def`; an `async def` shares the
  server's event loop. `/health` runs no check: it says the process is up.
- A catch-all route here takes every GET below its mount in `app.py`, not `/health`
  or `/ready`.
- Import a second file beside this one as `api.rest_fastapi.<name>`.
- Serve the app through `serve.py`: started as `app:app` from this directory, it
  takes the name of the `src/app` package.
