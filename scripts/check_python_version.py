#!/usr/bin/env python3
"""
title: check_python_version — fail early on a too-old interpreter
summary: Reads project.requires-python from parsed pyproject.toml when tomllib or tomli is available, retaining a comment-safe best-effort literal fallback on older hosts, and fails clearly when the selected interpreter is too old. The source remains 3.6-safe. Uses the highest leading major/minor lower bound (>=, >, ~= or ==), never below the 3.10 fallback floor.

check_python_version.py - fail early when the selected project interpreter is too old.

The minimum Python is declared once, in pyproject.toml (`requires-python`); this
reads it (3.6-safe, optional TOML reader) and fails with a clear message when the selected
`python3` is older -- instead of letting pytest or application imports die later
with cryptic SyntaxErrors. Kept Python 3.6-compatible on purpose (no f-strings, no
annotations) so an old interpreter still reaches this message rather than crashing
on the syntax of the very guard meant to help it.
"""

import os
import re
import sys

from exit_codes import ExitCode, finish, report

_FALLBACK = (3, 10)


def required_min(root):
    """Return the (major, minor) floor from pyproject.toml requires-python.

    Uses the highest >=, >, ~= or == bound, ignoring upper bounds and exclusions.
    Reads the leading major/minor regardless of a version's suffix.
    Patch versions and strictness are outside this major/minor guard.
    Never goes below _FALLBACK, including when metadata declares no lower bound, so
    the guard is best-effort and never itself the thing that breaks a build.
    Without tomllib or tomli, scans literal assignment lines instead; check_M
    requires a TOML reader to judge policy.
    """
    try:
        with open(os.path.join(root, "pyproject.toml")) as fh:
            text = fh.read()
    except OSError:  # noqa: DROP001 -- this best-effort version guard uses the documented floor when project metadata cannot be read
        return _FALLBACK
    reader = None
    try:
        import tomllib

        reader = tomllib
    except ImportError:
        try:
            import tomli

            reader = tomli
        except ImportError:  # noqa: DROP001 -- old hosts retain the documented best-effort literal scanner
            pass
    if reader is None:
        match = re.search(
            r'(?m)^[ \t]*requires-python\s*=\s*(["\'])([^"\'\n]*)\1', text
        )
        requirement = match.group(2) if match else None
    else:
        try:
            data = reader.loads(text)
        except ValueError:  # noqa: DROP001 -- invalid metadata uses this best-effort guard's documented floor; check_M reports invalid TOML
            return _FALLBACK
        project = data.get("project")
        requirement = (
            project.get("requires-python") if isinstance(project, dict) else None
        )
    if not isinstance(requirement, str):
        return _FALLBACK
    bounds = []
    for clause in requirement.split(","):
        bound = re.match(
            r"\s*(?:>=|>|~=|==)\s*([0-9]+)(?:\.([0-9]+))?",
            clause,
        )
        if bound:
            bounds.append((int(bound.group(1)), int(bound.group(2) or 0)))
    return max([_FALLBACK] + bounds)


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    minimum = required_min(root)
    current = sys.version_info[:2]
    if current < minimum:
        return report(
            ExitCode.FAILED,
            "check_python_version: this project requires Python >=%d.%d" % minimum,
            "%s is %d.%d" % (sys.executable, current[0], current[1]),
            "point PY at a newer interpreter, e.g. `make PY=python3.11 test`, "
            "or create .venv (make picks up .venv/bin/python by itself)",
        )
    sys.stdout.write(
        "check_python_version: %s (%d.%d) satisfies >=%d.%d\n"
        % (sys.executable, current[0], current[1], minimum[0], minimum[1])
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
