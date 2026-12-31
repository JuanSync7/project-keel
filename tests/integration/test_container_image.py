"""
title: Integration — the container image would start from what it copies, and agrees with the config
kind: tests
layer: n/a
summary: Starts the start command of containers/Dockerfile in a scratch folder that holds only what the file copies, and asks its health check, without Docker. Holds the Python release to config/project.json, and keeps root and secrets out of the image.

The scratch server runs on this environment's packages: that the image installs them
is read from the text. Docker itself builds the image in the template's canary only.
"""

import io
import json
import posixpath
import signal
import subprocess
import sys
import tarfile
import time
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

import pytest

import live_server
import optional_deps

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402

pytestmark = pytest.mark.integration

# The editable install lists src/ of the checkout: hide what the image would lack.
_ONLY_PACKAGES = """import sys
sys.path[:] = [p for p in sys.path if p.startswith((sys.prefix, sys.base_prefix))]
"""


def _steps() -> list[tuple[str, str]]:
    """(instruction, its arguments) for each step of the Dockerfile."""
    text = (_ROOT / "containers/Dockerfile").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip() and ln.lstrip()[0] != "#"]
    joined = "\n".join(lines).replace("\\\n", " ").splitlines()
    return [(ln.split()[0].upper(), ln.split(None, 1)[1]) for ln in joined]


def _all(name: str) -> list[str]:
    return [rest for step, rest in _steps() if step == name]


def _setting(*path: str) -> object:
    loaded = config_loader.read(str(_ROOT))
    rows = config_loader.rows(path)
    return config_loader.resolve(loaded, rows, config_loader.CONFIG_FILE)[path]


def _matches(rule: list[str], path: list[str]) -> bool:
    """Docker's reading of one pattern: it names *path* or a folder above it."""
    if not rule:
        return True
    if rule[0] == "**":
        return any(_matches(rule[1:], path[i:]) for i in range(len(path)))
    return bool(path) and fnmatchcase(path[0], rule[0]) and _matches(rule[1:], path[1:])


def _sent(path: str) -> bool:
    """Whether the ignore file lets *path* into the build: the last match decides."""
    sent = True
    ignore = _ROOT / "containers/Dockerfile.dockerignore"
    for line in ignore.read_text(encoding="utf-8").splitlines():
        rule = line.strip().removeprefix("!").strip("/")
        if rule and rule[0] != "#" and _matches(rule.split("/"), path.split("/")):
            sent = line.startswith("!")
    return sent


def _copy_as_the_build_does(image: Path) -> Path:
    """Put every file a COPY takes from the project under *image*, and return the
    folder the image starts in. A COPY --from takes nothing from the project. The
    files travel in a tar archive, as Docker sends them, and nothing is added for
    an import: a file the image lacks must stop the server here too."""
    sent = io.BytesIO()
    workdir = PurePosixPath("/")
    with tarfile.open(fileobj=sent, mode="w") as context:
        for step, rest in _steps():
            if step == "WORKDIR":
                workdir /= rest
            if step != "COPY" or "--from=" in rest:
                continue
            *sources, to = [word for word in rest.split() if not word.startswith("--")]
            for source in sources:
                assert source == "." or _sent(source), f"{source} is not sent"
                into = workdir / to
                if to.endswith(("/", ".")) and (_ROOT / source).is_file():
                    into /= PurePosixPath(source).name
                name = into.relative_to("/").as_posix()

                def sendable(
                    member: tarfile.TarInfo, source: str = source, name: str = name
                ) -> tarfile.TarInfo | None:
                    below = posixpath.relpath(member.name, name)
                    path = posixpath.normpath(posixpath.join(source, below))
                    return member if below == "." or _sent(path) else None

                context.add(_ROOT / source, name, filter=sendable)
    sent.seek(0)
    with tarfile.open(fileobj=sent) as context:
        # Python 3.10 before 3.10.12 has no extraction filter to choose.
        context.extraction_filter = getattr(tarfile, "data_filter", None)
        context.extractall(image)
    return image / workdir.relative_to("/")


def test_the_image_starts_and_is_healthy_with_only_what_it_copies(
    tmp_path: Path,
) -> None:
    optional_deps.importorskip("uvicorn", extra="transport")
    optional_deps.importorskip("fastapi", extra="transport")
    folder = _copy_as_the_build_does(tmp_path / "image")
    (tmp_path / "sitecustomize.py").write_text(_ONLY_PACKAGES, encoding="utf-8")
    env = build_child_env(
        extra={**live_server.server_env(str(_ROOT)), "PYTHONPATH": str(tmp_path)}
    )
    port, free = (
        _setting("transports", "rest", "port"),
        live_server.free_port("0.0.0.0"),
    )

    def argv(command: str) -> list[str]:
        words = [w.replace(str(port), str(free)) for w in json.loads(command)]
        return [sys.executable if word == "python" else word for word in words]

    probe = argv(_all("HEALTHCHECK")[-1].split("CMD", 1)[1])
    start = argv(_all("CMD")[-1])
    assert "0.0.0.0" in start, "no other machine could reach it"

    def healthy() -> bool:
        return not subprocess.run(
            probe, cwd=folder, env=env, stderr=subprocess.DEVNULL
        ).returncode

    assert not healthy(), "the HEALTHCHECK passes with no server"
    log = tmp_path / "log"
    with log.open("w") as out:
        server = subprocess.Popen(start, cwd=folder, env=env, stdout=out, stderr=out)
    try:
        deadline = time.monotonic() + 30
        while not (up := healthy()) and server.poll() is None:
            if time.monotonic() > deadline:
                break
            time.sleep(0.1)
        server.send_signal(signal.SIGTERM)
        status = server.wait(30)
    finally:
        server.kill()
        server.wait()
    assert up, f"the HEALTHCHECK never passed on port {port}:\n{log.read_text()}"
    assert status == 0, log.read_text()


def test_the_base_image_is_the_configured_python() -> None:
    release = str(_setting("toolchain", "python"))
    images = [w for rest in _all("FROM") for w in rest.split() if ":" in w]
    tags = [w.split("@")[0].rsplit(":", 1)[1] for w in images if "python:" in w]
    assert tags, "no stage starts from a python image with a tag"
    assert [
        t for t in tags if not (t + "-").startswith((release + "-", release + "."))
    ] == []


def test_the_image_installs_the_rest_packages() -> None:
    ran = " ".join(_all("RUN"))
    assert "[transport" in ran or "requirements.txt" in ran


def test_the_server_is_not_root_and_no_secret_is_written_in() -> None:
    assert _all("USER") and _all("USER")[-1].split(":")[0] not in ("root", "0")
    secret = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIALS")
    names = [
        w.split("=")[0] for rest in _all("ENV") + _all("ARG") for w in rest.split()
    ]
    assert [name for name in names if name.upper().endswith(secret)] == []


def test_no_secret_document_or_tool_output_is_sent() -> None:
    names = [".git/config", ".env", "docs/README.md", "tests/live_server.py"]
    names += ["api/rest_fastapi/showcase_api.py", "config/own.local.json"]
    names += [
        "src/app/" + name
        for name in (".env.prod", "prod.env", "server.key", "tls.pem", "id_rsa")
        + ("credentials.json", "pip.conf", ".venv/x", "node_modules/x", "build/x")
        + ("__pycache__/x.pyc", "x.egg-info/PKG-INFO", ".mypy_cache/x", "dist/x")
    ]
    assert [name for name in names if _sent(name)] == []
