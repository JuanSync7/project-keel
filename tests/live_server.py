"""
title: Live-server harness — the REST app as a real process on a loopback socket, and an MCP server over its real stdio
summary: Starts the REST app as a real server process on a free local port, waits until it answers, and always stops it afterwards. End-to-end tests use it to send real HTTP requests; it can also list the app's routes and talk to an MCP server.

Every setting comes from config/project.json `e2e`; only the port comes from the OS. The
server's log goes to an unnamed temporary file, so nothing is written into the tree.

A `finally` does not run on SIGTERM or SIGHUP, so while the server lives those signals
stop the group first and are then raised again. If the test runner dies outright, the
child notices on a pipe whose only write end the runner holds.

A stdlib-only launcher starts uvicorn, so that module search and import state match
`python -m uvicorn`. Only one function names a web framework: the route walker of an
app's `kind`.
"""

import ipaddress
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager, nullcontext

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_SCRIPTS = os.path.join(_ROOT, "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import config_loader
import git_tree
from scripts.child_env import build_child_env
from scripts.resource_limits import ChildSession

__all__ = [
    "APP_KINDS",
    "SECONDS_TEXT",
    "LiveServerError",
    "free_port",
    "live_server",
    "app_routes",
    "is_seconds",
    "load_apps_config",
    "load_e2e_config",
    "load_mcp_config",
    "load_server_config",
    "loopback_opener",
    "mcp_exchange",
    "rest_dir",
    "server_env",
]

_MANIFEST = os.path.join("config", "project.json")
_BLOCK = "e2e"
_SERVER = "server"
_APPS = "apps"
_REST = "rest"
# The server keys and the type each must hold. A bool is an int to isinstance,
# so numbers are checked with is_seconds, which refuses it.
_SERVER_STRINGS = ("app", "host", "probe_path")
_SERVER_NUMBERS = (
    "probe_interval_s",
    "ready_timeout_s",
    "request_timeout_s",
    "stop_timeout_s",
)
# How many lines of the server's log an error carries: enough for a traceback's
# cause, short enough to read in a pytest report.
_LOG_TAIL_LINES = 40
_OK = 200
_JSON = "application/json"
# How the child `app_routes` starts receives a boolean on its command line.
_FLAG = {False: "no", True: "yes"}


class LiveServerError(Exception):
    """The server could not be configured, started or made ready."""


# What is_seconds accepts, for a refusal.
SECONDS_TEXT = "a positive number of seconds, at most %d" % config_loader.MOST_SECONDS


def is_seconds(value):
    """True for a number of seconds every wait a test makes on it takes."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 < value <= config_loader.MOST_SECONDS
    )


def _configured(root, *keys):
    """([the value of each of *keys*], the manifest) of *root*'s config."""
    try:
        manifest = config_loader.read(str(root))
        got = config_loader.resolve(
            manifest, config_loader.rows(*keys), _MANIFEST, environ={}
        )
    except config_loader.ConfigError as exc:
        raise LiveServerError("; ".join(exc.lines)) from exc
    return [got[key] for key in keys], manifest


def load_e2e_config(root):
    """config/project.json's `e2e` block, refused by name when absent."""
    (block,), manifest = _configured(root, (_BLOCK,))
    if not isinstance(block, dict):
        raise LiveServerError("%s has no `%s` object" % (_MANIFEST, _BLOCK))
    return block, manifest


def load_server_config(root):
    """`e2e.server` with every key checked; an error names the dotted key."""
    block, _manifest = load_e2e_config(root)
    server = block.get(_SERVER)
    where = "%s.%s" % (_BLOCK, _SERVER)
    if not isinstance(server, dict):
        raise LiveServerError("%s: `%s` must be an object" % (_MANIFEST, where))
    for key in _SERVER_STRINGS:
        if not isinstance(server.get(key), str) or not server[key]:
            raise LiveServerError(
                "%s: `%s.%s` must be a non-empty string" % (_MANIFEST, where, key)
            )
    for key in _SERVER_NUMBERS:
        if not is_seconds(server.get(key)):
            raise LiveServerError(
                "%s: `%s.%s` must be %s" % (_MANIFEST, where, key, SECONDS_TEXT)
            )
    try:
        loopback = ipaddress.ip_address(server["host"]).is_loopback
    except ValueError:  # noqa: DROP001 -- not loopback raises LiveServerError below
        loopback = False
    if not loopback:
        raise LiveServerError(
            "%s: `%s.host` is %r, not a loopback IP address -- a scenario server "
            "must not listen beyond this host" % (_MANIFEST, where, server["host"])
        )
    if not server["probe_path"].startswith("/"):
        raise LiveServerError(
            "%s: `%s.probe_path` must start with /" % (_MANIFEST, where)
        )
    return dict(server)


# The keys of one `e2e.apps` entry; `kind` names the deriver (APP_KINDS).
_APP_KEYS = ("app", "dir", "factory", "kind")
_APP_IMPORT = re.compile(r"^[A-Za-z_][\w.]*:[A-Za-z_][\w.]*$")


def load_apps_config(root):
    """`e2e.apps`: {name: {"dir", "app", "factory", "kind"}} with every entry
    checked; an error names the dotted key. An app is a name, the directory its
    module is imported from (relative to *root*), the `module:attribute` that
    names it, whether that attribute is a factory the gate calls to get the app,
    and the `kind` of deriver that reads its routes (one of APP_KINDS)."""
    (apps,), _manifest = _configured(root, (_BLOCK, _APPS))
    where = "%s.%s" % (_BLOCK, _APPS)
    for name, entry in apps.items():
        key = "%s.%s" % (where, name)
        if not name or any(c.isspace() for c in name):
            raise LiveServerError(
                "%s: `%s` is an app name with no whitespace and not empty, as the "
                "first word of its endpoint ids" % (_MANIFEST, key)
            )
        if not isinstance(entry, dict):
            raise LiveServerError("%s: `%s` must be an object" % (_MANIFEST, key))
        for extra in sorted(set(entry) - set(_APP_KEYS)):
            raise LiveServerError(
                "%s: `%s.%s` is not a key of an app (%s)"
                % (_MANIFEST, key, extra, ", ".join(_APP_KEYS))
            )
        directory = entry.get("dir")
        if (
            not isinstance(directory, str)
            or not directory
            or os.path.isabs(directory)
            or ".." in directory.split("/")
        ):
            raise LiveServerError(
                "%s: `%s.dir` must be a relative path below the project root, "
                "with no `..`" % (_MANIFEST, key)
            )
        try:
            git_tree.confined_path(str(root), directory)
        except git_tree.PathEscape:
            raise LiveServerError(
                "%s: `%s.dir` must be a relative path below the project root, "
                "with no `..`; %r resolves outside the project root"
                % (_MANIFEST, key, directory)
            ) from None
        if not isinstance(entry.get("app"), str) or not _APP_IMPORT.match(entry["app"]):
            raise LiveServerError(
                "%s: `%s.app` must be `module:attribute`" % (_MANIFEST, key)
            )
        if not isinstance(entry.get("factory"), bool):
            raise LiveServerError(
                "%s: `%s.factory` must be a boolean" % (_MANIFEST, key)
            )
        if entry.get("kind") not in APP_KINDS:
            raise LiveServerError(
                "%s: `%s.kind` must be one of %s, not %r"
                % (_MANIFEST, key, ", ".join(APP_KINDS), entry.get("kind"))
            )
    return {name: dict(entry) for name, entry in apps.items()}


def load_mcp_config(root):
    """(`e2e.list_timeout_s`, `e2e.mcp_env`) checked; an error names the key."""
    block, _manifest = load_e2e_config(root)
    timeout = block.get("list_timeout_s")
    if not is_seconds(timeout):
        raise LiveServerError(
            "%s: `%s.list_timeout_s` must be %s" % (_MANIFEST, _BLOCK, SECONDS_TEXT)
        )
    env = block.get("mcp_env")
    if not isinstance(env, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in env.items()
    ):
        raise LiveServerError(
            "%s: `%s.mcp_env` must map names to strings" % (_MANIFEST, _BLOCK)
        )
    return timeout, dict(env)


def server_env(root):
    """The variables a REST server under test starts with: `e2e.server.env`, and
    for each name in `e2e.server.secret_env` a random value, new at each call, so
    no secret's value is ever committed."""
    keys = [(_BLOCK, _SERVER, key) for key in ("env", "secret_env")]
    (plain, hidden), _manifest = _configured(root, *keys)
    return {**plain, **{name: secrets.token_urlsafe(32) for name in hidden}}


def rest_dir(root):
    """The REST transport's directory, from `transports.available.rest`."""
    (available,), _manifest = _configured(root, ("transports", "available"))
    path = available.get(_REST)
    if not isinstance(path, str) or not path:
        raise LiveServerError(
            "%s: `transports.available.%s` names no directory" % (_MANIFEST, _REST)
        )
    return os.path.join(root, path)


def _served(root, rest_dir_path, app):
    """(*app* named from *root*, the directory it is imported from, what follows that
    on sys.path), all as serve.py has them, so an import made late in a startup or a
    handler finds what it finds there: src/app, not the transport's app.py."""
    root, rest = str(root), str(rest_dir_path)
    folder = os.path.relpath(rest, root)
    if folder == os.curdir or folder.startswith(os.pardir):
        return app, rest, []
    name = ".".join(folder.split(os.sep)) + "." + app
    return name, root, [os.path.join(root, "scripts"), os.path.join(root, "src"), rest]


def loopback_opener():
    """A urllib opener with no proxy, so a proxy variable in the environment
    cannot reroute a loopback request."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _family(host):
    return socket.AF_INET6 if ":" in host else socket.AF_INET


def _url_host(host):
    return "[%s]" % host if ":" in host else host


def free_port(host):
    """A port the OS reports free on *host* now. Another process can take it
    before the server binds; the server then exits and the harness reports
    its log rather than hanging."""
    with socket.socket(_family(host), socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def _log_tail(log):
    log.flush()
    log.seek(0)
    lines = log.read().decode("utf-8", "replace").splitlines()
    return "\n".join(lines[-_LOG_TAIL_LINES:])


def _session(proc, grace):
    """The repo's holder of *proc*'s session: it reads the exit without
    reaping, so the leader's id stays taken while its group is signalled."""
    session = ChildSession(grace)
    session.proc = proc
    return session


def _stop_group(proc, stop_timeout_s):
    """SIGTERM the session of *proc*, SIGKILL what still runs of it after
    *stop_timeout_s* (a grandchild, the leader gone or not), then reap the
    leader. Nothing is signalled once the leader has been reaped."""
    session = _session(proc, stop_timeout_s)
    try:
        session.end()
    finally:
        session.release()


# Signals whose default action ends the runner without unwinding its stack, so
# the harness's `finally` never runs and the server, in its own session, is
# orphaned: a CI cancel, `timeout` and a batch scheduler's time limit send
# SIGTERM, a closed terminal SIGHUP. SIGINT already unwinds (KeyboardInterrupt);
# SIGKILL cannot be caught at all.
_UNWINDLESS = tuple(
    getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)
)


# Stdin source avoids importing this harness in the server. These modules are already
# present under `python -m`; the watcher imports signal only after EOF, when
# the server must end, so app imports see the normal module search and cache.
_SERVER_LAUNCHER = """
import _thread, os, runpy, sys
fd, count = int(sys.argv.pop(1)), int(sys.argv.pop(1))
beside = [sys.argv.pop(1) for _ in range(count)]
os.set_inheritable(fd, False)
def watch_parent():
    try:
        os.read(fd, 1)
    finally:
        os.close(fd)
        import signal
        os.killpg(os.getpgrp(), signal.SIGKILL)
_thread.start_new_thread(watch_parent, ())
sys.path[:1] = [os.getcwd(), *beside]
runpy._run_module_as_main("uvicorn")
"""


class _Terminated(KeyboardInterrupt):
    """A signal in _UNWINDLESS landed while the server was in use. A
    KeyboardInterrupt, so a pytest run holding the server in a wide fixture ends
    and tears it down rather than failing one test and running the next."""


@contextmanager
def _termination_deferred():
    """While inside, a signal in _UNWINDLESS is recorded and, once the block has
    ended, re-raised under the handler it replaced, so the runner still ends the
    way it would have. Yields a context manager: only inside that one does the
    first signal also raise _Terminated, to end a wait or a scenario. The handler
    never touches the process: it may have interrupted a wait or poll that holds
    Popen's lock, which a second wait on the same stack never gets. Python lets
    only the main thread install a handler; elsewhere this guard adds nothing."""
    if threading.current_thread() is not threading.main_thread():
        yield nullcontext
        return
    previous, received, armed = {}, [], False

    def record(signum, _frame):
        nonlocal armed
        received.append(signum)
        if armed:
            armed = False  # raise once: what follows is the way out
            raise _Terminated(signum)

    @contextmanager
    def interruptible():
        nonlocal armed
        armed = True
        try:
            if received:
                raise _Terminated(received[0])
            yield
        finally:
            armed = False

    try:
        for sig in _UNWINDLESS:
            if signal.getsignal(sig) == signal.SIG_IGN:
                continue  # nohup's SIGHUP: a run that ignores it carries on
            old = signal.signal(sig, record)
            # None: a handler installed outside Python, which cannot be put back
            # from here; the default action is the closest to it.
            previous[sig] = signal.SIG_DFL if old is None else old
        yield interruptible
    finally:
        for sig, old in previous.items():
            signal.signal(sig, old)
        for signum in received:
            os.kill(os.getpid(), signum)


class _Handle:
    """What a scenario holds: the base URL, the pid, a request method and `env`,
    the `server_env` the server started with, so a caller can send its token."""

    def __init__(self, base_url, pid, port, request_timeout_s, env):
        self.base_url = base_url
        self.env = env
        self.pid = pid
        self.port = port
        self.timeout = request_timeout_s
        self._opener = loopback_opener()

    def request(self, method, path, body=None, headers=None):
        """(status, headers, body bytes); an HTTP error status is returned,
        not raised. A dict or list *body* is sent as JSON."""
        data, headers = None, dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = _JSON
        req = urllib.request.Request(
            self.base_url + path, data=data, headers=headers, method=method
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, dict(exc.headers), exc.read()

    def json(self, method, path, body=None, headers=None):
        """(status, decoded JSON body)."""
        status, _headers, raw = self.request(method, path, body, headers)
        return status, json.loads(raw.decode("utf-8"))


def _wait_ready(proc, log, probe_url, config, ready_timeout_s, interruptible):
    """Return once *probe_url* answers 200. Only the probe and the pause are
    interruptible. The exit is read without reaping: the stop that follows
    signals the leader's group."""
    session = _session(proc, 0)
    opener = loopback_opener()
    deadline = time.monotonic() + ready_timeout_s
    while True:
        code = session.exit_status()
        if code is not None:
            raise LiveServerError(
                "the server exited with code %s before %s answered; its log:\n%s"
                % (code, probe_url, _log_tail(log))
            )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise LiveServerError(
                "the server did not answer 200 at %s within %ss "
                "(config/project.json `e2e.server.ready_timeout_s`); its log:\n%s"
                % (probe_url, ready_timeout_s, _log_tail(log))
            )
        with interruptible():
            try:
                with opener.open(probe_url, timeout=remaining) as resp:
                    if resp.status == _OK:
                        return
            except urllib.error.HTTPError as exc:
                exc.close()  # answering, not ready: keep polling until the deadline
            except OSError:  # noqa: DROP001 -- not listening yet: keep polling until the deadline
                pass
            time.sleep(min(config["probe_interval_s"], max(remaining, 0)))


@contextmanager
def live_server(
    root, rest_dir_path, probe_path=None, ready_timeout_s=None, app=None, on_start=None
):
    """Serve the REST app from *rest_dir_path* as a real process and yield a
    handle once its probe answers 200. The overrides exist for the harness's
    own RED proofs; a scenario takes every value from `e2e.server`.
    *on_start*, when given, receives {"pid", "port"} as soon as the process
    exists, so a caller can check the process is gone after a failed start."""
    config = load_server_config(root)
    probe_path = config["probe_path"] if probe_path is None else probe_path
    ready_timeout_s = (
        config["ready_timeout_s"] if ready_timeout_s is None else ready_timeout_s
    )
    app_dir, beside = str(rest_dir_path), []
    if app is None:
        app, app_dir, beside = _served(root, rest_dir_path, config["app"])
    env = server_env(root)
    host = config["host"]
    port = free_port(host)
    base_url = "http://%s:%d" % (_url_host(host), port)
    cmd = [
        sys.executable,
        "-",
        app,
        "--app-dir",
        app_dir,
        "--host",
        host,
        "--port",
        str(port),
    ]
    # Only this process holds the write end. Every server receives just its
    # own read end, so a second server cannot keep an orphaned first one alive.
    with tempfile.TemporaryFile() as launcher, tempfile.TemporaryFile() as log:
        # Python 3.14 imports linecache for -c, but neither a module nor
        # stdin source does; stdin preserves the app's initial import cache.
        launcher.write(_SERVER_LAUNCHER.encode("utf-8"))
        launcher.seek(0)
        parent_read, parent_write = os.pipe()
        try:
            with _termination_deferred() as interruptible:
                proc = None
                try:
                    try:
                        proc = subprocess.Popen(
                            cmd[:2]
                            + [str(parent_read), str(len(beside)), *beside]
                            + cmd[2:],
                            cwd=str(root),
                            env=build_child_env(root=str(root), extra=env),
                            stdin=launcher,
                            stdout=log,
                            stderr=subprocess.STDOUT,
                            start_new_session=True,
                            close_fds=True,
                            pass_fds=(parent_read,),
                        )
                    finally:
                        os.close(parent_read)
                    if on_start is not None:
                        on_start({"pid": proc.pid, "port": port})
                    _wait_ready(
                        proc,
                        log,
                        base_url + probe_path,
                        config,
                        ready_timeout_s,
                        interruptible,
                    )
                    with interruptible():
                        yield _Handle(
                            base_url, proc.pid, port, config["request_timeout_s"], env
                        )
                finally:
                    if proc is not None:
                        _stop_group(proc, config["stop_timeout_s"])
        finally:
            os.close(parent_write)


def _load_app(rest_dir_path, app):
    """The object *app* (`module:attribute`) names, imported with
    *rest_dir_path* first on sys.path, as uvicorn's `--app-dir` does."""
    import importlib.util

    module_name, _, attribute = app.partition(":")
    if not module_name or not attribute:
        raise LiveServerError("app %r is not `module:attribute`" % app)
    sys.path.insert(0, str(rest_dir_path))
    # find_spec does not execute the named module, but imports its parents:
    # validate each parent before looking up a child that could import it.
    parts = module_name.split(".")
    for length in range(1, len(parts) + 1):
        name = ".".join(parts[:length])
        spec = importlib.util.find_spec(name)
        if spec is None:
            raise ModuleNotFoundError("No module named %r" % name)
        _require_under(spec, rest_dir_path, name)
    target = importlib.import_module(module_name)
    for part in attribute.split("."):
        target = getattr(target, part)
    return target


def _require_under(spec, directory, name):
    """Refuse a module spec that does not lie under *directory*: one named like a
    module the process imported before (`json`, a package of the framework)
    resolves to that module, not the app's file, and the walk would judge the
    wrong thing."""
    base = os.path.realpath(str(directory))
    # Of a namespace package, the part searched first: a module found in another
    # part is refused when its own spec comes here.
    found = (
        [spec.origin]
        if spec.origin
        else list(spec.submodule_search_locations or [])[:1]
    )
    if found and all(
        os.path.realpath(path) == base
        or os.path.realpath(path).startswith(base.rstrip(os.sep) + os.sep)
        for path in found
    ):
        return
    raise LiveServerError(
        "the module %r the app names resolved to %s, which is not under %s: "
        "use a module inside that directory; if its name clashes with a module "
        "already imported, rename the app's module"
        % (name, found[0] if found else "no file", directory)
    )


def _where(endpoint):
    """`file:line` of *endpoint*'s source, or None for an object without code."""
    code = getattr(endpoint, "__code__", None)
    if code is None:
        return None
    return "%s:%d" % (os.path.relpath(code.co_filename), code.co_firstlineno)


# What a route the framework adds to serve the API's own documentation is:
# FastAPI registers each as a Starlette route whose endpoint is a closure made
# inside its own `FastAPI.setup`. The app's `docs_url` and `openapi_url` are
# not evidence of that: `FastAPI(openapi_url=None)` serves none of them and
# keeps a default `docs_url`, so a project route at that path would pass.
_FRAMEWORK_MODULE = "fastapi.applications"
_FRAMEWORK_QUALNAME = "FastAPI.setup.<locals>."


def _is_framework_docs(endpoint):
    return getattr(endpoint, "__module__", None) == _FRAMEWORK_MODULE and str(
        getattr(endpoint, "__qualname__", "")
    ).startswith(_FRAMEWORK_QUALNAME)


def _walk_fastapi_openapi(app_dir_path, app, *, factory=False, document=False):
    """The one place that names a web framework: {"routes": [...]} (and, with
    *document*, {"document": the app's OpenAPI document}): every route the app
    serves, as the installed FastAPI flattens its included routers, with the
    effective `include_in_schema` of each and whether the framework itself added
    it for the API's documentation. With *factory* the app is what calling the
    named attribute returns. Runs in the child `app_routes` starts, as the
    walker of the `fastapi-openapi` kind."""
    from fastapi import routing
    from fastapi.testclient import TestClient

    served = _load_app(app_dir_path, app)
    if factory:
        served = served()
    # The client's context enters ASGI lifespan, as uvicorn does for scenarios;
    # both inventories must see startup registrations before shutdown runs.
    with TestClient(served):
        # FastAPI that resolves included routers lazily keeps them as one entry in
        # app.routes and exposes iter_route_contexts to flatten them; an older one
        # copies each route into app.routes, which is flat already.
        flatten = getattr(routing, "iter_route_contexts", None)
        leaves = list(flatten(served.routes)) if flatten else list(served.routes)
        routes = []
        for leaf in leaves:
            original = getattr(leaf, "original_route", leaf)
            kind = type(original)
            in_schema = getattr(leaf, "include_in_schema", None)
            routes.append(
                {
                    "type": "%s.%s" % (kind.__module__, kind.__qualname__),
                    "api": isinstance(original, routing.APIRoute),
                    "methods": sorted(getattr(original, "methods", None) or [])
                    if isinstance(original, routing.APIRoute)
                    else [],
                    "path": getattr(leaf, "path_format", None)
                    or getattr(leaf, "path", None),
                    "in_schema": in_schema if isinstance(in_schema, bool) else None,
                    "framework_docs": _is_framework_docs(
                        getattr(leaf, "endpoint", None)
                    ),
                    "where": _where(getattr(leaf, "endpoint", None)),
                }
            )
        record = {"routes": routes}
        if document:
            record["document"] = served.openapi()
    return record


# The route walkers by `e2e.apps.<app>.kind`, a closed vocabulary: the REST
# transport keeps its own route export behind `e2e.openapi_exporter` the same
# way, so a second web framework is one more walker here and one more deriver
# in tests/integration/test_e2e_coverage.py, and no other line names it.
_WALKERS = {"fastapi-openapi": _walk_fastapi_openapi}
APP_KINDS = tuple(sorted(_WALKERS))
# The kind of the REST transport's app: api/rest_fastapi serves it.
_REST_KIND = "fastapi-openapi"


def _walk_routes(kind, app_dir_path, app, *, factory=False, document=False):
    """The record of the walker of *kind*; an unknown kind is a LiveServerError
    naming the kinds there are."""
    walker = _WALKERS.get(kind)
    if walker is None:
        raise LiveServerError(
            "no route walker for the app kind %r; the kinds are %s"
            % (kind, ", ".join(APP_KINDS))
        )
    return walker(app_dir_path, app, factory=factory, document=document)


def rest_routes(root, rest_dir_path, timeout_s, app=None):
    """The `_walk_routes` record of the REST app, built in a child process so
    importing the app touches neither this process's modules nor its sys.path.
    *app* defaults to `e2e.server.app`, the object the scenario server loads."""
    app_dir, more = str(rest_dir_path), {"env": server_env(root)}
    if app is None:
        app = load_server_config(root)["app"]
        app, app_dir, more["beside"] = _served(root, rest_dir_path, app)
    return app_routes(root, app_dir, app, timeout_s, kind=_REST_KIND, **more)


def app_routes(
    root,
    app_dir_path,
    app,
    timeout_s,
    *,
    kind,
    factory=False,
    document=False,
    env=None,
    beside=(),
):
    """The `_walk_routes` record of the app `module:attribute` names, imported
    from *app_dir_path*, built in a child process by the walker of *kind*.
    *factory* and *document* are `_walk_routes`'s; *env* is what the child gets more, and
    *beside* what follows *app_dir_path* on its sys.path."""
    try:
        proc = subprocess.run(
            [
                sys.executable,
                os.path.abspath(__file__),
                str(app_dir_path),
                app,
                kind,
                _FLAG[factory],
                _FLAG[document],
                *beside,
            ],
            cwd=str(root),
            env=build_child_env(root=str(root), extra=env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        raise LiveServerError(
            "walking the routes of %s did not finish within %ss (config/project.json "
            "`e2e.list_timeout_s`)" % (app, timeout_s)
        ) from None
    if proc.returncode != 0:
        raise LiveServerError(
            "walking the routes of %s exited with code %d: %s"
            % (app, proc.returncode, proc.stderr.strip())
        )
    try:
        record = json.loads(proc.stdout)
    except ValueError:
        raise LiveServerError(
            "walking the routes of %s printed no JSON: %r" % (app, proc.stdout[:200])
        ) from None
    if not record.get("routes"):
        raise LiveServerError(
            "walking the routes of %s found no route, so nothing can be judged -- "
            "zero items" % app
        )
    return record


def mcp_exchange(root, path, messages, timeout_s, extra_env=None):
    """Send *messages* to the MCP server script at *path* over its stdio, close
    its stdin, and return the decoded reply lines. A reply that is not JSON,
    a non-zero exit, or no exit within *timeout_s* (the group is killed) is a
    LiveServerError naming `e2e.list_timeout_s` for the timeout."""
    payload = "".join(json.dumps(m) + "\n" for m in messages)
    # Files, not pipes: waiting on the exit alone leaves the leader unreaped
    # while its group is killed, and a grandchild cannot hold the read open.
    with (
        tempfile.TemporaryFile() as stdin,
        tempfile.TemporaryFile() as stdout,
        tempfile.TemporaryFile() as stderr,
    ):
        stdin.write(payload.encode("utf-8"))
        stdin.seek(0)
        proc = subprocess.Popen(
            [sys.executable, str(path)],
            cwd=str(root),
            env=build_child_env(root=str(root), extra=extra_env),
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
        )
        session = _session(proc, 0)
        try:
            if session.wait_exit(time.monotonic() + timeout_s) is None:
                raise LiveServerError(
                    "%s did not answer and exit within %ss (config/project.json "
                    "`e2e.list_timeout_s`); it was killed" % (path, timeout_s)
                )
        finally:
            session.kill()
            session.release()
        stdout.seek(0)
        stderr.seek(0)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
    if proc.returncode != 0:
        raise LiveServerError(
            "%s exited with code %s; stderr:\n%s" % (path, proc.returncode, err)
        )
    replies = []
    for number, line in enumerate(out.splitlines(), 1):
        if not line.strip():
            continue
        try:
            replies.append(json.loads(line))
        except ValueError:
            raise LiveServerError(
                "%s wrote a line that is not JSON-RPC (stdout line %d): %r"
                % (path, number, line[:200])
            ) from None
    return replies


if __name__ == "__main__":
    # The child `app_routes` starts: argv is the app directory, the app, its
    # kind, the factory and document flags, and what follows on sys.path. Stdout
    # carries the answer alone: whatever the app prints there goes to stderr.
    sys.path[:0] = sys.argv[6:]
    with os.fdopen(os.dup(1), "w", encoding="utf-8") as answer:
        os.dup2(2, 1)
        json.dump(
            _walk_routes(
                sys.argv[3],
                sys.argv[1],
                sys.argv[2],
                factory=sys.argv[4] == _FLAG[True],
                document=sys.argv[5] == _FLAG[True],
            ),
            answer,
        )
