"""
title: Unit — the REST app's cross-origin rule, refusals and readiness
kind: tests
layer: backend
summary: Tests which web pages may call the REST API from a browser: only an origin listed in config/project.json `transports.rest.cors_origins`, and only with GET. With an empty list, no page from elsewhere can read it. Also that a readiness check which fails or hangs is named, in bounded time.

The app is copied beside a scratch config, so the project's own list decides nothing
here. In the template, the shipped list admits the Astro dev server, whose pages call
the API across origins, and no other host.
"""

import asyncio
import json
import runpy
import sys
import threading
import time
from collections import Counter
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import optional_deps
from script_copy import copy_transport

optional_deps.importorskip("fastapi", extra="transport")
optional_deps.importorskip("httpx", extra="dev")

import anyio.to_thread  # noqa: E402
import httpx  # noqa: E402
from api.rest_fastapi.aad import build_aad_router  # noqa: E402
from fastapi import FastAPI, routing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from scripts import config_loader  # noqa: E402

from backend.agent_surface import AgentCard, AgentSurface  # noqa: E402

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_DEV = "http://localhost:4321"
_ALLOW = "access-control-allow-origin"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """client(transports block) -> a TestClient over a copy of app.py whose
    config holds that block."""
    # app.py loads its DTO module under this name: contained here.
    monkeypatch.setitem(sys.modules, "_keel_rest_schemas", None)
    monkeypatch.delitem(sys.modules, "_keel_rest_schemas")

    def build(transports):
        api = tmp_path / "api" / "rest_fastapi"
        copy_transport(tmp_path, _ROOT)
        (tmp_path / "config").mkdir()
        (tmp_path / config_loader.CONFIG_FILE).write_text(
            json.dumps({"name": "cors-test", "transports": transports}),
            encoding="utf-8",
        )
        return TestClient(runpy.run_path(str(api / "app.py"))["app"])

    return build


def _get(client, origin):
    answer = client.get("/health", headers={"origin": origin})
    assert answer.status_code == 200
    return answer.headers.get(_ALLOW)


@pytest.mark.parametrize("transports", [{}, {"rest": {"cors_origins": []}}])
def test_no_origin_is_allowed_unless_one_is_listed(client, transports):
    assert _get(client(transports), _DEV) is None


def test_only_a_listed_origin_is_allowed_and_only_to_get(client):
    api = client({"rest": {"cors_origins": [_DEV]}})
    assert _get(api, _DEV) == _DEV
    for other in ("http://localhost:4322", "http://127.0.0.1:4321", "null"):
        assert _get(api, other) is None, other
    post = api.options(
        "/things",
        headers={"origin": _DEV, "access-control-request-method": "POST"},
    )
    assert post.status_code == 400
    assert "POST" not in post.headers["access-control-allow-methods"]


def test_every_origin_is_a_choice_the_project_writes(client):
    assert _get(client({"rest": {"cors_origins": ["*"]}}), "https://x.example") == "*"


@pytest.mark.parametrize(
    "origins",
    [
        "http://localhost:4321",
        ["localhost:4321"],
        ["http://localhost:4321/"],
        ["http://Localhost:4321"],
        ["https://site.example/app"],
        ["https://*.site.example"],
        ["https://user:pw@site.example"],
        ["https://site.example?x"],
        ["https://site.example:443"],
        ["http://site.example:80"],
        ["https://site.example:0"],
        ["ftp://site.example"],
        ["http://"],
        ["*", "https://site.example"],
        ["https://site.example", "https://site.example"],
        [""],
        ["http://localhost:08080"],
        ["http://localhost:0005173"],
        ["http://[0:0:0:0:0:0:0:1]:5173"],
        ["http://[2001:0db8::1]"],
        ["http://[::ffff:127.0.0.1]"],
        ["https://site%2eexample"],
        ["https://a,site.example"],
        ["https://a;site.example"],
        None,
    ],
)
def test_an_entry_no_browser_sends_as_an_origin_is_refused(client, origins):
    """Each would match no request, so the page it was written for stays
    blocked with nothing saying why."""
    with pytest.raises(config_loader.ConfigError, match=r"transports\.rest\.cors_"):
        client({"rest": {"cors_origins": origins}})


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:8080",
        "https://site.example:8443",
        "http://[::1]:4321",
        "https://[2001:db8::1]",
        "http://[::ffff:7f00:1]",
    ],
)
def test_an_origin_as_a_browser_serializes_it_is_admitted(client, origin):
    served = client({"rest": {"cors_origins": [origin]}})
    assert _get(served, origin) == origin


def test_the_shipped_list_admits_the_docs_dev_server_and_no_other_host():
    if not (_ROOT / "copier.yml").is_file():
        pytest.skip("a generated project: the list is the project's own")
    assert config_loader.cors_origins(str(_ROOT)) == (_DEV, "http://127.0.0.1:4321")


def _repeated(app):
    """The (method, path) pairs two routes of *app* answer: the first registered
    wins, so the other one is never reached."""
    # A newer FastAPI nests an included router, an older one copies its routes in.
    flatten = getattr(routing, "iter_route_contexts", list)
    seen = Counter(
        (method, route.path)
        for route in flatten(app.routes)
        for method in route.methods or ()
    )
    return sorted(pair for pair, times in seen.items() if times > 1)


def test_no_two_routes_of_the_app_answer_the_same_method_and_path(client):
    app = runpy.run_path(str(_ROOT / "api/rest_fastapi/app.py"))["app"]
    assert _repeated(app) == [], (
        "a route is registered twice and the second is never reached; give it another "
        "path, for an agent surface build_aad_router(..., health_path=...)"
    )
    # An agent surface mounted at the default health path is the case it is for.
    surface = Mock(spec=AgentSurface)
    surface.card.return_value = AgentCard(slug="a", name="A")
    mounted = client({}).app
    mounted.include_router(build_aad_router(surface))
    assert _repeated(mounted) == [("GET", "/health")]


@pytest.mark.parametrize("value", [-(2**31) - 1, 2**31, 10**22])
def test_a_value_grpc_cannot_carry_is_refused(client, value):
    api = client({})
    assert api.post("/things", json={"name": "a", "value": value}).status_code == 422
    for kept in (-(2**31), 2**31 - 1):
        answer = api.post("/things", json={"name": "a", "value": kept})
        assert (answer.status_code, answer.json()["value"]) == (200, kept)


@pytest.mark.parametrize(
    "body",
    [
        '{"name": "a", "value": NaN}',
        '{"name": "a", "value": 1e999}',
        '{"name": "\\ud800"}',
        '{"value": -Infinity}',
    ],
    ids=["nan", "past-float", "lone-surrogate", "missing-beside-infinity"],
)
def test_a_value_no_json_answer_can_hold_is_refused_as_422(client, body):
    """FastAPI's 422 repeats the refused value, and here that raised: the client
    got a 500 and the log a traceback for the client's own mistake."""
    api = client({})
    headers = {"content-type": "application/json"}
    answer = api.post("/things", content=body, headers=headers)
    assert answer.status_code == 422
    errors = answer.json()["detail"]
    assert errors and all(e["loc"][0] == "body" and e["msg"] for e in errors)
    # The everyday refusal is FastAPI's own, the refused value included.
    answer = api.post("/things", content='{"name": 3}', headers=headers)
    assert (answer.status_code, answer.json()["detail"][0]["input"]) == (422, 3)


def test_health_answers_while_every_worker_thread_is_blocked(client):
    """A plain `def` route waits for one of the pool's threads, so a hung database
    failed the probe and the platform restarted a server that was alive."""
    app = client({}).app

    async def probe():
        pool = anyio.to_thread.current_default_thread_limiter()
        for request in range(int(pool.total_tokens)):
            pool.acquire_on_behalf_of_nowait(request)
        transport = httpx.ASGITransport(app)
        async with httpx.AsyncClient(transport=transport, base_url="http://x") as api:
            return await asyncio.wait_for(api.get("/health"), 5)

    assert asyncio.run(probe()).json() == {"status": "ok"}


@pytest.fixture
def ready():
    """ready(*checks) -> GET /ready's (status, body) for a project with those checks.
    On an app of its own, so what this project mounts decides nothing."""
    made = runpy.run_path(str(_ROOT / "api/rest_fastapi/app.py"))["ready"]
    # The running module's own names; run_path returns a copy of them.
    names = made.__globals__
    api = FastAPI()
    api.add_api_route("/ready", made)

    def answer(*checks, seconds=2.0):
        names["own"] = SimpleNamespace(ready_checks=checks)
        names["_READY_SECONDS"] = seconds
        got = TestClient(api).get("/ready")
        return got.status_code, got.json()

    answer.names = names
    return answer


def test_ready_names_every_check_that_failed_and_says_why_in_the_log_only(
    ready, caplog
):
    seen = []

    def passes(app):
        seen.append(app.title)

    async def waits(_app):
        return True

    def storage(_app):
        raise RuntimeError("sentinel-5b1f")

    def leaves(_app):
        raise KeyboardInterrupt

    async def queue(_app):
        return 0

    async def quits(_app):
        raise KeyboardInterrupt

    class Unhashable(list):
        def __call__(self, _app):
            return self

    assert ready() == (200, {"status": "ready"})
    assert ready(passes, waits) == (200, {"status": "ready"})
    assert ready(partial(passes)) == (200, {"status": "ready"})
    assert len(seen) == 2 and seen[0].endswith(" API"), seen
    down = {"status": "not ready", "failed": ["storage", "leaves", "queue"]}
    assert ready(storage, passes, leaves, queue) == (503, down)
    assert ready(quits, Unhashable([1]))[1]["failed"] == ["quits"]
    assert ready(Unhashable())[1]["failed"] == ["Unhashable"]
    told = [record.getMessage() for record in caplog.records]
    assert [line for line in told if "storage" in line and "sentinel" in line], told


def test_a_check_that_hangs_fails_in_bounded_time_and_holds_one_thread(ready):
    release, starts = threading.Event(), []

    def stuck(_app):
        starts.append(1)
        release.wait(30)

    async def asleep(_app):
        await asyncio.sleep(30)

    began = time.monotonic()
    for _probe in range(3):
        code, body = ready(stuck, asleep, seconds=0.1)
        assert (code, body["failed"]) == (503, ["stuck", "asleep"])
    assert len(starts) == 1, "each probe started another thread"
    assert time.monotonic() - began < 10
    release.set()
    assert ready(stuck) == (200, {"status": "ready"})


def test_the_wait_for_the_checks_is_the_configured_one(tmp_path):
    """Read as the app starts, from the config of the project that serves it."""
    copy_transport(tmp_path, _ROOT)
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / config_loader.CONFIG_FILE).write_text(
        '{"name": "x", "transports": {"rest": {"ready_seconds": 0.25}}}', "utf-8"
    )
    made = runpy.run_path(str(tmp_path / "api/rest_fastapi/app.py"))
    assert made["_READY_SECONDS"] == 0.25


def test_a_check_whose_thread_did_not_start_is_run_by_the_next_probe(
    ready, monkeypatch
):
    def passes(_app):
        pass

    with monkeypatch.context() as patch:
        patch.setitem(ready.names, "Thread", Mock(side_effect=RuntimeError("full")))
        assert ready(passes)[1]["failed"] == ["passes"]
    assert ready(passes) == (200, {"status": "ready"})
