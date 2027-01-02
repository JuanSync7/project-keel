"""
title: Serve the REST API
kind: script
layer: backend
summary: `make run-api`: serves the REST API with uvicorn. Memory is capped, and the first SIGTERM or Ctrl-C lets open requests finish within config/project.json `transports.serve.shutdown_grace_seconds` before it exits 0.

scripts/resource_limits.py shutdown_owner takes a signal until uvicorn does, and again
when uvicorn raises it after its stop, so the process does not die by it. Under `--reload`,
or with several workers (`WEB_CONCURRENCY`), uvicorn's supervisor owns the signals and the
stop line is not written. A refused
setting, `transports.rest` and project_api.py `required_settings` included, is CONFIG before
anything starts, or USAGE for a conflict hunk. A start uvicorn gives up, a port in use included, is
FAILED.
"""

import argparse
import importlib
import os
import runpy
import sys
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
        config_loader.ready_seconds(_ROOT)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the REST server's settings are refused",
            "; ".join(exc.lines),
            "correct each config/project.json transports.rest key the line names",
        )
    try:
        # fastapi is the app's own import: under --reload only the child would
        # miss it, and the supervisor would wait on a dead child.
        import fastapi  # noqa: F401
        import uvicorn
    except ImportError as exc:
        # Absent is the module itself missing; the module present with one of
        # its own dependencies gone is a broken install, and "not installed"
        # would send the operator to reinstall what is there.
        if optional_import.absent_module(exc, ("fastapi", "uvicorn")) is None:
            return report(
                ExitCode.FAILED,
                "the REST server's packages are installed but failed to import",
                "%s: %s (raised at %s)"
                % (type(exc).__name__, exc, optional_import.failure_site(exc, _ROOT)),
                "repair that installation (api/rest_fastapi/requirements.txt lists "
                "what it needs)",
            )
        return report(
            ExitCode.BACKEND_ABSENT,
            "%s is not installed" % exc.name,
            sys.executable,
            "run `make setup`, or install the REST transport's requirements (api/rest_fastapi/requirements.txt)",
        )
    sys.stderr.write(resource_limits.cap_memory(memory_cap) + "\n")
    app = "api.rest_fastapi.app:app"
    options = {"host": args.host, "port": args.port, "timeout_graceful_shutdown": grace}
    server = uvicorn.Server(uvicorn.Config(app, **options))
    # uvicorn reads WEB_CONCURRENCY; only its own supervisor starts the workers.
    supervised = args.reload or server.config.workers > 1

    def stop(_signum):
        server.should_exit = True  # it sees this from its first moment on

    with (
        project_imports(_ROOT),
        resource_limits.shutdown_owner("REST server", stop) as owner,
    ):
        if (Path(_HERE) / "project_api.py").is_file():
            # Through the app, which uvicorn then finds loaded: a second import of
            # the project's file would run its top level twice.
            own = None
            try:
                with owner.idle():  # a stop signal ends this import at once
                    own = importlib.import_module("api.rest_fastapi.app").own
            except resource_limits.ShutdownRequested:
                return ExitCode.OK
            except Exception:
                if not args.reload:
                    raise
                # The reloader's child says it again, and waits for the repair.
            faults = [_faults(each) for each in getattr(own, "required_settings", ())]
            if any(faults):
                return report(
                    ExitCode.CONFIG,
                    "the project's settings are refused",
                    "; ".join(filter(None, faults)),
                    "correct each one the line names, then run again "
                    "(api/rest_fastapi/project_api.py required_settings)",
                )
        if owner.signum is not None:
            return ExitCode.OK  # the project does not start for a stop
        try:
            if supervised:
                uvicorn.run(app, app_dir=_ROOT, reload=args.reload, **options)
            else:
                server.run()
            failed = not (supervised or server.started)
        except SystemExit:  # noqa: DROP001 -- the report below says FAILED
            failed = True  # by a status the exit-code list does not hold
        if failed:
            return report(
                ExitCode.FAILED,
                "the REST server could not start",
                "%s:%d" % (args.host, args.port),
                "read the error above: a startup that failed names what it needs, and "
                "a port in use needs another --port, which `make run-api` reads from "
                "config/project.json transports.rest.port",
            )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
