"""
title: Unit — exit_line splits a child's stderr at the line that says how it ended
kind: tests
layer: n/a
summary: tests/exit_line.py read returns the text above the last line and that line's program, code, name and meaning, and fails on an empty stderr, a last line of another shape, one with no newline, a name that is not the code's, a success named as a wrapped status, and a blank meaning.
@covers tests/exit_line.py
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import exit_line

pytestmark = pytest.mark.unit


def test_read_splits_the_text_above_from_the_parts_of_the_last_line():
    assert exit_line.read("note\nt.py: exit 1 FAILED: a: b; c\n") == (
        "note\n",
        "t.py",
        1,
        "FAILED",
        "a: b; c",
    )
    assert exit_line.read("t.sh: exit 0 OK: fine\n").before == ""
    assert exit_line.read("t.py: exit 2 PASSED_THROUGH: x\n").code == 2
    assert exit_line.read("t.py: exit 77 UNLISTED: x\n").name == "UNLISTED"


@pytest.mark.parametrize(
    "stderr",
    [
        "",
        "a: b; c\n",
        "t.py: exit 0 OK: fine\nmore\n",
        "t.py: exit 0 OK: fine",
        "t.py: exit 1 USAGE: a\n",
        "t.py: exit 77 FAILED: a\n",
        "t.py: exit 0 PASSED_THROUGH: a\n",
        "t.py: exit 1 FAILED:  \n",
    ],
)
def test_read_refuses_a_stderr_that_does_not_end_on_an_exit_line(stderr):
    with pytest.raises(AssertionError):
        exit_line.read(stderr)
