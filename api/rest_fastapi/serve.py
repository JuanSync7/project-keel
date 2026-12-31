"""
title: Serve the REST API
kind: script
layer: backend
summary: `make run-api`: serves the REST API with uvicorn. Memory is capped, and the first SIGTERM or Ctrl-C lets open requests finish within config/project.json `transports.serve.shutdown_grace_seconds` before it exits 0.

scripts/resource_limits.py shutdown_owner takes the signal and tells uvicorn, which serves
in a daemon thread, so a route still blocked after the grace is left behind. A second
signal ends the process at once. Under `--reload`
uvicorn's supervisor owns the signals and the stop line is not written. A refused
setting, `transports.rest` and project_api.py `required_settings` included, is CONFIG before
anything starts, or USAGE for a conflict hunk. A start uvicorn gives up, a port in use included, is
FAILED.
"""

import argparse
import importlib
import os
import runpy
import sys
import threading
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
_ROOT = os.path.dirname(os.path.dirname(_HERE))
# The repository root, so the shared limits import as `scripts.resource_limits`,
# and the scripts directory, so the exit helper imports as `exit_codes`, as
# export_openapi.py imports it.
_imports = runpy.run_path(str(Path(_ROOT) / "scripts" / "import_paths.py"))
project_imports = _imports["project_imports"]
with project_imports(str(_ROOT)):
    import optional_import
    from exit_codes import ExitCode, finish, report
    from scripts import config_loader, resource_limits

    from backend.shared import IdentityUnreadable, project_identity
    from backend.util import SettingsError, read_settings

_LIMITS = "config/project.json transports.serve"
# What the event loop has to end what is left once the server has stopped.
_SETTLE_SECONDS = 2
_APP = "api.rest_fastapi.app:app"


def port_number(text):
    """A port a socket can have: a bind takes a larger one modulo 65536."""
    if not 0 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError("%s is not from 0 to 65535" % text)
    return int(text)


def _faults(settings):
    """What stops *settings* from being read, or None."""
    try:
        read_settings(settings)
    except SettingsError as exc:
        return str(exc)
    return None


def _serve(server, owner):
    """Run the uvicorn *server* until it has stopped, and say whether it had started.

    In a daemon thread, because the threads of plain `def` routes take that from the
    thread that starts them. Python waits at its exit for any other thread, so one
    blocked route held the process past the grace, until it was killed."""
    serve, over, ended = server.serve, threading.Event(), []

    async def noted(sockets=None):
        try:
            await serve(sockets)
            ended.append(server.started or owner.signum is not None)
        finally:
            over.set()

    def run():
        try:
            server.run()
        finally:
            over.set()

    server.serve = noted  # which run() calls
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    over.wait()
    # The event loop now waits for each task that outlived its cancel, without a limit.
    thread.join(_SETTLE_SECONDS)
    return ended == [True]


def main(argv=None):
    """Serve api.rest_fastapi.app:app from the root on --host/--port."""
    parser = argparse.ArgumentParser(description="Serve the REST API under uvicorn.")
    parser.add_argument("--host", default="127.0.0.1", help="the address to bind")
    parser.add_argument("--port", type=port_number, required=True, help="the TCP port")
    parser.add_argument(
        "--reload", action="store_true", help="restart on a source change (development)"
    )
    args = parser.parse_args(argv)
    try:
        memory_cap, grace = resource_limits.serve_limits()
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the REST server's limits are refused",
            "; ".join(exc.lines),
            "set %s inside its bound" % _LIMITS,
        )
    try:
        # The reload supervisor imports the app in a child, beyond this entry's
        # exit helper; preflight the same domain reader before starting it.
        project_identity(_ROOT)
    except IdentityUnreadable as exc:
        return report(
            ExitCode.CONFIG,
            "the REST server's identity is refused",
            str(exc),
            "repair config/project.json, then run again",
        )
    try:
        config_loader.cors_origins(_ROOT)
        config_loader.max_request_bytes(_ROOT)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the REST server's settings are refused",
            "; ".join(exc.lines),
            "correct each config/project.json transports.rest key the line names",
        )
    try:
        import uvicorn
    except ImportError as exc:
        # Absent is the module `uvicorn` itself missing; uvicorn present with one
        # of its own dependencies gone is a broken install, and "not installed"
        # would send the operator to reinstall what is there.
        if optional_import.absent_module(exc, ("uvicorn",)) is None:
            return report(
                ExitCode.FAILED,
                "uvicorn is installed but failed to import",
                "%s: %s (raised at %s)"
                % (type(exc).__name__, exc, optional_import.failure_site(exc, _ROOT)),
                "repair that installation (api/rest_fastapi/requirements.txt lists "
                "what it needs)",
            )
        return report(
            ExitCode.BACKEND_ABSENT,
            "uvicorn is not installed",
            sys.executable,
            "install the REST transport's requirements (api/rest_fastapi/requirements.txt)",
        )
    sys.stderr.write(resource_limits.cap_memory(memory_cap) + "\n")
    server, importing = None, False

    def stop(signum):
        if server is not None:
            server.should_exit = True
        elif importing:
            raise resource_limits.ShutdownRequested(signum)

    with (
        project_imports(_ROOT),
        resource_limits.shutdown_owner("REST server", stop) as owner,
    ):
        if (Path(_HERE) / "project_api.py").is_file():
            # Through the app, which uvicorn then finds loaded: a second import of
            # the project's file would run its top level twice.
            own = None
            try:
                importing = True  # a stop signal ends this import at once
                own = importlib.import_module("api.rest_fastapi.app").own
            except resource_limits.ShutdownRequested:
                return ExitCode.OK
            except Exception:
                if not args.reload:
                    raise
                # The reloader's child says it again, and waits for the repair.
            finally:
                importing = False
            faults = [_faults(each) for each in getattr(own, "required_settings", ())]
            if any(faults):
                return report(
                    ExitCode.CONFIG,
                    "the project's settings are refused",
                    "; ".join(filter(None, faults)),
                    "correct each one the line names, then run again "
                    "(api/rest_fastapi/project_api.py required_settings)",
                )
        options = {
            "host": args.host,
            "port": args.port,
            "timeout_graceful_shutdown": grace,
        }
        server = (
            None if args.reload else uvicorn.Server(uvicorn.Config(_APP, **options))
        )
        if owner.signum is not None:
            return ExitCode.OK  # it came before the server could be told
        try:
            if server is None:
                # Its supervisor needs the main thread, and serves in a child.
                uvicorn.run(_APP, app_dir=_ROOT, reload=True, **options)
            started = server is None or _serve(server, owner)
        except SystemExit:  # noqa: DROP001 -- the report below says FAILED
            started = False
        if not started:
            # uvicorn's own way out of a start that failed is a status the exit-code
            # list does not hold, or none; an error of the app's is printed above.
            return report(
                ExitCode.FAILED,
                "the REST server could not start",
                "%s:%d" % (args.host, args.port),
                "read the error above: a startup that failed names what it needs, and "
                "a port in use needs another --port",
            )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
