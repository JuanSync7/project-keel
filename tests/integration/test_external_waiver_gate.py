"""
title: Integration — external lint waivers still match a diagnostic
kind: tests
layer: n/a
summary: Fails a lint suppression that no longer suppresses anything: ruff reports no problem with that code on that line. It covers the codes pyproject.toml lists as `external`.

A code ruff does not know needs a named gate that owns it. Zero codes or zero
suppressions fails. The reasons on suppressions are test_banned_api_gate.py's.

The cases that plant each fault are in test_external_waiver_gate_proof.py, which
stays in the template.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # before 3.11; pytest itself depends on tomli there
    import tomli as tomllib

from scripts import config_loader
from scripts.child_env import build_child_env

import source_tree as st

_ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration

# Ruff cannot judge these custom rules; their owning gate must ship as well.
_CUSTOM_GATE = "tests/integration/test_swallowed_error_gate.py"
_CUSTOM_GATES = dict.fromkeys(
    ("DROP001", "DROP002", "DROP003"),
    _CUSTOM_GATE,
)


def _run(root, argv, *, input_text=None):
    key = ("tests", "child_timeout_seconds")
    timeout = config_loader.resolve(
        config_loader.read(str(root)),
        config_loader.rows(key),
        config_loader.CONFIG_FILE,
    )[key]
    return subprocess.run(
        argv,
        cwd=root,
        input=input_text,
        capture_output=True,
        text=True,
        env=build_child_env(root=str(root)),
        timeout=timeout,
    )


def _ruff(root, *args):
    return _run(root, [sys.executable, "-m", "ruff", *args])


def stale_external_waivers(root):
    """Return file, line and code findings; refuse an unjudgeable policy or scope."""
    root = Path(root).resolve()
    policy = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    external = policy["tool"]["ruff"]["lint"]["external"]
    assert isinstance(external, list) and external, "external: zero codes"
    assert all(isinstance(code, str) and code for code in external), external

    rules = _ruff(root, "rule", "--all", "--output-format", "json")
    assert rules.returncode == 0, rules.stdout + rules.stderr
    known = {rule["code"] for rule in json.loads(rules.stdout)}
    for code in sorted(set(external) - known):
        owner = _CUSTOM_GATES.get(code)
        assert owner and (root / owner).is_file(), (
            "%s: unknown to Ruff and no named custom gate owns it" % code
        )
    codes = sorted(set(external) & known)
    assert codes, "external: zero Ruff codes to judge"

    # Let make expand wildcards and includes in this project, including pruned roots.
    scope = _run(
        root,
        [
            "make",
            "--no-print-directory",
            "-s",
            "-f",
            "Makefile",
            "-f",
            "-",
            "__keel_waiver_roots",
        ],
        input_text=(
            ".PHONY: __keel_waiver_roots\n"
            "__keel_waiver_roots:\n\t@printf '%s\\n' $(PY_ROOTS)\n"
        ),
    )
    assert scope.returncode == 0, scope.stdout + scope.stderr
    roots = scope.stdout.splitlines()
    assert roots and all(roots), "Makefile PY_ROOTS: zero roots"
    files = _ruff(root, "check", "--show-files", *roots)
    assert files.returncode == 0, files.stdout + files.stderr
    waivers = []
    for name in files.stdout.splitlines():
        path = Path(name).relative_to(root).as_posix()
        for line, (named, _reason) in st.noqa_reasons(root, path).items():
            waivers.extend((path, line, code) for code in codes if code in named)
    assert waivers, "external: zero Ruff waivers to judge"

    diagnostics = set()
    for code in codes:
        result = _ruff(
            root,
            "check",
            "--no-cache",
            "--select",
            code,
            "--ignore-noqa",
            "--output-format",
            "json",
            *roots,
        )
        assert result.returncode in (0, 1), result.stdout + result.stderr
        for diagnostic in json.loads(result.stdout):
            if diagnostic["code"] == code:
                path = Path(diagnostic["filename"]).relative_to(root).as_posix()
                diagnostics.add((path, diagnostic["location"]["row"], code))
    return [
        "%s:%d: stale external waiver %s" % waiver
        for waiver in sorted(set(waivers) - diagnostics)
    ]


def test_tree_has_no_stale_external_waivers():
    findings = stale_external_waivers(_ROOT)
    assert not findings, "\n".join(findings)
