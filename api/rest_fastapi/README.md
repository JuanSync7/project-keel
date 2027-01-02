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
updated: 2026-12-31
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


def greeting_is_set(app):
    return app.state.settings.greeting != ""


required_settings = [Settings]  # serve.py reads each before the server starts
ready_checks = [greeting_is_set]  # GET /ready runs each
```

Each route needs an end-to-end scenario that names it, or `make test` fails. Name what the
test server needs in config/project.json: `e2e.server.env`, here `{"GREETING": "hi"}`, and
`e2e.server.secret_env` for a secret, here `["API_TOKEN"]`. No gate knows a secret you
leave out, so a committed value of it goes unseen. Then write `tests/e2e/test_greeting.py`:

```python
"""
title: E2E — the greeting
kind: tests
layer: n/a
summary: A caller gets the configured greeting from the real server.
"""

import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.endpoint("rest GET /greeting")
def test_a_caller_is_greeted(rest_server):
    assert rest_server.json("GET", "/greeting") == (200, {"greeting": "hi"})
```

- `Settings` holds one field for each setting (CONVENTIONS §8). `serve.py` reads each
  class in `required_settings` before anything starts: every missing or wrong variable
  is named in one line, and the exit is 14. A class not listed there is yours alone.
- The variable is the field's upper-case name, so `path`, `home` or `user` reads the
  system's own: call it `data_path`. Raise `SettingsError` in `__post_init__` for a rule
  of your own.
- Read a setting in the startup, not at import: `make check-openapi` imports this
  file with none set. Read a secret with `settings.api_token.reveal()`.
- Declare each status a GET route answers, such as `responses={401: {}}`.
- `GET /ready` calls each function in `ready_checks` with the app. One fails by raising,
  by returning a false value other than `None`, or by taking longer than
  `transports.rest.ready_seconds` in config/project.json, two seconds as shipped. The
  answer is 200, or 503 naming those that failed; the log says why. Write a check that blocks as
  a plain `def`; an `async def` shares the server's event loop. A GET `/ready` of your
  own in this file replaces keel's. `/health` runs no check: it says the process is up.
- A catch-all route here takes every GET below its mount in `app.py`, not `/health`
  or `/ready`.
- Import a second file beside this one as `api.rest_fastapi.<name>`.
- Serve the app through `serve.py`: started as `app:app` from this directory, it
  takes the name of the `src/app` package.
