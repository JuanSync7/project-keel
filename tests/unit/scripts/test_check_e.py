"""
title: Unit — structure-check export reader grammar
summary: The export reader refuses repeated __all__ occurrences; check_E warns for unjudged modules and leaves package declarations to check_C.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_UNREAD = (
    "check_E cannot judge exports: __all__ must be one plain top-level assignment "
    "of a list or tuple of string literals -- write the whole list as one assignment"
)


@pytest.mark.parametrize(
    "tail",
    [
        "if True:\n    __all__.extend(['undocumented'])\n",
        "def f():\n    __all__.clear()\n",
        "__all__ = ['second']\n",
        "exports = __all__\n",
    ],
)
def test_export_reader_refuses_all_with_another_occurrence(tail):
    tree = ast.parse("__all__ = ['first']\n" + tail)
    assert cs._exported_names(tree) == []


def test_export_reader_accepts_one_plain_assignment():
    assert cs._exported_names(ast.parse("__all__ = ['first', 'second']")) == [
        "first",
        "second",
    ]


@pytest.fixture
def judge(tmp_path, monkeypatch):
    """Judge exports without leaking run_checks' state into other tests."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    for name in ("_CONFIG_READ", "_READ_REPORTED", "_PARSE_REPORTED"):
        monkeypatch.setattr(cs, name, getattr(cs, name).copy())
    monkeypatch.setattr(cs, "CHECKS", (("C", cs.check_C), ("E", cs.check_E)))

    def run(path, source):
        module = tmp_path / path
        module.parent.mkdir(parents=True)
        (module.parent / "__init__.py").write_text("__all__ = []\n", encoding="utf-8")
        module.write_text(source, encoding="utf-8")
        return cs.run_checks(str(tmp_path), project_checks=False)

    return run


@pytest.mark.parametrize("path", ["src/pkg/mod.py", "scripts/mod.py"])
@pytest.mark.parametrize(
    "tail,line",
    [
        ("__all__ += ['g']\n", 2),
        ("__all__.extend(['g'])\n", 2),
        ("__all__ = ['g']\n", 2),
        ("exports = __all__\n", 2),
        ("if True:\n    __all__.append('g')\n", 3),
    ],
)
def test_refused_module_exports_warn_with_line_and_package_remedy(
    judge, path, tail, line
):
    findings = judge(
        path, "__all__ = ['f']\n" + tail + "def f(): pass\ndef g(): pass\n"
    )
    assert findings == [
        (
            "E",
            "warning",
            f"{path}:{line}: {_UNREAD}",
        )
    ]


@pytest.mark.parametrize("value", ["base.__all__ + ['g']", "names", "list(names)"])
def test_an_export_list_that_is_not_literal_warns(judge, value):
    findings = judge("src/pkg/mod.py", f"__all__ = {value}\ndef g(): pass\n")
    assert findings == [("E", "warning", f"src/pkg/mod.py:1: {_UNREAD}")]


def test_the_literal_names_beside_a_computed_one_are_still_judged(judge):
    findings = judge("src/pkg/mod.py", "__all__ = [*names, 'g']\ndef g(): pass\n")
    assert sorted(tier for _, tier, _ in findings) == ["error", "warning"], findings
    assert ("E", "warning", f"src/pkg/mod.py:1: {_UNREAD}") in findings


@pytest.mark.parametrize(
    "path,tier",
    [("src/pkg/__init__.py", "error"), ("scripts/pkg/__init__.py", "warning")],
)
def test_refused_package_exports_are_reported_only_by_check_c(judge, path, tier):
    findings = judge(path, "__all__ = ['f']\n__all__ += ['g']\n")
    assert len(findings) == 1
    assert findings[0][:2] == ("C", tier)
    assert f"{path}:2: check_C cannot judge exports:" in findings[0][2]


@pytest.mark.parametrize(
    "source,errors",
    [
        ("__all__ = ['f']\ndef f(): pass\n", 1),
        ("__all__: list = ('f',)\ndef f(): pass\n", 1),
        ("__all__ = ['f']\ndef f():\n    'Summary.'\n", 0),
        ("__all__ = []\n", 0),
        ("# __all__\nNOTE = '__all__'\ndef f(): pass\n", 0),
    ],
)
def test_judged_or_absent_exports_keep_their_verdict(judge, source, errors):
    findings = judge("src/pkg/mod.py", source)
    assert len(findings) == errors
    assert all(
        tier == "error" and "exported symbol 'f'" in msg for _, tier, msg in findings
    )
