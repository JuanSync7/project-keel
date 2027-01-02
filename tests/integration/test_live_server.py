"""
title: Integration — the live-server harness starts a real process, waits on a probe and leaves nothing behind
kind: tests
layer: n/a
summary: Tests the harness that starts the REST app as a real process for end-to-end tests: it waits until the server answers, and always kills the server afterwards, even when the test fails or the runner itself is stopped by a signal.

A server that never becomes ready times out after `e2e.server.ready_timeout_s`, and one
that exits early fails at once with its log. The runner first resets the signal it will
get, because a caller under nohup hands on SIGHUP ignored. A proxy setting must not
reroute a local request. It skips without uvicorn or FastAPI, naming the `transport`
extra.
"""

import contextlib
import json
import os
import runpy
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import git_tree
import pytest
from scripts.child_env import build_child_env

import live_server
import optional_deps
import script_copy

optional_deps.importorskip("uvicorn", extra="transport")
optional_deps.importorskip("fastapi", extra="transport")

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
# An address nothing listens on: TEST-NET-1 (RFC 5737) is never routed.
_UNROUTABLE_PROXY = "http://192.0.2.1:9"


def _rest_dir():
    return live_server.rest_dir(str(_ROOT))


def _assert_gone(pid, host, port):
    """The process group is gone and the port refuses a connection."""
    with pytest.raises(ProcessLookupError):
        os.killpg(pid, 0)
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection((host, port), timeout=1).close()


def _enter_and_fail(raising=None, seen=None, **overrides):
    """Enter the harness and fail inside it: with *raising*, as a scenario
    whose assertion raised; without, because entry should not have yielded."""
    with live_server.live_server(str(_ROOT), _rest_dir(), **overrides) as server:
        if raising is None:
            pytest.fail("a server that never became ready must not be yielded")
        seen["pid"], seen["port"] = server.pid, server.port
        raise raising


def test_the_server_answers_over_the_socket_and_leaves_no_process():
    config = live_server.load_server_config(str(_ROOT))
    before = signal.getsignal(signal.SIGTERM)
    with live_server.live_server(str(_ROOT), _rest_dir()) as server:
        status, _headers, body = server.request("GET", config["probe_path"])
        assert status == 200, body
        pid, port = server.pid, server.port
        os.killpg(pid, 0)  # alive while inside: raises if it is not
        assert signal.getsignal(signal.SIGTERM) is not before  # the guard is on
    _assert_gone(pid, config["host"], port)
    assert signal.getsignal(signal.SIGTERM) is before  # and put back


def test_a_server_that_never_becomes_ready_times_out_and_is_killed():
    config = live_server.load_server_config(str(_ROOT))
    timeout = 2
    seen = {}
    started = time.monotonic()
    with pytest.raises(live_server.LiveServerError) as caught:
        _enter_and_fail(
            probe_path="/__never_ready__",
            ready_timeout_s=timeout,
            on_start=seen.update,
        )
    elapsed = time.monotonic() - started
    message = str(caught.value)
    assert "e2e.server.ready_timeout_s" in message, message
    assert "/__never_ready__" in message, message
    assert elapsed < timeout + config["stop_timeout_s"] + 5, elapsed
    _assert_gone(seen["pid"], config["host"], seen["port"])


def test_a_server_that_exits_early_fails_fast_with_its_log():
    config = live_server.load_server_config(str(_ROOT))
    seen = {}
    started = time.monotonic()
    with pytest.raises(live_server.LiveServerError) as caught:
        _enter_and_fail(app="no_such_module:app", on_start=seen.update)
    elapsed = time.monotonic() - started
    message = str(caught.value)
    assert "exited with code" in message, message
    assert "no_such_module" in message, message  # the log tail carries the cause
    assert elapsed < config["ready_timeout_s"], elapsed
    _assert_gone(seen["pid"], config["host"], seen["port"])


def test_a_failing_scenario_still_kills_the_server():
    config = live_server.load_server_config(str(_ROOT))
    seen = {}
    with pytest.raises(RuntimeError, match="the scenario failed"):
        _enter_and_fail(raising=RuntimeError("the scenario failed"), seen=seen)
    _assert_gone(seen["pid"], config["host"], seen["port"])


_RUNNER = """
import signal, sys, time
# A nohup caller may ignore SIGHUP. This scenario requires its default action
# when the harness restores and re-raises it after stopping the server.
signal.signal(getattr(signal, {name!r}), signal.SIG_DFL)
sys.path.insert(0, {tests!r})
import live_server
root = {root!r}
with live_server.live_server(root, live_server.rest_dir(root)) as server:
    with open({out!r} + ".tmp", "w") as fh:
        fh.write("%d %d" % (server.pid, server.port))
    import os
    os.replace({out!r} + ".tmp", {out!r})
    time.sleep(600)
"""


def _wait_for(path, proc, deadline_s):
    deadline = time.monotonic() + deadline_s
    while not path.is_file():
        assert proc.poll() is None, "the runner exited with %s" % proc.returncode
        assert time.monotonic() < deadline, "the runner never reported a server"
        time.sleep(0.1)
    pid, port = path.read_text(encoding="utf-8").split()
    return int(pid), int(port)


@pytest.mark.parametrize(
    "name", [n for n in ("SIGTERM", "SIGHUP") if hasattr(signal, n)]
)
def test_a_runner_ended_by_a_signal_leaves_no_server(tmp_path, name):
    # A CI cancel, `timeout` or a batch scheduler's time limit sends SIGTERM to
    # the runner, and a closed terminal SIGHUP; neither unwinds to the harness's
    # `finally` by default, and the server is in its own session.
    sig = getattr(signal, name)
    config = live_server.load_server_config(str(_ROOT))
    out = tmp_path / "server"
    script = tmp_path / "runner.py"
    script.write_text(
        _RUNNER.format(
            tests=str(_ROOT / "tests"), root=str(_ROOT), out=str(out), name=name
        ),
        encoding="utf-8",
    )
    runner = subprocess.Popen(
        [sys.executable, str(script)],
        cwd=str(_ROOT),
        env=build_child_env(root=str(_ROOT)),
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    pid = None
    try:
        pid, port = _wait_for(out, runner, config["ready_timeout_s"] + 10)
        os.kill(runner.pid, sig)
        assert runner.wait(timeout=config["stop_timeout_s"] + 10) == -sig
        _assert_gone(pid, config["host"], port)
    finally:
        # A RED run must not leave the orphan it reports.
        for group in (runner.pid, pid):
            if group is not None:
                with contextlib.suppress(ProcessLookupError):  # noqa: DROP002 -- teardown: a process already gone is the end state it wants
                    os.killpg(group, signal.SIGKILL)
        runner.wait()


def test_loopback_requests_ignore_proxy_environment(monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, _UNROUTABLE_PROXY)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    config = live_server.load_server_config(str(_ROOT))
    with live_server.live_server(str(_ROOT), _rest_dir()) as server:
        status, _headers, _body = server.request("GET", config["probe_path"])
    assert status == 200


def test_a_missing_or_mistyped_server_key_is_named(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    manifest = (_ROOT / "config" / "project.json").read_text(encoding="utf-8")
    data = json.loads(manifest)
    data["e2e"]["server"]["ready_timeout_s"] = "30"
    (config_dir / "project.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(live_server.LiveServerError, match="e2e.server.ready_timeout_s"):
        live_server.load_server_config(str(tmp_path))
    data["e2e"]["server"]["host"] = "10.0.0.1"
    data["e2e"]["server"]["ready_timeout_s"] = 30
    (config_dir / "project.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(live_server.LiveServerError, match="e2e.server.host"):
        live_server.load_server_config(str(tmp_path))


@pytest.mark.parametrize(
    "key",
    [
        "list_timeout_s",
        "server.ready_timeout_s",
        "server.probe_interval_s",
        "server.request_timeout_s",
        "server.stop_timeout_s",
    ],
)
def test_a_limit_no_wait_takes_is_refused_by_its_key(tmp_path: Path, key: str) -> None:
    # 2147484 seconds is the first a wait on a child's pipes overflows on.
    data = json.loads((_ROOT / "config" / "project.json").read_text(encoding="utf-8"))
    *inner, name = key.split(".")
    block = data["e2e"][inner[0]] if inner else data["e2e"]
    (tmp_path / "config").mkdir()
    manifest = tmp_path / "config" / "project.json"
    load = live_server.load_server_config if inner else live_server.load_mcp_config
    for seconds in (live_server.config_loader.MOST_SECONDS, 2147484):
        block[name] = seconds
        manifest.write_text(json.dumps(data), encoding="utf-8")
        if seconds != 2147484:
            load(str(tmp_path))
            continue
        with pytest.raises(live_server.LiveServerError, match="e2e." + key):
            load(str(tmp_path))


def test_a_walk_that_finds_no_route_is_an_error_not_a_pass(tmp_path):
    (tmp_path / "app.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI(openapi_url=None)\n",
        encoding="utf-8",
    )
    timeout, _extra = live_server.load_mcp_config(str(_ROOT))
    with pytest.raises(live_server.LiveServerError, match="found no route.*zero items"):
        live_server.rest_routes(str(_ROOT), str(tmp_path), timeout, app="app:app")


@pytest.mark.parametrize("linked", ["app.py", "pkg/__init__.py", "pkg/sub/__init__.py"])
def test_a_linked_module_is_refused_before_its_top_level_runs(tmp_path, linked):
    app_dir = tmp_path / "declared"
    (app_dir / "pkg" / "sub").mkdir(parents=True)
    for package in ("pkg", "pkg/sub"):
        (app_dir / package / "__init__.py").write_text("", encoding="utf-8")
    source = "from fastapi import FastAPI\napp = FastAPI()\n"
    (app_dir / "app.py").write_text(source, encoding="utf-8")
    (app_dir / "pkg" / "app.py").write_text(source, encoding="utf-8")
    (app_dir / "pkg" / "sub" / "app.py").write_text(source, encoding="utf-8")
    witness = tmp_path / "executed"
    outside = tmp_path / "outside.py"
    outside.write_text(
        "from pathlib import Path\nPath(%r).write_text('executed')\n" % str(witness)
        + source,
        encoding="utf-8",
    )
    (app_dir / linked).unlink()
    (app_dir / linked).symlink_to(outside)
    module = {"app.py": "app", "pkg/__init__.py": "pkg.app"}.get(linked, "pkg.sub.app")
    timeout, _extra = live_server.load_mcp_config(str(_ROOT))
    with pytest.raises(live_server.LiveServerError, match="not under"):
        live_server.app_routes(
            str(_ROOT), str(app_dir), module + ":app", timeout, kind="fastapi-openapi"
        )
    assert not witness.exists(), "external module executed before refusal"


_NEEDS_A_TOKEN = """
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException

@asynccontextmanager
async def startup(app):
    app.state.told = os.environ["GREETING"], os.environ["API_TOKEN"]
    yield

app = FastAPI(lifespan=startup)

@app.get("/health")
def health():
    return {}

@app.get("/mine")
def mine(authorization: str = Header("")):
    if authorization != "Bearer " + app.state.told[1]:
        raise HTTPException(401)
    return {"greeting": app.state.told[0]}
"""


def _service(root, **server):
    """A scratch project whose REST app reads two variables when it starts."""
    data = json.loads((_ROOT / "config/project.json").read_text(encoding="utf-8"))
    data["e2e"]["server"].update(server)
    rest = root / data["transports"]["available"]["rest"]
    rest.mkdir(parents=True, exist_ok=True)
    (rest / "app.py").write_text(_NEEDS_A_TOKEN, encoding="utf-8")
    (root / "config").mkdir(exist_ok=True)
    (root / "config/project.json").write_text(json.dumps(data), encoding="utf-8")
    return str(root), str(rest)


def test_a_service_that_needs_a_secret_starts_and_answers_its_caller(tmp_path):
    root, rest = _service(tmp_path, env={"GREETING": "hi"}, secret_env=["API_TOKEN"])
    seen = set()
    for _run in range(2):
        with live_server.live_server(root, rest) as server:
            token = server.env["API_TOKEN"]
            assert server.request("GET", "/mine")[0] == 401
            headers = {"Authorization": "Bearer " + token}
            answer = server.json("GET", "/mine", headers=headers)
            assert answer == (200, {"greeting": "hi"})
            seen.add(token)
    assert len(seen) == 2 and all(len(token) >= 32 for token in seen), seen
    walked = live_server.rest_routes(root, rest, 30)["routes"]
    assert "/mine" in {route["path"] for route in walked}


# In place of uvicorn: imports the app serve.py names and runs its startup.
_STUB_UVICORN = """
import importlib, sys
from fastapi.testclient import TestClient

def run(app, **_options):
    print("uvicorn ran", flush=True)
    module, _, name = app.partition(":")
    with TestClient(getattr(importlib.import_module(module), name)) as client:
        sys.stdout.write(client.get("/greeting").text)

def Config(app, **_options):
    return app

class Server:
    started = True
    workers = 1

    def __init__(self, app):
        self.config = self
        self.run = lambda: run(app)
"""


# What the README's example grows into: a second /health and a catch-all page, a
# startup that imports src/app late and says where it looks, and output on stdout.
_LATE_STARTUP = """
    import os, sys
    from app import __all__ as composed
    here = [p for p in dict.fromkeys(sys.path) if p.startswith(ROOT)]
    assert here[:4] == [ROOT + d for d in ("", "/scripts", "/src", REST)], here
    ready_checks.append(late)
    print("greeting opened")
    os.write(1, b"greeting opened\\n")
"""
_CATCH_ALL = """
from app import __all__ as composed  # noqa: E402
from api.rest_fastapi.second import REST  # noqa: E402
ROOT = %r

@router.get("/health")
@router.get("/{path:path}")
def page(path: str = ""):
    return {"page": path}

def late(_app):
    return False
"""


@pytest.fixture
def own_routes(tmp_path):
    """A scratch project with the README's project_api.py, grown as above."""
    text = (_ROOT / "api/rest_fastapi/README.md").read_text(encoding="utf-8")
    module = text.split("```python\n", 1)[1].split("```", 1)[0]
    root, stub = tmp_path / "project", tmp_path / "stub"
    # Shipping one would hand the file to `copier update`.
    assert not (_ROOT / "api/rest_fastapi/project_api.py").exists()
    script_copy.copy_transport(root, _ROOT)
    _service(root, env={"GREETING": "hi"}, secret_env=["API_TOKEN"])
    (root / "api/rest_fastapi/app.py").write_bytes(
        (_ROOT / "api/rest_fastapi/app.py").read_bytes()
    )
    (root / "api/rest_fastapi/project_api.py").write_text(
        module.replace("(app):\n", "(app):" + _LATE_STARTUP).replace(
            "    yield", "    yield\n    print('greeting closed')"
        )
        + _CATCH_ALL % str(root),
        encoding="utf-8",
    )
    (root / "api/rest_fastapi/second.py").write_text('REST = "/api/rest_fastapi"\n')
    stub.mkdir()
    (stub / "uvicorn.py").write_text(_STUB_UVICORN, encoding="utf-8")
    return root, stub


def test_the_projects_own_routes_and_startup_run_in_every_server(own_routes):
    root, stub = own_routes
    rest = live_server.rest_dir(str(root))
    with live_server.live_server(str(root), rest) as server:
        assert server.json("GET", "/greeting") == (200, {"greeting": "hi"})
        assert server.json("GET", "/health") == (200, {"status": "ok"})
        assert server.json("GET", "/ready") == (
            503,
            {"status": "not ready", "failed": ["late"]},
        )
        assert server.json("GET", "/a/page") == (200, {"page": "a/page"})
    walked = live_server.rest_routes(str(root), rest, 30)["routes"]
    assert "/greeting" in {route["path"] for route in walked}
    served = _serve(root, stub, GREETING="hi", API_TOKEN="t")
    assert served.returncode == 0, served.stderr
    assert '{"greeting":"hi"}' in served.stdout


def _serve(root, stub, *options, **variables):
    """serve.py run in *root* with the stub uvicorn and *variables*."""
    # src/ after serve.py's own folder, where an editable install puts it.
    path = os.pathsep.join([str(stub), str(root / "src")])
    script = os.path.join(live_server.rest_dir(str(root)), "serve.py")
    return subprocess.run(
        [sys.executable, script, "--port", "1", *options],
        cwd=str(root),
        env=build_child_env(extra={"PYTHONPATH": path, **variables}),
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize("options", [(), ("--reload",)], ids=["plain", "reload"])
def test_a_missing_secret_stops_the_server_as_config_naming_it(own_routes, options):
    root, stub = own_routes
    module = root / "api/rest_fastapi/project_api.py"
    text = module.read_text(encoding="utf-8")
    field = "    greeting: str"
    assert field in text
    text = text.replace(field, "    page: int = 1\n" + field)
    second = "@dataclass\nclass More:\n    region: str\n\nrequired_settings = [More, "
    module.write_text(text.replace("required_settings = [", second), "utf-8")
    served = _serve(root, stub, *options, PAGE="sentinel-5b1f")
    assert served.returncode == 14, served.stderr
    for told in (
        "API_TOKEN is not set",
        "PAGE is not a whole number",
        "REGION is not set",
    ):
        assert told in served.stderr, served.stderr
    assert "sentinel" not in served.stderr and "Traceback" not in served.stderr
    assert "greeting opened" not in served.stdout


_NOT_FOR_KEEL = """
from fastapi import APIRouter
from pydantic import BaseModel

class Settings(BaseModel):
    hosts: list[str]

health = APIRouter(prefix="/ready")
@health.get("", status_code=200)
def ready():
    return {"mine": True}

router = APIRouter()
router.include_router(health)
"""


def test_a_project_with_its_own_settings_class_and_ready_route_keeps_both(own_routes):
    root, stub = own_routes
    module = root / "api/rest_fastapi/project_api.py"
    module.write_text(_NOT_FOR_KEEL, encoding="utf-8")
    served = _serve(root, stub)
    assert served.returncode == 0, served.stderr
    with live_server.live_server(str(root), str(module.parent)) as server:
        assert server.json("GET", "/ready") == (200, {"mine": True})


def test_a_post_only_ready_route_leaves_the_readiness_answer_in_place(own_routes):
    module = own_routes[0] / "api/rest_fastapi/project_api.py"
    module.write_text(_NOT_FOR_KEEL.replace("health.get", "health.post"), "utf-8")
    with live_server.live_server(str(own_routes[0]), str(module.parent)) as server:
        assert server.json("GET", "/ready") == (200, {"status": "ready"})
        assert server.json("POST", "/ready") == (200, {"mine": True})


def test_the_reloader_starts_over_a_project_module_that_does_not_import(own_routes):
    root, stub = own_routes
    (root / "api/rest_fastapi/project_api.py").write_text("def (", encoding="utf-8")
    assert "uvicorn ran" in _serve(root, stub, "--reload").stdout
    assert "uvicorn ran" not in _serve(root, stub).stdout


def test_a_late_import_works_from_a_checkout_whose_path_holds_a_separator(own_routes):
    root, _stub = own_routes
    moved = root.with_name("a%sb" % os.pathsep)
    root.rename(moved)
    module = moved / "api/rest_fastapi/project_api.py"
    text = module.read_text(encoding="utf-8")
    module.write_text(text.replace(repr(str(root)), repr(str(moved))), encoding="utf-8")
    root = str(moved)
    with live_server.live_server(root, live_server.rest_dir(root)) as server:
        assert server.json("GET", "/greeting") == (200, {"greeting": "hi"})


def test_a_project_module_with_no_router_is_named(own_routes):
    root, _stub = own_routes
    rest = live_server.rest_dir(str(root))
    Path(rest, "project_api.py").write_text("", encoding="utf-8")
    with pytest.raises(live_server.LiveServerError, match=r"project_api.*router"):
        live_server.rest_routes(str(root), rest, 30)


@pytest.mark.parametrize("replaced", [False, True], ids=["appended", "replaced"])
def test_an_update_merges_app_py_with_the_routes_a_project_wrote_there(
    tmp_path, replaced
):
    """The mount's place in app.py: a project that wrote its routes at the end, or in
    place of the example, takes the mount with no conflict."""
    new = (_ROOT / "api/rest_fastapi/app.py").read_text(encoding="utf-8")
    start = new.index("# The project's own routes")
    mount = new[start : new.index("(own.router)\n") + len("(own.router)\n\n\n")]
    note = new[new.index("    # Above the project's mount") :].split("\n")[0] + "\n"
    old = new.replace(mount, "").replace(note, "")
    assert "project_api" in mount and "project" not in old[old.index("def health") :]
    kept = old[: old.index('@app.post("/things"')] if replaced else old + "\n\n"
    own = '@app.get("/mine")\ndef mine() -> str:\n    return "mine"\n'
    for name, text in (("ours", kept + own), ("base", old), ("theirs", new)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    merged = subprocess.run(
        ["git", "merge-file", "-p", "ours", "base", "theirs"],
        cwd=str(tmp_path),
        env=build_child_env(root=str(_ROOT)),
        capture_output=True,
        text=True,
    )
    assert merged.returncode == 0, merged.stdout[-1500:]
    assert mount in merged.stdout and own in merged.stdout


def test_no_module_puts_the_transport_folder_first_on_the_import_path():
    """Its app.py would answer `from app import X` in every module loaded later in
    the same process, a project's own tests of src/app included."""
    ahead = [
        rel
        for rel in git_tree.candidate_files(str(_ROOT))
        if rel.endswith(".py") and rel != "tests/integration/test_live_server.py"
        for line in (_ROOT / rel).read_text(encoding="utf-8").splitlines()
        if "sys.path.insert(0" in line and "rest_fastapi" in line
    ]
    assert ahead == []


# Answers a contract may declare, then answers that break the one they have.
_CONTRACTS = """
import asyncio
from fastapi import FastAPI, Response
from fastapi.responses import RedirectResponse, StreamingResponse

app = FastAPI()

def answers(path, status, media=None, **contract):
    @app.get(path, **contract)
    def route():
        return Response(None, status, media_type=media)

@app.get("/health")
def health():
    return {}

class Metrics(Response):
    media_type = "text/plain; version=0.0.4"

@app.get("/metrics", response_class=Metrics)
def metrics():
    return Metrics("up 1")

@app.get("/empty", status_code=204)
def empty():
    pass

@app.get("/login", status_code=307, response_class=RedirectResponse)
def login():
    return "/health"

@app.get("/feed", response_class=StreamingResponse,
         responses={200: {"content": {"text/event-stream": {}}}})
def feed():
    async def events():
        while True:
            yield "data: x\\n\\n"
            await asyncio.sleep(0.05)
    return StreamingResponse(events(), media_type="text/event-stream")

answers("/latest", 404, responses={404: {}})
answers("/ready", 503, responses={503: {}})
answers("/range", 409, responses={"4XX": {}})
answers("/other", 502, responses={"default": {}})
answers("/file", 200, "application/pdf", response_class=Response)
answers("/image", 200, "image/png", response_class=Response,
        responses={200: {"content": {"image/*": {}}}})

answers("/x-failed", 500)
answers("/x-gone", 404, responses={410: {}})
answers("/x-media", 200, "text/html")
answers("/x-moved", 307, responses={308: {}})
answers("/x-refused-media", 403, "text/html",
        responses={403: {"content": {"application/json": {}}}})
"""


def test_the_get_rule_compares_an_answer_with_its_contract_and_no_more(tmp_path):
    rule = runpy.run_path(str(_ROOT / "tests/e2e/test_rest_over_socket.py"))
    root, rest = _service(tmp_path)
    (Path(rest) / "app.py").write_text(_CONTRACTS, encoding="utf-8")
    with live_server.live_server(root, rest) as server:
        assert rule["_undeclared"](server) == [
            ("/x-failed", 500, ""),
            ("/x-gone", 404, ""),
            ("/x-media", 200, "text/html"),
            ("/x-moved", 307, ""),
            ("/x-refused-media", 403, "text/html"),
        ]


def test_a_route_that_answers_an_undeclared_status_is_named(tmp_path):
    rule = runpy.run_path(str(_ROOT / "tests/e2e/test_rest_over_socket.py"))
    root, rest = _service(tmp_path, env={"GREETING": "hi"}, secret_env=["API_TOKEN"])
    app = Path(rest) / "app.py"
    for source, wrong in (
        (_NEEDS_A_TOKEN, [("/mine", 401, "application/json")]),
        (_NEEDS_A_TOKEN.replace('"/mine"', '"/mine", responses={401: {}}'), []),
        (
            _NEEDS_A_TOKEN.replace('"/mine"', '"/mine", response_class=HTMLResponse')
            .replace("import FastAPI,", "import responses, FastAPI,")
            .replace("HTMLResponse", "responses.HTMLResponse")
            .replace("raise HTTPException(401)", "return responses.JSONResponse({})"),
            [("/mine", 200, "application/json")],
        ),
        (_NEEDS_A_TOKEN.replace("401", "500"), [("/mine", 500, "application/json")]),
    ):
        app.write_text(source, encoding="utf-8")
        with live_server.live_server(root, rest) as server:
            assert rule["_undeclared"](server) == wrong


@pytest.mark.parametrize(
    "server",
    [
        {"env": []},
        {"secret_env": "API_TOKEN"},
    ],
    ids=["not-a-map", "not-a-list"],
)
def test_a_server_variable_the_harness_cannot_give_is_refused(tmp_path, server):
    root, _rest = _service(tmp_path, **server)
    with pytest.raises(
        live_server.LiveServerError, match=r"e2e\.server\.(secret_)?env"
    ):
        live_server.server_env(root)
