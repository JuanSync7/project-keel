"""
title: Unit — export_openapi --check (skip vs fail)
kind: tests
layer: n/a
summary: The OpenAPI drift guard may legitimately no-op — the ambient python3 can be too old to parse the app, or FastAPI can be absent — but it must no-op ONLY for those environment reasons. A genuine breakage in the app raises too (a duplicate operation id, a bad response_model, a NameError in the import graph), and every exception used to collapse into the same `return 0`, so a check inside `make verify` reported success while checking nothing — inherited by every generated project, since copier.yml does not exclude it. Pins the environment/defect split in both --check and write modes, mirroring tests/unit/scripts/test_generate_aad_schema.py.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "api" / "rest_fastapi"))
sys.path.insert(0, str(_ROOT / "scripts"))

import export_openapi as eo  # noqa: E402
import optional_import  # noqa: E402

pytestmark = pytest.mark.unit

# The environment cannot run the check: nothing is known about the contract, so a
# pre-commit hook on an arbitrary host must stay out of the way.
ENVIRONMENT = [
    ModuleNotFoundError("No module named 'fastapi'", name="fastapi"),
    ModuleNotFoundError("No module named 'pydantic'", name="pydantic"),
]

# The environment ran the check and the APP is broken. Every one of these means
# `make check-openapi` would fail too — the committed contract is unverifiable and
# the gate must say so rather than launder it into a green run.
DEFECT = [
    TypeError("unhashable type"),
    AttributeError("'FastAPI' object has no attribute 'openapi'"),
    ValueError("Duplicate Operation ID read_thing for function read_thing"),
    RuntimeError("route registration failed"),
    KeyError("paths"),
    NameError("name 'Thing' is not defined"),
    # The project's own import graph failed: the check ran, found the app
    # broken, and must say so (KEEL-IMPORTSKIP-1). None of these is a declared
    # optional module missing from the host.
    ImportError("cannot import name 'project_identity' from 'backend'", name="backend"),
    ImportError("cannot import name 'FastAPI' from 'fastapi'", name="fastapi"),
    ModuleNotFoundError("No module named 'backend.shared'", name="backend.shared"),
    ModuleNotFoundError("No module named 'fastapi.nothing'", name="fastapi.nothing"),
    ModuleNotFoundError("No module named 'fastapi' (mentioned in text only)"),
    SyntaxError("invalid syntax", ("app.py", 12, 1, "x =", 12, 4)),
]


def _raise(exc):
    def _boom():
        raise exc

    return _boom


def _ids(excs):
    return [type(e).__name__ for e in excs]


# --- MUST-FAIL: the check ran and found the app broken ------------------------


@pytest.mark.parametrize("exc", DEFECT, ids=_ids(DEFECT))
def test_check_fails_when_the_app_itself_is_broken(monkeypatch, capsys, exc):
    """The defect this file exists for: `--check` returned 0 for every one of
    these, inside `make verify`, in keel and in every project generated from it."""
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    rc = eo.main(["--check"])
    err = capsys.readouterr().err
    assert rc != 0, "a broken app reported a passing OpenAPI check"
    assert type(exc).__name__ in err, err


@pytest.mark.parametrize("exc", DEFECT, ids=_ids(DEFECT))
def test_write_mode_fails_when_the_app_is_broken(monkeypatch, tmp_path, exc):
    """Write mode already failed on everything; it must keep doing so."""
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    assert eo.main(["--out", str(tmp_path / "openapi.json")]) != 0


# --- MUST-SKIP: the environment cannot run the check at all -------------------


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_check_skips_when_the_environment_cannot_run_it(monkeypatch, capsys, exc):
    """A `language: system` pre-commit hook execs the ambient python3, which may
    be old or FastAPI-less. Absent is not broken (ADR-K-0007): say so, exit 0."""
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    rc = eo.main(["--check"])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert "skip" in err.lower(), err


def test_a_syntax_error_is_a_skip_only_below_the_declared_floor(monkeypatch, capsys):
    """The documented old pre-commit python3 cannot parse the app; a supported
    interpreter that cannot is the project's defect."""
    exc = SyntaxError("invalid syntax", ("app.py", 12, 1, "x =", 12, 4))
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    monkeypatch.setattr(optional_import, "_interpreter", lambda: (3, 6))
    assert eo.main(["--check"]) == 0
    assert "skip" in capsys.readouterr().err.lower()
    monkeypatch.setattr(optional_import, "_interpreter", lambda: (3, 11))
    assert eo.main(["--check"]) != 0
    assert "app.py" in capsys.readouterr().err


def test_the_failure_names_the_file_the_import_failed_in(monkeypatch, capsys):
    """An import failure inside the project names the file, so the fix starts
    there instead of at the skip line."""
    try:
        exec(compile("import not_a_real_module_for_the_test", "backend_x.py", "exec"))
    except ModuleNotFoundError as exc:
        err = exc
    monkeypatch.setattr(eo, "_spec", _raise(err))
    assert eo.main(["--check"]) != 0
    assert "not_a_real_module_for_the_test" in capsys.readouterr().err


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_write_mode_still_fails_when_deps_are_absent(monkeypatch, tmp_path, exc):
    """Skipping is a --check affordance only: `make check-openapi` writing
    nothing and reporting success would be the same defect one target over."""
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    assert eo.main(["--out", str(tmp_path / "openapi.json")]) != 0
