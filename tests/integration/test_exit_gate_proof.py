"""
title: Integration — a process ends only through the exit helper catches each planted fault
kind: tests
layer: n/a
summary: Proves that the two gates on how a script ends catch each planted fault, in Python and in shell: an exit that goes round the helper, a dropped status, a blank message or a wrong table row. The allowed forms must pass.

The gate itself, test_exit_gate.py, ships to projects; its proof stays in the template
(ADR K-0033). It also compares the hand-written Script/When table with the entry
scripts.
"""

import ast
import collections
import datetime
import json
import os
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import exit_code_table as et  # noqa: E402
import expiring_tier  # noqa: E402
from expiring_tier_data import CEILING  # noqa: E402
from test_exit_gate import (  # noqa: E402
    _SH_MAX_DEPTH,
    _helper_contract,
    _own_fix,
    _sh_name_uses,
    entry_findings,
    exit_form_findings,
    exit_helper_red,
    helper_findings,
    library_findings,
    shell_commands,
    shell_file_tiers,
    shell_findings,
)

import hermetic_git  # noqa: E402
import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


# --- the tree itself -------------------------------------------------------------


def script_table_findings(text, scripts):
    """Membership differences between the Script/When table and entry scripts."""
    table = cs._pipe_table(text, ("Script", "When"))
    if table is None:
        return ["no Script/When table was judged -- zero items"]
    named = [row[0].strip("`") for row in table[1]]
    if not scripts:
        return ["no script entry block was judged -- zero items"]
    findings = [
        "missing Script/When row: " + path for path in set(scripts) - set(named)
    ]
    findings.extend(
        "stale Script/When row: " + path for path in set(named) - set(scripts)
    )
    findings.extend(
        "duplicate Script/When row: " + path
        for path, count in collections.Counter(named).items()
        if count > 1
    )
    return sorted(findings)


def test_the_script_when_table_names_every_script_entry_and_only_those():
    if not (_ROOT / "copier.yml").is_file():
        pytest.skip("not a copier template — this is a generated project")
    guide, _target = et.load_policy(str(_ROOT))
    scripts = [
        path
        for path in st.python_files(_ROOT)
        if not path.startswith("tests/") and et.entry_blocks(st.parse(_ROOT, path))
    ]
    findings = script_table_findings(
        (_ROOT / guide).read_text(encoding="utf-8"), scripts
    )
    assert not findings, "\n".join(findings)


def shell_file_findings(text, relpath, known, quiet):
    """Every finding of the exit gate over one shell script: an ending not
    through the helper, a script that does not source the helper, and one
    that sources it but never ends through it. A CRLF line end is the one
    finding, because every other would follow from it."""
    return shell_file_tiers(text, relpath, known, quiet)[0]


def test_script_when_completeness_is_skipped_in_a_generated_project(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(sys.modules[__name__], "_ROOT", tmp_path)
    with pytest.raises(pytest.skip.Exception, match="not a copier template"):
        test_the_script_when_table_names_every_script_entry_and_only_those()


@pytest.mark.parametrize(
    "rows, scripts, expected",
    [
        (["one.py"], ["one.py"], []),
        (["one.py"], ["one.py", "two.py"], ["missing Script/When row: two.py"]),
        (["one.py", "two.py"], ["one.py"], ["stale Script/When row: two.py"]),
        (["one.py", "one.py"], ["one.py"], ["duplicate Script/When row: one.py"]),
        (["one.py"], [], ["no script entry block was judged -- zero items"]),
    ],
)
def test_script_when_membership_is_compared_in_both_directions(rows, scripts, expected):
    text = "| Script | When |\n|---|---|\n" + "".join(
        "| `%s` | 0: success |\n" % path for path in rows
    )
    assert script_table_findings(text, scripts) == expected


def test_a_missing_script_when_table_is_not_a_pass():
    assert script_table_findings("", ["one.py"]) == [
        "no Script/When table was judged -- zero items"
    ]


# --- fixtures: each check can fail -------------------------------------------------

_GOOD = (
    "import sys\n"
    "from exit_codes import ExitCode, finish, report\n"
    "\n"
    "def main():\n"
    "    if len(sys.argv) > 1:\n"
    "        return report(ExitCode.USAGE, 'tool: no', sys.argv[1], 'drop it')\n"
    "    return ExitCode.OK\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    finish(main())\n"
)
_GUIDE = "docs/guides/limits.md"
_MAKEFILE = "verify:\n\tpython scripts/tool.py\n"


_BASELINE = "config/gate-baseline.json"


def _tree(tmp_path, tool=_GOOD, extra=None, *, template=True):
    """A tree with the real helper, one gate script, and a current table: the
    template, or a project generated from it."""
    root = tmp_path / "proj"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "docs" / "guides").mkdir(parents=True)
    shutil.copy(str(_ROOT / et.HELPER), str(root / et.HELPER))
    if template:
        (root / "copier.yml").write_text("", encoding="utf-8")
    (root / "scripts" / "tool.py").write_text(tool, encoding="utf-8")
    for relpath, text in (extra or {}).items():
        (root / relpath).parent.mkdir(parents=True, exist_ok=True)
        (root / relpath).write_text(text, encoding="utf-8")
    (root / "Makefile").write_text(_MAKEFILE, encoding="utf-8")
    (root / "config" / "project.json").write_text(
        json.dumps(
            {
                et.BLOCK: {et.GUIDE_KEY: _GUIDE, et.TARGET_KEY: "verify"},
                "expiring_tier": {"baseline": _BASELINE, "expires": CEILING},
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (root / _GUIDE).write_text(
        "# Limits\n\n%s\n%s\n\nprose\n" % (et.BEGIN, et.END), encoding="utf-8"
    )
    return root


def _generate(root):
    assert et.main([], root=str(root)) == 0


def test_a_tree_that_ends_through_the_helper_has_no_finding(tmp_path):
    root = _tree(tmp_path)
    _generate(root)
    result = helper_findings(root)
    assert result == {"files": 2, "entries": 1, "findings": []}
    assert et.table_findings(str(root)) == []


_EXIT_FORMS = {
    "os.abort": "import os\nos.abort()\n",
    "aliased os.abort": "import os as proc\nproc.abort()\n",
    "from os import abort": "from os import abort as stop\nstop()\n",
    "kill self": "import os\nos.kill(os.getpid(), 15)\n",
    "kill zero": "import os\nos.kill(0, 15)\n",
    "kill group": "import os\nos.kill(os.getpgrp(), 15)\n",
    "killpg self": "import os\nos.killpg(os.getpid(), 15)\n",
    "killpg zero": "import os\nos.killpg(0, 15)\n",
    "killpg group": "import os as proc\nproc.killpg(proc.getpgrp(), 15)\n",
    "imported kill self": "from os import kill, getpid\nkill(getpid(), 15)\n",
    "getattr os exit": "import os\ngetattr(os, '_exit')(1)\n",
    "getattr sys exit": "import sys as s\ngetattr(s, 'exit')(1)\n",
    "getattr builtins exit": "import builtins as b\ngetattr(b, 'quit')()\n",
    "getattr implicit builtins exit": "getattr(__builtins__, 'exit')()\n",
    "getattr os abort": "import os\ngetattr(os, 'abort')()\n",
    "parser error": (
        "import argparse\nparser = argparse.ArgumentParser()\nparser.error('bad')\n"
    ),
    "parser alias error": (
        "import argparse\np = argparse.ArgumentParser()\nq = p\nq.error('bad')\n"
    ),
    "parser subclass error": (
        "from argparse import ArgumentParser as Parser\n"
        "class Local(Parser):\n    pass\n"
        "class Child(Local):\n    pass\nChild().error('bad')\n"
    ),
    "sys.exit": "import sys\nsys.exit(1)\n",
    "sys.exit(main())": (
        "import sys\n\ndef main():\n    return 1\n\n"
        "if __name__ == '__main__':\n    sys.exit(main())\n"
    ),
    "aliased sys": "import sys as s\ns.exit(1)\n",
    "from sys import exit": "from sys import exit as leave\nleave(1)\n",
    "raise SystemExit": "raise SystemExit(2)\n",
    "raise SystemExit bare": "def f():\n    raise SystemExit\n",
    "SystemExit subclass": "class Stop(SystemExit):\n    pass\n",
    "SystemExit renamed": "Stop = SystemExit\n",
    "os._exit": "import os\nos._exit(3)\n",
    "from os import _exit": "from os import _exit\n",
    "exit builtin": "exit(1)\n",
    "quit builtin": "quit()\n",
    "argparse exit": "import argparse\nargparse.ArgumentParser().exit(2, 'no')\n",
    "builtins.SystemExit": "import builtins\nraise builtins.SystemExit(7)\n",
    "builtins aliased": "import builtins as b\nraise b.SystemExit(7)\n",
    "builtins.quit": "import builtins\nbuiltins.quit(7)\n",
    "__builtins__.SystemExit": "raise __builtins__.SystemExit(7)\n",
    "from builtins import SystemExit": (
        "from builtins import SystemExit as Stop\nraise Stop(7)\n"
    ),
    "from builtins import quit": "from builtins import quit as leave\nleave(7)\n",
    "a local raises": "def raises(exc):\n    raise exc\n\nraises(SystemExit)\n",
    "raised inside pytest.raises": (
        "import pytest\n\ndef f():\n    pytest.raises(ValueError, SystemExit(7))\n"
    ),
    "raised in an except type": (
        "def f(exc):\n    raise exc\n\n"
        "try:\n    pass\nexcept f(SystemExit(7)):\n    pass\n"
    ),
    "second import name": "from scripts.exit_codes import finish\n",
    "second import name 2": "import scripts.exit_codes\n",
    "second import name 3": "from scripts import exit_codes\n",
}


@pytest.mark.parametrize("form", sorted(_EXIT_FORMS))
def test_each_exit_form_outside_the_helper_is_a_finding(tmp_path, form):
    root = _tree(tmp_path, extra={"src/pkg/mod.py": _EXIT_FORMS[form]})
    findings = helper_findings(root)["findings"]
    assert findings, form
    assert all(f.startswith("src/pkg/mod.py:") for f in findings), findings
    # Green again once the exit is gone: the finding was the exit's, not the file's.
    (root / "src" / "pkg" / "mod.py").write_text("X = 1\n", encoding="utf-8")
    assert helper_findings(root)["findings"] == []


_SRC_ENTRY = (
    "import sys\n\ndef main():\n    return 3\n\n"
    "if __name__ == '__main__':\n    sys.exit(main())\n"
)


@pytest.mark.parametrize(
    "path, template, source, red",
    [
        ("src/tool/__main__.py", False, _SRC_ENTRY, 0),
        ("src/tool/__main__.py", True, _SRC_ENTRY, 1),
        ("api/tool.py", False, _SRC_ENTRY, 1),
        ("src/tool/a.py", False, _SRC_ENTRY.replace("(main())", "(3)"), 1),
        ("src/tool/a.py", False, _SRC_ENTRY.replace("return 3", "sys.exit(3)"), 1),
        ("src/tool/a.py", False, "import sys\n\nsys.exit(main())\n", 1),
        ("src/tool/a.py", False, "raise SystemExit(main())\n", 1),
    ],
)
def test_a_project_s_src_ends_with_sys_exit_in_its_entry_block_alone(
    tmp_path, path, template, source, red
):
    """An installed package has no scripts/, so `finish` cannot load there."""
    root = _tree(tmp_path, extra={path: source}, template=template)
    findings = _red(root)
    assert len(findings) == red, findings
    own = path.startswith("src/") and not template
    assert all(("`sys.exit(main())`" in f) == own for f in findings), findings


def _red(root):
    """The first gate's red Python lines as a reader sees them."""
    shell = {"findings": [], "held_status": []}
    return exit_helper_red(helper_findings(root)["findings"], shell, str(root))


_HELPED = "from exit_codes import ExitCode, fail, finish, passthrough, report\n"
_GUARD = "\nif __name__ == '__main__':\n    "


@pytest.mark.parametrize(
    "source",
    [
        "def main():\n    return 3\n" + _GUARD + "main()\n",
        "def run():\n    return 3\n" + _GUARD + "run()\n",
        "import argparse\np = argparse.ArgumentParser()\np.error('no')\n",
        "from scripts.exit_codes import finish\n",
        _HELPED + "\ndef main():\n    return ExitCode.OK\n" + _GUARD + "main()\n",
        _HELPED + "\ndef main():\n    return 3\n" + _GUARD + "finish(main())\n",
        _HELPED + "\ndef f():\n    finish(ExitCode.OK)\n",
        _HELPED + "\ndef f():\n    return report(ExitCode.USAGE, '', 'x', 'y')\n",
        _HELPED + "\ndef f():\n    return report(ExitCode.USAGE, 'x')\n",
        _HELPED + "\ndef f():\n    return ExitCode.NONE_SUCH\n",
    ],
)
def test_no_message_for_a_project_s_src_names_the_helper_as_the_fix(tmp_path, source):
    root = _tree(tmp_path, extra={"src/tool/a.py": source}, template=False)
    red = _red(root)
    assert red
    for line in red:
        fix = line.split(" -- ", 1)[1]
        assert "sys.exit(main())" in fix and "finish(" not in fix, line
        assert "return the member" not in fix and "say what failed" not in fix, line


def test_the_fix_a_src_entry_block_is_told_turns_it_green(tmp_path):
    source = "import sys\n\ndef main():\n    return 3\n" + _GUARD
    root = _tree(tmp_path, extra={"src/a.py": source + "main()\n"}, template=False)
    assert len(_red(root)) == 1
    (root / "src/a.py").write_text(source + "sys.exit(main())\n", encoding="utf-8")
    assert _red(root) == []


def test_an_exit_an_earlier_keel_recorded_under_src_still_only_warns(
    tmp_path, monkeypatch
):
    root = _tree(
        tmp_path, extra={"src/a.py": "import sys\nsys.exit(3)\n"}, template=False
    )
    entry = (
        "src/a.py: `.exit` ends the process here -- end the process through "
        "`finish(main())` (scripts/exit_codes.py)"
    )
    monkeypatch.setattr(expiring_tier, "run_today", lambda _root: datetime.date.min)
    (root / _BASELINE).write_text(
        json.dumps({"commit": "v1", "checks": {"exit-helper": [entry]}}),
        encoding="utf-8",
    )
    with pytest.warns(expiring_tier.ExpiringTierWarning, match=r"sys\.exit\(main"):
        assert _red(root) == []


def test_a_shared_src_module_is_told_the_same_fix(tmp_path):
    line = _own_fix(str(tmp_path))(
        "src/a.py:3: fail is imported by src/b.py, so it must raise or return, never "
        "end the process; return to the entry point and let it call finish"
    )
    assert "never end the process -- " in line and "call finish" not in line


def test_a_shell_script_under_src_keeps_the_shell_fix(tmp_path):
    line = "src/tool/go.sh:2: `exit 3` -- end through the shell helper"
    assert _own_fix(str(tmp_path))(line) == line


@pytest.mark.parametrize("usage", [1, None])
@pytest.mark.parametrize(
    "source",
    [
        "from argparse import ArgumentParser as Parser\nParser()\n",
        "import argparse\nclass Local(argparse.ArgumentParser):\n    pass\nLocal()\n",
    ],
)
def test_argparse_usage_must_match_the_documented_member(
    usage: int | None, source: str
) -> None:
    tree = ast.parse(source)
    findings = exit_form_findings(tree, "tool.py", usage)
    assert len(findings) == 1
    assert findings[0].startswith("tool.py:%d:" % len(source.splitlines()))
    assert "ExitCode.USAGE" in findings[0]


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.kill(child_pid, 15)\n",
        "import os\nos.killpg(child_group, 15)\n",
        "import os\ngetattr(os, 'path')\n",
        "import logging\nlogging.error('bad')\n",
        "import argparse\nargparse.ArgumentParser().parse_args()\n",
        "def refuse(parser):\n    parser.error('bad')\n",
        "import argparse\nclass Parser(argparse.ArgumentParser):\n"
        "    def refuse(self):\n        self.error('bad')\n",
        "raise RuntimeError('uncaught')\n",
    ],
)
def test_other_targets_and_standard_parser_exits_are_allowed(source: str) -> None:
    assert exit_form_findings(ast.parse(source), "tool.py") == []


_SELF_SIGNAL = "import os\nimport signal\n"


@pytest.mark.parametrize(
    ("relpath", "source", "found"),
    [
        ("tool.py", "def handler(signum, _f):\n    os.kill(os.getpid(), signum)\n", 0),
        ("tool.py", "for signum in pending:\n    os.kill(os.getpid(), signum)\n", 0),
        ("tool.py", "STOP = 15\nos.kill(os.getpid(), STOP)\n", 1),
        ("tool.py", "os.kill(os.getpid(), signal.SIGTERM)\n", 1),
        ("tests/test_a.py", "os.kill(os.getpid(), signal.SIGTERM)\n", 0),
        ("tests/test_a.py", "os.kill(os.getpid(), signal.SIGKILL)\n", 1),
        ("tests/test_a.py", "os.kill(os.getpid(), 15)\n", 1),
        (
            "tool.py",
            "SIG = 9\ndef other(SIG):\n    pass\nos.kill(os.getpid(), SIG)\n",
            1,
        ),
        ("tool.py", "for s in (signal.SIGKILL,):\n    os.kill(os.getpid(), s)\n", 1),
        ("tool.py", "for s in [9]:\n    os.kill(os.getpid(), s)\n", 1),
        ("tool.py", "for s in {signal.SIGTERM}:\n    os.kill(os.getpid(), s)\n", 1),
        ("tool.py", "for s in (9,):\n    pass\nos.kill(os.getpid(), s)\n", 1),
        ("tool.py", "def die(s=9):\n    os.kill(os.getpid(), s)\n", 1),
        ("tool.py", "def die(*, s=9):\n    os.kill(os.getpid(), s)\n", 1),
        ("tool.py", "def die(s):\n    os.killpg(0, s)\n", 1),
        ("tool.py", "def die(s):\n    os.kill(0, s)\n", 1),
        ("tests/test_a.py", "os.killpg(os.getpgrp(), signal.SIGTERM)\n", 1),
        (
            "tool.py",
            "def outer(s):\n    def inner():\n        os.kill(os.getpid(), s)\n",
            1,
        ),
        (
            "tool.py",
            "for s in pending:\n    def inner():\n        os.kill(os.getpid(), s)\n",
            1,
        ),
        ("tool.py", "for s in pending:\n    pass\nos.kill(os.getpid(), s)\n", 1),
        ("tool.py", "def die(*, s):\n    os.kill(os.getpid(), s)\n", 0),
        (
            "tool.py",
            "for s in dict.fromkeys(pending):\n    os.kill(os.getpid(), s)\n",
            0,
        ),
        ("tool.py", "def die(s, /):\n    os.kill(os.getpid(), s)\n", 0),
        ("tool.py", "async def die(s):\n    os.kill(os.getpid(), s)\n", 0),
        ("tool.py", "die = lambda s: os.kill(os.getpid(), s)\n", 0),
        ("tool.py", "die = lambda s=9: os.kill(os.getpid(), s)\n", 1),
        ("tool.py", "def die(s):\n    os.killpg(os.getpid(), s)\n", 1),
        ("tests/test_a.py", "os.kill(os.getpid(), thing.SIGTERM)\n", 1),
        (
            "tests/test_a.py",
            "from signal import SIGTERM as term\nos.kill(os.getpid(), term)\n",
            0,
        ),
        (
            "tests/test_a.py",
            "from signal import SIGKILL as stop\nos.kill(os.getpid(), stop)\n",
            1,
        ),
    ],
)
def test_a_received_signal_may_be_sent_on_but_a_chosen_one_ends_the_process(
    relpath: str, source: str, found: int
) -> None:
    tree = ast.parse(_SELF_SIGNAL + source)
    assert len(exit_form_findings(tree, relpath)) == found


@pytest.mark.parametrize(
    "source",
    [
        "try:\n    pass\nexcept SystemExit:\n    pass\n",
        "try:\n    pass\nexcept (ValueError, SystemExit) as e:\n    print(e.code)\n",
        "import pytest\n\ndef test_x():\n    with pytest.raises(SystemExit):\n        pass\n",
        "import pytest as pt\n\ndef test_x():\n    with pt.raises(SystemExit):\n        pass\n",
        "from pytest import raises\n\ndef test_x():\n"
        "    with raises((ValueError, SystemExit)):\n        pass\n",
        "import pytest\n\ndef test_x():\n"
        "    with pytest.raises(expected_exception=SystemExit):\n        pass\n",
        "import builtins\n\ntry:\n    pass\nexcept builtins.SystemExit:\n    pass\n",
        "x = 'sys.exit(1)'\nexit_code = 3\n",
    ],
)
def test_catching_or_expecting_an_exit_is_not_a_finding(tmp_path, source):
    root = _tree(tmp_path, extra={"tests/test_mod.py": source})
    assert helper_findings(root)["findings"] == []


# --- fixtures: os._exit in the child branch of a fork -----------------------------

_REPORTER = (
    "import contextlib\n"
    "import os\n"
    "import pty\n"
    "\n"
    "async def handler():\n"
    "    pid, fd = pty.fork()\n"
    "    if pid == 0:\n"
    "        with contextlib.suppress(OSError):\n"
    "            os.chdir('/')\n"
    "            env = {'A': '1'}\n"
    "            os.execvpe('sh', ['sh'], env)\n"
    "        os._exit(1)\n"
    "    return fd\n"
)
# The nearest accepted source: each refused row below changes one property of it.
_FORKED = (
    "import os\n"
    "\n"
    "def run():\n"
    "    pid = os.fork()\n"
    "    if pid == 0:\n"
    "        os._exit(1)  # finding\n"
    "    return pid\n"
)
_CHILD_TESTS = ("pid == 0", "0 == pid", "not pid")
_PARENT_TESTS = ("pid", "pid != 0", "0 != pid", "pid > 0", "0 < pid")


def _forked(body="os._exit(1)", *, test="pid == 0", head=""):
    """A function that forks and runs *body* where *test* says the child runs."""
    return (
        "import os\nimport pty\n\n%sdef run():\n    pid = os.fork()\n" % head
        + "    if %s:\n        %s\n    return pid\n" % (test, body)
    )


def _child_on_else(test, body="os._exit(1)"):
    """A function that forks and runs *body* in the else of *test*."""
    return (
        "import os\n\ndef run():\n    pid = os.fork()\n"
        "    if %s:\n        print(pid)\n    else:\n        %s\n    return pid\n"
        % (test, body)
    )


_ACCEPTED_CHILDREN = {
    "the reporter's async pty.fork shape": _REPORTER,
    "os.fork": _FORKED,
    "os.forkpty": (
        "import os\n\ndef run():\n    pid, fd = os.forkpty()\n"
        "    if pid == 0:\n        os._exit(1)\n    return fd\n"
    ),
    "pty.fork under an alias": (
        "import pty as p\nimport os\n\ndef run():\n    pid, fd = p.fork()\n"
        "    if not pid:\n        os._exit(1)\n    return fd\n"
    ),
    "os under an alias": (
        "import os as o\n\ndef run():\n    pid = o.fork()\n"
        "    if pid == 0:\n        o._exit(1)\n    return pid\n"
    ),
    "os also imported as a dotted module": (
        "import os\nimport os.path\n\ndef run():\n    pid = os.fork()\n"
        "    if pid == 0:\n        os._exit(1)\n    return pid\n"
    ),
    "an annotated fork assignment": (
        "import os\n\ndef run():\n    pid: int = os.fork()\n"
        "    if pid == 0:\n        os._exit(1)\n    return pid\n"
    ),
    "the call inside try and except": _forked(
        "try:\n            os.chdir('/')\n        except OSError:\n"
        "            os._exit(2)"
    ),
    "the call inside with": _forked(
        "with open('x') as f:\n            os._exit(len(f.name))"
    ),
    "the call inside for and while": _forked(
        "for _ in range(1):\n            while True:\n                os._exit(1)"
    ),
    "the call after another statement of the branch": _forked(
        "os.chdir('/')\n        os._exit(1)"
    ),
    "the fork at module level": (
        "import os\n\npid = os.fork()\nif pid == 0:\n    os._exit(1)\n"
    ),
    "the fork in a method": (
        "import os\n\nclass K:\n    def run(self):\n        pid = os.fork()\n"
        "        if pid == 0:\n            os._exit(1)\n"
    ),
    "import os.path alone binds the name os": _FORKED.replace(
        "import os\n", "import os.path\n"
    ),
    "import os twice": _FORKED.replace("import os\n", "import os\nimport os\n"),
    "import os inside a module level try": _FORKED.replace(
        "import os\n", "try:\n    import os\nexcept ImportError:\n    raise\n"
    ),
    "import os inside a module level if": _FORKED.replace(
        "import os\n", "if True:\n    import os\n"
    ),
    "import os in an except body": _FORKED.replace(
        "import os\n", "try:\n    pass\nexcept ImportError:\n    import os\n"
    ),
    "import os in a try else body": _FORKED.replace(
        "import os\n",
        "try:\n    pass\nexcept ImportError:\n    pass\nelse:\n    import os\n",
    ),
    "import os in a finally body": _FORKED.replace(
        "import os\n", "try:\n    pass\nfinally:\n    import os\n"
    ),
    "import os in a with body": _FORKED.replace(
        "import os\n", "with open('x'):\n    import os\n"
    ),
    "import os in a for body": _FORKED.replace(
        "import os\n", "for _ in range(1):\n    import os\n"
    ),
    "import os in a while body": _FORKED.replace(
        "import os\n", "while True:\n    import os\n    break\n"
    ),
}
_ACCEPTED_CHILDREN.update(
    ("the child test %r" % test, _forked(test=test)) for test in _CHILD_TESTS
)
_ACCEPTED_CHILDREN.update(
    ("the parent test %r with the child in else" % test, _child_on_else(test))
    for test in _PARENT_TESTS
)


def _check_accepted_children(rows):
    """Refuse a variant whose edit disappeared and left the plain fork."""
    assert rows, "no accepted child source -- zero items"
    for name, source in rows.items():
        assert name == "os.fork" or source != _FORKED, (
            "%s collapsed to the plain fork" % name
        )


_check_accepted_children(_ACCEPTED_CHILDREN)


def test_helper_contract_follows_new_helpers_and_message_arguments():
    tree = ast.parse(
        "import sys\n"
        "def _require_parts(problem, source, remedy):\n    pass\n"
        "def report(code, problem, source, remedy):\n    _require_parts(problem, source, remedy)\n"
        "def finish(result):\n    sys.exit(result)\n"
        "def fail(code, problem, source, remedy):\n    finish(report(code, problem, source, remedy))\n"
        "def fatal(code, problem, source, remedy):\n    fail(code, problem, source, remedy)\n"
        "def ordinary():\n    def nested():\n        sys.exit(1)\n    return nested\n"
    )
    parts, messages, endings = _helper_contract(tree)
    assert parts == ("problem", "source", "remedy")
    assert set(messages) == {"report", "fail", "fatal"}
    assert set(endings) == {"finish", "fail", "fatal"}


@pytest.mark.parametrize(
    "source, message",
    [
        ("", "no message validator"),
        ("def _require_parts():\n    pass\n", "validates no message part"),
        (
            "def _require_parts(what):\n    pass\ndef finish(result):\n    sys.exit(result)\n",
            "no message or ending helper",
        ),
        (
            "def _require_parts(what):\n    pass\ndef report(what):\n    _require_parts(what)\n",
            "no message or ending helper",
        ),
    ],
)
def test_an_incomplete_helper_contract_is_not_an_empty_inventory(source, message):
    with pytest.raises(AssertionError, match=message):
        _helper_contract(ast.parse(source))


def test_an_accepted_child_variant_cannot_collapse_to_the_plain_fork():
    with pytest.raises(AssertionError, match="variant.*plain fork"):
        _check_accepted_children({"os.fork": _FORKED, "variant": _FORKED})


def test_distinct_accepted_child_sources_are_allowed():
    _check_accepted_children({"os.fork": _FORKED, "variant": _REPORTER})


@pytest.mark.parametrize("name", sorted(_ACCEPTED_CHILDREN))
def test_os_exit_in_the_child_branch_of_a_fork_is_no_finding(name):
    findings = exit_form_findings(ast.parse(_ACCEPTED_CHILDREN[name]), "mod.py")
    assert findings == [], name


def _marked_line(source):
    """The 1-based line of the one line a refused source marks as its finding."""
    marked = [n for n, line in enumerate(source.splitlines(), 1) if "# finding" in line]
    assert len(marked) == 1, "one marked line per source, found %r" % marked
    return marked[0]


# {name: (the one property changed from the nearest accepted source, source)}
_REFUSED_CHILDREN = {
    "parent branch": (
        "the exit is in the body of 'if pid', the parent's",
        _FORKED.replace("pid == 0", "pid"),
    ),
    "parent branch of a pid != 0 test": (
        "the exit is in the body of 'if pid != 0', the parent's",
        _FORKED.replace("pid == 0", "pid != 0"),
    ),
    "else of the child test": (
        "the exit is in the else of 'if pid == 0', the parent's",
        _FORKED.replace(
            "    if pid == 0:\n        os._exit(1)  # finding\n",
            "    if pid == 0:\n        print(pid)\n    else:\n"
            "        os._exit(1)  # finding\n",
        ),
    ),
    "else of a negated child test": (
        "the exit is in the else of 'if not pid', the parent's",
        _child_on_else("not pid", "os._exit(1)  # finding"),
    ),
    "early return form": (
        "the parent returns inside 'if pid' and the child's code follows the if",
        "import os\n\ndef run():\n    pid = os.fork()\n    if pid:\n"
        "        return pid\n    os._exit(1)  # finding\n",
    ),
    "exit after an if pid with no else": (
        "'if pid' has no else, so the exit after it is in no child branch",
        "import os\n\ndef run():\n    pid = os.fork()\n    if pid:\n"
        "        print(pid)\n    os._exit(1)  # finding\n",
    ),
    "no fork": (
        "no fork assignment in the scope: pid is a parameter",
        "import os\n\ndef run(pid):\n    if pid == 0:\n"
        "        os._exit(1)  # finding\n",
    ),
    "pid from another call": (
        "pid is assigned from os.getpid, not a fork",
        _FORKED.replace("os.fork()", "os.getpid()"),
    ),
    "pid from a wrapped fork": (
        "the assigned value wraps the fork call in int()",
        _FORKED.replace("os.fork()", "int(os.fork())"),
    ),
    "fork imported by name": (
        "fork is a bare name from 'from os import fork'",
        _FORKED.replace("import os\n", "import os\nfrom os import fork\n").replace(
            "os.fork()", "fork()"
        ),
    ),
    "fork of another module": (
        "fork is called on a module that is neither os nor pty",
        _FORKED.replace("import os\n", "import os\nimport shutil\n").replace(
            "os.fork()", "shutil.fork()"
        ),
    ),
    "fork in another function": (
        "the fork is in one function and the if in another",
        "import os\n\ndef spawn():\n    pid = os.fork()\n    return pid\n\n"
        "def run(pid):\n    if pid == 0:\n        os._exit(1)  # finding\n",
    ),
    "fork in the enclosing function": (
        "the fork is in the enclosing function and the if in a nested def",
        "import os\n\ndef outer():\n    pid = os.fork()\n\n    def run():\n"
        "        if pid == 0:\n            os._exit(1)  # finding\n    return run\n",
    ),
    "fork after the if": (
        "the fork assignment follows the if in the source",
        "import os\n\ndef run():\n    if pid == 0:\n"
        "        os._exit(1)  # finding\n    pid = os.fork()\n    return pid\n",
    ),
    "fork under two targets": (
        "the fork assignment has two targets",
        _FORKED.replace("pid = os.fork()", "pid = other = os.fork()"),
    ),
    "pid in a three-name target": (
        "the pty.fork result is unpacked into three names",
        "import os\nimport pty\n\ndef run():\n    pid, fd, extra = pty.fork()\n"
        "    if pid == 0:\n        os._exit(1)  # finding\n    return fd\n",
    ),
    "pid second of the pair": (
        "the child's pid is the second element of the pty.fork pair",
        "import os\nimport pty\n\ndef run():\n    fd, pid = pty.fork()\n"
        "    if pid == 0:\n        os._exit(1)  # finding\n    return fd\n",
    ),
    "pid assigned twice": (
        "pid is assigned a second time before the if",
        _FORKED.replace("    if pid", "    pid = pid + 0\n    if pid"),
    ),
    "pid in an augmented assignment": (
        "pid is bound again by an augmented assignment",
        _FORKED.replace("    if pid", "    pid += 0\n    if pid"),
    ),
    "pid as a for target": (
        "pid is bound again as a for target",
        _FORKED.replace("    if pid", "    for pid in ():\n        pass\n    if pid"),
    ),
    "pid as a with target": (
        "pid is bound again by with-as",
        _FORKED.replace(
            "    if pid", "    with open('x') as pid:\n        pass\n    if pid"
        ),
    ),
    "pid by a walrus": (
        "pid is bound again by a walrus",
        _FORKED.replace("    if pid", "    (pid := 0)\n    if pid"),
    ),
    "pid by an except clause": (
        "pid is bound again by except-as",
        _FORKED.replace(
            "    if pid",
            "    try:\n        pass\n    except OSError as pid:\n        pass\n    if pid",
        ),
    ),
    "pid deleted": (
        "pid is deleted before the if",
        _FORKED.replace("    if pid", "    del pid\n    if pid"),
    ),
    "pid a parameter": (
        "pid is also a parameter of the function",
        _FORKED.replace("def run():", "def run(pid=0):"),
    ),
    "pid declared global": (
        "pid is declared global in the function",
        _FORKED.replace("    pid = os.fork()", "    global pid\n    pid = os.fork()"),
    ),
    "pid declared nonlocal": (
        "pid is declared nonlocal in the function",
        "import os\n\ndef outer():\n    pid = 1\n\n    def run():\n"
        "        nonlocal pid\n        pid = os.fork()\n        if pid == 0:\n"
        "            os._exit(1)  # finding\n    return run\n",
    ),
    "pid as a nested def name": (
        "a nested def is also named pid",
        _FORKED.replace("    if pid", "    def pid():\n        pass\n    if pid"),
    ),
    "combined test": (
        "the test is joined with 'and'",
        _FORKED.replace("pid == 0", "pid == 0 and os.getpid()"),
    ),
    "or test": (
        "the test is joined with 'or'",
        _FORKED.replace("pid == 0", "pid == 0 or os.getpid()"),
    ),
    "compare to another value": (
        "the test compares pid with 1",
        _FORKED.replace("pid == 0", "pid == 1"),
    ),
    "compare to false": (
        "the test compares pid with False, not the integer 0",
        _FORKED.replace("pid == 0", "pid == False"),
    ),
    "walrus in the test": (
        "the test holds a walrus",
        _FORKED.replace("pid == 0", "(code := pid) == 0"),
    ),
    "chained compare": (
        "the test is a chained comparison",
        _FORKED.replace("pid == 0", "0 == pid == 0"),
    ),
    "nested def": (
        "the call is in a def nested in the child branch",
        _forked("def leave():\n            os._exit(1)  # finding\n        leave()"),
    ),
    "nested async def": (
        "the call is in an async def nested in the child branch",
        _forked(
            "async def leave():\n            os._exit(1)  # finding\n        leave()"
        ),
    ),
    "lambda": (
        "the call is in a lambda in the child branch",
        _forked("leave = lambda: os._exit(1)  # finding"),
    ),
    "class": (
        "the call is in a class body in the child branch",
        _forked("class Leave:\n            os._exit(1)  # finding"),
    ),
    "helper function": (
        "the child branch calls a helper that holds the exit",
        "import os\n\ndef die():\n    os._exit(1)  # finding\n\ndef run():\n"
        "    pid = os.fork()\n    if pid == 0:\n        die()\n    return pid\n",
    ),
    "bare reference": (
        "os._exit is bound to a name instead of called",
        _forked("leave = os._exit  # finding"),
    ),
    "reference as an argument": (
        "os._exit is passed as an argument instead of called",
        _forked("print(os._exit)  # finding"),
    ),
    "from os import _exit": (
        "the module also imports _exit by name, which no shape accepts",
        _FORKED.replace(
            "import os\n", "import os\nfrom os import _exit  # finding\n"
        ).replace("os._exit(1)  # finding", "os._exit(1)"),
    ),
    "os name rebound": (
        "the name os is assigned again after the import",
        _FORKED + "os = None\n",
    ),
    "os name rebound by another import": (
        "the name os is also bound to another module",
        _FORKED.replace("import os\n", "import os\nimport sys as os\n"),
    ),
    "os a parameter": (
        "os is a parameter of the function",
        _FORKED.replace("def run():", "def run(os):"),
    ),
    "os not imported": (
        "the module never imports os",
        _FORKED.replace("import os\n", ""),
    ),
    "sys.exit in the child": (
        "the child ends with sys.exit",
        _forked("sys.exit(1)  # finding", head="import sys\n"),
    ),
    "builtin exit in the child": (
        "the child ends with the builtin exit",
        _forked("exit(1)  # finding"),
    ),
    "builtin quit in the child": (
        "the child ends with the builtin quit",
        _forked("quit()  # finding"),
    ),
    "SystemExit in the child": (
        "the child raises SystemExit",
        _forked("raise SystemExit(1)  # finding"),
    ),
    "argparse exit in the child": (
        "the child calls an argparse parser's exit",
        _forked(
            "argparse.ArgumentParser().exit(2)  # finding", head="import argparse\n"
        ),
    ),
    # Rows below: the module name (rule R6) and the pid binding count (rule R7).
    "os imported only in another function": (
        "import os is only inside def load(), not in the module scope",
        "def load():\n    import os\n\n" + _FORKED.replace("import os\n\n", ""),
    ),
    "os imported only in the same function": (
        "import os is only inside run(), not in the module scope",
        _FORKED.replace("import os\n\n", "").replace(
            "    pid = os.fork()", "    import os\n    pid = os.fork()"
        ),
    ),
    "os imported only in a class body": (
        "import os is only inside a class body, not in the module scope",
        _FORKED.replace("import os\n", "class K:\n    import os\n"),
    ),
    "a star import beside import os": (
        "the module has a from-import of *, which may rebind os",
        _FORKED.replace("import os\n", "import os\nfrom evil import *\n"),
    ),
    "os also bound by a function parameter": (
        "a function elsewhere takes a parameter named os",
        _FORKED + "\ndef other(os):\n    return os\n",
    ),
    "os declared global without a rebind": (
        "a function declares global os; refused on purpose, the gate does not "
        "judge whether it rebinds",
        _FORKED + "\ndef other():\n    global os\n    return os\n",
    ),
    "pid rebound by nonlocal in a nested def": (
        "a nested def declares nonlocal pid and rebinds it",
        _FORKED.replace(
            "    if pid",
            "    def poke():\n        nonlocal pid\n        pid = 5\n    if pid",
        ),
    ),
    "pid rebound by global in a nested def at module level": (
        "the fork is at module level and a function declares global pid",
        "import os\n\ndef poke():\n    global pid\n    pid = 5\n\n"
        "pid = os.fork()\nif pid == 0:\n    os._exit(1)  # finding\n",
    ),
    "pid walrus in a nested def default": (
        "a nested def default holds a walrus on pid",
        _FORKED.replace(
            "    if pid", "    def poke(x=(pid := 5)):\n        pass\n    if pid"
        ),
    ),
    "pid walrus in a nested def decorator": (
        "a nested def decorator holds a walrus on pid",
        _FORKED.replace(
            "    if pid",
            "    @(pid := print)\n    def poke():\n        pass\n    if pid",
        ),
    ),
    "pid walrus in a lambda default": (
        "a lambda default holds a walrus on pid",
        _FORKED.replace("    if pid", "    poke = lambda x=(pid := 5): x\n    if pid"),
    ),
    "pid walrus in a class base list": (
        "a class base list holds a walrus on pid",
        _FORKED.replace(
            "    if pid", "    class K((pid := object)):\n        pass\n    if pid"
        ),
    ),
    "pid a local of a nested def": (
        "a nested def has its own local named pid; refused on purpose, the count "
        "does not stop at a nested scope",
        _FORKED.replace(
            "    if pid",
            "    def poke():\n        pid = 5\n        return pid\n    if pid",
        ),
    ),
    "pid a parameter of a nested def": (
        "a nested def takes a parameter named pid; refused on purpose, the count "
        "does not stop at a nested scope",
        _FORKED.replace(
            "    if pid", "    def poke(pid):\n        return pid\n    if pid"
        ),
    ),
    "pid a parameter of any def when the fork is at module level": (
        "the fork is at module level and some function takes a parameter named pid",
        "import os\n\ndef poke(pid):\n    return pid\n\n"
        "pid = os.fork()\nif pid == 0:\n    os._exit(1)  # finding\n",
    ),
    # R9: module scope is what a listed statement kind leads to, so a statement
    # kind the list never named (match) cannot license the name.
    "os imported only in a module level match arm, fork at module level": (
        "the import sits in a match arm, a statement kind module scope does not list",
        "match 1:\n    case 1:\n        import os\n\n"
        "pid = os.fork()\nif pid == 0:\n    os._exit(1)  # finding\n",
    ),
    "os imported only in a module level match arm, fork in a def": (
        "the import sits in a match arm, a statement kind module scope does not list",
        "match 1:\n    case 1:\n        import os\n\n"
        "def run():\n    pid = os.fork()\n    if pid == 0:\n"
        "        os._exit(1)  # finding\n    return pid\n",
    ),
    "pid captured by a match pattern": (
        "a match case binds pid in the fork's scope",
        _FORKED.replace(
            "    if pid",
            "    match 1:\n        case pid:\n            pass\n    if pid",
        ),
    ),
}


def _refused_source(name):
    """The refused source with the line of its one finding."""
    source = _REFUSED_CHILDREN[name][1]
    return source, _marked_line(source)


@pytest.mark.parametrize("name", sorted(_REFUSED_CHILDREN))
def test_an_os_exit_outside_the_child_branch_of_a_fork_stays_one_finding(name):
    source, line = _refused_source(name)
    findings = exit_form_findings(ast.parse(source), "mod.py")
    # The row's first element names the one property it changes from the
    # accepted source; every other property is the accepted one's.
    assert [f.split(": ")[0] for f in findings] == ["mod.py:%d" % line], (
        _REFUSED_CHILDREN[name][0]
    )


def test_a_refused_exit_keeps_its_finding_text():
    source, line = _refused_source("parent branch")
    findings = exit_form_findings(ast.parse(source), "mod.py")
    assert findings == [
        "mod.py:%d: `._exit` ends the process here -- end the process through "
        "`finish(main())` (%s)" % (line, et.HELPER)
    ]


def test_the_reporters_terminal_module_is_no_finding_through_the_whole_gate(tmp_path):
    root = _tree(tmp_path, extra={"src/pkg/terminal.py": _REPORTER})
    assert helper_findings(root)["findings"] == []


def test_the_same_module_with_the_exit_after_the_if_is_one_finding(tmp_path):
    moved = _REPORTER.replace("        os._exit(1)\n    return fd\n", "    return fd\n")
    moved += "    os._exit(1)\n"
    root = _tree(tmp_path, extra={"src/pkg/terminal.py": moved})
    findings = helper_findings(root)["findings"]
    assert [f.split(": ")[0] for f in findings] == [
        "src/pkg/terminal.py:%d" % len(moved.splitlines())
    ]


_BAD_ENTRIES = {
    "int return": _GOOD.replace("return ExitCode.OK", "return 0"),
    "bare failure member": _GOOD.replace(
        "return ExitCode.OK", "return ExitCode.FAILED"
    ),
    "falls off the end": _GOOD.replace("    return ExitCode.OK\n", ""),
    "status dropped": _GOOD.replace("finish(main())", "main()"),
    "unknown member": _GOOD.replace("ExitCode.USAGE", "ExitCode.NOPE"),
    "another module's call": _GOOD.replace(
        "return ExitCode.OK", "return sys.getrecursionlimit()"
    ),
    "finish outside the block": _GOOD.replace(
        "def main():\n", "def stop():\n    finish(ExitCode.OK)\n\ndef main():\n"
    ),
    "finish of a literal": _GOOD.replace("finish(main())", "finish(1)"),
    "report of the success member": _GOOD.replace(
        "return ExitCode.OK", "return report(ExitCode.OK, 'a', 'b', 'c')"
    ),
    "status dropped, helper not imported": (
        "import sys\n\ndef main():\n    sys.stderr.write('check failed\\n')\n"
        "    return 1\n\nif __name__ == '__main__':\n    main()\n"
    ),
    "status dropped in a nested statement": (
        "def main():\n    return 1\n\n"
        "if __name__ == '__main__':\n    try:\n        main()\n"
        "    finally:\n        print('done')\n"
    ),
}
# Each line rebinds `rc` after `rc = ExitCode.OK` in a way the reader of
# returns does not follow, so the name can hold a status that is no member.
_REBINDINGS = {
    "tuple unpacking": "    rc, out = divmod(7, 8)\n",
    "starred unpacking": "    [rc, *rest] = [7, 8]\n",
    "for loop": "    for rc in (7,):\n        pass\n",
    "augmented assign": "    rc += 5\n",
    "walrus": "    if (rc := 9):\n        pass\n",
    "with as": "    with open(sys.argv[0]) as rc:\n        pass\n",
    "except as": "    try:\n        pass\n    except ValueError as rc:\n        pass\n",
    "import as": "    import os as rc\n",
    "global": "    global rc\n",
    "delete": "    del rc\n",
    "nested def": "    def rc():\n        return 7\n",
}
_REBOUND = _GOOD.replace(
    "    return ExitCode.OK\n", "    rc = ExitCode.OK\n%s    return rc\n"
)
_BAD_ENTRIES.update({"rebound by " + k: _REBOUND % v for k, v in _REBINDINGS.items()})
_BAD_ENTRIES["rebound by a parameter default"] = (
    "from exit_codes import ExitCode, finish\n\nrc = ExitCode.OK\n\n"
    "def main(rc=7):\n    return rc\n\nif __name__ == '__main__':\n    finish(main())\n"
)
_BAD_ENTRIES["rebound by another function's global"] = (
    "from exit_codes import ExitCode, finish\n\nrc = ExitCode.OK\n\n"
    "def spoil():\n    global rc\n    rc = 7\n\n"
    "def main():\n    spoil()\n    return rc\n\n"
    "if __name__ == '__main__':\n    finish(main())\n"
)
_BAD_ENTRIES["rebound in a module-level branch"] = (
    "import sys\nfrom exit_codes import ExitCode, finish\n\nrc = ExitCode.OK\n"
    "if sys.argv:\n    rc, _ = 7, 8\n\n"
    "def main():\n    return rc\n\nif __name__ == '__main__':\n    finish(main())\n"
)

# `passthrough` marks a wrapped tool's status. Handed main's own result, or a
# status this script wrote itself, it would label the script's choice as a
# tool's and let a main returning integers past the gate.
_INT_MAIN = _GOOD.replace("return ExitCode.OK", "return 0").replace(
    "return report(ExitCode.USAGE, 'tool: no', sys.argv[1], 'drop it')", "return 2"
)
_BAD_ENTRIES["finish of passthrough of main"] = _INT_MAIN.replace(
    "finish(main())", "finish(passthrough(main()))"
).replace("finish, report", "finish, passthrough, report")
_BAD_ENTRIES["finish of passthrough of a name bound to main"] = _INT_MAIN.replace(
    "    finish(main())\n", "    rc = main()\n    finish(passthrough(rc))\n"
).replace("finish, report", "finish, passthrough, report")
_BAD_ENTRIES["passthrough of a module function returning integers"] = (
    "import sys\n"
    "from exit_codes import ExitCode, finish, passthrough\n"
    "\n"
    "def main2():\n"
    "    return 1 if len(sys.argv) > 1 else 0\n"
    "\n"
    "def main():\n"
    "    return passthrough(main2())\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    finish(main())\n"
)
# The same status dressed as a computed one: a builtin, an `or`, a sign.
for _label, _dressed in (
    ("through a builtin", "int(main2())"),
    ("or a literal", "main2() or 0"),
):
    _BAD_ENTRIES["passthrough of a module function returning integers " + _label] = (
        _BAD_ENTRIES["passthrough of a module function returning integers"].replace(
            "passthrough(main2())", "passthrough(%s)" % _dressed
        )
    )
_BAD_ENTRIES["passthrough of a negative literal"] = _BAD_ENTRIES[
    "passthrough of a module function returning integers"
].replace("passthrough(main2())", "passthrough(-1)")


def test_a_name_bound_only_by_plain_assignments_is_followed(tmp_path):
    """The control for the rebinding fixtures: the same script without the
    rebinding line has no finding, annotated or not."""
    for line in ("", "    rc: ExitCode = ExitCode.OK\n", "    other, x = 1, 2\n"):
        root = _tree(tmp_path / str(len(line)), tool=_REBOUND % line)
        assert helper_findings(root)["findings"] == [], line


def test_a_passthrough_of_a_wrapped_status_is_no_finding(tmp_path):
    """The control for the passthrough fixtures: a status read from the child
    the script ran, where it ran it, passes through."""
    tool = (
        "import subprocess\n"
        "from exit_codes import finish, passthrough\n"
        "\n"
        "def main():\n"
        "    return passthrough(subprocess.run(['true']).returncode)\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    finish(main())\n"
    )
    root = _tree(tmp_path, tool=tool)
    assert helper_findings(root)["findings"] == []


@pytest.mark.parametrize(
    "entry",
    [
        "    main(); finish(ExitCode.OK)\n",
        "    status = main()\n    finish(ExitCode.OK)\n",
        "    status: ExitCode = main()\n    finish(ExitCode.OK)\n",
        "    status = main()\n    print(status)\n    finish(ExitCode.OK)\n",
        "    status: ExitCode = main()\n    print(status)\n    finish(ExitCode.OK)\n",
        "    a = b = main()\n    finish(ExitCode.OK)\n",
        "    a, b = main()\n    finish(ExitCode.OK)\n",
        "    [a, *b] = main()\n    finish(ExitCode.OK)\n",
        "    a = (b, c) = main()\n    finish(ExitCode.OK)\n",
    ],
    ids=[
        "expression",
        "unused-name",
        "unused-annotated-name",
        "bound-printed",
        "annotated-bound-printed",
        "chained",
        "tuple",
        "list-starred",
        "mixed-chained",
    ],
)
def test_an_entry_reports_a_dropped_result_even_when_it_calls_finish(entry):
    tree = ast.parse(
        "from exit_codes import ExitCode, finish, report\n"
        "def main():\n"
        "    return report(ExitCode.USAGE, 'bad', 'input', 'fix it')\n"
        "if __name__ == '__main__':\n" + entry
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert len(findings) == 1, findings
    assert findings[0].startswith("tool.py:5: "), findings
    assert "drops what `main` returns" in findings[0], findings


@pytest.mark.parametrize(
    "binding",
    ["ns.status = main()", 'd["s"] = main()', "s += main()"],
    ids=["attribute", "subscript", "augmented"],
)
def test_a_status_in_an_extended_binding_is_dropped(tmp_path, binding):
    tool = (
        "from exit_codes import ExitCode, finish\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    " + binding + "\n    finish(ExitCode.OK)\n"
    )
    result = helper_findings(_tree(tmp_path, tool=tool))
    assert result["entries"] > 0, "no entry block was judged -- zero items"
    assert result["findings"] == [
        "scripts/tool.py:5: the entry block drops what `main` returns, so the process "
        "exits 0 whatever it found -- write `finish(main())` with `main` "
        "returning members (scripts/exit_codes.py), or return nothing from it"
    ], result


@pytest.mark.parametrize(
    ("binding", "handed"),
    [
        ("ns.status = main()", "(ns.status)"),
        ('d["s"] = main()', "d['s']"),
        ("s += main()", "s"),
    ],
    ids=["attribute", "subscript", "augmented"],
)
def test_a_status_in_an_extended_binding_handed_to_finish_passes(
    tmp_path, binding, handed
):
    tool = (
        "from exit_codes import ExitCode, finish\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    " + binding + "\n    finish(" + handed + ")\n"
    )
    result = helper_findings(_tree(tmp_path, tool=tool))
    assert result["entries"] > 0, "no entry block was judged -- zero items"
    assert result["findings"] == [], result


@pytest.mark.parametrize(
    ("binding", "handed"),
    [
        ("ns.status = main()", "ns.other"),
        ('d["s"] = main()', "d['t']"),
    ],
    ids=["other-attribute", "other-key"],
)
def test_a_status_handed_on_through_a_different_target_is_dropped(
    tmp_path, binding, handed
):
    # Same base, different member: a matcher that treats every attribute or
    # subscript as one target would pass these.
    tool = (
        "from exit_codes import ExitCode, finish\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    " + binding + "\n    finish(" + handed + ")\n"
    )
    result = helper_findings(_tree(tmp_path, tool=tool))
    assert result["entries"] > 0, "no entry block was judged -- zero items"
    drop = (
        "scripts/tool.py:5: the entry block drops what `main` returns, so the process "
        "exits 0 whatever it found -- write `finish(main())` with `main` "
        "returning members (scripts/exit_codes.py), or return nothing from it"
    )
    assert drop in result["findings"], result


def test_a_finding_names_the_target_as_written():
    tree = ast.parse(
        "from exit_codes import ExitCode, finish\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    ns.a, ns.b = main()\n    finish(ns.a)\n"
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert len(findings) > 0, findings
    assert all("<exit-target-" not in finding for finding in findings), findings
    assert any("ns.a" in finding for finding in findings), findings


def test_a_dropped_tool_result_is_not_a_passthrough_of_the_scripts_own_status():
    tree = ast.parse(
        "import subprocess\n"
        "from exit_codes import finish, passthrough\n"
        "def tool_status():\n"
        "    return passthrough(subprocess.call(['x']))\n"
        "def main():\n"
        "    return passthrough(tool_status())\n"
        "if __name__ == '__main__':\n"
        "    tool_status()\n"
        "    finish(main())\n"
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert any(
        "tool.py:8: the entry block drops what `tool_status` returns" in f
        for f in findings
    )
    assert not any("passthrough" in f for f in findings), findings
    reading = et.read_tree(tree, "tool.py", frozenset({"OK"}))
    assert reading.passes, reading
    assert reading.findings == [], reading


def test_a_drop_keeps_the_generated_projects_baseline_text():
    tree = ast.parse(
        "from exit_codes import ExitCode, finish\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    main(); finish(ExitCode.OK)\n"
    )
    assert entry_findings(tree, "tool.py", frozenset({"OK"})) == [
        "tool.py:5: the entry block drops what `main` returns, so the process "
        "exits 0 whatever it found -- write `finish(main())` with `main` "
        "returning members (scripts/exit_codes.py), or return nothing from it"
    ]


@pytest.mark.parametrize("entry", ["    main()\n", "    status = main()\n"])
def test_a_main_drop_without_finish_has_only_the_hands_nothing_finding(entry):
    tree = ast.parse(
        "from exit_codes import ExitCode, finish\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n" + entry
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert len(findings) == 1, findings
    assert "hands nothing to `finish`" in findings[0], findings


def test_a_printed_binding_without_the_helper_is_clean():
    tree = ast.parse(
        "def helper():\n    return 'text'\n"
        "if __name__ == '__main__':\n"
        "    text = helper()\n    print(text)\n"
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert findings == []


def test_a_bound_main_without_the_helper_is_clean():
    # `main` is a status-returning function in every module, but a module
    # that never binds the helper has no exit status to lose.
    tree = ast.parse(
        "import json\ndef main():\n    return {'a': 1}\n"
        "if __name__ == '__main__':\n"
        "    data = main()\n    print(json.dumps(data))\n"
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert findings == []


@pytest.mark.parametrize(
    "entry",
    [
        "    rc = main()\n    status = rc\n    finish(status)\n",
        "    rc = main()\n    held = rc\n    status = held\n    finish(status)\n",
        "    rc = ExitCode.OK\n    status = rc\n    rc = main()\n    finish(status)\n",
        "    rc = main()\n    status = ExitCode.OK\n"
        "    def unused():\n        status = rc\n    finish(status)\n",
    ],
    ids=["one-hop", "two-hop", "copied-before-the-call", "copied-in-a-nested-def"],
)
def test_a_status_moved_to_a_second_name_is_dropped(entry):
    # The gate reads names, not the order or scope they are bound in, so it
    # credits only the name the result was bound to: the entry line is
    # `finish(main())`.
    tree = ast.parse(
        "from exit_codes import ExitCode, finish, report\n"
        "def main():\n    return report(ExitCode.USAGE, 'bad', 'input', 'fix')\n"
        "if __name__ == '__main__':\n" + entry
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert any("the entry block drops what `main`" in f for f in findings), findings


def test_a_status_forwarded_to_a_name_finish_never_reads_is_dropped():
    tree = ast.parse(
        "from exit_codes import ExitCode, finish\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    rc = main()\n    kept = rc\n    finish(ExitCode.OK)\n"
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert len(findings) == 1
    assert findings[0].startswith("tool.py:5: the entry block drops what `main`")


@pytest.mark.parametrize(
    ("setup", "entry"),
    [
        (
            "import argparse\ndef build_parser():\n    return argparse.ArgumentParser()\n",
            "    parser = build_parser()\n    args = parser.parse_args()\n"
            "    finish(main(args))\n",
        ),
        (
            "import os\ndef find_root():\n    return '/project'\n",
            "    root = find_root()\n    os.chdir(root)\n    finish(main())\n",
        ),
    ],
    ids=["parser", "root"],
)
def test_an_entry_uses_an_ordinary_value_before_finish(setup, entry):
    tree = ast.parse(
        "from exit_codes import ExitCode, finish\n"
        + setup
        + "def main(*args):\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n" + entry
    )
    assert entry_findings(tree, "tool.py", frozenset({"OK"})) == []


def test_a_bare_ordinary_result_has_only_the_drop_finding():
    tree = ast.parse(
        "from exit_codes import ExitCode, finish\n"
        "def warm_cache():\n    return {}\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    warm_cache()\n    finish(main())\n"
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert len(findings) == 1, findings
    assert "tool.py:7: the entry block drops what `warm_cache` returns" in findings[0]


def test_hands_nothing_does_not_cover_another_functions_drop():
    tree = ast.parse(
        "from exit_codes import ExitCode, finish\n"
        "def helper():\n    return ExitCode.OK\n"
        "def main():\n    return ExitCode.OK\n"
        "if __name__ == '__main__':\n"
        "    helper(); main()\n"
    )
    findings = entry_findings(tree, "tool.py", frozenset({"OK"}))
    assert len(findings) == 2, findings
    assert any("hands nothing to `finish`" in f for f in findings), findings
    assert any(
        "tool.py:7: the entry block drops what `helper` returns" in f for f in findings
    ), findings


@pytest.mark.parametrize(
    "entry",
    [
        "    finish(main())\n",
        "    setup()\n    finish(main())\n",
        "    status = main()\n    finish(status)\n",
        "    status: ExitCode = main()\n    finish(status)\n",
        "    a = b = main()\n    finish(a)\n",
        "    a = b = main()\n    finish(b)\n",
        "    if main():\n        print('used')\n    finish(ExitCode.OK)\n",
    ],
    ids=[
        "forwarded",
        "setup",
        "bound",
        "annotated-bound",
        "chained-first",
        "chained-last",
        "condition-uses-value",
    ],
)
def test_an_entry_that_uses_its_returned_values_stays_clean(entry):
    tree = ast.parse(
        "from exit_codes import ExitCode, finish, report\n"
        "def setup():\n    return None\n"
        "def main():\n"
        "    return report(ExitCode.USAGE, 'bad', 'input', 'fix it')\n"
        "if __name__ == '__main__':\n" + entry
    )
    assert entry_findings(tree, "tool.py", frozenset({"OK"})) == []


@pytest.mark.parametrize(
    "block",
    [
        "    main()\n",
        "    print(helper())\n",
        "    import asyncio\n    asyncio.run(serve())\n",
    ],
)
def test_an_entry_block_that_drops_no_value_needs_no_finish(tmp_path, block):
    """An entry block with no status to hand over (a server, a demo): it calls
    a function that returns nothing, or it uses the value a function returns."""
    source = (
        "def main():\n    print('served')\n\n"
        "def helper():\n    return 'text'\n\n"
        "async def serve():\n    return None\n\n"
        "if __name__ == '__main__':\n" + block
    )
    root = _tree(tmp_path, extra={"src/pkg/__main__.py": source})
    assert helper_findings(root)["findings"] == []


@pytest.mark.parametrize("case", sorted(_BAD_ENTRIES))
def test_an_entry_that_does_not_return_members_through_finish_is_a_finding(
    tmp_path, case
):
    assert _BAD_ENTRIES[case] != _GOOD, case
    root = _tree(tmp_path, tool=_BAD_ENTRIES[case])
    findings = helper_findings(root)["findings"]
    assert findings, case
    assert all(f.startswith("scripts/tool.py") for f in findings), findings


_BLANK_PARTS = {
    "blank what": "report(ExitCode.USAGE, '', sys.argv[1], 'drop it')",
    "blank on": "report(ExitCode.USAGE, 'tool: no', '  ', 'drop it')",
    "blank next": "report(ExitCode.USAGE, 'tool: no', sys.argv[1], '')",
    "none part": "report(ExitCode.USAGE, 'tool: no', None, 'drop it')",
    "missing part": "report(ExitCode.USAGE, 'tool: no', sys.argv[1])",
    "blank keyword": "report(ExitCode.USAGE, 'tool: no', sys.argv[1], next_step='')",
    "starred": "report(ExitCode.USAGE, *sys.argv[1:4])",
}


@pytest.mark.parametrize("case", sorted(_BLANK_PARTS))
def test_a_blank_or_missing_message_part_is_a_finding(tmp_path, case):
    good = "report(ExitCode.USAGE, 'tool: no', sys.argv[1], 'drop it')"
    assert good in _GOOD
    root = _tree(tmp_path, tool=_GOOD.replace(good, _BLANK_PARTS[case]))
    findings = helper_findings(root)["findings"]
    assert len(findings) == 1 and "scripts/tool.py:6: `report`" in findings[0], findings


def test_a_blank_part_of_fail_is_a_finding(tmp_path):
    source = (
        "import exit_codes\n\ndef stop(path):\n"
        "    exit_codes.fail(exit_codes.ExitCode.USAGE, 'no', path, ' ')\n"
    )
    root = _tree(tmp_path, extra={"scripts/lib.py": source})
    findings = helper_findings(root)["findings"]
    assert len(findings) == 1 and "`fail` has a blank `next_step`" in findings[0]


def test_a_blank_next_step_after_refused_arguments_is_a_finding(tmp_path):
    source = (
        "import exit_codes\n\ndef answer(stop):\n"
        "    return exit_codes.refused_arguments(stop, ' ')\n"
    )
    root = _tree(tmp_path, extra={"scripts/lib.py": source})
    (finding,) = helper_findings(root)["findings"]
    assert "`refused_arguments` has a blank `next_step`" in finding


@pytest.mark.parametrize(
    "call",
    [
        "exit_codes.fail(7, 'a', path, 'c')",
        "exit_codes.report(7, 'a', path, 'c')",
        "exit_codes.fail(exit_codes.ExitCode.OK, 'a', path, 'c')",
        "exit_codes.report(code=path, what='a', on=path, next_step='c')",
        "exit_codes.fail(what='a', on=path, next_step='c')",
    ],
)
def test_a_code_the_helper_would_refuse_is_a_finding_in_any_module(tmp_path, call):
    """`report` raises on a code that is not a failure member, so the call
    would end on a traceback; a module with no entry block is read too."""
    source = "import exit_codes\n\ndef stop(path):\n    return %s\n" % call
    root = _tree(tmp_path, extra={"scripts/lib.py": source})
    findings = helper_findings(root)["findings"]
    assert len(findings) == 1 and findings[0].startswith("scripts/lib.py:4:"), findings


def _add_member(root, annotation=""):
    """Append to *root*'s enum a member its list does not hold yet, and return
    its name: one past the highest value, so the fixture holds whatever
    members a project has added. The line goes in at the class's last line,
    found in the syntax tree, so it does not depend on how the members before
    it are laid out. *annotation* is written between the name and the `=`."""
    path = root / et.HELPER
    text = path.read_text(encoding="utf-8")
    members = et.read_members(str(root))
    enum = next(
        node
        for node in ast.parse(text).body
        if isinstance(node, ast.ClassDef) and node.name == et.ENUM
    )
    name = "PLANTED_%d" % len(members)
    assert name not in {m.name for m in members}
    lines = text.splitlines(keepends=True)
    lines.insert(
        enum.end_lineno,
        "    %s%s = (%d, 'it was planted', 'nothing')\n"
        % (name, annotation, members[-1].value + 1),
    )
    path.write_text("".join(lines), encoding="utf-8")
    return name


def test_a_member_added_without_regenerating_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    _generate(root)
    assert et.table_findings(str(root)) == []
    name = _add_member(root)
    findings = et.table_findings(str(root))
    assert findings == ["%s: the exit-code table names no member `%s`" % (_GUIDE, name)]
    assert et.main(["--check"], root=str(root)) == 1
    _generate(root)
    assert et.table_findings(str(root)) == []


def test_an_annotated_member_is_refused_not_skipped(tmp_path):
    """`NAME: tuple = (...)` is a member at run time; a reader that skipped it
    would call a table without its row current."""
    root = _tree(tmp_path)
    _generate(root)
    _add_member(root, annotation=": tuple")
    findings = et.table_findings(str(root))
    assert len(findings) == 1 and "%s:" % et.HELPER in findings[0], findings
    assert et.main(["--check"], root=str(root)) == 2


def test_a_table_row_no_member_backs_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    _generate(root)
    guide = root / _GUIDE
    text = guide.read_text(encoding="utf-8")
    last = et.read_members(str(root))[-1]
    row = "| %d | `%s` |" % (last.value, last.name)
    assert text.count(row) == 1
    guide.write_text(
        text.replace(
            row, "| %d | `GHOST` | nothing | nothing |\n" % (last.value + 1) + row
        ),
        encoding="utf-8",
    )
    findings = et.table_findings(str(root))
    assert len(findings) == 1 and "`GHOST`, which nothing backs" in findings[0]
    assert et.main(["--check"], root=str(root)) == 1


def test_a_script_row_that_says_another_code_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    _generate(root)
    guide = root / _GUIDE
    text = guide.read_text(encoding="utf-8")
    row = "| `scripts/tool.py` | 0, 2 |"
    assert text.count(row) == 1
    guide.write_text(text.replace(row, "| `scripts/tool.py` | 0 |"), encoding="utf-8")
    findings = et.table_findings(str(root))
    assert len(findings) == 1 and "script `scripts/tool.py`" in findings[0]


def test_a_tree_with_no_python_file_is_an_error_not_a_pass(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(st.SourceTreeError, match="zero items"):
        helper_findings(tmp_path / "empty")


def test_a_file_that_does_not_parse_is_an_error_not_a_skip(tmp_path):
    root = _tree(tmp_path, extra={"src/bad.py": "def (:\n"})
    with pytest.raises(st.SourceTreeError, match="src/bad.py"):
        helper_findings(root)


# --- fixtures: a shared module never ends the process -----------------------------

_LAYERS = {"search_roots": ["", "scripts/"], "order": [["scripts"]]}
_USER = "import lib\n\nlib.check()\n"


def _shared(tmp_path, lib, exempt=None, user=_USER):
    """A project whose scripts/user.py imports scripts/lib.py."""
    layers = dict(_LAYERS)
    if exempt is not None:
        layers["may_end_the_process"] = exempt
    root = _tree(tmp_path, extra={"scripts/lib.py": lib, "scripts/user.py": user})
    (root / "config" / "project.json").write_text(
        json.dumps({"import_layers": layers}), encoding="utf-8"
    )
    return root


_FAIL_IN_A_FUNCTION = (
    "from exit_codes import ExitCode, fail\n"
    "\n"
    "def check():\n"
    "    fail(ExitCode.USAGE, 'lib: bad', 'input', 'fix it')\n"
)


@pytest.mark.parametrize(
    "lib, line, name",
    [
        (_FAIL_IN_A_FUNCTION, 4, "fail"),
        (
            "import exit_codes\n"
            "exit_codes.fail(exit_codes.ExitCode.USAGE, 'lib: bad', 'in', 'fix')\n",
            2,
            "fail",
        ),
        (
            "from exit_codes import ExitCode, finish\n"
            "\n"
            "def check():\n"
            "    finish(ExitCode.OK)\n",
            4,
            "finish",
        ),
        (
            "import exit_codes\n"
            "_f = exit_codes.fail\n"
            "\n"
            "def check():\n"
            "    _f(exit_codes.ExitCode.USAGE, 'lib: bad', 'input', 'fix it')\n",
            5,
            "fail",
        ),
        (
            "from exit_codes import ExitCode, fail\n"
            "die = fail\n"
            "stop = die\n"
            "\n"
            "def check():\n"
            "    stop(ExitCode.USAGE, 'lib: bad', 'input', 'fix it')\n",
            6,
            "fail",
        ),
        (
            "import exit_codes\n"
            "helper = exit_codes\n"
            "\n"
            "def check():\n"
            "    helper.fail(helper.ExitCode.USAGE, 'lib: bad', 'input', 'fix it')\n",
            5,
            "fail",
        ),
    ],
    ids=[
        "fail in a function",
        "fail at module level",
        "finish in a function",
        "fail rebound to a name",
        "fail rebound twice",
        "the helper module rebound to a name",
    ],
)
def test_a_shared_module_that_ends_the_process_is_a_finding(tmp_path, lib, line, name):
    result = library_findings(_shared(tmp_path, lib))
    assert result["findings"] == [
        "scripts/lib.py:%d: %s is imported by scripts/user.py, so it must raise or "
        "return, never end the process; return to the entry point and let it call "
        "finish" % (line, name)
    ], result


def test_an_entry_block_or_passthrough_in_a_shared_module_is_no_finding(tmp_path):
    lib = (
        "from exit_codes import ExitCode, finish, passthrough\n"
        "\n"
        "def check():\n"
        "    return passthrough(3)\n"
        "\n"
        "def main():\n"
        "    return ExitCode.OK\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    finish(main())\n"
    )
    result = library_findings(_shared(tmp_path, lib))
    assert result == {"modules": 1, "findings": []}, result


def test_a_module_only_tests_import_is_not_shared(tmp_path):
    root = _shared(tmp_path, _FAIL_IN_A_FUNCTION, user="")
    (root / "tests").mkdir()
    (root / "tests" / "test_lib.py").write_text("import lib\n", encoding="utf-8")
    result = library_findings(root)
    assert result == {"modules": 0, "findings": []}, result


def test_an_exempt_module_is_no_finding(tmp_path):
    exempt = {"scripts/lib.py": "it runs before its importer can hold a main"}
    result = library_findings(_shared(tmp_path, _FAIL_IN_A_FUNCTION, exempt))
    assert result["findings"] == [], result


def test_a_stale_exemption_is_a_finding(tmp_path):
    exempt = {"scripts/lib.py": "it once ended the process"}
    result = library_findings(_shared(tmp_path, "def check():\n    return 1\n", exempt))
    assert result["findings"] == [
        "config/project.json: import_layers.may_end_the_process names "
        "`scripts/lib.py`, which is no shared module that ends the process; "
        "delete the entry"
    ], result


def test_an_exemption_with_a_blank_reason_is_an_error_not_a_pass(tmp_path):
    root = _shared(tmp_path, _FAIL_IN_A_FUNCTION, {"scripts/lib.py": " -- "})
    with pytest.raises(st.SourceTreeError, match="may_end_the_process"):
        library_findings(root)


# --- fixtures: a shell script ends only through the helper ------------------------

_SH_HEAD = '#!/bin/sh\n. "$(dirname "$0")/exit_codes.sh"\n'
_SH_TAIL = 'exit "$EXIT_OK"\n'
_SH_GOOD = (
    _SH_HEAD
    + '[ "$#" -eq 0 ] || exit_fail "$EXIT_USAGE" "tool: no argument" "$1" "drop it"\n'
    + "shellcheck tool.sh\n"
    + "status=$?\n"
    + '[ "$status" -eq 0 ] || exit_passthrough "$status"\n'
    + _SH_TAIL
)


def _sh_tree(
    tmp_path,
    monkeypatch,
    scripts,
    no_scripts=None,
    excluded=None,
    *,
    enabled=True,
    git=True,
):
    """A git work tree holding the real Python helper, a shell block and
    *scripts* {relpath: text}; nothing is committed, and git lists untracked
    files, as a commit could carry them."""
    work = tmp_path / "work"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    root = tmp_path / "proj"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
    shutil.copy(str(_ROOT / et.HELPER), str(root / et.HELPER))
    shell = {
        "enabled": enabled,
        "no_scripts": no_scripts,
        "excluded_paths": excluded or {},
    }
    (root / "config" / "project.json").write_text(
        json.dumps({"shell": shell}, sort_keys=True), encoding="utf-8"
    )
    for relpath, text in scripts.items():
        (root / relpath).parent.mkdir(parents=True, exist_ok=True)
        (root / relpath).write_text(text, encoding="utf-8")
    if not git:
        return root
    subprocess.run(
        ["git", "init", "-q"],
        cwd=str(root),
        env=hermetic_git.git_env(work),
        check=True,
        capture_output=True,
    )
    return root


_SH_PASSES = {
    "the good script": "",
    "a braced member": 'exit "${EXIT_USAGE}"\n',
    "a trap on another signal": "trap 'rm -f x' INT TERM\n",
    "a query of the traps": "trap -p EXIT\ntrap\n",
    "an EXIT trap that says the line first": (
        'trap \'exit_line "$?"; rm -f "$tmp"\' EXIT\n'
    ),
    "an EXIT trap of the line alone": "trap 'exit_line \"$?\"' 0\n",
    "an EXIT trap in a subshell": "( trap 'rm -f x' EXIT; make )\n",
    "an unquoted member": "exit $EXIT_USAGE\n",
    "a wrapped status": 'shellcheck x.sh || exit_passthrough "$?"\n',
    "a comment": "# exit 3\n",
    "a double-quoted word": 'echo "exit 3; exit $?"\n',
    "a single-quoted word": "echo 'exit 3'\n",
    "a here-document body": "cat <<EOF\nexit 3\nEOF\n",
    "a quoted here-document": "cat <<-'END'\n\texit 3\n\tEND\n",
    "a member under a keyword": 'if true; then exit "$EXIT_FAILED"; fi\n',
    "a descriptor redirection": 'echo x >&2 2>/dev/null\nexit "$EXIT_USAGE" 2>&1\n',
    "a quoted command name": '"exit" "$EXIT_USAGE"\n',
    "a query of the exit builtin": "command -v exit >/dev/null\n",
    "a status held by local": 'f() {\n    false\n    local rc="$?"\n    exit_passthrough "$rc"\n}\n',
    "a braced status name": 'false\nrc=${?}\nexit_passthrough "${rc}"\n',
    "a return of a member": 'f() { return "$EXIT_USAGE"; }\n',
    "a return of the last status": 'f() { false; return "$?"; }\n',
    "a return of a held status": 'f() { false; rc=$?; return "$rc"; }\n',
    "a quote inside a quoted substitution": 'echo "$(printf \'"\')"\n',
    "a quoted brace in an expansion": 'echo ${y:-"}"}\n',
    "a single-quoted brace in an expansion": "echo ${y:-'{'}\n",
    "a quoted brace in a quoted expansion": 'echo "${y:-"}"}"\n',
    "a literal single quote in a quoted expansion": 'echo "${y:-\'}"\n',
    "a nested expansion": "echo ${y:-${z:-a}}\n",
    "a continued failure": 'exit_fail "$EXIT_USAGE" \\\n  "tool: no input" none "pass one"\n',
    "plain reads of a held status": (
        'false\nrc=$?\necho "$rc" ${rc} $rc "${rc}"\n'
        '[ "$rc" -eq 0 ] || exit_passthrough "$rc"\n'
    ),
    "a status held by local in two functions": (
        'f() { false; local rc=$?; return "$rc"; }\n'
        'g() { false; local rc="${?}"; exit_passthrough "$rc"; }\n'
    ),
    "a held status named in a comment": (
        'false\nrc=$? # rc=3 here would rename it\nexit_passthrough "$rc"\n'
    ),
    "case patterns named exit and quit": 'case "$1" in exit|quit) echo stop ;; esac\n',
    "a case pattern named return": (
        'case "$1" in\n  return) : ;;\n  "exit") : ;;\n  (\'quit\') : ;;\n'
        "  *) : ;;\nesac\n"
    ),
    "a case pattern inside a substitution": (
        'x=$(case "$1" in exit) echo a ;; return) echo b ;; esac)\n'
    ),
    "a last case clause with no terminator": 'case "$1" in exit) :\nesac\n',
    "case clauses that fall through": (
        'case "$1" in exit) : ;& return) : ;;& *) : ;; esac\n'
    ),
    "a case nested in a case body": (
        'case "$1" in a) case "$2" in exit) : ;; esac ;; return) : ;; esac\n'
    ),
    "a case subject on the next line": 'case "$1"\nin exit) : ;; esac\n',
    "process substitutions as arguments": "diff <(sort a) <(sort b)\n",
    "a redirection from a process substitution": (
        "while read -r l; do :; done < <(ls)\n"
    ),
    "a redirection to a process substitution": "echo x > >(cat) 2> >(cat >&2)\n",
    "a process substitution inside a word": "echo a<(ls)b\n",
    "an expansion named command in a substitution": 'v=$("$cmd" --version)\n',
    "an expansion named command in a subshell": '( "$cmd" 3 )\nexit_passthrough "$?"\n',
    "an expansion named command piped on": '"$cmd" 3 | cat\n"$@" |& cat\n',
    "an expansion named command in the background": '"$cmd" 3 &\nwait\n',
    "an eval piped on with |&": 'eval "$x" |& cat\n',
    "an eval in the background before a redirection": 'eval "$x" & >log\nwait\n',
    "an eval in a process substitution": 'cat <(eval "$x")\n',
    "an eval in a backquote": 'v=`eval "$x"`\n',
    "an ANSI-C quoted word": "echo $'it\\'s'\n",
    "an array append of an expansion": 'args+=("$a")\n',
    "an array append of an option and an expansion": 'args+=(-v "$f")\n',
    "a string append to PATH": 'PATH+=":$HOME/bin"\n',
    "a string append holding an expansion": 'opts+=" --x=$v"\n',
    "an append before a command": 'opts+=" -q" true\n',
    "an ANSI-C quoted brace in an expansion": "echo ${y:-$'}'}\n",
    "an ANSI-C quoted name that is not exit": "$'exit 3'\n",
    "an array assignment": "a=(exit quit)\n",
    "an appended array": "a+=(exit)\n",
    "an array after declare": "declare -a a=(exit)\n",
    "an array with a quoted parenthesis": "a=(\")\" exit '(')\n",
    "an array over two lines with a comment": "a=(exit # one\n  return)\n",
    "a status bound by export": 'false\nexport rc=$?\nexit_passthrough "$rc"\n',
    "a status bound by declare": 'false\ndeclare rc="$?"\nexit_passthrough "$rc"\n',
    "a status bound in an else branch": (
        'if true; then :; else rc=$?; fi\nexit_passthrough "$rc"\n'
    ),
    "a status bound and handed on in one line": 'false; rc=$?; exit_passthrough "$rc"\n',
    "a held status named in a quoted here-document": (
        "false\nrc=$?\ncat <<'EOF'\nrc=3\nEOF\nexit_passthrough \"$rc\"\n"
    ),
}


@pytest.mark.parametrize("body", list(_SH_PASSES.values()), ids=list(_SH_PASSES))
def test_a_shell_script_that_ends_through_the_helper_has_no_finding(
    tmp_path, monkeypatch, body
):
    script = _SH_GOOD.replace(_SH_TAIL, body + _SH_TAIL)
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    assert shell_findings(root) == {"files": 1, "findings": [], "held_status": []}


# The fragments of the findings at a command whose name holds an expansion and
# at an `eval`, where either could end the script.
_SH_UNJUDGED_NAME = "the gate cannot judge whether it ends the script"
_SH_UNREAD_STRING = "runs a string the gate cannot read"
# The fragment of the finding at a use of a handed-on name that is no plain read.
_SH_CANNOT_SHOW = "so the gate cannot show it still holds that status"
# (body placed on line 3, its finding's line, a fragment of the finding)
_SH_TAKES_TRAP = "takes the EXIT trap"
_SH_FINDINGS = {
    "a number": ("exit 3\n", 3, "`exit 3` writes a number"),
    "a quoted number": ('exit "3"\n', 3, "writes a number"),
    "the last status": ("exit $?\n", 3, "`exit $?` is not a member"),
    "no status": ("exit\n", 3, "`exit` with no status"),
    "an unknown member": ('exit "$EXIT_NOPE"\n', 3, "names EXIT_NOPE"),
    "two words": ('exit "$EXIT_USAGE" 2\n', 3, "is not a member"),
    "a failure that is OK": (
        'exit_fail "$EXIT_OK" a b c\n',
        3,
        "a member other than OK",
    ),
    "a failure that is a number": ("exit_fail 3 a b c\n", 3, "other than OK"),
    "a failure of three parts": ('exit_fail "$EXIT_USAGE" a b\n', 3, "four"),
    "a blank part": ('exit_fail "$EXIT_USAGE" a "" c\n', 3, "blank message part"),
    "a space part": ("exit_fail \"$EXIT_USAGE\" a ' ' c\n", 3, "blank message part"),
    "a passthrough of a number": ("exit_passthrough 3\n", 3, "own status"),
    "a passthrough of a member": (
        'exit_passthrough "$EXIT_FAILED"\n',
        3,
        "own status",
    ),
    "a passthrough of nothing": ("exit_passthrough\n", 3, "takes one argument"),
    "under a keyword": ("if true; then exit 1; fi\n", 3, "`exit 1`"),
    "after an and": ("true && exit 1\n", 3, "`exit 1`"),
    "after an or": ("false || exit 1\n", 3, "`exit 1`"),
    "in a subshell": ("(exit 1)\n", 3, "`exit 1`"),
    "in a substitution": ("x=$(exit 1)\n", 3, "`exit 1`"),
    "in a backquote": ("x=`exit 1`\n", 3, "`exit 1`"),
    "in a substitution inside an expansion": (
        "echo ${y:-$(exit 3)}\n",
        3,
        "`exit 3`",
    ),
    "after an expansion holding a quoted brace": (
        'echo ${y:-"}"}\nexit 1\n',
        4,
        "`exit 1`",
    ),
    "in a quoted substitution": ('x="$(exit 3)"\n', 3, "`exit 3`"),
    "in a quoted backquote": ('x="`exit 3`"\n', 3, "`exit 3`"),
    "in a substitution inside a quoted word": (
        'echo "a $(exit 3) b"\n',
        3,
        "`exit 3`",
    ),
    "in a quoted substitution after a quoted newline": (
        'echo "a\n$(exit 3)"\n',
        4,
        "`exit 3`",
    ),
    "after an assignment": ("x=1 exit 1\n", 3, "`exit 1`"),
    "before a comment": ("exit 1 # done\n", 3, "`exit 1`"),
    "after a here-document": ("cat <<EOF\nx\nEOF\nexit 1\n", 6, "`exit 1`"),
    "after a continued line": ("echo a \\\n  b\nexit 1\n", 5, "`exit 1`"),
    "after a quoted newline": ('echo "a\nb"\nexit 1\n', 5, "`exit 1`"),
    "a descriptor taken for a status": ("exit 1>&2\n", 3, "`exit` with no status"),
    "an open quote": ("echo 'a\n", 3, "a single quote is never closed"),
    "an open here-document": ("cat <<EOF\nx\n", 3, "never closed by EOF"),
    "an arithmetic exit": ("exit $((1 + 2))\n", 3, "is not a member"),
    "a quoted exit": ('"exit" 3\n', 3, "writes a number"),
    "an escaped exit": ("\\exit 3\n", 3, "writes a number"),
    "a split quoted exit": ("e'xi't 3\n", 3, "writes a number"),
    "command exit": ("command exit 3\n", 3, "writes a number"),
    "command -p exit": ("command -p exit 3\n", 3, "writes a number"),
    "builtin exit": ("builtin exit 3\n", 3, "writes a number"),
    "a passthrough of a name never assigned": (
        'exit_passthrough "$status"\n',
        3,
        "renames",
    ),
    "a passthrough of a renamed status": (
        'status=3\nexit_passthrough "$status"\n',
        3,
        _SH_CANNOT_SHOW,
    ),
    "a passthrough of a status assigned twice": (
        'false\nstatus=$?\nstatus=1\nexit_passthrough "$status"\n',
        5,
        _SH_CANNOT_SHOW,
    ),
    "a passthrough of a loop variable": (
        'for s in 1; do exit_passthrough "$s"; done\n',
        3,
        _SH_CANNOT_SHOW,
    ),
    "a passthrough of a read variable": (
        'read -r s\nexit_passthrough "$s"\n',
        3,
        _SH_CANNOT_SHOW,
    ),
    "a passthrough of a positional": ('exit_passthrough "$1"\n', 3, "renames"),
    "a passthrough of arithmetic": (
        'exit_passthrough "$((1 + 2))"\n',
        3,
        "renames",
    ),
    "a return of a number": ("f() {\n    return 3\n}\n", 4, "`return 3`"),
    "a return of zero": ("f() { return 0; }\n", 3, "`return 0`"),
    "a bare return": ("f() { true; return; }\n", 3, "`return` with no status"),
    "a return of arithmetic": ("f() { return $((2)); }\n", 3, "`return $((2))`"),
    "a held status written in an unquoted here-document": (
        'false\nrc=$?\ncat <<EOF\n${rc:=3}\nEOF\nexit_passthrough "$rc"\n',
        6,
        _SH_CANNOT_SHOW,
    ),
    "an exit in a case body": ('case "$1" in exit) exit 3 ;; esac\n', 3, "`exit 3`"),
    "an exit in a case body on its own line": (
        'case "$1" in\n  exit)\n    exit 3\n    ;;\nesac\n',
        5,
        "`exit 3`",
    ),
    "an exit in a case body inside a substitution": (
        'x=$(case "$1" in exit) exit 3 ;; esac)\n',
        3,
        "`exit 3`",
    ),
    "an exit in a case subject": (
        'case "$(exit 3)" in *) : ;; esac\n',
        3,
        "`exit 3`",
    ),
    "an exit after a case": ("case x in exit) : ;; esac\nexit 3\n", 4, "`exit 3`"),
    "an exit in a last clause with no terminator": (
        "case x in a) exit 3\nesac\n",
        3,
        "`exit 3`",
    ),
    "a case never closed": ("case x in a) : ;;\n", 3, "a `case` is never closed"),
    "a case with no in": ("case x a) : ;; esac\n", 3, "a `case` names no `in`"),
    "in a process substitution": ("diff <(exit 3) b\n", 3, "`exit 3`"),
    "in an output process substitution": ("tee >(exit 3)\n", 3, "`exit 3`"),
    "in a process substitution redirected from": (
        "while :; do :; done < <(exit 3)\n",
        3,
        "`exit 3`",
    ),
    "a redirection with no target": (
        "echo x >\n",
        3,
        "cannot be read to its end: a redirection names no target",
    ),
    "a redirection before a separator": (
        "cat < ; :\n",
        3,
        "a redirection names no target",
    ),
    "a redirection before a parenthesis": (
        "echo x >>(cat)\n",
        3,
        "a redirection names no target",
    ),
    "an EXIT trap": ("trap 'rm -f x' EXIT\n", 3, _SH_TAKES_TRAP),
    "an EXIT trap by number": ("trap cleanup INT 0\n", 3, _SH_TAKES_TRAP),
    "an EXIT trap by its long name": ("trap -- cleanup sigexit\n", 3, _SH_TAKES_TRAP),
    "an EXIT trap reset": ("trap - EXIT\n", 3, _SH_TAKES_TRAP),
    "an EXIT trap reset by number": ("trap 0\n", 3, _SH_TAKES_TRAP),
    "an EXIT trap that says the line last": (
        "trap 'rm -f x; exit_line \"$?\"' EXIT\n",
        3,
        _SH_TAKES_TRAP,
    ),
    "an EXIT trap that reads the status too early": (
        'trap "exit_line "$?"" EXIT\n',
        3,
        _SH_TAKES_TRAP,
    ),
    "a trap on a signal an expansion names": (
        "trap cleanup $sig\n",
        3,
        "names a signal the gate cannot read",
    ),
    "a command named by an expansion": ("x=exit; $x 3\n", 3, _SH_UNJUDGED_NAME),
    "a command named by a braced expansion": ("${x} 3\n", 3, _SH_UNJUDGED_NAME),
    "a command named by a quoted expansion": ('"$cmd" 3\n', 3, _SH_UNJUDGED_NAME),
    "a command named by a backquote": ("`echo exit` 3\n", 3, _SH_UNJUDGED_NAME),
    "a command named by an expansion after command": (
        'command "$x" 3\n',
        3,
        _SH_UNJUDGED_NAME,
    ),
    "a command named by an expansion after an or": (
        'true || "$x" 3\n',
        3,
        _SH_UNJUDGED_NAME,
    ),
    "a command named by an expansion last in a pipeline": (
        'cat | "$x" 3\n',
        3,
        _SH_UNJUDGED_NAME,
    ),
    "a command named by an expansion before &>": (
        "x=exit; $x 3 &>/dev/null\n",
        3,
        _SH_UNJUDGED_NAME,
    ),
    "an eval before &>": ('eval "exit 3" &>/dev/null\n', 3, _SH_UNREAD_STRING),
    "an eval before &>>": ('eval "exit 3" &>>log\n', 3, _SH_UNREAD_STRING),
    "an eval before >&": ('eval "exit 3" >&2\n', 3, _SH_UNREAD_STRING),
    "an eval before <&": ('eval "exit 3" <&0\n', 3, _SH_UNREAD_STRING),
    "an eval after &&": ('true && eval "exit 3"\n', 3, _SH_UNREAD_STRING),
    "an eval in a case clause ended by ;&": (
        'case x in a) eval "exit 3" ;& b) : ;; esac\n',
        3,
        _SH_UNREAD_STRING,
    ),
    "an eval in a case clause ended by ;;&": (
        'case x in a) eval "exit 3" ;;& b) : ;; esac\n',
        3,
        _SH_UNREAD_STRING,
    ),
    "all arguments run in a function": ('f() { "$@"; }\n', 3, _SH_UNJUDGED_NAME),
    "an eval": ('eval "exit 3"\n', 3, _SH_UNREAD_STRING),
    "an eval after command": ('command eval "exit 3"\n', 3, _SH_UNREAD_STRING),
    "an ANSI-C quoted exit": ("$'exit' 3\n", 3, "writes a number"),
    "an ANSI-C escaped exit": ("$'\\x65xit' 3\n", 3, "writes a number"),
    "an octal escaped exit": ("$'\\145xit' 3\n", 3, "writes a number"),
    "an exit after an ANSI-C quoted quote": (
        "echo $'it\\'s'; exit 3\n",
        3,
        "`exit 3`",
    ),
    "an exit in an array's substitution": ("a=($(exit 3))\n", 3, "`exit 3`"),
    "an exit after an array": ("a=(x\n  y)\nexit 3\n", 5, "`exit 3`"),
    "an array never closed": ("a=(x\n", 3, "an array is never closed"),
    "an exit in a function defined with the keyword": (
        "function f { exit 3; }\n",
        3,
        "`exit 3`",
    ),
    "an exit in a keyword function with its brace below": (
        "if true; then function f\n{\n  exit 3\n}\nfi\n",
        5,
        "`exit 3`",
    ),
    "a return of a renamed status": (
        'f() { s=2; return "$s"; }\n',
        3,
        _SH_CANNOT_SHOW,
    ),
    "a continued failure of three parts": (
        'exit_fail "$EXIT_USAGE" \\\n  "tool: no input" none\n',
        3,
        "four",
    ),
    "a return of an unknown member": (
        'f() { return "$EXIT_NOPE"; }\n',
        3,
        "names EXIT_NOPE",
    ),
}


@pytest.mark.parametrize("case", list(_SH_FINDINGS.values()), ids=list(_SH_FINDINGS))
def test_each_shell_ending_outside_the_helper_is_a_finding_at_its_line(
    tmp_path, monkeypatch, case
):
    body, line, fragment = case
    script = _SH_HEAD + body + _SH_TAIL
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    result = shell_findings(root)
    assert result["files"] == 1
    assert len(result["findings"]) == 1, result
    (finding,) = result["findings"]
    assert finding.startswith("scripts/tool.sh:%d: " % line), finding
    assert fragment in finding, finding


# Each line writes `rc`, or uses it in a way the gate cannot show is a plain
# read, after `rc=$?` and before `exit_passthrough "$rc"` hands it on.
_SH_STATUS_WRITES = {
    "let": "let rc=3",
    "a quoted let": 'let "rc = 3"',
    "an arithmetic assignment": "(( rc = 3 ))",
    "an arithmetic increment": "(( rc++ ))",
    "an arithmetic expansion": "echo $((rc = 3))",
    "a default assignment": ': "${rc:=3}"',
    "an unset-only assignment": ": ${rc=3}",
    "printf -v": "printf -v rc 3",
    "read": "read rc",
    "mapfile": "mapfile rc",
    "readarray": "readarray -t rc",
    "an append": "rc+=1",
    "an array append of an expansion": 'rc+=("$a")',
    "a string append of an expansion": 'rc+=" $v"',
    "an element": "rc[0]=3",
    "a plain assignment": "rc=1",
    "an assignment of more than the status": "rc=$?1",
    "unset": "unset rc",
    "a nameref": "declare -n ref=rc",
    "a loop": "for rc in 1; do :; done",
    "getopts": "getopts ab rc",
    "a local with no value": "f() { local rc; }",
    "a length": 'echo "${#rc}"',
    "an indirect expansion": 'echo "${!rc}"',
    "a test that it is set": "[[ -v rc ]]",
    "wait -p": "wait -n -p rc",
    "a descriptor it names": "exec {rc}>&-",
    "an old arithmetic expansion": "echo $[rc = 3]",
    "an argument of a function the script defines": "f() { :; }; f rc",
    "a function it names": "function rc { :; }",
    "a read inside a word": 'echo "$(read rc)"',
    "a word only an expansion reads": "echo ${x:-rc}",
}
# The line of an unquoted here-document body that holds the name, for each
# expansion of it that could write a held status.
_SH_BODY_WRITES = {
    "an arithmetic expansion": "$((rc = 3))",
    "a substitution": "$(read rc)",
    "a default assignment": "${rc:=3}",
    "a backquote": "`read rc`",
}


@pytest.mark.parametrize(
    "write", list(_SH_STATUS_WRITES.values()), ids=list(_SH_STATUS_WRITES)
)
def test_any_use_of_a_held_status_but_a_plain_read_is_a_finding_at_its_line(
    tmp_path, monkeypatch, write
):
    """A name `exit_passthrough` or `return` hands on is held only if every
    mention of it outside a comment is its binding or the plain read `$name`
    or `${name}`; any other is one finding at its own line, and the ending
    that hands it on is none."""
    body = 'false\nrc=$?\n%s\nexit_passthrough "$rc"\n' % write
    root = _sh_tree(
        tmp_path, monkeypatch, {"scripts/tool.sh": _SH_HEAD + body + _SH_TAIL}
    )
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:5: "), finding
    assert "`rc`" in finding and "line 6" in finding, finding
    assert _SH_CANNOT_SHOW in finding, finding


@pytest.mark.parametrize("template", [True, False], ids=["template", "project"])
def test_a_held_status_finding_warns_and_every_other_exit_fault_still_fails(
    tmp_path, monkeypatch, template
):
    """The held-status rule warns and never fails (scripts/expiring_tier_data.py
    `WARN_ONLY`): its finding keeps its text and goes to `exit-held-status`,
    which warns in the template and in a project with no baseline, while a
    bare `exit 3` beside it is still red under `exit-helper`."""
    held = 'false\nrc=$?\nrc=2\nexit_passthrough "$rc"\n'
    root = _sh_tree(
        tmp_path,
        monkeypatch,
        {
            "scripts/held.sh": _SH_HEAD + held + _SH_TAIL,
            "scripts/bare.sh": _SH_HEAD + "exit 3\n" + _SH_TAIL,
        },
    )
    manifest = root / "config" / "project.json"
    loaded = json.loads(manifest.read_text(encoding="utf-8"))
    loaded["expiring_tier"] = config_loader.read(str(_ROOT))["expiring_tier"]
    manifest.write_text(json.dumps(loaded, sort_keys=True), encoding="utf-8")
    if template:
        (root / expiring_tier.TEMPLATE_MARK).write_text("_subdirectory: .\n")
    shell = shell_findings(root)
    (finding,) = shell["held_status"]
    assert finding.startswith("scripts/held.sh:5: "), finding
    assert _SH_CANNOT_SHOW in finding and finding in shell["findings"], finding
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        red = exit_helper_red([], shell, str(root))
    warned = "\n".join(
        str(w.message)
        for w in caught
        if issubclass(w.category, expiring_tier.ExpiringTierWarning)
    )
    assert finding in warned and "exit-held-status" in warned, warned
    assert red, "the bare exit 3 was not red"
    assert all(line.startswith("scripts/bare.sh:") for line in red), red


# The fragment of the carriage-return finding that says the shell reads the
# CR as part of a word, true only where the CR ends a word.
_SH_CR_IN_A_WORD = "which the shell reads as part of its last word"
_SH_CR_CASES = {
    "every line, the first in the #! line": (
        _SH_GOOD.replace("\n", "\r\n"),
        1,
        "the system reads as part of the interpreter's name",
    ),
    "one line": (
        _SH_GOOD.replace("shellcheck tool.sh\n", "shellcheck tool.sh\r\n"),
        4,
        _SH_CR_IN_A_WORD,
    ),
    "the last line with no newline": (_SH_GOOD[:-1] + "\r", 7, _SH_CR_IN_A_WORD),
    "a substitution in a quoted word": (
        _SH_GOOD.replace(_SH_TAIL, 'x="$(true\r\n)"\n' + _SH_TAIL),
        7,
        _SH_CR_IN_A_WORD,
    ),
    "a comment": (
        _SH_GOOD.replace(_SH_TAIL, "# a note\r\n" + _SH_TAIL),
        7,
        "inside a comment",
    ),
    "a single-quoted string": (
        _SH_GOOD.replace(_SH_TAIL, "echo 'a\r\nb'\n" + _SH_TAIL),
        7,
        "inside a quoted string",
    ),
    "a double-quoted string": (
        _SH_GOOD.replace(_SH_TAIL, 'echo "a\r\nb"\n' + _SH_TAIL),
        7,
        "inside a quoted string",
    ),
    "a quoted here-document body": (
        _SH_GOOD.replace(_SH_TAIL, "cat <<'EOF'\na\r\nEOF\n" + _SH_TAIL),
        8,
        "inside a here-document body",
    ),
    "an unquoted here-document body": (
        _SH_GOOD.replace(_SH_TAIL, "cat <<EOF\na\r\nEOF\n" + _SH_TAIL),
        8,
        "inside a here-document body",
    ),
}


@pytest.mark.parametrize("case", list(_SH_CR_CASES.values()), ids=list(_SH_CR_CASES))
def test_a_carriage_return_line_end_is_one_finding_that_names_where_it_is(
    tmp_path, monkeypatch, case
):
    """A CR before a newline is red wherever it is, as the file's one
    finding; the finding says where the CR sits and claims the shell reads
    it as part of a word only where it ends one."""
    script, line, fragment = case
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:%d: " % line), finding
    assert "carriage return" in finding and "LF line endings" in finding, finding
    assert fragment in finding, finding
    if fragment != _SH_CR_IN_A_WORD:
        assert _SH_CR_IN_A_WORD not in finding, finding


def test_a_carriage_return_in_a_here_document_names_the_way_to_write_crlf(
    tmp_path, monkeypatch
):
    """A here-document that must emit CRLF stays LF in the file; the finding
    names the way to add the carriage returns as the text is written."""
    body = "cat <<'EOF'\na\r\nEOF\n"
    script = _SH_GOOD.replace(_SH_TAIL, body + _SH_TAIL)
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    (finding,) = shell_findings(root)["findings"]
    assert """awk '{ printf "%s\\r\\n", $0 }'""" in finding, finding


def test_a_carriage_return_in_a_file_the_gate_cannot_read_claims_no_place(
    tmp_path, monkeypatch
):
    """bash reads `esac` and a CR as one word, so a CRLF `case` cannot be
    read to its end: the finding names the carriage return and claims no
    place for it."""
    body = "case x in a) : ;;\r\nesac\r\n"
    script = _SH_GOOD.replace(_SH_TAIL, body + _SH_TAIL)
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:7: "), finding
    assert "carriage return" in finding and "LF line endings" in finding, finding
    assert _SH_CR_IN_A_WORD not in finding and "inside" not in finding, finding


# The fragment of the finding at an ending whose handed name nothing binds.
_SH_RENAMES = "renames a wrapped tool's status"
# (body after `false` on line 3, the finding's line, a fragment of it) for
# each shape that writes `rc=$?` but binds nothing, with the ending on line 5.
_SH_NOT_BINDINGS = {
    "an echo of the assignment": ("echo rc=$?\n", 5, _SH_RENAMES),
    "a subshell": ("(rc=$?)\n", 4, _SH_CANNOT_SHOW),
    "a substitution": ("x=$(rc=$?)\n", 4, _SH_CANNOT_SHOW),
    "a pipeline": ("rc=$? | cat\n", 4, _SH_CANNOT_SHOW),
    "the background": ("rc=$? &\n", 4, _SH_CANNOT_SHOW),
    "an assignment before a command": ("rc=$? true\n", 4, _SH_CANNOT_SHOW),
}


@pytest.mark.parametrize(
    "case", list(_SH_NOT_BINDINGS.values()), ids=list(_SH_NOT_BINDINGS)
)
def test_only_a_bare_assignment_statement_binds_a_held_status(
    tmp_path, monkeypatch, case
):
    """`name=$?` binds the held name only as a whole simple command in the
    main shell; any other shape that writes it binds nothing and is one
    finding."""
    shape, line, fragment = case
    body = 'false\n%sexit_passthrough "$rc"\n' % shape
    root = _sh_tree(
        tmp_path, monkeypatch, {"scripts/tool.sh": _SH_HEAD + body + _SH_TAIL}
    )
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:%d: " % line), finding
    assert fragment in finding, finding


@pytest.mark.parametrize(
    "line", list(_SH_BODY_WRITES.values()), ids=list(_SH_BODY_WRITES)
)
def test_a_held_status_an_unquoted_here_document_expands_is_a_finding(
    tmp_path, monkeypatch, line
):
    """An unquoted here-document body is expanded, so a name an expansion in
    it could write is a finding at its line."""
    body = 'false\nrc=$?\ncat <<EOF\n%s\nEOF\nexit_passthrough "$rc"\n' % line
    root = _sh_tree(
        tmp_path, monkeypatch, {"scripts/tool.sh": _SH_HEAD + body + _SH_TAIL}
    )
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:6: "), finding
    assert _SH_CANNOT_SHOW in finding, finding


# (held name, the line that mentions it) for each word that holds the name
# but names no variable.
_SH_NOT_MENTIONS = {
    "a file name": ("rc", "ls a.rc"),
    "an option": ("rc", "cmd --rc"),
    "an argument": ("rc", "echo rc"),
    "a subcommand named status": ("status", "git status"),
    "a redirection target": ("rc", "echo x >rc.log"),
    "a case pattern": ("rc", 'case "$1" in rc) : ;; esac'),
    "a path run as a command": ("rc", "./rc.sh"),
    "an assigned value": ("rc", "x=rc"),
    "a quoted argument": ("rc", 'echo "rc is $rc"'),
    "an unquoted here-document": ("rc", "cat <<EOF\nrc is $rc\nEOF"),
}


@pytest.mark.parametrize(
    "case", list(_SH_NOT_MENTIONS.values()), ids=list(_SH_NOT_MENTIONS)
)
def test_a_word_that_names_no_variable_is_no_mention(tmp_path, monkeypatch, case):
    """A mention of a held name is a word that names the variable: a file
    name, an option or an argument of a command that names no variable is
    none."""
    name, line = case
    body = 'false\n{0}=$?\n{1}\nexit_passthrough "${0}"\n'.format(name, line)
    root = _sh_tree(
        tmp_path, monkeypatch, {"scripts/tool.sh": _SH_HEAD + body + _SH_TAIL}
    )
    assert shell_findings(root)["findings"] == []


def test_a_binding_after_the_ending_binds_nothing(tmp_path, monkeypatch):
    body = 'false\nexit_passthrough "$rc"\nrc=$?\n'
    root = _sh_tree(
        tmp_path, monkeypatch, {"scripts/tool.sh": _SH_HEAD + body + _SH_TAIL}
    )
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:4: "), finding
    assert _SH_RENAMES in finding, finding


def test_each_ending_needs_its_own_binding_before_it(tmp_path, monkeypatch):
    """A binding before the second ending does not bind the first."""
    body = 'f() { exit_passthrough "$rc"; }\nfalse\nrc=$?\nexit_passthrough "$rc"\n'
    root = _sh_tree(
        tmp_path, monkeypatch, {"scripts/tool.sh": _SH_HEAD + body + _SH_TAIL}
    )
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:3: "), finding
    assert _SH_RENAMES in finding, finding


class _Visits(list):
    """A list that counts each item it hands out, by iteration or by index."""

    def __init__(self, items):
        super().__init__(items)
        self.visits = 0

    def __iter__(self):
        for item in super().__iter__():
            self.visits += 1
            yield item

    def __getitem__(self, k):
        self.visits += 1
        return super().__getitem__(k)


class _Scanned(str):  # noqa: SLOT000 - str allows no slot for the visit count
    """A str that counts each character a `count` or a slice of it reads."""

    visits = 0

    def count(self, sub, start=0, end=None):
        stop = len(self) if end is None else end
        self.visits += max(0, stop - start)
        return super().count(sub, start, end)

    def __getitem__(self, k):
        if isinstance(k, slice):
            self.visits += len(range(*k.indices(len(self))))
        return super().__getitem__(k)


@pytest.mark.parametrize("layout", ["interleaved", "grouped"])
def test_the_held_status_scan_visits_each_span_a_bounded_number_of_times(layout):
    """The scan of a held name walks the spans no command reads, the marks
    of the words and the text it counts lines in once, not once per use of
    the name: twice the comments, reads and mentions costs at most a little
    over twice the visits. `echo rc` is a word the marks judge, so the walk
    of the marks is counted, not skipped as a plain read is. A count, not a
    clock, so a slow host cannot fail it; it counts list indexing,
    iteration, `str.count` and slicing, and a scan made quadratic by some
    other means would pass it."""

    def visits(n):
        if layout == "grouped":
            # All comments before all reads reproduces queue row 70's shape.
            body = "# a comment\n" * n + 'echo "$rc"\n' * n
        else:
            body = '# a comment\necho "$rc"\necho rc\n' * n
        text = _Scanned(
            _SH_HEAD + "false\nrc=$?\n" + body + 'exit_passthrough "$rc"\n' + _SH_TAIL
        )
        _commands, spans, bindings, marks = shell_commands(str(text))
        spans, marks = _Visits(spans), _Visits(marks)
        _bound, other = _sh_name_uses(text, spans, "rc", bindings, marks)
        assert other == [], other
        return spans.visits + marks.visits + text.visits

    small, large = visits(500), visits(1000)
    assert small >= 500, small
    assert large <= 2 * small + 10, (small, large)


def test_a_carriage_return_inside_a_line_is_no_finding(tmp_path, monkeypatch):
    script = _SH_GOOD.replace(_SH_TAIL, "printf 'a\rb'\n" + _SH_TAIL)
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    assert shell_findings(root) == {"files": 1, "findings": [], "held_status": []}


def test_a_shell_script_that_does_not_source_the_helper_is_a_finding(
    tmp_path, monkeypatch
):
    script = _SH_GOOD.replace(_SH_HEAD, "#!/bin/sh\n")
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    assert shell_findings(root)["findings"] == [
        "scripts/tool.sh:1: does not source %s, so it cannot end through it; add "
        '`. "$(dirname "$0")/%s"` after the child_env re-exec line and before any ending'
        % (et.HELPER_SH, os.path.basename(et.HELPER_SH))
    ]


_SH_BEFORE_SOURCE = {
    "an exit of a member": 'exit "$EXIT_USAGE"\n',
    "a failure": 'exit_fail "$EXIT_USAGE" a b c\n',
    "a passthrough": 'false || exit_passthrough "$?"\n',
    "a return of a member": 'f() { return "$EXIT_USAGE"; }\n',
}


@pytest.mark.parametrize(
    "body", list(_SH_BEFORE_SOURCE.values()), ids=list(_SH_BEFORE_SOURCE)
)
def test_an_ending_before_the_line_that_sources_the_helper_is_a_finding(
    tmp_path, monkeypatch, body
):
    """The helper's names are unset until the line that sources it, so an
    ending that needs them must come after that line, in the text."""
    script = "#!/bin/sh\n" + body + _SH_HEAD.split("\n", 1)[1] + _SH_TAIL
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:2: "), finding
    assert "before line 3, which sources" in finding, finding


@pytest.mark.parametrize(
    "target",
    [
        '"$(dirname "$0")/lib.sh"',
        "./my_exit_codes.sh",
        '"$(dirname "$0")/exit_codes.sh.in"',
    ],
)
def test_a_shell_script_that_sources_another_file_is_a_finding(
    tmp_path, monkeypatch, target
):
    """Only a path ending in `/exit_codes.sh` is the helper; sourcing any
    other file leaves its names unset."""
    script = _SH_GOOD.replace('"$(dirname "$0")/exit_codes.sh"', target)
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": script})
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:1: does not source"), finding


# (opening, closing, levels a repetition spends) of each shape the reader
# nests into: a double quote is a level of its own.
_SH_NESTINGS = {
    "substitutions": ("$(", ")", 1),
    "quoted substitutions": ('"$(', ')"', 2),
    "expansions": ("${y:-", "}", 1),
    "quoted expansions": ('"${y:-', '}"', 2),
}


@pytest.mark.parametrize("shape", list(_SH_NESTINGS.values()), ids=list(_SH_NESTINGS))
def test_nesting_past_the_bound_is_one_finding_never_a_recursion_error(shape):
    """Past _SH_MAX_DEPTH levels the reader stops with one finding at the
    file and the line the nesting opens on; at the bound it reads."""
    opening, closing, levels = shape
    head = _SH_HEAD + "\n"

    def script(depth):
        return (
            head + "echo " + opening * depth + "a" + closing * depth + "\n" + _SH_TAIL
        )

    known, quiet = {"OK", "USAGE"}, {"OK"}
    at_bound = script(_SH_MAX_DEPTH // levels)
    assert shell_file_findings(at_bound, "s.sh", known, quiet) == []
    findings = shell_file_findings(script(3000), "s.sh", known, quiet)
    assert len(findings) == 1, findings[:3]
    assert findings[0].startswith("s.sh:4: cannot be read to its end"), findings
    assert "nests deeper than %d" % _SH_MAX_DEPTH in findings[0], findings


def test_a_backquote_counts_toward_the_nesting_bound():
    """A backquote is read by a reader of its own, which starts at the
    depth it was opened at, so the bound holds across it."""
    nested = "$(" * _SH_MAX_DEPTH + "a" + ")" * _SH_MAX_DEPTH
    text = _SH_HEAD + "echo `" + nested + "`\n" + _SH_TAIL
    (finding,) = shell_file_findings(text, "s.sh", {"OK"}, {"OK"})
    assert finding.startswith("s.sh:3: cannot be read to its end"), finding
    assert "nests deeper than %d" % _SH_MAX_DEPTH in finding, finding


def test_a_shell_script_that_never_ends_through_the_helper_is_a_finding(
    tmp_path, monkeypatch
):
    root = _sh_tree(tmp_path, monkeypatch, {"scripts/tool.sh": _SH_HEAD + "true\n"})
    (finding,) = shell_findings(root)["findings"]
    assert finding.startswith("scripts/tool.sh:1: never ends through"), finding


def test_the_helper_and_an_excluded_script_are_not_judged(tmp_path, monkeypatch):
    members = et.read_members(str(_ROOT))
    root = _sh_tree(
        tmp_path,
        monkeypatch,
        {
            et.HELPER_SH: et.render_shell(members),
            "vendor/tool.sh": "exit 3\n",
            "scripts/tool.sh": _SH_GOOD,
        },
        excluded={"vendor": "a vendored tool"},
    )
    assert shell_findings(root) == {"files": 1, "findings": [], "held_status": []}


def test_a_shell_script_found_by_its_shebang_is_judged(tmp_path, monkeypatch):
    root = _sh_tree(
        tmp_path, monkeypatch, {"bin/tool": "#!/usr/bin/env bash\nexit 3\n"}
    )
    findings = shell_findings(root)["findings"]
    assert findings[0].startswith("bin/tool:1: does not source"), findings
    assert findings[1].startswith("bin/tool:2: `exit 3` writes a number"), findings


def test_no_shell_script_and_no_reason_is_a_finding_not_a_pass(tmp_path, monkeypatch):
    root = _sh_tree(tmp_path, monkeypatch, {})
    result = shell_findings(root)
    assert result["files"] == 0
    assert len(result["findings"]) == 1 and "zero items" in result["findings"][0]


def test_no_shell_script_with_a_reason_passes(tmp_path, monkeypatch):
    root = _sh_tree(tmp_path, monkeypatch, {}, no_scripts="its gates are Python")
    assert shell_findings(root) == {"files": 0, "findings": [], "held_status": []}


def test_a_blank_no_scripts_reason_is_refused_not_a_pass(tmp_path, monkeypatch):
    root = _sh_tree(tmp_path, monkeypatch, {}, no_scripts="   ")
    with pytest.raises(config_loader.ConfigError, match="shell.no_scripts"):
        shell_findings(root)


def test_with_shell_off_every_shell_script_is_still_judged(tmp_path, monkeypatch):
    """The answer `shell` switches the shell tools only: the helper ships
    either way, so with `shell.enabled` false a script still ends through
    it, and a bare `exit 3` is a finding at its file and line."""
    root = _sh_tree(
        tmp_path,
        monkeypatch,
        {"scripts/ops/deploy.sh": "#!/bin/sh\nexit 3\n"},
        enabled=False,
    )
    result = shell_findings(root)
    assert result["files"] == 1, result
    assert any(
        f.startswith("scripts/ops/deploy.sh:2: `exit 3` writes a number")
        for f in result["findings"]
    ), result


def test_with_shell_off_no_shell_script_needs_no_reason(tmp_path, monkeypatch):
    """Off, a project with no shell script is the expected case, so zero
    scripts passes without `shell.no_scripts`; on, the same tree is the
    zero-items finding."""
    (tmp_path / "off").mkdir()
    (tmp_path / "on").mkdir()
    off = _sh_tree(tmp_path / "off", monkeypatch, {}, enabled=False)
    assert shell_findings(off) == {"files": 0, "findings": [], "held_status": []}
    on = _sh_tree(tmp_path / "on", monkeypatch, {}, enabled=True)
    (finding,) = shell_findings(on)["findings"]
    assert "shell.no_scripts gives no reason" in finding, finding


def test_with_no_repository_every_walked_shell_script_is_judged(tmp_path, monkeypatch):
    """A freshly generated project has no git yet and `make test` runs there:
    with no repository the gate judges every shell script the structure walk
    reaches, less the helper and `shell.excluded_paths`, as the
    committed-secrets gate falls back, rather than failing on git."""
    members = et.read_members(str(_ROOT))
    root = _sh_tree(
        tmp_path,
        monkeypatch,
        {
            et.HELPER_SH: et.render_shell(members),
            "vendor/tool.sh": "exit 3\n",
            "scripts/tool.sh": "#!/bin/sh\nexit 3\n",
        },
        excluded={"vendor": "a vendored tool"},
        git=False,
    )
    result = shell_findings(root)
    assert result["files"] == 1, result
    assert any(
        f.startswith("scripts/tool.sh:2: `exit 3` writes a number")
        for f in result["findings"]
    ), result
