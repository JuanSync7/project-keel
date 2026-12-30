"""
title: Integration — the container image builds from files that exist and agrees with the config
kind: tests
layer: n/a
summary: Holds containers/Dockerfile and .dockerignore to the project without Docker: every COPY source exists and is sent, the start command parses, the Python release and the port are config/project.json's, and nothing git ignores reaches the image.

The secret scan reads what git can commit, so a file git ignores is one nobody scanned.
A Dockerfile of your own may break a rule here on purpose: change the test with it.
"""

import argparse
import json
import runpy
import shlex
import sys
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402

pytestmark = pytest.mark.integration


def _steps(name: str) -> list[str]:
    """The arguments of every *name* instruction of the Dockerfile."""
    text = (_ROOT / "containers/Dockerfile").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    steps = "\n".join(lines).replace("\\\n", " ").splitlines()
    return [ln.split(None, 1)[1] for ln in steps if ln.startswith(name + " ")]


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
    """Whether .dockerignore lets *path* into the build: the last match decides."""
    sent = True
    for line in (_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines():
        rule = line.strip().removeprefix("!").strip("/")
        if not rule or rule.startswith("#"):
            continue
        if _matches(rule.split("/"), path.split("/")):
            sent = line.startswith("!")
    return sent


def _copied() -> list[str]:
    words = [shlex.split(step) for step in _steps("COPY")]
    return [w for step in words for w in step[:-1] if not w.startswith("--")]


def test_every_copied_path_exists_and_is_sent() -> None:
    assert _copied(), "the Dockerfile copies nothing"
    assert [p for p in _copied() if not (_ROOT / p).exists() or not _sent(p)] == []


def test_the_base_image_is_the_configured_python() -> None:
    assert _steps("FROM") == ["python:%s-slim" % _setting("toolchain", "python")]


def test_the_start_command_parses_and_serves_the_configured_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (step,) = _steps("CMD")
    interpreter, script, *argv = json.loads(step)
    assert interpreter == "python"
    port = _setting("transports", "rest", "port")
    parse, seen = argparse.ArgumentParser.parse_args, []

    class Parsed(Exception):
        """Raised once the arguments are read, so nothing is served."""

    def stop(self: argparse.ArgumentParser, args: list[str]) -> None:
        seen.append(parse(self, args))
        raise Parsed

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", stop)
    with pytest.raises(Parsed):
        runpy.run_path(str(_ROOT / script))["main"](argv)
    assert (seen[0].host, seen[0].port, seen[0].reload) == ("0.0.0.0", port, False)
    assert _steps("EXPOSE") == [str(port)]
    (probe,) = _steps("HEALTHCHECK")
    assert "'127.0.0.1', %d," % port in probe
    compile(json.loads(probe.split("CMD", 1)[1])[2], "HEALTHCHECK", "exec")


def test_the_server_does_not_run_as_root() -> None:
    assert [user.split(":")[0].isdigit() for user in _steps("USER")] == [True]
    assert int(_steps("USER")[0].split(":")[0]) > 0


def test_nothing_git_ignores_is_sent() -> None:
    names = []
    for line in (_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines():
        rule = line.strip().rstrip("/")
        if rule and not rule.startswith(("#", "!")):
            name = rule.replace("[cod]", "c").replace("**", "a/b").replace("*", "x")
            names.append(name.lstrip("/"))
            if "/" not in rule:
                names += [folder + "/a/" + name for folder in _copied()]
    # git and the secret scan read these; an image has no use for them.
    names += [".git/config", ".env.production", "src/app/.env.example"]
    assert [name for name in names if _sent(name)] == []


def test_the_showcase_stays_out_and_the_server_goes_in() -> None:
    assert not _sent("api/rest_fastapi/showcase_api.py")
    assert _sent("api/rest_fastapi/serve.py") and _sent("src/backend/__init__.py")
