"""
title: Integration — the change-comment gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate test_change_comment_gate.py can fail: a comment that opens with a change phrase is reported, and an unreadable list is an error. The gate itself, test_change_comment_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

from test_change_comment_gate import (  # noqa: E402
    _BLOCK,
    change_findings,
    opening_phrase,
)

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


# --- fixtures: each rule can fail ---------------------------------------------------

_LISTS_FIXTURE = {
    "phrases": ["now", "fixed", "new:"],
    "directives": ["!", "type:", "noqa"],
}


def _project(tmp_path, text, lists=None):
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    (root / "src").mkdir()
    block = _LISTS_FIXTURE if lists is None else lists
    (root / st.CONFIG).write_text(json.dumps({_BLOCK: block}), encoding="utf-8")
    (root / "src" / "mod.py").write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    "text, line, phrase",
    [
        ("# now uses X\nx = 1\n", 1, "now"),
        ("x = 1  # Fixed the off-by-one\n", 1, "fixed"),
        ("x = 1\n#    NOW, the cache\n", 2, "now"),
        ("# New: a second reader\n", 1, "new:"),
        ("# now\n", 1, "now"),
        ("# The reader is shared.\n# Now the cache holds it.\n", 2, "now"),
        ("import os  # noqa: E402\n# now uses the cache\n", 2, "now"),
    ],
    ids=[
        "own line",
        "trailing",
        "indented and upper case",
        "phrase with punctuation",
        "phrase alone",
        "after a sentence ends",
        "after a trailing directive",
    ],
)
def test_a_comment_that_opens_with_a_change_phrase_is_a_finding(
    tmp_path, text, line, phrase
):
    findings = change_findings(_project(tmp_path, text))["findings"]
    assert findings == [
        "src/mod.py:%d: the comment opens with `%s`, which reports a change; say "
        "why the code is as it is, and leave the change to the commit message"
        % (line, phrase)
    ], findings


@pytest.mark.parametrize(
    "text",
    [
        "# nowhere else holds the cache\n",
        "# The cache is read once, and\n# now the reader holds it\n",
        "x = '# now uses X'\n# the string above is no comment\n",
        "#!/usr/bin/env python3\n# the entry\n",
        "x = []  # type: list\n",
        "# fixedpoint: a second run changes nothing\n",
        "# fixed_point: a second run changes nothing\n",
        "# fixed-point: a second run changes nothing\n",
        "# now-playing selects the track\n",
    ],
    ids=[
        "not a whole word",
        "a continuation line",
        "inside a string",
        "a shebang",
        "a type comment",
        "longer word",
        "identifier",
        "hyphenated term",
        "hyphenated identifier",
    ],
)
def test_a_comment_that_explains_is_no_finding(tmp_path, text):
    result = change_findings(_project(tmp_path, text))
    assert result["findings"] == [] and result["comments"] > 0, result


@pytest.mark.parametrize(
    "lists",
    [
        None,
        {"phrases": [], "directives": ["!"]},
        {"phrases": ["now", " "], "directives": ["!"]},
        {"phrases": ["now"]},
        {"phrases": "now", "directives": ["!"]},
        {"phrases": ["now"], "directives": []},
        {"phrases": ["now"], "directives": [""]},
        {"phrases": ["now"], "directives": [" "]},
    ],
)
def test_a_malformed_block_is_an_error_not_a_pass(tmp_path, lists):
    root = _project(tmp_path, "# a comment\n")
    manifest = {} if lists is None else {_BLOCK: lists}
    (root / st.CONFIG).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(st.SourceTreeError, match=_BLOCK):
        change_findings(root)


def test_a_tree_with_no_comment_is_an_error_not_a_pass(tmp_path):
    with pytest.raises(st.SourceTreeError) as caught:
        change_findings(_project(tmp_path, "x = 1\n"))
    assert str(caught.value) == "%s/proj: no comment to judge -- zero items" % tmp_path


def test_a_tree_with_no_python_file_is_an_error_not_a_pass(tmp_path):
    root = _project(tmp_path, "")
    (root / "src" / "mod.py").unlink()
    with pytest.raises(st.SourceTreeError) as caught:
        change_findings(root)
    assert str(caught.value) == "%s: no Python file to judge -- zero items" % root


@pytest.mark.parametrize("directive", ["pragma", "noqa", "region"])
def test_a_directive_prefix_does_not_hide_a_different_word(directive):
    word = directive + "tic"
    assert opening_phrase("# " + word, (word,), (directive,)) == word


@pytest.mark.parametrize("suffix", ["", ": details", " details"])
def test_a_whole_directive_is_skipped(suffix):
    assert opening_phrase("# pragma" + suffix, ("pragma",), ("pragma",)) is None
