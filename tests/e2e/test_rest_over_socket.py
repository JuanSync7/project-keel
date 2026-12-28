"""
title: E2E — the core REST routes answer over a real socket
kind: tests
layer: n/a
summary: A client drives the REST transport's own routes - the health probe and creating a thing - over HTTP against the real server process, not an in-process client. These routes ship in every project, so this scenario survives the showcase prune.
"""

import pytest

pytestmark = [pytest.mark.e2e]


def _undeclared(server):
    """(path, status, media type) of each GET route whose answer to a caller with
    no token its contract does not declare: 200, 401 or 403, and any 4xx from a
    route that takes parameters, since none is sent."""
    wrong = []
    for path, item in sorted(server.json("GET", "/openapi.json")[1]["paths"].items()):
        route = item.get("get")
        if route is None:
            continue
        status, headers, _body = server.request("GET", path)
        media = headers.get("content-type", "").split(";")[0]
        declared = route["responses"].get(str(status), {})
        # FastAPI writes no media type for a status declared by description alone.
        content = declared.get("content", {} if status == 200 else {media: {}})
        allowed = status in (200, 401, 403) or (
            400 <= status < 500 and route.get("parameters")
        )
        if not (declared and allowed and media in content):
            wrong.append((path, status, media))
    return wrong


def test_every_get_route_answers_what_its_contract_declares(rest_server):
    wrong = _undeclared(rest_server)
    assert wrong == [], "name each status in the route's `responses=`: %s" % wrong


@pytest.mark.endpoint("rest GET /health")
def test_health_answers_over_a_real_socket(rest_server):
    status, body = rest_server.json("GET", "/health")
    assert status == 200
    assert body == {"status": "ok"}


@pytest.mark.endpoint("rest POST /things")
def test_creating_a_thing_returns_it_and_a_bad_body_is_422(rest_server):
    status, body = rest_server.json("POST", "/things", {"name": "n", "value": 3})
    assert (status, body) == (200, {"name": "n", "value": 3})

    status, body = rest_server.json("POST", "/things", {"name": "n"})
    assert (status, body) == (200, {"name": "n", "value": 0})

    status, body = rest_server.json("POST", "/things", {"value": "x"})
    assert status == 422, body
