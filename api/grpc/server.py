"""
title: gRPC API
layer: backend
public_api: no
summary: Starts the gRPC server, a thin layer over the backend. The host, port, worker count and most calls held at once come from config/project.json `transports.grpc`. It listens without TLS and, as shipped, on this machine only.

Memory is capped before it listens. The first SIGTERM or SIGINT gives the calls in
flight `transports.serve.shutdown_grace_seconds`, and the process then exits 0. A
setting refused before it listens is CONFIG, or USAGE for a conflict hunk.

It admits `transports.grpc.maximum_concurrent_rpcs` RPCs at once, raised to the
worker count when unset. A set limit below the workers is refused before a server
exists.
An address it cannot bind, a port another server holds included, is FAILED.
"""

from __future__ import annotations

import runpy
import sys
from concurrent import futures
from pathlib import Path

import grpc

_REPO = Path(__file__).resolve().parents[2]
_imports = runpy.run_path(str(Path(_REPO) / "scripts" / "import_paths.py"))
project_imports = _imports["project_imports"]
with project_imports(str(_REPO)):
    import thing_pb2
    import thing_pb2_grpc
    from exit_codes import ExitCode, finish, report
    from scripts import config_loader, resource_limits

    from backend import do_thing

_HOST = ("transports", "grpc", "host")
_PORT = ("transports", "grpc", "port")
_WORKERS = ("transports", "grpc", "workers")
_MAXIMUM_CONCURRENT_RPCS = ("transports", "grpc", "maximum_concurrent_rpcs")


class AddressRefused(RuntimeError):
    """The configured address cannot be bound: taken, or not this machine's."""


class ThingService(thing_pb2_grpc.ThingServiceServicer):
    def CreateThing(self, request, context):
        thing = do_thing(request.name, request.value)  # delegate to domain
        return thing_pb2.Thing(name=thing.name, value=thing.value)


def configured(root: str | None = None) -> tuple[dict, bool]:
    """({path: value} of the transport's keys in *root*'s config (this checkout
    when None), whether the file sets the admission limit);
    config_loader.WrongValue for a value out of its bound."""
    loaded = config_loader.read(str(_REPO) if root is None else root)
    values = config_loader.resolve(
        loaded,
        config_loader.rows(_HOST, _PORT, _WORKERS, _MAXIMUM_CONCURRENT_RPCS),
        config_loader.CONFIG_FILE,
    )
    # resolve has refused any parent on this path that is not an object.
    block = loaded.get("transports", {}).get("grpc", {})
    return values, _MAXIMUM_CONCURRENT_RPCS[-1] in block


def serve(
    port: int | None = None,
    workers: int | None = None,
    root: str | None = None,
    host: str | None = None,
) -> None:
    """Serve ThingService until the server terminates or a stop signal ends
    it; *host*, *port* and *workers* default to the configured values.
    An admission limit the file does not set is raised to the effective worker
    count; a set one below that count is refused before serving."""
    values, limit_set = configured(root)
    memory_cap, grace = resource_limits.serve_limits(root)
    host = values[_HOST] if host is None else host
    # An IPv6 address holds colons, so it is bracketed before the port.
    address = f"[{host}]" if ":" in host else host
    port = values[_PORT] if port is None else port
    workers = values[_WORKERS] if workers is None else workers
    limit = values[_MAXIMUM_CONCURRENT_RPCS]
    if not limit_set:
        limit = max(limit, workers)
    if limit < workers:
        raise config_loader.WrongValue(
            config_loader.CONFIG_FILE,
            [
                "transports.grpc.maximum_concurrent_rpcs must be >= "
                "transports.grpc.workers (%s); increase the limit or reduce workers"
                % workers
            ],
        )
    print(resource_limits.cap_memory(memory_cap), file=sys.stderr)
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=workers),
        maximum_concurrent_rpcs=limit,
        # gRPC shares a port by default: a second server would start without an
        # error and take part of the first one's calls.
        options=(("grpc.so_reuseport", 0),),
    )
    thing_pb2_grpc.add_ThingServiceServicer_to_server(ThingService(), server)
    try:
        server.add_insecure_port(f"{address}:{port}")
    except RuntimeError as exc:  # what grpc raises for any address it cannot bind
        raise AddressRefused(f"{address}:{port}: {exc}") from exc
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
    signal ends the server; USAGE for a manifest hunk, CONFIG for another
    refused setting, FAILED for an address it cannot bind."""
    try:
        serve(root=root)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the gRPC server's settings are refused",
            "; ".join(exc.lines),
            "set each key the line names inside its bound",
        )
    except AddressRefused as exc:
        return report(
            ExitCode.FAILED,
            "the gRPC server cannot listen",
            str(exc),
            "stop the program that holds the port, or change config/project.json "
            "transports.grpc",
        )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
