"""
title: Integration — a comment explains the code, it does not report a change
kind: tests
layer: n/a
summary: Judges thought-opening Python comments through tests/source_tree.py and fails a configured change phrase at a whole-word boundary. Letters, digits, underscores and hyphens continue a word. Word directives require the same boundary; punctuation directives keep their tool syntax. Missing or malformed lists, zero Python files and zero comments fail loudly. Comments come from tokenize, so a # inside a string is excluded. A trailing comment, the first own-line comment in a run and a line after sentence-ending punctuation open thoughts; a trailing directive cannot hide the next own-line comment. The lists come from config/project.json change_comments.phrases and change_comments.directives. Continuation lines and mid-sentence change reports remain outside this heuristic. The gate enforces the comment discipline in docs/guides/python-style.md section 2; it judges no documentation prose.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

_BLOCK = "change_comments"
_LISTS = ("phrases", "directives")


def read_lists(root):
    """(phrases, directives) from config/project.json `change_comments`,
    lowercased. Raises SourceTreeError naming the block when either is not a
    non-empty list of non-blank strings: a gate with nothing to match passes
    everything."""
    path = Path(str(root)) / st.CONFIG
    try:
        block = json.loads(path.read_text(encoding="utf-8")).get(_BLOCK)
    except (OSError, ValueError) as exc:
        raise st.SourceTreeError("%s: cannot be read (%s)" % (st.CONFIG, exc)) from exc
    if not isinstance(block, dict):
        raise st.SourceTreeError("%s: no `%s` block" % (st.CONFIG, _BLOCK))
    out = []
    for key in _LISTS:
        values = block.get(key)
        if (
            not isinstance(values, list)
            or not values
            or not all(isinstance(v, str) and v.strip() for v in values)
        ):
            raise st.SourceTreeError(
                "%s: %s.%s is not a non-empty list of non-blank strings"
                % (st.CONFIG, _BLOCK, key)
            )
        out.append(tuple(v.lower() for v in values))
    return out[0], out[1]


def _opens_with(body, phrase):
    """Whether *phrase* ends before a word or identifier continues."""
    if not body.startswith(phrase):
        return False
    rest = body[len(phrase) :]
    return not rest or not (rest[0].isalnum() or rest[0] in "_-")


def opening_phrase(text, phrases, directives):
    """The phrase *text*, a comment, opens with as a whole word, else None.
    A comment that opens with a directive is never matched."""
    body = text.lstrip("#").lstrip().lower()
    if any(
        body.startswith(directive)
        if not directive[-1].isalnum()
        else _opens_with(body, directive)
        for directive in directives
    ):
        return None
    for phrase in phrases:
        if _opens_with(body, phrase):
            return phrase
    return None


def change_findings(root):
    """{files, comments, findings}: one finding per comment that opens with
    a change phrase."""
    phrases, directives = read_lists(root)
    files = st.python_files(root)
    if not files:
        raise st.SourceTreeError("%s: no Python file to judge -- zero items" % root)
    comments, findings = 0, []
    for relpath in files:
        for lineno, text in st.comment_starts(root, relpath):
            comments += 1
            phrase = opening_phrase(text, phrases, directives)
            if phrase is not None:
                findings.append(
                    "%s:%d: the comment opens with `%s`, which reports a change; "
                    "say why the code is as it is, and leave the change to the "
                    "commit message" % (relpath, lineno, phrase)
                )
    if not comments:
        raise st.SourceTreeError("%s: no comment to judge -- zero items" % root)
    return {"files": len(files), "comments": comments, "findings": sorted(findings)}


# --- the tree itself -------------------------------------------------------------


def test_no_comment_in_the_tree_reports_a_change():
    result = change_findings(_ROOT)
    assert not result["findings"], "\n".join(result["findings"])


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
