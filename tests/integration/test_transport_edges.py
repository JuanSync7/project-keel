"""
title: Integration — the shipped transports at their edges
kind: tests
layer: backend
summary: Tests what the MCP and REST servers do when a client goes away, a number is one JSON cannot hold, a tool prints, a body is too long, or the port is taken. It proves keel's own transport code, so it stays in the template (docs/adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md).
@covers mcp/protocol.py
@covers api/rest_fastapi/app.py
@covers api/rest_fastapi/serve.py
"""

import http.client
import io
import json
import runpy
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "mcp"))
sys.path.insert(0, str(_ROOT / "scripts"))

import protocol as p  # noqa: E402
from agents.wiki_navigator import answer  # noqa: E402
from exit_codes import ExitCode  # noqa: E402
from scripts import config_loader, resource_limits  # noqa: E402
from scripts.child_env import build_child_env  # noqa: E402

import optional_deps  # noqa: E402
from live_server import live_server  # noqa: E402
from script_copy import copy_with_imports  # noqa: E402

pytestmark = pytest.mark.integration

_SERVE = _ROOT / "api" / "rest_fastapi" / "serve.py"


def _call(name):
    params = {"name": name}
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}


# --- a client that is gone ----------------------------------------------------


def test_a_client_gone_before_its_answer_ends_the_session_quietly():
    """The client's end of the pipe closes while a request is in flight: that is
    the end of the session, as a closed stdin is, never a traceback or the
    interpreter's own failed flush at exit."""
    child = subprocess.Popen(
        [sys.executable, str(_ROOT / "mcp" / "action_server.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=build_child_env(),
    )
    child.stdout.close()
    child.stdin.write(json.dumps(_call("none")).encode() + b"\n")
    child.stdin.close()
    err = child.stderr.read().decode()
    child.stderr.close()
    assert child.wait(timeout=30) == 0, err
    assert "Traceback" not in err and "BrokenPipe" not in err, err


# --- what is not JSON is never answered in kind --------------------------------


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999"])
@pytest.mark.parametrize("where", ["id", "argument"])
def test_a_number_json_cannot_hold_is_a_parse_error(number, where):
    """Python reads and writes NaN and Infinity, and JSON has neither: an id
    echoed as `NaN` was a line no other client can parse."""
    seen = []
    tool = p.Tool("t", "records", {"type": "object"}, seen.append)
    line = '{"jsonrpc":"2.0","id":%s,"method":"tools/call","params":%s}' % (
        (number, '{"name":"t"}')
        if where == "id"
        else ("1", '{"name":"t","arguments":{"x":%s}}' % number)
    )
    out = io.StringIO()
    p.serve_stdio(p.ToolServer("probe", (tool,)), io.BytesIO(line.encode()), out)
    (reply,) = [json.loads(text) for text in out.getvalue().splitlines()]
    assert (reply["id"], reply["error"]["code"]) == (None, -32700)
    assert seen == []


# --- a tool an extending project adds -------------------------------------------


def test_what_a_handler_prints_never_reaches_the_wire(capsys):
    """stdout is the wire: a handler's print was a line the client could not
    parse, between it and the answer it waits for."""
    tool = p.Tool(
        "t", "prints", {"type": "object"}, lambda _a: sys.stdout.write("debug\n")
    )
    line = io.BytesIO(json.dumps(_call("t")).encode())
    p.serve_stdio(p.ToolServer("probe", (tool,)), stdin=line)
    out, err = capsys.readouterr()
    assert [json.loads(line)["id"] for line in out.splitlines()] == [1]
    assert err == "debug\n"


def test_two_tools_of_one_name_are_refused_at_registration():
    """tools/list showed both and tools/call ran the last."""
    tools = tuple(
        p.Tool("t", text, {"type": "object"}, lambda _a, text=text: text)
        for text in ("first", "second")
    )
    with pytest.raises(p.InvalidSchema, match="two tools are named t"):
        p.ToolServer("probe", tools)


# --- an address the REST server cannot have ------------------------------------


@pytest.mark.parametrize("reload", [False, True])
def test_a_port_in_use_is_a_failure_naming_the_address(reload):
    """uvicorn ends the process itself, and without --reload with 3, no status
    of the exit-code list. The real one, on a port this test holds."""
    optional_deps.importorskip("uvicorn", extra="transport")
    with socket.create_server(("127.0.0.1", 0)) as held:
        address = "127.0.0.1:%d" % held.getsockname()[1]
        argv = [sys.executable, str(_SERVE), "--port", address.split(":")[1]]
        done = subprocess.run(
            argv + (["--reload"] if reload else []),
            capture_output=True,
            text=True,
            env=build_child_env(),
            timeout=60,
        )
    assert done.returncode == ExitCode.FAILED, done.stderr
    assert address in done.stderr.splitlines()[-1]


@pytest.mark.parametrize("port", ["-1", "65536", "99999"])
def test_a_port_no_socket_has_is_refused_as_usage(port):
    """The bind took it modulo 65536 and served on a port nobody named."""
    done = subprocess.run(
        [sys.executable, str(_SERVE), "--port=" + port],
        capture_output=True,
        text=True,
        env=build_child_env(),
        timeout=60,
    )
    assert done.returncode == ExitCode.USAGE, done.stderr
    assert port + " is not from 0 to 65535" in done.stderr


# --- a question of any length ---------------------------------------------------


def test_a_question_reaches_the_retrieval_child_off_its_command_line(
    tmp_path, monkeypatch
):
    """An argument is limited to 128 KiB on Linux, so a long question failed with
    "Argument list too long", and any question showed in the process list."""
    seen = []

    def run_tool(argv, **kwargs):
        seen.append(argv)
        return resource_limits.run_tool(argv, **kwargs)

    monkeypatch.setattr("agents.gated_edits.run_tool", run_tool)
    (tmp_path / "config").mkdir()
    (tmp_path / config_loader.CONFIG_FILE).write_text("{}", encoding="utf-8")
    (tmp_path / "n.md").write_text("---\nvisibility: public\n---\n# N\n", "utf-8")
    node = {"node_id": "n", "path": "n.md", "title": "Naïve", "visibility": "public"}
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / "corpus.json").write_text(
        json.dumps({"schema_version": 1, "leave_out": [], "nodes": [node]}), "utf-8"
    )
    for pad in ("", "zq " * 100_000):
        got = answer(pad + "--help naïve", root=str(tmp_path))
        assert [c.node_id for c in got.citations] == ["n"]
    assert not [part for argv in seen for part in argv if "naïve" in part]


# --- a request body past transports.rest.max_request_bytes ---------------------

_LIMIT = config_loader.max_request_bytes(str(_ROOT))
_POST = b"POST /things HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
_ORIGIN = b"Origin: http://localhost:4321\r\n"
_HEALTH = b"GET /health HTTP/1.1\r\nHost: x\r\n\r\n"


@pytest.fixture(scope="module")
def rest():
    """The shipped app under a real uvicorn, with the shipped limit."""
    optional_deps.importorskip("uvicorn", extra="transport")
    with live_server(_ROOT, _SERVE.parent) as server:
        yield server


def _thing(size):
    """A valid /things body of exactly *size* bytes."""
    frame = b'{"name": "%s"}'
    return frame % (b"a" * (size - len(frame) + 2))


def _chunked(body, step=65536):
    parts = (body[at : at + step] for at in range(0, len(body), step))
    return b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in parts) + b"0\r\n\r\n"


def _length(size):
    return b"Content-Length: %d\r\n\r\n" % size


_CHUNKS = b"Transfer-Encoding: chunked\r\n\r\n"


def _answer(server, sends, pause=0.0):
    """(status, headers, body) of the answer to *sends*, each sent in turn."""
    with socket.create_connection(("127.0.0.1", server.port), timeout=30) as conn:
        for part in sends:
            conn.sendall(part)
            time.sleep(pause)
        reply = http.client.HTTPResponse(conn)
        reply.begin()
        return reply.status, reply.headers, json.loads(reply.read())


@pytest.mark.parametrize("chunked", [False, True])
@pytest.mark.parametrize("over", [0, 1, 3_000_000])
def test_a_body_past_the_limit_is_413_and_the_connection_goes_on(rest, over, chunked):
    """A direct server read a body of any size into memory. The next request is
    already on the connection, as a pipelining client sends it."""
    body = _thing(_LIMIT + over)
    framed = _CHUNKS + _chunked(body) if chunked else _length(len(body)) + body
    with socket.create_connection(("127.0.0.1", rest.port), timeout=30) as conn:
        conn.sendall(_POST + _ORIGIN + framed + _HEALTH)
        text = b""
        while b'{"status":"ok"}' not in text:
            piece = conn.recv(65536)
            assert piece, text[-300:]
            text += piece
    assert text.startswith(b"HTTP/1.1 %d " % (413 if over else 200)), text[:200]
    assert (b'{"detail":"the request body is over %d bytes"}' % _LIMIT in text) == bool(
        over
    )
    assert b"access-control-allow-origin: http://localhost:4321" in text


def test_a_length_past_the_limit_is_refused_before_any_body(rest):
    status, headers, body = _answer(rest, [_POST + _length(_LIMIT + 1)])
    assert (status, headers["content-type"]) == (413, "application/json")
    assert list(body) == ["detail"]


def test_a_slow_body_inside_the_limit_is_served(rest):
    body = _thing(60)
    slow = [_POST + _length(60)] + [body[at : at + 10] for at in range(0, 60, 10)]
    assert _answer(rest, slow, pause=0.05)[0] == 200


def test_the_nginx_edge_allows_what_the_server_does():
    conf = (_ROOT / "api" / "edge_nginx" / "nginx.conf").read_text(encoding="utf-8")
    assert "client_max_body_size %d;" % _LIMIT in conf


@pytest.fixture
def limited(monkeypatch):
    """The shipped middleware at 10 bytes over routes a project might add."""
    optional_deps.importorskip("fastapi", extra="transport")
    optional_deps.importorskip("httpx", extra="dev")
    import fastapi
    from fastapi.testclient import TestClient
    from starlette.requests import ClientDisconnect

    monkeypatch.setitem(sys.modules, "_keel_rest_schemas", None)
    monkeypatch.delitem(sys.modules, "_keel_rest_schemas")
    shipped = runpy.run_path(str(_SERVE.with_name("app.py")))
    app = fastapi.FastAPI()
    app.add_middleware(shipped["body_limit"], limit=10)
    app.state.read = []

    @app.post("/count")
    async def count(request: fastapi.Request):
        async for piece in request.stream():
            app.state.read.append(len(piece))
        return sum(app.state.read)

    @app.post("/swallow")
    async def swallow(request: fastapi.Request):
        try:
            return len(await request.body())
        except (fastapi.HTTPException, ClientDisconnect):  # noqa: DROP001 -- the handler under test is one that drops it
            return "swallowed"

    @app.post("/wrap")
    async def wrap(request: fastapi.Request):
        try:
            return len(await request.body())
        except fastapi.HTTPException as exc:
            raise RuntimeError("wrapped") from exc

    @app.get("/stream")
    def stream():
        pieces = (b"x" * 8 for _ in range(4))
        return fastapi.responses.StreamingResponse(pieces)

    @app.websocket("/ws")
    async def ws(socket: fastapi.WebSocket):
        await socket.accept()
        await socket.send_text(str(len(await socket.receive_text())))

    return TestClient(app)


@pytest.mark.parametrize("route", ["/count", "/swallow", "/wrap", "/nowhere"])
def test_every_route_answers_413_once_however_it_reads(limited, route):
    """A handler that catches the refusal, or raises its own error for it,
    still answers 413; an unread body with no length is not counted."""
    exact, chunks = [b"x" * 5] * 2, iter([b"x" * 5] * 2)
    for body in (exact[0] * 2, chunks):
        limited.app.state.read.clear()
        answer = limited.post(route, content=body)
        assert (answer.status_code, answer.text) in [(200, "10"), (404, answer.text)]
    refused = {"detail": "the request body is over 10 bytes"}
    limited.app.state.read.clear()
    answer = limited.post(route, content=b"x" * 11)
    assert (answer.status_code, answer.json()) == (413, refused)
    assert limited.app.state.read == [], "it was read before it was refused"
    answer = limited.post(route, content=iter([b"x" * 5] * 3))
    if route != "/nowhere":
        assert (answer.status_code, answer.json()) == (413, refused)
    assert sum(limited.app.state.read) <= 10


@pytest.mark.parametrize("claimed", ["3", "-1", "+3", "many", ""])
def test_a_length_that_is_not_the_bodys_does_not_lift_the_limit(limited, claimed):
    """A server in front may pass one on; the bytes are counted all the same."""
    headers = {"content-length": claimed}
    answer = limited.post("/count", content=b"x" * 11, headers=headers)
    assert answer.status_code == 413


def test_an_answer_and_a_websocket_are_not_request_bodies(limited):
    assert limited.get("/stream").content == b"x" * 32
    with limited.websocket_connect("/ws") as ws:
        ws.send_text("y" * 40)
        assert ws.receive_text() == "40"


@pytest.mark.parametrize(
    ("value", "reload"),
    [("0", False), ("-1", True), ("true", False), ("null", True), ('"1m"', False)],
)
def test_a_refused_body_limit_is_config_before_the_server_starts(
    tmp_path, value, reload
):
    optional_deps.importorskip("uvicorn", extra="transport")
    # serve.py loads the second by path, which the helper does not follow.
    copy_with_imports(
        tmp_path, _ROOT, ["api/rest_fastapi/serve.py", "scripts/import_paths.py"]
    )
    # Without it `backend` is whichever checkout this environment installed.
    (tmp_path / "src").symlink_to(_ROOT / "src")
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / config_loader.CONFIG_FILE).write_text(
        '{"name": "x", "transports": {"rest": {"max_request_bytes": %s}}}' % value,
        encoding="utf-8",
    )
    done = subprocess.run(
        [sys.executable, str(tmp_path / "api/rest_fastapi/serve.py"), "--port=0"]
        + (["--reload"] if reload else []),
        capture_output=True,
        text=True,
        env=build_child_env(),
        timeout=60,
    )
    assert done.returncode == ExitCode.CONFIG, done.stderr
    assert "transports.rest.max_request_bytes" in done.stderr
