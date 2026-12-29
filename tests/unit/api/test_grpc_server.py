"""
title: Unit — the gRPC transport's server entry
kind: tests
layer: backend
summary: Tests the start-up of the gRPC server with fake grpc modules, so neither the grpcio package nor a socket is needed. Host, port, workers and limits come from config/project.json, and a refused one ends as CONFIG before anything listens.
"""

import importlib.util
import json
import os
import signal
import sys
import types
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "scripts"))

from exit_codes import ExitCode  # noqa: E402
from scripts import config_loader  # noqa: E402

pytestmark = pytest.mark.unit

_SERVER = _ROOT / "api" / "grpc" / "server.py"


class _FakeServer:
    """What grpc.server returns, recording what the transport asked of it."""

    def __init__(self, executor, maximum_concurrent_rpcs=None, options=()):
        self.workers = executor._max_workers
        self.maximum_concurrent_rpcs = maximum_concurrent_rpcs
        self.options = dict(options)
        self.ports = []
        self.events = []
        self.signal_while_waiting = False

    def add_insecure_port(self, address):
        self.ports.append(address)
        return 1

    def start(self):
        self.events.append("start")

    def wait_for_termination(self, timeout=None):
        self.events.append("wait")
        if self.signal_while_waiting:
            # A real server blocks here until stop; the signal stands in for
            # the operator's SIGTERM arriving while it serves.
            os.kill(os.getpid(), signal.SIGTERM)
        return True

    def stop(self, grace):
        self.events.append(("stop", grace))


def _load_server():
    spec = importlib.util.spec_from_file_location("keel_grpc_server", _SERVER)
    module = importlib.util.module_from_spec(spec)
    # server.py puts src/ first on sys.path at import, and a later in-process
    # `from app import app` would then find the src/app package.
    with pytest.MonkeyPatch.context() as import_patch:
        import_patch.setattr(sys, "path", sys.path.copy())
        spec.loader.exec_module(module)
    return module


@pytest.fixture
def grpc_server(monkeypatch):
    """api/grpc/server.py loaded against fake grpc modules; `.made` lists the
    fake servers it built."""
    made = []

    def server(executor, **kwargs):
        made.append(_FakeServer(executor, **kwargs))
        return made[-1]

    fake_grpc = types.ModuleType("grpc")
    fake_grpc.server = server
    stubs = types.ModuleType("thing_pb2_grpc")
    stubs.ThingServiceServicer = object
    stubs.add_ThingServiceServicer_to_server = lambda servicer, srv: None
    monkeypatch.setitem(sys.modules, "grpc", fake_grpc)
    monkeypatch.setitem(sys.modules, "thing_pb2", types.ModuleType("thing_pb2"))
    monkeypatch.setitem(sys.modules, "thing_pb2_grpc", stubs)
    module = _load_server()
    module.made = made
    module.caps = []
    # The real cap would bound the test process itself.
    monkeypatch.setattr(module.resource_limits, "cap_memory", _record(module.caps))
    return module


def _record(caps):
    def cap_memory(megabytes):
        caps.append(megabytes)
        return "memory cap: recorded"

    return cap_memory


def _project(tmp_path, grpc_block):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": {"grpc": grpc_block}}), encoding="utf-8"
    )
    return str(tmp_path)


def test_loading_the_server_restores_the_import_path(grpc_server, monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    before = sys.path.copy()
    _load_server()
    assert sys.path == before


def test_serve_listens_on_the_configured_port_with_the_configured_workers(
    grpc_server, tmp_path
):
    block = {"port": 50123, "workers": 3, "max_concurrent_calls": 9}
    grpc_server.serve(root=_project(tmp_path, block))
    (server,) = grpc_server.made
    assert server.calls == 9
    assert server.ports == ["127.0.0.1:50123"]
    assert server.workers == 3
    assert server.events[:2] == ["start", "wait"]


@pytest.mark.parametrize(
    "block, expected",
    [
        ({"workers": 3}, 32),
        ({"workers": 40}, 40),
        ({"workers": 2, "maximum_concurrent_rpcs": 2}, 2),
        ({"workers": 3, "maximum_concurrent_rpcs": 7}, 7),
    ],
)
def test_serve_bounds_admitted_rpcs(grpc_server, tmp_path, block, expected):
    grpc_server.serve(root=_project(tmp_path, block))
    (server,) = grpc_server.made
    assert server.maximum_concurrent_rpcs == expected


def test_an_unset_limit_rises_to_the_workers_the_caller_names(grpc_server, tmp_path):
    grpc_server.serve(root=_project(tmp_path, {}), workers=40)
    (server,) = grpc_server.made
    assert (server.workers, server.maximum_concurrent_rpcs) == (40, 40)


@pytest.mark.parametrize("configured_workers, workers", [(4, None), (2, 5)])
def test_limit_below_effective_workers_is_refused(
    grpc_server, tmp_path, configured_workers, workers
):
    root = _project(
        tmp_path, {"workers": configured_workers, "maximum_concurrent_rpcs": 3}
    )
    with pytest.raises(config_loader.WrongValue, match="maximum_concurrent_rpcs"):
        grpc_server.serve(root=root, workers=workers)
    assert grpc_server.made == [] and grpc_server.caps == []


@pytest.mark.parametrize("limit", [0, -1, True, "8", None])
def test_invalid_admission_limit_uses_config_refusal(
    grpc_server, tmp_path, capsys, limit
):
    root = _project(tmp_path, {"maximum_concurrent_rpcs": limit})
    assert grpc_server.main(root=root) is ExitCode.CONFIG
    assert grpc_server.made == [] and grpc_server.caps == []
    assert "transports.grpc.maximum_concurrent_rpcs" in capsys.readouterr().err


def test_an_explicit_limit_below_the_workers_is_refused(grpc_server, tmp_path):
    root = _project(tmp_path, {"workers": 40, "maximum_concurrent_rpcs": 16})
    with pytest.raises(config_loader.WrongValue, match="maximum_concurrent_rpcs"):
        grpc_server.serve(root=root)
    assert grpc_server.made == []


def test_main_reports_admission_limit_below_workers(grpc_server, tmp_path, capsys):
    root = _project(tmp_path, {"workers": 4, "maximum_concurrent_rpcs": 3})
    assert grpc_server.main(root=root) is ExitCode.CONFIG
    assert grpc_server.made == [] and grpc_server.caps == []
    error = capsys.readouterr().err
    assert "transports.grpc.maximum_concurrent_rpcs" in error
    assert "transports.grpc.workers" in error


@pytest.mark.parametrize(
    "host, address",
    [
        ("0.0.0.0", "0.0.0.0:50123"),
        ("things.internal", "things.internal:50123"),
        ("::", "[::]:50123"),
        ("::1", "[::1]:50123"),
    ],
)
def test_serve_listens_on_the_configured_host(grpc_server, tmp_path, host, address):
    grpc_server.serve(root=_project(tmp_path, {"host": host, "port": 50123}))
    (server,) = grpc_server.made
    assert server.ports == [address]


def test_a_host_the_caller_names_wins(grpc_server, tmp_path):
    root = _project(tmp_path, {"host": "0.0.0.0", "port": 50123})
    grpc_server.serve(host="::1", root=root)
    (server,) = grpc_server.made
    assert server.ports == ["[::1]:50123"]


def test_a_port_and_worker_count_the_caller_names_win(grpc_server, tmp_path):
    root = _project(tmp_path, {"port": 50123, "workers": 3})
    grpc_server.serve(port=50999, workers=2, root=root)
    (server,) = grpc_server.made
    assert (server.ports, server.workers) == (["127.0.0.1:50999"], 2)


@pytest.mark.parametrize(
    "block, key",
    [
        ({"host": ""}, "transports.grpc.host"),
        ({"host": None}, "transports.grpc.host"),
        ({"host": "[::1]"}, "transports.grpc.host"),
        ({"host": "127.0.0.1:50051"}, "transports.grpc.host"),
        ({"host": "unix:/tmp/s"}, "transports.grpc.host"),
        ({"host": "a b"}, "transports.grpc.host"),
        ({"port": 0}, "transports.grpc.port"),
        ({"port": 65536}, "transports.grpc.port"),
        ({"port": "50051"}, "transports.grpc.port"),
        ({"workers": 0}, "transports.grpc.workers"),
        ({"max_concurrent_calls": 0}, "transports.grpc.max_concurrent_calls"),
        ({"workers": True}, "transports.grpc.workers"),
    ],
)
def test_a_setting_out_of_bound_is_refused_before_a_server(
    grpc_server, tmp_path, block, key
):
    with pytest.raises(config_loader.WrongValue, match=key.replace(".", r"\.")):
        grpc_server.serve(root=_project(tmp_path, block))
    assert grpc_server.made == []


def test_serve_caps_memory_at_the_configured_size_before_it_listens(
    grpc_server, tmp_path
):
    root = _project(tmp_path, {"port": 50123})
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": {"serve": {"memory_cap_mb": 512}}}),
        encoding="utf-8",
    )
    grpc_server.serve(root=root)
    assert grpc_server.caps == [512]


def test_sigterm_while_serving_stops_the_server_with_the_configured_grace(
    grpc_server, tmp_path, monkeypatch, capsys
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": {"serve": {"shutdown_grace_seconds": 3}}}),
        encoding="utf-8",
    )
    before = signal.getsignal(signal.SIGTERM)
    real_server = grpc_server.grpc.server

    def server(executor, **kwargs):
        made = real_server(executor, **kwargs)
        made.signal_while_waiting = True
        return made

    monkeypatch.setattr(grpc_server.grpc, "server", server)
    grpc_server.serve(root=str(tmp_path))
    (made,) = grpc_server.made
    assert made.events == ["start", "wait", ("stop", 3)]
    assert "gRPC server: stopping on SIGTERM" in capsys.readouterr().err
    assert signal.getsignal(signal.SIGTERM) is before


@pytest.mark.parametrize(
    "block, key",
    [
        ({"serve": {"memory_cap_mb": 0}}, "transports.serve.memory_cap_mb"),
        ({"grpc": {"port": 0}}, "transports.grpc.port"),
    ],
)
def test_main_fails_a_refused_setting_as_config_before_a_server(
    grpc_server, tmp_path, capsys, block, key
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": block}), encoding="utf-8"
    )
    assert grpc_server.main(root=str(tmp_path)) is ExitCode.CONFIG
    assert grpc_server.made == [] and grpc_server.caps == []
    assert key in capsys.readouterr().err


def test_main_is_success_once_the_server_has_stopped(grpc_server, tmp_path):
    assert grpc_server.main(root=_project(tmp_path, {"port": 50123})) is (ExitCode.OK)
    assert grpc_server.made[0].events[:2] == ["start", "wait"]


def test_the_port_is_never_shared_with_a_second_server(grpc_server, tmp_path):
    """gRPC shares a port by default (SO_REUSEPORT): a second server started
    without an error and took part of the first one's calls."""
    grpc_server.serve(root=_project(tmp_path, {"port": 50123}))
    (server,) = grpc_server.made
    assert server.options == {"grpc.so_reuseport": 0}


def test_an_address_that_cannot_be_bound_is_a_named_failure(
    grpc_server, tmp_path, monkeypatch, capsys
):
    def refused(self, address):
        raise RuntimeError("Failed to bind to address %s" % address)

    monkeypatch.setattr(_FakeServer, "add_insecure_port", refused)
    root = _project(tmp_path, {"port": 50123})
    assert grpc_server.main(root=root) is ExitCode.FAILED
    assert "127.0.0.1:50123" in capsys.readouterr().err
    assert grpc_server.made[0].events == []
