"""
title: Unit — check_structure check_C (package boundary and __all__)
kind: tests
layer: n/a
summary: check_C errors for a directory under src/ that holds Python files and no __init__.py, and for an __init__.py that does not assign __all__ at module level, judged from the syntax tree so the word in a docstring, a comment, a string or an unrelated name passes nothing. A plain or annotated assignment passes. A += or an extend, append or remove call on __all__ is an error that says the check cannot judge it, because the exports reader that check_E and the corpus builder share follows neither, and an annotation with no value is no assignment. A file that does not parse is one error, and a clean tree stays clean.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """run_checks rebinds module state; monkeypatch restores keel's afterwards."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set(cs._PARSE_REPORTED))
    monkeypatch.setattr(cs, "CHECKS", (("C", cs.check_C),))


def _judge(tmp_path, init_text):
    """check_C's findings for a one-package src/ tree whose __init__.py is *init_text*."""
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "mod.py").write_text("X = 1\n", encoding="utf-8")
    (package / "__init__.py").write_text(init_text, encoding="utf-8")
    return [m for _l, tier, m in cs.run_checks(str(tmp_path), project_checks=False)]


@pytest.mark.parametrize(
    "init_text",
    [
        '__all__ = ["X"]\n',
        '__all__: list = ["X"]\n',
        '__all__ = ("X",)\n',
        "__all__ = []\n",
        'from .mod import X\n__all__ = ["X"]\n',
        'if True:\n    pass\n__all__ = sorted(["X"])\n',
    ],
    ids=["list", "annotated", "tuple", "empty", "after-import", "computed"],
)
def test_a_module_level_assignment_of_all_passes(tmp_path, init_text):
    assert _judge(tmp_path, init_text) == []


@pytest.mark.parametrize(
    "init_text",
    [
        '"""The public API is listed in __all__ below."""\nX = 1\n',
        "# __all__ lives in the other file\nX = 1\n",
        'NOTE = "__all__ = [1]"\nX = 1\n',
        "__all___extra = 1\n",
        "__all__: list\n",
        "def f():\n    __all__ = ['X']\n",
        "class K:\n    __all__ = ['X']\n",
        "x.__all__ = ['X']\n",
    ],
    ids=[
        "docstring",
        "comment",
        "string",
        "other-name",
        "annotation-only",
        "inside-function",
        "inside-class",
        "attribute",
    ],
)
def test_the_word_without_a_module_level_assignment_is_an_error(tmp_path, init_text):
    errs = _judge(tmp_path, init_text)
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py" in errs[0] and "__all__" in errs[0], errs
    assert "cannot judge" not in errs[0], errs


@pytest.mark.parametrize(
    "init_text",
    [
        '__all__ = ["X"]\n__all__ += ["Y"]\n',
        '__all__ = ["X"]\n__all__.extend(["Y"])\n',
        '__all__ = ["X"]\n__all__.append("Y")\n',
        '__all__ = ["X"]\n__all__.remove("X")\n',
        '__all__ += ["Y"]\n',
        "__all__ = []\n__all__ += mod.__all__\n",
    ],
    ids=["aug", "extend", "append", "remove", "aug-alone", "aug-of-module"],
)
def test_an_all_that_is_changed_after_its_assignment_is_one_the_check_cannot_judge(
    tmp_path, init_text
):
    errs = _judge(tmp_path, init_text)
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py:" in errs[0] and "cannot judge" in errs[0], errs


def test_an_init_that_does_not_parse_is_one_error_naming_the_file(tmp_path):
    errs = _judge(tmp_path, "__all__ = [\n")
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py" in errs[0] and "cannot be parsed" in errs[0], errs


def test_a_package_with_python_files_and_no_init_is_still_an_error(tmp_path):
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "mod.py").write_text("X = 1\n", encoding="utf-8")
    errs = [m for _l, _t, m in cs.run_checks(str(tmp_path), project_checks=False)]
    assert len(errs) == 1 and "no __init__.py" in errs[0], errs
