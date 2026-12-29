"""
title: E2E — the core REST routes answer over a real socket
kind: tests
layer: n/a
summary: A client drives the REST transport's own routes - the health probe and creating a thing - over HTTP against the real server process, not an in-process client. These routes ship in every project, so this scenario survives the showcase prune.
"""

from contextlib import closing
from fnmatch import fnmatch
from http.client import HTTPConnection

import pytest

pytestmark = [pytest.mark.e2e]


def _answer(server, path):
    """(status, media type) of a GET with no token or parameter. A redirect is the
    answer, not followed, and the body is left unread: a stream has no end."""
    address = server.base_url.partition("//")[2]
    with closing(HTTPConnection(address, timeout=server.timeout)) as connection:
        connection.request("GET", path)
        answer = connection.getresponse()
        return answer.status, answer.getheader("content-type", "").split(";")[0]


def _undeclared(server):
    """(path, status, media type) of each GET route whose answer its contract does
    not declare, by its own rules: a status, its class (`4XX`) or `default`, and a
    media type or range where the contract names one."""
    wrong = []
    for path, item in sorted(server.json("GET", "/openapi.json")[1]["paths"].items()):
        route = item.get("get")
        if route is None:
            continue
        status, media = _answer(server, path)
        names = (str(status), "%dXX" % (status // 100), "default")
        declared = [route["responses"][n] for n in names if n in route["responses"]]
        content = declared[0].get("content") if declared else ()
        if content is not None and not any(
            fnmatch(media, kind.split(";")[0]) for kind in content
        ):
            wrong.append((path, status, media))
    return wrong


def test_every_get_route_answers_what_its_contract_declares(rest_server):
    wrong = _undeclared(rest_server)
    assert wrong == [], (
        "declare each status and media type in the route's `responses=`: %s" % wrong
    )


@pytest.mark.endpoint("rest GET /health")
def test_health_answers_over_a_real_socket(rest_server):
    status, body = rest_server.json("GET", "/health")
    assert status == 200
    assert body == {"status": "ok"}


@pytest.mark.endpoint("rest GET /ready")
def test_ready_names_each_check_that_did_not_pass(rest_server):
    """A project's own check may need what a test server lacks, so both are right."""
    status, body = rest_server.json("GET", "/ready")
    if status == 200:
        assert body == {"status": "ready"}
    else:
        assert (status, body.pop("status")) == (503, "not ready"), body
        assert body.pop("failed") and body == {}


@pytest.mark.endpoint("rest POST /things")
def test_creating_a_thing_returns_it_and_a_bad_body_is_422(rest_server):
    status, body = rest_server.json("POST", "/things", {"name": "n", "value": 3})
    assert (status, body) == (200, {"name": "n", "value": 3})

    status, body = rest_server.json("POST", "/things", {"name": "n"})
    assert (status, body) == (200, {"name": "n", "value": 0})

    status, body = rest_server.json("POST", "/things", {"value": "x"})
    assert status == 422, body
