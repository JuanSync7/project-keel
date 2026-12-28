"""
title: Integration — the shipped transports at their edges
kind: tests
layer: backend
summary: Tests what the MCP and REST servers do when a client goes away, a number is one JSON cannot hold, a tool prints, or the port is taken. It proves keel's own transport code, so it stays in the template (docs/adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md).
@covers mcp/protocol.py
@covers api/rest_fastapi/serve.py
"""

import io
import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "mcp"))
sys.path.insert(0, str(_ROOT / "scripts"))

import protocol as p  # noqa: E402
from exit_codes import ExitCode  # noqa: E402
from scripts.child_env import build_child_env  # noqa: E402

import optional_deps  # noqa: E402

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
