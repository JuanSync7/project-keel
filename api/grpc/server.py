"""
title: gRPC API
layer: backend
public_api: no
summary: Thin gRPC transport over the backend domain. `serve` listens without TLS on config/project.json `transports.grpc.host` (loopback as shipped) and `transports.grpc.port` with `transports.grpc.workers` threads, admitting `transports.grpc.maximum_concurrent_rpcs` RPCs (unset, raised to the workers), read through scripts/config_loader.py, unless the caller names others; a configured value out of its bound or a set limit below the workers is config_loader.WrongValue before any server exists. Before it listens it caps its address space at `transports.serve.memory_cap_mb` (scripts/resource_limits.py cap_memory), and its shutdown owner is scripts/resource_limits.py shutdown_owner: the first SIGTERM or SIGINT stops the server with `transports.serve.shutdown_grace_seconds` for the calls in flight, and serve returns. `main` is the entry: exit 0 once the server has stopped, or CONFIG through scripts/exit_codes.py report, naming the key, for a setting refused before it listens; serve itself raises the ConfigError. A manifest hunk is USAGE (2); other loader refusals are CONFIG (14).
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
    )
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
