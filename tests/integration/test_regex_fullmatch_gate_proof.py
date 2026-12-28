"""
title: Integration — the whole-value regex gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate test_regex_fullmatch_gate.py can fail: a whole-value match that accepts trailing input is reported. The gate itself, test_regex_fullmatch_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

from test_regex_fullmatch_gate import (  # noqa: E402
    _match_lines,
    match_findings,
)

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "source",
    [
        "import re\nTOKEN = re.compile(r'^word$')\nTOKEN.match(value)\n",
        "import re\nre.match(r'^word$', value)\n",
        "import re as rx\nrx.compile(r'^word$').match(value)\n",
        "from re import compile as regex\nTOKEN = regex(r'^word$')\nTOKEN.match(value)\n",
        "from re import match as start\nstart(pattern=r'^word$', string=value)\n",
        "import re\nTOKEN: object = re.compile(r'^word$', re.I)\nTOKEN.match(value)\n",
        "import re\nre.match(r'word\\\\$', value)\n",
        "import re\nTOKEN = re.compile(r'^word$', re.MULTILINE)\nTOKEN.match(value)\n",
        "import re\nre.match(r'^word$', value, flags=re.I | re.M)\n",
        "import re\nre.match(r'(?m)^word$', value)\n",
        "from re import match, M\nmatch(r'^word$', value, M)\n",
        "import re\nre.match(r'^word$', value, 8)\n",
    ],
)
def test_a_synthetic_module_with_an_unsafe_match_fails_the_gate(tmp_path, source):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "bad.py").write_text(source, encoding="utf-8")
    findings = match_findings(tmp_path)
    assert findings == [
        "scripts/bad.py:%d: use fullmatch for a whole-value check ending in $"
        % len(source.splitlines())
    ]


@pytest.mark.parametrize(
    "source",
    [
        "import re\nre.fullmatch(r'^word$', value)\n",
        "import re\nTOKEN = re.compile(r'^word$')\nTOKEN.fullmatch(value)\n",
        "import re\nre.match(r'^word', value)\n",
        "import re\nre.match(r'word\\$', value)\n",
        "import re\nre.search(r'^word$', value, re.M)\n",
        "import re\nre.compile(r'^word$', re.M).finditer(value)\n",
        "other.match(value)\n",
    ],
)
def test_full_matches_prefixes_and_multiline_scans_are_allowed(source):
    assert _match_lines(ast.parse(source)) == []


def test_an_empty_source_tree_cannot_pass(tmp_path):
    with pytest.raises(st.SourceTreeError, match="zero items"):
        match_findings(tmp_path)


@pytest.mark.parametrize(
    "source",
    [
        "import re\nclass C:\n RX = re.compile('^x$')\n def check(self):\n  self.RX.match(value)",
        "import re\nclass C:\n RX = re.compile('^x$')\nC.RX.match(value)",
        "import re\nclass C:\n def __init__(self):\n  self.RX = re.compile('^x$')\n def check(self):\n  self.RX.match(value)",
        "import re\nre.match(rb'^x$', value)",
        "import re\nre.match(r'(^x$)', value)",
        "import re\nRX = re.compile('^x$')\ndef f(value=RX.match(text)): pass",
        "import re\nre.match('^x$|^y', value)",
        "import re\nRX = re.compile('^x$')\ndef f():\n RX = re.compile('prefix')\nRX.match(value)",
        "import re\ncheck = lambda value: re.match('^x$', value)",
        "import re\nRX = re.compile('^x$')\ncheck = lambda value: RX.match(value)",
        "import re\ndef load():\n global RX\n RX = re.compile('^x$')\ndef f():\n RX.match(value)",
        "import re\nRX = re.compile('prefix')\ndef load():\n global RX\n RX = re.compile('^x$')\nRX.match(value)",
        "import re\nRX = re.compile('^x$')\nclass C:\n RX = re.compile('prefix')\n def f(self):\n  RX.match(value)",
        "import re\nre.match(r'(?:(x$))', value)",
        "import re\nre.match(r'(?#[)x$', value)",
        "import re\nre.match(r'^(?:x$|y$)', value)",
        "import re\nre.match('(?x) a  # see (\\n$', value)",
        "import re\ndef o():\n RX = None\n def i():\n  nonlocal RX\n  RX = re.compile('^x$')\n i()\n RX.match(value)",
    ],
)
def test_qualified_bytes_and_shadowed_patterns_are_judged(source):
    assert _match_lines(ast.parse(source)) == [len(source.splitlines())]


@pytest.mark.parametrize("home", ["api", "mcp", "runtimes", "evals", "demo"])
def test_every_code_home_is_judged(tmp_path, home):
    (tmp_path / home).mkdir()
    (tmp_path / home / "probe.py").write_text(
        "import re\nre.match('^x$', value)\n", encoding="utf-8"
    )
    assert match_findings(tmp_path) == [
        home + "/probe.py:2: use fullmatch for a whole-value check ending in $"
    ]


@pytest.mark.parametrize(
    "source",
    [
        "import re\nre.match(r'[$]', value)",
        "import re\nre.match(r'word(?:\\s|$)', value)",
        "import re\nre.match(r'word(?=\\s|$)', value)",
        "import re\nre.match(r'word(?:$|\\s)', value)",
        "import re\nre.match(r'word((?:x$)|y)', value)",
        "import re\nre.match(r'[]$]', value)",
        "import re\nre.match(r'[^]$]', value)",
    ],
)
def test_prefix_boundaries_do_not_become_whole_value_checks(source):
    assert _match_lines(ast.parse(source)) == []


@pytest.mark.parametrize(
    "body",
    [
        "def f():\n RX = re.compile('^x$')\nRX.match(v)",
        "class C:\n RX = re.compile('^x$')\n def f(self):\n  RX.match(v)",
        "def init():\n global RX\n RX = re.compile('^x$')\n"
        "def o():\n RX = re.compile('prefix')\n def i():\n  global RX\n  RX.match(v)",
        "def o():\n RX = None\n def i():\n  nonlocal RX\n  RX = re.compile('^x$')\n RX.match(v)",
        "class C: pass\nC.RX = re.compile('prefix')\ndef f():\n global C\n"
        " C.RX = re.compile('^x$')\n return C.RX.match(v)",
        "RX = re.compile('^x$')\n[RX.match(v) for RX in [RX]]",
        "RX = re.compile('^x$')\nRX = re.compile('prefix')\nRX.match(v)",
        "if (RX := re.compile('^x$')):\n RX.match(v)",
    ],
    ids=[
        "function-local",
        "class-body",
        "declared-global",
        "declared-nonlocal",
        "attribute-of-a-global",
        "comprehension-target",
        "rebound",
        "walrus",
    ],
)
def test_one_unsafe_binding_makes_the_name_unsafe_in_the_whole_module(body):
    source = "import re\nRX = re.compile('prefix')\n" + body
    compile(source, "<row>", "exec")
    assert _match_lines(ast.parse(source)) == [len(source.splitlines())]


def test_another_name_in_the_module_keeps_its_prefix_match():
    source = "import re\nRX = re.compile('^x$')\nHEAD = re.compile('x')\nHEAD.match(v)"
    assert _match_lines(ast.parse(source)) == []


@pytest.mark.parametrize(
    "function, pattern, value",
    [
        ("_guard_form", "_GUARD_PLAIN_LEAD", "override "),
        ("_guard_definitions", "_GUARD_PLAIN_LEAD", "override "),
        ("_guard_definitions", "_RULE_HEAD", "deploy:"),
    ],
)
def test_guard_whole_value_sites_refuse_a_trailing_newline(function, pattern, value):
    """Exercise the bound matcher each site uses before line normalization."""
    import check_structure as cs

    tree = ast.parse((_ROOT / "scripts/check_structure.py").read_text("utf-8"))
    owner = next(node for node in tree.body if getattr(node, "name", None) == function)
    calls = [
        node.func
        for node in ast.walk(owner)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == pattern
    ]
    assert len(calls) == 1, calls
    matcher = getattr(getattr(cs, pattern), calls[0].attr)
    assert matcher(value), (function, pattern, value)
    assert matcher(value + "\n") is None, (function, pattern, value)
