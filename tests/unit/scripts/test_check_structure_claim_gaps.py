"""
title: Unit — check_structure gates that passed a false claim
kind: tests
layer: n/a
summary: A guard variable no test command reads, an entry waiver hiding absence findings, write spellings check_V missed, a frozen marker no class carries, a wrong-typed token, a missing requires-python, a spaced header key and a skipped source directory are each reported.
"""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
from corpus_level import docstring_meta  # noqa: E402

from hermetic_git import git_env  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """An empty project root with the gate's module state isolated."""
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    (root / "src").mkdir()
    monkeypatch.setattr(cs, "ROOT", str(root))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    monkeypatch.setattr(cs, "_RUN_MEMO", {})
    return root


def _put(root, relpath, text):
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --- check_W: the condition, not the body, is what tests a variable -----------


def _guard(body):
    value = cs._GUARD_IGNORE_CLAUSE + "x))" + body
    return cs._guard_value_findings("Makefile:1", value, ["CI", "RALPH"])


@pytest.mark.parametrize(
    "body",
    [
        '@if [ -n "$(CI)" ]; then echo "unless $(RALPH) set"; exit 1; fi',
        '@if [ -n "$(CI)" ]; then exit 1; echo $$RALPH; fi',
        '@test -z "$(CI)" || exit 1; echo ${RALPH}',
    ],
)
def test_a_variable_named_outside_the_guard_condition_is_not_tested(body):
    found = _guard(body)
    assert len(found) == 1 and "misses RALPH" in found[0], found


@pytest.mark.parametrize(
    "body",
    [
        '@test -z "$(CI)" || exit 1; test -z "$(RALPH)" || exit 1',
        '@case "$(CI)$(RALPH)" in "") ;; *) exit 1 ;; esac',
        '@if [ -n "$(CI)" ]; then exit 1; fi; if [ -n "$(RALPH)" ]; then exit 1; fi',
    ],
)
def test_a_guard_may_test_each_variable_in_its_own_command(body):
    assert _guard(body) == []


@pytest.mark.parametrize(
    "message",
    [
        'echo "refused; unset $(RALPH)"',
        'echo >&2 "$(RALPH)"',
        "{ printf '%s' \"$$RALPH\"; }",
        '>&2 echo "$(RALPH)"',
        ': "$(RALPH)"',
        "X=$(RALPH)",
        "true # [ $(RALPH) ]",
    ],
)
def test_a_variable_in_a_message_is_not_tested(message):
    found = _guard('@if [ -n "$(CI)" ]; then %s; exit 1; fi' % message)
    assert len(found) == 1 and "misses RALPH" in found[0], found


@pytest.mark.parametrize("ref", ["$(RALPH)", "${RALPH}", "$$RALPH", "$${RALPH}"])
def test_every_spelling_in_the_condition_tests_the_variable(ref):
    assert _guard('@if [ -n "$(CI)%s" ]; then exit 1; fi' % ref) == []


@pytest.mark.parametrize(
    "body",
    [
        '@echo \\"x\\"; test -z "$(CI)$(RALPH)" || exit 1',
        '@echo "a \\" b"; test -z "$(CI)$(RALPH)" || exit 1',
        "@echo 'a\\'; test -z \"$(CI)$(RALPH)\" || exit 1",
        '@command test -z "$(CI)$(RALPH)" || exit 1',
        '@if builtin [ -n "$(CI)$(RALPH)" ]; then exit 1; fi',
    ],
)
def test_a_test_is_found_after_an_escape_or_a_builtin_prefix(body):
    assert _guard(body) == []


@pytest.mark.parametrize(
    "body",
    [
        '@refuse "$(CI)$(RALPH)"; exit 1',
        '@echo "$(CI)$(RALPH)" | grep -q . && exit 1',
        '@command -v test "$(CI)$(RALPH)"; exit 1',
        '@echo \\"; echo test "$(CI)$(RALPH)"; exit 1',
    ],
)
def test_a_refused_guard_is_told_which_commands_test(body):
    found = _guard(body)
    assert len(found) == 1 and "misses CI, RALPH" in found[0], found
    for command in ("`test`", "`[`", "`[[`", "`case`"):
        assert command in found[0], found


# --- check_M: an entry's waiver does not waive what is absent ------------------


def _parity(toml):
    practices = {
        "rulesets": {"ruff": {"extend_select": ["S"]}, "mypy": {"flags": ["strict"]}}
    }
    return cs._ruleset_parity_findings(practices, toml)[0]


@pytest.mark.parametrize(
    "toml",
    [
        '[tool.ruff.lint.per-file-ignores]\n"t/*" = ["S101"]  # practice-ok: r\n',
        '[project]\n# practice-ok: r\nname = "x"\n',
        '[project]\nkeywords = [\n  "x",  # practice-ok: r\n]\n',
    ],
)
def test_an_entry_waiver_leaves_absent_settings_reported(toml):
    found = _parity(toml)
    assert len(found) == 2, found


@pytest.mark.parametrize(
    "toml",
    [
        "# practice-ok: r\n\n[project]\nname = 'x'\n",
        "[tool.ruff.lint]  # practice-ok: r\n",
        "[project]\nname = 'x'\n# practice-ok: r\n",
    ],
)
def test_a_waiver_on_its_own_or_on_a_table_header_waives_absence(toml):
    assert _parity(toml) == []


# --- check_V: the spellings of a write ----------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        'import pathlib\npathlib.Path(p).write_text("x")',
        "import pathlib as pl\npl.Path(p).unlink()",
        'from pathlib import Path as P\nP(p).open("w")',
        'from pathlib import Path\nPath(p).open(mode="a")',
        "from pathlib import Path\nPath(p).open(mode)",
        "from os import remove\nremove(p)",
        "import os as o\no.replace(a, b)",
        "import shutil as sh\nsh.rmtree(p)",
        "from shutil import rmtree as r\nr(p)",
        "import os\nos.open(p, os.O_WRONLY)",
        "import os\nos.open(p, flags=os.O_RDONLY | os.O_CREAT)",
        "from os import O_APPEND, open\nopen(p, O_APPEND)",
        "import os\nos.utime(p)",
        "import os\nos.chown(p, 1, 1)",
        "import os\nos.mkfifo(p)",
        'import io\nio.open(p, "w")',
    ],
)
def test_a_write_is_seen_however_it_is_spelled(source):
    assert len(cs._write_sites(ast.parse(source))) == 1, source


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.open(p, os.O_RDONLY)",
        "import os\nos.open(p, flags)",
        "from pathlib import Path\nPath(p).open()",
        'from pathlib import Path\nPath(p).open("rb")',
        "from dataclasses import replace\nreplace(a)",
        "import mylib as sh\nsh.rmtree(p)",
        "def remove(p):\n    pass\nremove(p)",
        "text.replace(a, b)",
        "handle.open('w')",
        "from os import remove\nremove = xs.remove\nremove(p)",
        "from os import remove\nfor remove in fns:\n    remove(p)",
        "from os import remove\nwith held() as remove:\n    remove(p)",
        "from os import remove\ndef f(xs):\n    remove = xs.remove\n    remove(p)",
        "from os import remove\ndef f():\n    for remove in fns:\n        remove(p)",
        "from os import remove\ndef f(remove):\n    remove(p)",
        "import os as o\no = fake()\no.replace(a, b)",
        "from io import open as op\nop = fake\nop(p, 'w')",
        "from pathlib import Path as P\nP = Fake\nP(p).unlink()",
    ],
)
def test_a_lookalike_is_not_a_write(source):
    assert cs._write_sites(ast.parse(source)) == [], source


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.open(p, os.O_WRONLY)",
        "from os import O_APPEND, open\nopen(p, O_APPEND)",
    ],
)
def test_a_low_level_open_is_named_os_open(source):
    assert [what for _, what in cs._write_sites(ast.parse(source))] == ["os.open"]


# --- check_K: a marker that no class carries ----------------------------------


def _frozen(tree, source, marker="practice: frozen-config"):
    _put(
        tree, "config/practices.json", json.dumps({"tokens": {"config_marker": marker}})
    )
    _put(tree, "src/m.py", source)
    cs.check_K()


@pytest.mark.parametrize(
    "source, line",
    [
        ("# practice: frozen-config\n\nclass C:\n    pass\n", 1),
        ("class C:\n    pass\n\n\n# practice: frozen-config\n", 5),
        ("# practice: frozen-config\nimport os\n", 1),
    ],
)
def test_a_marker_on_no_class_is_reported(tree, source, line):
    _frozen(tree, source)
    assert cs.errors == []
    assert len(cs.warnings) == 1 and "m.py:%d:" % line in cs.warnings[0], cs.warnings


def test_an_attached_marker_is_not_an_orphan(tree):
    _frozen(
        tree,
        "from typing import NamedTuple\n# practice: frozen-config\n"
        "class C(NamedTuple):\n    a: int\n",
    )
    assert (cs.errors, cs.warnings) == ([], [])


@pytest.mark.parametrize("marker", [3, ["m"], {"m": 1}, False])
def test_a_marker_token_that_is_no_string_is_refused(tree, marker):
    with pytest.raises(cs.config_loader.WrongValue, match="config_marker"):
        _frozen(tree, "x = 1\n", marker)


# --- check_J and check_L: a wrong-typed token is not the unset one ------------


@pytest.mark.parametrize("value", ["json", 3, {"json": 1}, False])
def test_a_tensor_token_that_is_no_list_is_refused(tree, value):
    _put(
        tree,
        "config/practices.json",
        json.dumps({"tokens": {"tensor_base_types": value}}),
    )
    _put(
        tree,
        "config/project.json",
        json.dumps({"practices": {"profiles": {"cuda": True}}}),
    )
    with pytest.raises(cs.config_loader.WrongValue, match="tensor_base_types"):
        cs.check_L()


@pytest.mark.parametrize("value", ["json", 3, {"json": 1}, False])
def test_an_exception_token_that_is_no_list_is_one_error(tree, monkeypatch, value):
    _put(
        tree,
        "config/practices.json",
        json.dumps({"tokens": {"stdlib_exception_modules": value}}),
    )
    monkeypatch.setattr(cs, "CHECKS", (("J", cs.check_J),))
    found = cs.run_checks(str(tree), project_checks=False)
    assert len(found) == 1, found
    assert found[0][:2] == ("J", "error"), found
    assert "tokens.stdlib_exception_modules is not a list" in found[0][2], found


# --- check_H: a declared Python with nothing to compare it to -----------------


@pytest.mark.parametrize(
    "pyproject",
    [
        None,
        "[project]\nname = 'x'\n",
        "[project]\nrequires-python = 3\n",
    ],
)
def test_a_python_floor_that_cannot_be_compared_is_a_warning(tree, pyproject):
    _put(
        tree,
        "config/project.json",
        json.dumps({"layers": {"backend": {"python": ">=3.12"}}}),
    )
    if pyproject:
        _put(tree, "pyproject.toml", pyproject)
    cs.check_H()
    said = [w for w in cs.warnings if "requires-python" in w]
    assert len(said) == 1, cs.warnings
    assert not [e for e in cs.errors if "requires-python" in e], cs.errors


@pytest.mark.parametrize("floor", ["<4", "==3.*", "!=3.9.*", ""])
@pytest.mark.parametrize("same", [True, False])
def test_any_requires_python_string_is_compared_bound_or_not(tree, floor, same):
    declared = floor if same else ">=3.12"
    _put(
        tree,
        "config/project.json",
        json.dumps({"layers": {"backend": {"python": declared}}}),
    )
    _put(tree, "pyproject.toml", '[project]\nrequires-python = "%s"\n' % floor)
    cs.check_H()
    said = [m for m in cs.errors + cs.warnings if "requires-python" in m]
    assert len(said) == (0 if same else 1), said
    assert not [w for w in cs.warnings if "requires-python" in w], cs.warnings


# --- the module header grammar ------------------------------------------------

_KEYS = ("title", "summary", "layer", "public_api", "owner", "visibility")
_HEAD = "title: T\nsummary: real\n"

_HEADERS = [
    *[("%s : value" % key, {key: "value"}) for key in _KEYS],
    ("\ntitle\t: T\nkind: tests\nsummary : s", {"title": "T", "summary": "s"}),
    # A spaced key after the block is prose: a numpy-style field list.
    *[
        (
            _HEAD + "\nAttributes\n----------\n%s : str" % key,
            {"title": "T", "summary": "real"},
        )
        for key in _KEYS[1:]
    ],
    ("Prose first.\n\nvisibility : str\neffect : str", {}),
    # A key the block states is never overridden below it.
    *[
        ("%s: kept\n\n%s: later" % (key, key), {key: "kept"})
        for key in ("summary", "visibility")
    ],
    (
        "visibility: restricted\nkind: x\n\nvisibility : str\nvisibility: public",
        {"visibility": "restricted"},
    ),
    # Inside the block the last occurrence wins.
    ("title: a\ntitle : b", {"title": "b"}),
    # A tight key the block does not state is read wherever it sits.
    ("Prose.\n\nowner: a\nowner: b", {"owner": "b"}),
]


@pytest.mark.parametrize("doc, expected", _HEADERS)
def test_both_header_readers_agree_on_what_a_header_states(doc, expected):
    class Policy:
        keys = _KEYS

    assert docstring_meta(doc)[0] == expected
    assert cs._module_meta(doc, Policy) == expected


# --- an ignored directory name inside a code root -----------------------------


def test_python_under_an_ignored_name_in_a_code_root_is_reported(tree, monkeypatch):
    env = git_env(str(tree))
    subprocess.run(["git", "init", "-q", str(tree)], check=True, env=env)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    _put(tree, ".gitignore", "venv/\n")
    _put(tree, "src/app/build/__init__.py", "")
    _put(tree, "src/app/build/other.py", "")
    _put(tree, "src/app/venv/ignored.py", "")
    _put(tree, "src/app/dist/data.txt", "")
    _put(tree, "build/top.py", "")
    cs.check_D()
    said = [w for w in cs.warnings if "no check reads" in w]
    assert len(said) == 1 and "src/app/build" in said[0], cs.warnings
    assert cs.errors == []


def test_a_tracked_file_that_is_not_on_disk_is_not_reported(tree, monkeypatch):
    env = git_env(str(tree))
    subprocess.run(["git", "init", "-q", str(tree)], check=True, env=env)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    _put(tree, "src/app/build/gone.py", "")
    subprocess.run(["git", "-C", str(tree), "add", "src"], check=True, env=env)
    (tree / "src/app/build/gone.py").unlink()
    cs.check_D()
    assert [w for w in cs.warnings if "no check reads" in w] == []
