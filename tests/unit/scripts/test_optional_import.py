"""
title: Unit — optional_import tells an absent optional module from the project's own failure
kind: tests
layer: n/a
summary: environment_gap answers only for a ModuleNotFoundError whose name attribute is a declared module, or for a SyntaxError under an interpreter older than the declared floor; message text never decides, an ImportError that lacks a symbol is a broken install, a name below or beside a declared one is the project's own graph, and an unreadable floor leaves a SyntaxError a failure. failure_site names the file and line the exception came from.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import optional_import as oi  # noqa: E402

pytestmark = pytest.mark.unit

DECLARED = ("fastapi", "pydantic")


def _project(tmp_path, python=">=3.10"):
    (tmp_path / "config").mkdir()
    config = {"layers": {"backend": {"python": python}}}
    (tmp_path / "config" / "project.json").write_text(json.dumps(config))
    return str(tmp_path)


def test_a_declared_module_that_is_not_installed_is_the_hosts_gap(tmp_path):
    exc = ModuleNotFoundError("anything at all", name="fastapi")
    gap = oi.environment_gap(exc, DECLARED, _project(tmp_path))
    assert gap is not None and "fastapi" in gap


@pytest.mark.parametrize(
    "exc",
    [
        ImportError("cannot import name 'x' from 'fastapi'", name="fastapi"),
        ImportError("No module named 'fastapi'", name="fastapi"),
        ModuleNotFoundError("No module named 'fastapi.sub'", name="fastapi.sub"),
        ModuleNotFoundError("No module named 'backend'", name="backend"),
        ModuleNotFoundError("No module named 'fastapi'"),
        ValueError("fastapi"),
    ],
    ids=[
        "symbol",
        "plain-import-error",
        "submodule",
        "other-module",
        "no-name",
        "other",
    ],
)
def test_everything_else_is_the_projects_own_failure(tmp_path, exc):
    assert oi.environment_gap(exc, DECLARED, _project(tmp_path)) is None


def test_a_syntax_error_is_the_hosts_gap_only_below_the_floor(tmp_path, monkeypatch):
    root = _project(tmp_path)
    exc = SyntaxError("invalid syntax")
    monkeypatch.setattr(oi, "_interpreter", lambda: (3, 9))
    gap = oi.environment_gap(exc, DECLARED, root)
    assert gap is not None and "3.9" in gap and "3.10" in gap
    monkeypatch.setattr(oi, "_interpreter", lambda: (3, 10))
    assert oi.environment_gap(exc, DECLARED, root) is None


@pytest.mark.parametrize("python", [None, "", "latest", ">=three.ten", 3.1])
def test_an_unreadable_floor_leaves_a_syntax_error_a_failure(
    tmp_path, monkeypatch, python
):
    monkeypatch.setattr(oi, "_interpreter", lambda: (2, 7))
    root = _project(tmp_path, python)
    assert oi.environment_gap(SyntaxError("x"), DECLARED, root) is None


def test_a_project_with_no_config_leaves_a_syntax_error_a_failure(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(oi, "_interpreter", lambda: (2, 7))
    assert oi.environment_gap(SyntaxError("x"), DECLARED, str(tmp_path)) is None


def test_the_failure_site_of_a_syntax_error_is_its_file_and_line(tmp_path):
    exc = SyntaxError("bad", (str(tmp_path / "pkg" / "m.py"), 7, 1, "x", 7, 2))
    assert oi.failure_site(exc, str(tmp_path)) == "%s:7" % Path("pkg", "m.py")


def test_the_failure_site_of_an_import_error_is_where_it_was_raised(tmp_path):
    module = tmp_path / "broken.py"
    module.write_text("\n\nraise ImportError('no')\n")
    sys.path.insert(0, str(tmp_path))
    try:
        with pytest.raises(ImportError) as caught:
            __import__("broken")
    finally:
        sys.path.remove(str(tmp_path))
        sys.modules.pop("broken", None)
    assert oi.failure_site(caught.value, str(tmp_path)) == "broken.py:3"


def test_a_failure_with_no_file_says_so(tmp_path):
    assert "could not be determined" in oi.failure_site(ValueError("x"), str(tmp_path))
