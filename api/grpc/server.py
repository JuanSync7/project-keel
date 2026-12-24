"""
title: gRPC API
layer: backend
public_api: no
summary: Thin gRPC transport over the backend domain. `serve` listens without TLS on config/project.json `transports.grpc.host` (loopback as shipped) and `transports.grpc.port` with `transports.grpc.workers` threads, read through scripts/config_loader.py, unless the caller names others; a configured value out of its bound is config_loader.WrongValue before any server exists. Before it listens it caps its address space at `transports.serve.memory_cap_mb` (scripts/resource_limits.py cap_memory), and its shutdown owner is scripts/resource_limits.py shutdown_owner: the first SIGTERM or SIGINT stops the server with `transports.serve.shutdown_grace_seconds` for the calls in flight, and serve returns. `main` is the entry: exit 0 once the server has stopped, or CONFIG through scripts/exit_codes.py report, naming the key, for a setting refused before it listens; serve itself raises the ConfigError. A manifest hunk is USAGE (2); other loader refusals are CONFIG (14).
"""

from __future__ import annotations

import sys
from concurrent import futures
from pathlib import Path

import grpc

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO / "src"))
# The repository root, so the config loader imports as `scripts.config_loader`.
sys.path.insert(1, str(_REPO))
# scripts/ itself, so the exit helper imports by its one bare name.
sys.path.insert(2, str(_REPO / "scripts"))
# Generated from proto/thing.proto via `make gen`.
import thing_pb2  # noqa: E402
import thing_pb2_grpc  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from scripts import config_loader, resource_limits  # noqa: E402

from backend import do_thing  # noqa: E402

_HOST = ("transports", "grpc", "host")
_PORT = ("transports", "grpc", "port")
_WORKERS = ("transports", "grpc", "workers")


class ThingService(thing_pb2_grpc.ThingServiceServicer):
    def CreateThing(self, request, context):
        thing = do_thing(request.name, request.value)  # delegate to domain
        return thing_pb2.Thing(name=thing.name, value=thing.value)


def configured(root: str | None = None) -> dict:
    """{path: value} of the transport's keys in *root*'s config (this checkout
    when None); config_loader.WrongValue for a value out of its bound."""
    loaded = config_loader.read(str(_REPO) if root is None else root)
    return config_loader.resolve(
        loaded, config_loader.rows(_HOST, _PORT, _WORKERS), config_loader.CONFIG_FILE
    )


def serve(
    port: int | None = None,
    workers: int | None = None,
    root: str | None = None,
    host: str | None = None,
) -> None:
    """Serve ThingService until the server terminates or a stop signal ends
    it; *host*, *port* and *workers* default to the configured values."""
    values = configured(root)
    memory_cap, grace = resource_limits.serve_limits(root)
    host = values[_HOST] if host is None else host
    # An IPv6 address holds colons, so it is bracketed before the port.
    address = f"[{host}]" if ":" in host else host
    port = values[_PORT] if port is None else port
    workers = values[_WORKERS] if workers is None else workers
    print(resource_limits.cap_memory(memory_cap), file=sys.stderr)
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=workers))
    thing_pb2_grpc.add_ThingServiceServicer_to_server(ThingService(), server)
    server.add_insecure_port(f"{address}:{port}")
    server.start()
    print(f"gRPC serving on {address}:{port}")
    # server.stop does not block: it refuses new calls, ends the ones still
    # running after the grace, and then wait_for_termination returns.
    with resource_limits.shutdown_owner(
        "gRPC server", stop=lambda _signum: server.stop(grace)
    ):
        server.wait_for_termination()


def main(root: str | None = None) -> ExitCode:
    """Serve with *root*'s settings (this checkout when None) until a stop
    signal ends the server; USAGE for a manifest hunk, CONFIG for another refused setting, before it listens."""
    try:
        serve(root=root)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the gRPC server's settings are refused",
            "; ".join(exc.lines),
            "set each key the line names inside its bound",
        )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
