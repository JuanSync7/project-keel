"""
title: Integration — the documents-of-the-Makefile gate goes red on each planted fault
kind: tests
layer: n/a
summary: Proves that the gate on what documents say of the Makefile reads a goal list in every form, keeps a decided ADR out, and fails a planted claim that the suite runs without parallel workers. The gate itself, test_makefile_docs_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

from test_makefile_docs_gate import (  # noqa: E402
    _frozen_record,
    _runs_workers,
    _verify_goal_lists,
    markdown_docs,
    unused_xdist_findings,
)

pytestmark = pytest.mark.integration


_GOALS = ["check-all", "lint", "test", "trace", "eval"]
_TARGETS = _GOALS + ["fmt", "secrets-install"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("make verify   # check-all + lint + test + trace + eval", [(1, _GOALS)]),
        ("make verify   # check-all + lint + test + trace", [(1, _GOALS[:4])]),
        ("make verify (check-all + lint + test + trace + eval)", [(1, _GOALS)]),
        (
            "| Full gate | `make verify` | `check-all`, `lint`, `test` and `trace` |",
            [(1, _GOALS[:4])],
        ),
        (
            "intro\n\nThe `verify` recipe runs each goal (`check-all`,\n"
            "`lint`, `test`, `trace` or `eval`) in order.",
            [(3, _GOALS)],
        ),
        (
            "- `make verify` runs `make check-all`, `make lint` and `make test`.",
            [(1, _GOALS[:3])],
        ),
        ("A goal such as `trace` or `eval` reports no counts to `make verify`.", []),
        ("CI runs `check-all`, `lint`, `test` and `trace` as separate steps.", []),
        ("`make verify` runs\n\n`check-all`, `lint`, `test` and `trace`.", []),
        ("`make verify`\n```\ncheck-all, lint, test, trace\n```", []),
        ("make verify: lint, types and tests, then fmt and secrets-install.", []),
        ("Run make verify (lint + test) first.", [(1, ["lint", "test"])]),
        ("make verify   # check-all + lint", [(1, ["check-all", "lint"])]),
        (
            "make verify   # check-all + pytest + lint + test + trace + eval",
            [(1, ["check-all", "pytest", "lint", "test", "trace", "eval"])],
        ),
        (
            "| Full gate | `make verify` | `check-all`, `pytest`, `lint` and `test` |",
            [(1, ["check-all", "pytest", "lint", "test"])],
        ),
    ],
    ids=[
        "plus-comment",
        "stale-plus-comment",
        "bare-in-parentheses",
        "table-row",
        "prose-across-lines",
        "list-item-make-prefixed",
        "an-example-of-a-few",
        "a-paragraph-not-naming-verify",
        "a-list-past-a-blank-line",
        "a-fenced-line-not-naming-verify",
        "english-words-not-a-list",
        "a-short-list-in-verifys-parentheses",
        "a-short-list-in-verifys-comment",
        "a-comment-list-with-a-word-no-target-is",
        "a-backticked-list-with-a-word-no-target-is",
    ],
)
def test_the_goal_list_reader_reads_a_list_in_any_form_beside_verify(text, expected):
    """The reader the drift test relies on: a `+`, comma, `and` or `or` list
    reads the same in a code line, a table row, a list item and a paragraph
    across a line break, and a stale list (one goal short) is still read; a
    list in verify's parentheses or comment is read at any length, and a list
    carrying a word no target has is read whole; an example of a few goals, a
    list in a unit that does not name verify, and English words that share a
    target's name are not."""
    assert list(_verify_goal_lists(text, _TARGETS, _GOALS)) == expected


@pytest.mark.parametrize(
    "frontmatter, frozen",
    [
        ({"kind": "adr", "status": "accepted"}, True),
        ({"kind": "adr", "status": "superseded"}, True),
        ({"kind": "adr", "status": "deprecated"}, True),
        ({"kind": "adr", "status": "proposed"}, False),
        ({"kind": "adr", "status": "draft"}, False),
        ({"kind": "adr", "status": "template"}, False),
        ({"kind": "design", "status": "accepted"}, False),
        ({"kind": "guide", "status": "stable"}, False),
    ],
    ids=lambda v: v if isinstance(v, bool) else "%(kind)s-%(status)s" % v,
)
def test_only_a_decided_adr_is_left_out_of_the_goal_list_check(frontmatter, frozen):
    """An ADR's decision text is never edited once accepted
    (docs/guides/doc-style.md §8), and a superseded or deprecated one was
    retired, not rewritten, so their goal lists and recipe quotes record a past
    recipe. A proposed or draft ADR is still being written and is held to the
    Makefile like every other document."""
    assert _frozen_record(frontmatter) is frozen


def test_a_planted_unused_xdist_claim_reds_only_while_make_test_passes_n():
    docs = markdown_docs()
    assert _runs_workers(), "make test passes no -n; the planted case proves nothing"
    assert unused_xdist_findings(docs, runs_workers=True) == [], (
        "the unplanted docs must be clean"
    )
    doc = sorted(docs)[0]
    planted = dict(docs)
    planted[doc] = docs[doc] + "\npytest-xdist is not\nused by the suite.\n"
    findings = unused_xdist_findings(planted, runs_workers=True)
    assert len(findings) == 1 and findings[0].startswith(doc + ":"), findings
    assert unused_xdist_findings(planted, runs_workers=False) == []
