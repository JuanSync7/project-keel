"""
title: Exit line — a child's stderr split at the last line that says how it ended
summary: read(stderr) splits what a process wrote into the text before its last line and that line's parts, `<prog>: exit <code> <NAME>: <meaning>` as scripts/exit_codes.py and scripts/exit_codes.sh print it, and fails when the last line is anything else, when NAME is not the code's own in ExitCode, or when the meaning is blank. A test that compares a child's stderr compares `before` or `meaning` with what it expects, so no comparison has to allow for a line it did not name. The shape is written here a second time on purpose: a helper that printed another one would fail. tests/unit/test_exit_line.py holds each refusal.
"""

import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from exit_codes import ExitCode

_LINE = re.compile(r"(?P<prog>\S+): exit (?P<code>\d+) (?P<name>[A-Z_]+): (?P<said>.+)")
# A status no member of ExitCode carries, or one a wrapped tool chose.
_OTHER = ("PASSED_THROUGH", "UNLISTED")

# *before* is the stderr text above the last line, *meaning* that line's text.
Ending = collections.namedtuple("Ending", "before prog code name meaning")


def read(stderr):
    """The Ending *stderr* closes with. AssertionError when its last line is
    not one an exit helper prints."""
    lines = stderr.splitlines(keepends=True)
    last = lines[-1] if lines else ""
    found = _LINE.fullmatch(last.rstrip("\n"))
    assert found and last.endswith("\n"), "the last stderr line is no exit line: %r" % (
        stderr[-2000:],
    )
    code, name, said = int(found["code"]), found["name"], found["said"]
    own = {int(m): m.name for m in ExitCode}.get(code)
    assert name == own or (name in _OTHER and code), last
    assert said.strip(), "the exit line says nothing: %r" % last
    return Ending("".join(lines[:-1]), found["prog"], code, name, said)
