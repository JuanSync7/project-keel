"""
title: Unit — generic-solution advisor literal collection
kind: tests
layer: n/a
summary: Assertion operands that are expressions contribute no literal answer keys; supported literal values are collected through the Python AST.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_generic as cg  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("parent", ["ordinary", "data", "fixtures"])
def test_data_classification_depends_only_on_the_checkout(
    tmp_path, monkeypatch, parent
):
    root = tmp_path / parent / "checkout"
    monkeypatch.setattr(cg, "ROOT", str(root))

    assert not cg._is_data_module(str(root / "src" / "logic.py"))
    assert cg._is_data_module(str(root / "src" / "data" / "values.py"))
    assert cg._is_data_module(str(root / "src" / "fixtures" / "values.py"))
    assert cg._is_data_module(str(root / "src" / "values_data.py"))


@pytest.mark.parametrize(
    "source",
    [
        "assert actual == expected\n",
        "assert actual.value == expected[0]\n",
        "self.assertEqual(actual(), expected)\n",
    ],
)
def test_nonliteral_assertion_operands_are_not_answer_keys(tmp_path, source):
    (tmp_path / "test_example.py").write_text(source, encoding="utf-8")

    assert cg.collect_expected(str(tmp_path)) == {}


@pytest.mark.parametrize(
    "expression, expected",
    [
        ('"answer/key-42"', {"answer/key-42"}),
        ("42", {42}),
        ("4.25", {4.25}),
        ("True", set()),
        ("None", set()),
        ("b'bytes'", set()),
        ("...", set()),
        ("2j", set()),
    ],
)
def test_assertions_collect_only_supported_literals(
    tmp_path, monkeypatch, expression, expected
):
    monkeypatch.setattr(cg, "ROOT", str(tmp_path))
    (tmp_path / "test_example.py").write_text(
        "assert actual == " + expression + "\n", encoding="utf-8"
    )

    assert cg.collect_expected(str(tmp_path)) == {
        value: {"test_example.py:1"} for value in expected
    }


@pytest.mark.parametrize("side", ["src", "tests"])
@pytest.mark.parametrize("contents", [None, "def broken(", b"\xff"])
@pytest.mark.parametrize("args", [[], ["--json"]])
def test_empty_or_unusable_scan_never_reports_clean(
    tmp_path, monkeypatch, capsys, side, contents, args
):
    monkeypatch.setattr(cg, "ROOT", str(tmp_path))
    for dirname in ("src", "tests"):
        (tmp_path / dirname).mkdir()
        if dirname != side or contents is not None:
            value = contents if dirname == side else "pass\n"
            path = tmp_path / dirname / "example.py"
            path.write_bytes(value if isinstance(value, bytes) else value.encode())
    assert cg.main(args) == ExitCode.NOTHING_JUDGED
    output = capsys.readouterr()
    assert "no hardcoded answer keys" not in output.out
    assert side in output.err


@pytest.mark.parametrize("args", [[], ["--json"]])
def test_clean_scan_reports_coverage_and_skips(tmp_path, monkeypatch, capsys, args):
    monkeypatch.setattr(cg, "ROOT", str(tmp_path))
    for dirname in ("src", "tests"):
        (tmp_path / dirname).mkdir()
        (tmp_path / dirname / "example.py").write_text("pass\n", encoding="utf-8")
        (tmp_path / dirname / "bad.py").write_text("def broken(", encoding="utf-8")
    assert cg.main(args) == ExitCode.OK
    output = capsys.readouterr()
    coverage = output.err if args else output.out
    assert "src: 1 parsed, 1 skipped" in coverage
    assert "tests: 1 parsed, 1 skipped" in coverage
    if args:
        assert json.loads(output.out) == []


@pytest.mark.parametrize(
    "source",
    [
        "assert actual == {'outer': [[['golden answer/42']]]}\n",
        "EXPECTED = {'outer': ['golden answer/42']}\nassert actual == EXPECTED\n",
        "EXPECTED: str = 'golden answer/42'\nassert actual == EXPECTED\n",
        "@pytest.mark.parametrize('given,expected', [('input', 'golden answer/42')])\ndef test_it(given, expected): assert f(given) == expected\n",
        "@pytest.mark.parametrize(argnames='expected', argvalues=[pytest.param('golden answer/42', id='label')])\ndef test_it(expected): assert f() == expected\n",
        "mock.assert_called_with(result={'outer': ['golden answer/42']})\n",
    ],
)
def test_golden_shapes_contribute_expected_literals(tmp_path, source):
    (tmp_path / "test_example.py").write_text(source, encoding="utf-8")
    assert "golden answer/42" in cg.collect_expected(str(tmp_path))


def test_recursive_bindings_terminate_and_messages_are_not_goldens(tmp_path):
    (tmp_path / "test_example.py").write_text(
        "A = B\nB = A\nassert actual == A\n"
        "self.assertEqual(actual, unknown, 'message only/42')\n",
        encoding="utf-8",
    )
    assert cg.collect_expected(str(tmp_path)) == {}


def test_allcaps_lookup_tables_are_logic_but_data_registries_are_exempt(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(cg, "ROOT", str(tmp_path))
    for dirname in ("src", "tests"):
        (tmp_path / dirname).mkdir()
    (tmp_path / "tests" / "test_it.py").write_text(
        "assert actual == 'golden answer/42'\n", encoding="utf-8"
    )
    for name in ("logic.py", "values_data.py"):
        (tmp_path / "src" / name).write_text(
            "ANSWERS = {'input': 'golden answer/42'}\n", encoding="utf-8"
        )
    findings, _, _ = cg.find()
    assert len(findings) == 1
    assert findings[0]["src"] == ["src/logic.py:1"]


@pytest.mark.parametrize(
    "source",
    [
        "@pytest.mark.parametrize('given,want', [('input value/1', 'golden answer/42')])\n"
        "def test_it(given, want):\n    assert f(given) == want\n",
        "@pytest.mark.parametrize(['want', 'given'], [('golden answer/42', 'input value/1')])\n"
        "def test_it(given, want):\n    assert f(given) == {'key': [want]}\n",
        "CASES = [pytest.param('input value/1', 'golden answer/42', id='one')]\n"
        "@pytest.mark.parametrize('given,want', CASES)\n"
        "def test_it(given, want):\n    self.assertEqual(f(given), want.name)\n",
        "@pytest.mark.parametrize('given,want', [('input value/1', 'golden answer/42')])\n"
        "class TestIt:\n    def test_it(self, given, want):\n"
        "        mock.assert_called_once_with(want['key'])\n",
    ],
)
def test_only_the_expected_parameters_are_goldens(tmp_path, source):
    (tmp_path / "test_example.py").write_text(source, encoding="utf-8")
    found = cg.collect_expected(str(tmp_path))
    assert "golden answer/42" in found
    assert "input value/1" not in found


@pytest.mark.parametrize(
    "table",
    [
        "ANSWERS = frozenset({'golden answer/42'})\n",
        "ANSWERS = dict(input='golden answer/42')\n",
        "ANSWERS = MappingProxyType({'input': 'golden answer/42'})\n",
        "ANSWERS = tuple(['golden answer/42'])\n",
        "ANSWER = 'golden answer/42'\n",
    ],
)
def test_only_a_scalar_constant_is_exempt(tmp_path, table):
    (tmp_path / "logic.py").write_text(table, encoding="utf-8")
    occurrences, _ = cg.collect_src(str(tmp_path))
    assert ("golden answer/42" in occurrences) is not table.startswith("ANSWER =")


@pytest.mark.parametrize("args", [[], ["--json"]])
def test_tests_without_expected_values_say_so(tmp_path, monkeypatch, capsys, args):
    monkeypatch.setattr(cg, "ROOT", str(tmp_path))
    for dirname in ("src", "tests"):
        (tmp_path / dirname).mkdir()
        (tmp_path / dirname / "example.py").write_text("pass\n", encoding="utf-8")
    assert cg.main(args) == ExitCode.OK
    output = capsys.readouterr()
    said = output.err if args else output.out
    assert "no expected values" in said
    assert "no hardcoded answer keys" not in output.out
    if args:
        assert json.loads(output.out) == []


@pytest.mark.parametrize(
    "case, read",
    [
        ("{'given': 'input value/1', 'want': 'golden answer/42'}", "case['want']"),
        ("('input value/1', 'golden answer/42')", "case[1]"),
        (
            "{'given': 'input value/1', 'want': {'key': 'golden answer/42'}}",
            "case['want']['key']",
        ),
    ],
)
def test_only_the_compared_fields_of_a_case_are_goldens(tmp_path, case, read):
    source = (
        "@pytest.mark.parametrize('case', [%s])\n"
        "def test_it(case):\n    assert f(case[0]) == %s\n" % (case, read)
    )
    (tmp_path / "test_example.py").write_text(source, encoding="utf-8")
    found = cg.collect_expected(str(tmp_path))
    assert "golden answer/42" in found
    assert "input value/1" not in found


_CASE = "{'want': 'golden answer/42'}"


@pytest.mark.parametrize(
    "case, read",
    [
        (_CASE, "case"),
        (_CASE, "case[key]"),
        (_CASE, "case['absent']"),
        # What a key or a position holds is unknown beside unpacking.
        ("{'want': 'old', **{'want': 'golden answer/42'}}", "case['want']"),
        ("{'want': 'old', KEY: 'golden answer/42'}", "case['want']"),
        ("(*NONE, 'golden answer/42', 'old')", "case[0]"),
    ],
)
def test_a_field_that_cannot_be_picked_keeps_the_whole_case(tmp_path, case, read):
    source = (
        "@pytest.mark.parametrize('case', [%s])\n"
        "def test_it(case):\n    assert f() == %s\n" % (case, read)
    )
    (tmp_path / "test_example.py").write_text(source, encoding="utf-8")
    assert "golden answer/42" in cg.collect_expected(str(tmp_path))
