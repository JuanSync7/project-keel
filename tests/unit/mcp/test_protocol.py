"""
title: Unit — MCP protocol boundary (malformed input is an error, not a crash)
kind: tests
layer: backend
summary: handle_message took `msg.get(...)` and `params.get("name")` on faith, so one malformed JSON-RPC line ended the session: a non-object message raised AttributeError, and a `name` that was a JSON array or object raised TypeError (unhashable) out of call_tool. serve_stdio wraps only json.loads, so either killed the loop for every subsequent request from that client. A transport must reject what it cannot parse with the error code JSON-RPC defines for it (-32600 invalid request, -32602 invalid params) and keep serving — validate at the boundary you own, and never let a caller's bad input take the server down. With a shutdown owner, serve_stdio ends on SIGTERM: at once while it waits for a line, after the response while it handles one. Stdin is read as bytes: a line that is not UTF-8, and one past config/project.json `transports.mcp.max_request_bytes`, never held whole, is -32700 and the loop goes on; a tool result JSON cannot hold is a tool error; ping gets an empty result.
"""

import datetime
import io
import json
import os
import signal
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "mcp"))

import protocol as p  # noqa: E402

pytestmark = pytest.mark.unit

_INVALID_REQUEST = -32600
_INVALID_PARAMS = -32602


@pytest.fixture()
def server():
    return p.ToolServer(name="probe", tools=[])


def _wire(*lines):
    """*lines* as a client writes them to the server's stdin: bytes."""
    return io.BytesIO(
        b"".join((x if isinstance(x, bytes) else x.encode()) + b"\n" for x in lines)
    )


def _replies(server, stdin, **limits):
    out = io.StringIO()
    p.serve_stdio(server, stdin=stdin, stdout=out, **limits)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def _call(name, arguments=None):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    }


# --- a message that is not a JSON-RPC object ---------------------------------


@pytest.mark.parametrize(
    "msg", [5, [1, 2], "hi", None, True], ids=["int", "list", "str", "null", "bool"]
)
def test_non_object_message_is_an_invalid_request_not_an_exception(server, msg):
    """Reproduced before the fix: AttributeError: 'int' object has no attribute
    'get'. Any JSON value is a legal line on the wire; only an object is a legal
    JSON-RPC request, and saying so is the transport's job."""
    response = p.handle_message(server, msg)
    assert response is not None, "a malformed request must be answered, not ignored"
    assert response["error"]["code"] == _INVALID_REQUEST, response
    assert response["id"] is None, "an unparseable request has no id to echo"


# --- a name the tool registry cannot look up ---------------------------------


@pytest.mark.parametrize(
    "name", [["x"], {"a": 1}, 5, True], ids=["list", "dict", "int", "bool"]
)
def test_unhashable_or_non_string_tool_name_is_invalid_params(server, name):
    """Reproduced before the fix: TypeError: unhashable type: 'list', raised out
    of handle_message and through serve_stdio, ending the session."""
    response = p.handle_message(server, _call(name))
    assert response["error"]["code"] == _INVALID_PARAMS, response


def test_params_that_are_not_an_object_are_invalid_params(server):
    """`msg.get("params") or {}` kept a list as a list, so the very next
    `.get` raised."""
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1, 2]}
    assert p.handle_message(server, msg)["error"]["code"] == _INVALID_PARAMS


def test_a_missing_name_is_still_a_tool_result_not_a_protocol_error(server):
    """The one shape that always behaved: an ABSENT name is a well-formed request
    for a tool that does not exist, which is a tool-level isError, not -32602.
    Kept so the fix does not over-reach into working behaviour."""
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {}}
    result = p.handle_message(server, msg)["result"]
    assert result["isError"] is True
    assert "unknown tool" in result["content"][0]["text"]


# --- the loop must survive it ------------------------------------------------


def test_serve_stdio_keeps_serving_after_a_malformed_line(server):
    """The consequence that made this a blocker rather than a wart: one bad line
    from any client silently ended the session for every request after it."""
    lines = [
        json.dumps(5),  # not an object
        json.dumps(_call(["x"])),  # unhashable name
        "{not json at all",  # unparseable
        json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/list"}),  # valid
    ]
    out = io.StringIO()
    p.serve_stdio(server, stdin=_wire(*lines), stdout=out)

    replies = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    assert replies[-1]["id"] == 9, (
        "the valid request after the malformed ones was never answered: %s" % replies
    )
    assert "tools" in replies[-1]["result"]


def test_an_unparseable_line_is_answered_with_a_parse_error(server):
    """JSON-RPC 2.0 answers a line that is not JSON with -32700 and a null id;
    dropping it leaves the client waiting on a reply that never comes."""
    out = io.StringIO()
    p.serve_stdio(server, stdin=_wire("{not json at all"), stdout=out)

    replies = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    assert len(replies) == 1, replies
    assert replies[0]["id"] is None, replies
    assert replies[0]["error"]["code"] == -32700, replies


def test_valid_traffic_is_unchanged(server):
    """Regression guard: the boundary check must not alter well-formed calls."""
    init = p.handle_message(
        server, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    )
    assert init["result"]["serverInfo"]["name"] == "probe"
    assert p.handle_message(server, {"jsonrpc": "2.0", "method": "note"}) is None
    unknown = p.handle_message(server, {"jsonrpc": "2.0", "id": 2, "method": "nope"})
    assert unknown["error"]["code"] == -32601


# --- a stop signal ends the loop between requests ----------------------------


class _SignallingStdin:
    """Lines to serve, with SIGTERM sent to this process at the read whose
    index is *signal_at*, standing in for a read the signal interrupts."""

    def __init__(self, lines, signal_at):
        self._lines = list(lines)
        self._signal_at = signal_at
        self.reads = 0

    def readline(self, _size=-1):
        self.reads += 1
        if self.reads == self._signal_at:
            os.kill(os.getpid(), signal.SIGTERM)
        return self._lines.pop(0).encode() + b"\n" if self._lines else b""


def _list_request(msg_id):
    return json.dumps({"jsonrpc": "2.0", "id": msg_id, "method": "tools/list"})


def test_sigterm_while_waiting_for_a_line_ends_the_loop_at_once(server, capsys):
    stdin = _SignallingStdin([_list_request(1), _list_request(2)], signal_at=2)
    out = io.StringIO()
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        p.serve_stdio(server, stdin=stdin, stdout=out, owner=owner)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [reply["id"] for reply in replies] == [1]
    assert stdin.reads == 2
    assert "MCP server probe: stopping on SIGTERM" in capsys.readouterr().err


def test_sigterm_during_a_request_ends_the_loop_after_its_response(capsys):
    def stop_mid_call(_arguments):
        os.kill(os.getpid(), signal.SIGTERM)
        return "done"

    tool = p.Tool("slow", "signals mid-call", {"type": "object"}, stop_mid_call)
    busy = p.ToolServer(name="probe", tools=(tool,))
    stdin = _SignallingStdin([json.dumps(_call("slow")), _list_request(2)], 0)
    out = io.StringIO()
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        p.serve_stdio(busy, stdin=stdin, stdout=out, owner=owner)
    (reply,) = [json.loads(line) for line in out.getvalue().splitlines()]
    assert reply["result"]["content"][0]["text"] == "done"
    assert stdin.reads == 1, "the request after the stop was read"


def test_end_of_stdin_ends_the_loop(server):
    out = io.StringIO()
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        p.serve_stdio(server, stdin=_wire(_list_request(1)), stdout=out, owner=owner)
    assert json.loads(out.getvalue())["id"] == 1


def test_run_stdio_server_caps_memory_then_serves_under_an_owner(
    server, monkeypatch, tmp_path, capsys
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(
            {
                "transports": {
                    "serve": {"memory_cap_mb": 256},
                    "mcp": {"max_request_bytes": 77},
                }
            }
        ),
        encoding="utf-8",
    )
    caps = []
    served = []
    monkeypatch.setattr(
        p.resource_limits,
        "cap_memory",
        lambda mb: caps.append(mb) or "memory cap: seen",
    )
    monkeypatch.setattr(
        p,
        "serve_stdio",
        lambda srv, owner=None, max_bytes=None: served.append(
            (srv, owner.name, max_bytes)
        ),
    )
    p.run_stdio_server(server, root=str(tmp_path))
    assert caps == [256]
    assert served == [(server, "MCP server probe", 77)]
    assert "memory cap: seen" in capsys.readouterr().err


@pytest.mark.parametrize("extra", [0, 1])
def test_protocol_json_depth_boundary(server, extra):
    from scripts import config_loader

    depth = config_loader.JSON_MAX_DEPTH + extra
    text = (
        '{"jsonrpc":"2.0","id":9,"method":"tools/list","pad":'
        + "[" * (depth - 1)
        + "0"
        + "]" * (depth - 1)
        + "}"
    )
    out = io.StringIO()
    p.serve_stdio(server, stdin=_wire(text, _list_request(10)), stdout=out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    if extra:
        assert replies[0] == {
            "jsonrpc": "2.0",
            "id": None,
            "error": {
                "code": -32700,
                "message": "parse error: JSON nesting exceeds keel's limit",
            },
        }
    else:
        assert replies[0]["id"] == 9
        assert "tools" in replies[0]["result"]
    assert replies[1]["id"] == 10


# --- what else a client or a tool can put on the wire --------------------------


def test_a_line_that_is_not_utf_8_is_a_parse_error_and_the_loop_goes_on(server):
    """Reproduced before the fix with stdin decoding strictly: the
    UnicodeDecodeError left readline, outside the parse guard."""
    first, second = _replies(server, _wire(b'{"id": "\xff"}', _list_request(2)))
    assert (first["id"], first["error"]["code"]) == (None, -32700)
    assert second["id"] == 2


def test_stdin_defaults_to_the_process_s_bytes_not_its_decoder(server, monkeypatch):
    strict = io.TextIOWrapper(_wire(b"\xff", _list_request(2)), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", strict)
    first, second = _replies(server, None)
    assert first["error"]["code"] == -32700
    assert second["id"] == 2


def _probe(result):
    tool = p.Tool("probe", "returns it", {"type": "object"}, lambda _args: result)
    return p.ToolServer(name="probe", tools=(tool,))


def test_a_result_holding_a_date_is_answered_with_its_text():
    """The text block already wrote a date as its text; structuredContent held
    the date itself, and writing the response ended the server."""
    probe = _probe({"day": datetime.date(2026, 1, 2)})
    first, second = _replies(probe, _wire(json.dumps(_call("probe")), _list_request(2)))
    assert first["result"]["isError"] is False
    assert first["result"]["structuredContent"] == {"day": "2026-01-02"}
    assert json.loads(first["result"]["content"][0]["text"]) == {"day": "2026-01-02"}
    assert second["id"] == 2


def _circular():
    loop = []
    loop.append(loop)
    return loop


@pytest.mark.parametrize(
    "result",
    [{("a", 1): 1}, {"n": float("nan")}, _circular()],
    ids=["tuple-key", "nan", "circular"],
)
def test_a_result_json_cannot_hold_is_a_tool_error_and_the_loop_goes_on(result):
    first, second = _replies(
        _probe(result), _wire(json.dumps(_call("probe")), _list_request(2))
    )
    assert first["result"]["isError"] is True
    text = first["result"]["content"][0]["text"]
    assert "probe ran" in text and "JSON" in text
    assert second["id"] == 2


def test_ping_is_answered_with_an_empty_result(server):
    ping = {"jsonrpc": "2.0", "id": 7, "method": "ping"}
    assert p.handle_message(server, ping) == {"jsonrpc": "2.0", "id": 7, "result": {}}


class _EndlessLine:
    """A client that sends *total* bytes with no newline, then one request. It
    counts the most bytes any one read asked for."""

    def __init__(self, total, then):
        self._left = total
        self._then = [then.encode() + b"\n"]
        self.largest = 0

    def readline(self, size=-1):
        assert size > 0, "a read with no bound"
        self.largest = max(self.largest, size)
        if self._left > 0:
            sent = min(size, self._left)
            self._left -= sent
            return b"x" * (sent - 1) + (b"x" if self._left else b"\n")
        return self._then.pop() if self._then else b""


def test_a_line_past_the_limit_is_refused_unread_and_the_loop_goes_on(server):
    stdin = _EndlessLine(total=10_000_000, then=_list_request(2))
    first, second = _replies(server, stdin, max_bytes=1000)
    assert (first["id"], first["error"]["code"]) == (None, -32700)
    assert "transports.mcp.max_request_bytes" in first["error"]["message"]
    assert second["id"] == 2
    assert stdin.largest <= 65536


@pytest.mark.parametrize("over", [0, 1])
def test_the_limit_counts_a_line_s_bytes_without_its_newline(server, over):
    line = _list_request(1)
    (reply,) = _replies(server, _wire(line), max_bytes=len(line) - over)
    assert ("error" in reply) is bool(over)


def test_sigterm_during_a_line_past_the_limit_ends_the_loop_at_once(server):
    class _Stopping(_EndlessLine):
        reads = 0

        def readline(self, size=-1):
            self.reads += 1
            if self.reads == 3:
                os.kill(os.getpid(), signal.SIGTERM)
            return super().readline(size)

    stdin = _Stopping(total=10_000_000, then=_list_request(2))
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        assert _replies(server, stdin, max_bytes=10, owner=owner) == []
    assert stdin.reads == 3


@pytest.mark.parametrize("value", [0, "1", None, True])
def test_a_request_limit_out_of_bound_is_refused_before_serving(
    server, tmp_path, monkeypatch, value
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": {"mcp": {"max_request_bytes": value}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(p.resource_limits, "cap_memory", lambda mb: "")
    monkeypatch.setattr(p, "serve_stdio", lambda *a, **k: pytest.fail("it served"))
    with pytest.raises(
        p.config_loader.WrongValue, match=r"transports\.mcp\.max_request_bytes"
    ):
        p.run_stdio_server(server, root=str(tmp_path))
