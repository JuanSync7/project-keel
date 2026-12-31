"""
title: Integration — a comment explains the code, it does not report a change
kind: tests
layer: n/a
summary: Fails a code comment that opens by reporting a change, such as "now uses X" or "Fixed the off-by-one". The commit message already carries that; the comment should say why the code is as it is (docs/guides/python-style.md section 2).

The phrases come from config/project.json `change_comments.phrases` and match whole
words, so "nowhere else" is no finding. A letter, a digit, `_` or `-` continues a word,
for a phrase and for a word directive. Only a comment that opens a thought is judged.
One that starts with a `change_comments.directives` entry is an instruction to a tool
and is skipped.

A walk with no file or no comment fails. It cannot see a phrase in mid-sentence, or a
change reported in other words.

test_change_comment_gate_proof.py plants each fault and stays in the template.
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
