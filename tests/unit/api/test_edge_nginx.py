"""
title: Unit — the nginx edge forwards to the configured ports
kind: tests
layer: backend
summary: Every address api/edge_nginx/nginx.conf forwards to carries the port config/project.json configures for that protocol, `transports.rest.port` behind proxy_pass and `transports.grpc.port` behind grpc_pass, and a file that forwards nowhere fails.

It skips only when `transports.available` declares no edge_nginx.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from scripts import config_loader  # noqa: E402

pytestmark = pytest.mark.unit

_AVAILABLE = ("transports", "available")
_PORTS = {
    "proxy_pass": ("transports", "rest", "port"),
    "grpc_pass": ("transports", "grpc", "port"),
}


def _directives(text):
    """Each uncommented nginx directive as (enclosing block words, its words)."""
    code = "\n".join(line.partition("#")[0] for line in text.splitlines())
    for mark in "{};":
        code = code.replace(mark, " %s " % mark)
    blocks, words = [], []
    for word in code.split():
        if word == "{":
            blocks.append(words)
            words = []
        elif word == "}":
            blocks = blocks[:-1]
            words = []
        elif word == ";":
            yield (blocks[-1] if blocks else []), words
            words = []
        else:
            words.append(word)


def _findings(text, ports):
    """What is wrong with where *text* forwards; *ports* is by pass directive."""
    upstreams, passes = {}, []
    for block, words in _directives(text):
        if block[:1] == ["upstream"] and words[:1] == ["server"]:
            upstreams.setdefault(block[1], []).append(words[1])
        elif words and words[0] in ports:
            passes.append((words[0], words[1]))
    if not passes:
        return ["no proxy_pass or grpc_pass: nothing was judged"]
    findings = []
    for directive, target in passes:
        address = target.rpartition("://")[2].partition("/")[0]
        key, port = ".".join(_PORTS[directive]), ports[directive]
        findings.extend(
            "%s forwards to %s, but %s is %s" % (directive, server, key, port)
            for server in upstreams.get(address, [address])
            if server.rpartition(":")[2] != str(port)
        )
    return findings


def _config(*keys):
    values = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(*keys),
        config_loader.CONFIG_FILE,
    )
    return [values[key] for key in keys]


def test_nginx_forwards_to_the_configured_ports():
    (available,) = _config(_AVAILABLE)
    directory = (available or {}).get("edge_nginx")
    if directory is None:
        pytest.skip("transports.available declares no edge_nginx")
    ports = dict(zip(_PORTS, _config(*_PORTS.values()), strict=True))
    conf = (_ROOT / directory / "nginx.conf").read_text(encoding="utf-8")
    assert _findings(conf, ports) == []


_EDGE = "upstream app { server 127.0.0.1:%s; }\nserver { location / { %s; } }\n"


@pytest.mark.parametrize(
    ("conf", "found"),
    [
        pytest.param(_EDGE % (8000, "proxy_pass http://app"), 0, id="same"),
        pytest.param(_EDGE % (8001, "proxy_pass http://app"), 1, id="upstream"),
        pytest.param(_EDGE % (8000, "proxy_pass http://h:8001/a/"), 1, id="direct"),
        pytest.param(_EDGE % (8000, "proxy_pass http://h"), 1, id="no-port"),
        pytest.param(_EDGE % (8000, "grpc_pass grpc://h:50051"), 0, id="grpc"),
        pytest.param(_EDGE % (8000, "grpc_pass grpc://app"), 1, id="grpc-upstream"),
        pytest.param(_EDGE % (8000, "# proxy_pass http://app\n"), 1, id="commented"),
        pytest.param("", 1, id="empty"),
    ],
)
def test_a_forward_to_another_port_is_found(conf, found):
    ports = {"proxy_pass": 8000, "grpc_pass": 50051}
    assert len(_findings(conf, ports)) == found, _findings(conf, ports)
