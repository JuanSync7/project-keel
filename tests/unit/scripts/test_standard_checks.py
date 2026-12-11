"""
title: Unit — standard_checks judges __all__ from the syntax tree on any repository
kind: tests
layer: n/a
summary: The R-CODE-12 rule, proven on planted trees under tmp_path in both shapes, a keel-shaped tree (src/<pkg>/ with AGENTS.md and config/project.json beside it) and a tree with no keel file at all. Each fault the old substring read let through, __all__ only in a comment or in a string, a computed list, a name that is not bound and a name listed twice, fails the runner with its own line, and a clean package passes; on the keel-shaped tree check_structure check_C reports the same line, because it calls the same function. A run over no Python file and a run over Python with no __init__.py each exit 13 with their own message, and a root that is missing or leaves the repository exits 2.
"""

import os
import stat
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import standard_checks as sc  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

_CLEAN = 'from .mod import f\n\n__all__ = ["f"]\n'
_MOD = "def f():\n    return 1\n"

# case -> (the __init__.py text, a phrase its finding holds)
_FAULTS = {
    "comment": ("# __all__ = ['f']\nfrom .mod import f\n", "defines no __all__"),
    "string": (
        "DOC = \"__all__ = ['f']\"\nfrom .mod import f\n",
        "defines no __all__",
    ),
    "computed": (
        'from .mod import f\n\nnames = ["f"]\n__all__ = names\n',
        "not a list or tuple literal",
    ),
    "unbound": (
        'from .mod import f\n\n__all__ = ["f", "ghost"]\n',
        "'ghost', which this module does not bind",
    ),
    "duplicate": (
        'from .mod import f\n\n__all__ = ["f", "f"]\n',
        "lists 'f' twice",
    ),
}


def _put(base, rel, text):
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _keel_shaped(tmp_path, init):
    """A tree shaped as the template lays one out: src/pkg beside AGENTS.md and a manifest."""
    _put(tmp_path, "AGENTS.md", "rules\n")
    _put(tmp_path, "CLAUDE.md", "@AGENTS.md\n")
    _put(tmp_path, "config/project.json", "{}\n")
    _put(tmp_path, "src/pkg/__init__.py", init)
    _put(tmp_path, "src/pkg/mod.py", _MOD)
    return ["src"]


def _bare(tmp_path, init):
    """A tree with no keel file at all."""
    _put(tmp_path, "lib/pkg/__init__.py", init)
    _put(tmp_path, "lib/pkg/mod.py", _MOD)
    return ["lib"]


_SHAPES = {"keel-shaped": _keel_shaped, "bare": _bare}


def _run(tmp_path, roots, capsys):
    code = sc.main(["--root", str(tmp_path), "--roots"] + roots)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize("shape", sorted(_SHAPES))
@pytest.mark.parametrize("case", sorted(_FAULTS))
def test_each_fault_fails_the_runner_on_either_tree(tmp_path, capsys, shape, case):
    text, phrase = _FAULTS[case]
    roots = _SHAPES[shape](tmp_path, text)
    code, out, err = _run(tmp_path, roots, capsys)
    assert code == ExitCode.FAILED, (out, err)
    assert phrase in out and "__init__.py:" in out, out
    assert "R-CODE-12" in err, err


@pytest.mark.parametrize("shape", sorted(_SHAPES))
def test_a_clean_package_passes_the_runner_on_either_tree(tmp_path, capsys, shape):
    roots = _SHAPES[shape](tmp_path, _CLEAN)
    code, out, err = _run(tmp_path, roots, capsys)
    assert code == ExitCode.OK, (out, err)
    assert "1 __init__.py file(s) judged, none failing" in out, out


@pytest.mark.parametrize("case", sorted(_FAULTS))
def test_check_c_reports_the_same_line_as_the_runner(tmp_path, monkeypatch, case):
    text, phrase = _FAULTS[case]
    _keel_shaped(tmp_path, text)
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    cs.check_C()
    assert len(cs.errors) == 1, cs.errors
    assert phrase in cs.errors[0] and "src/pkg/__init__.py:" in cs.errors[0], cs.errors


def test_check_c_passes_a_clean_package(tmp_path, monkeypatch):
    _keel_shaped(tmp_path, _CLEAN)
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    cs.check_C()
    assert cs.errors == []


def test_check_c_leaves_an_unparseable_init_to_check_d(tmp_path, monkeypatch):
    _keel_shaped(tmp_path, "def broken(:\n")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    cs.check_C()
    assert cs.errors == []


def test_the_runner_reports_an_unparseable_init(tmp_path, capsys):
    roots = _bare(tmp_path, "def broken(:\n")
    code, out, _ = _run(tmp_path, roots, capsys)
    assert code == ExitCode.FAILED and "cannot parse" in out, out


@pytest.mark.parametrize(
    "text, phrase",
    [
        (
            '__all__ = ["f"]\n__all__ += ["g"]\ndef f(): pass\ndef g(): pass\n',
            "not one top-level",
        ),
        (
            '__all__ = ["f"]\n__all__.append("g")\ndef f(): pass\n',
            "changed after it is written",
        ),
        (
            '__all__ = ["f"]\n__all__[0] = "g"\ndef f(): pass\n',
            "changed after it is written",
        ),
        (
            '__all__ = ["f"] + ["g"]\ndef f(): pass\ndef g(): pass\n',
            "not a list or tuple literal",
        ),
        ('__all__ = ["f", g]\ndef f(): pass\ng = 1\n', "not a string literal"),
        ('if True:\n    __all__ = ["f"]\ndef f(): pass\n', "not one top-level"),
        ('__all__ = ["f"]\n__all__ = ["f"]\ndef f(): pass\n', "not one top-level"),
        ('from .mod import *\n__all__ = ["f"]\n', "star import"),
    ],
)
def test_each_other_way_to_build_or_change_all_is_a_finding(text, phrase):
    messages = [m for _, m in sc.judge_init(text)]
    assert any(phrase in m for m in messages), messages


@pytest.mark.parametrize(
    "text",
    [
        '__all__ = ("f",)\ndef f(): pass\n',
        '__all__: list = ["f"]\ndef f(): pass\n',
        "__all__ = []\n",
        'import os.path\n__all__ = ["os"]\n',
        'try:\n    import fast as impl\nexcept ImportError:\n    impl = None\n__all__ = ["impl"]\n',
        'class A: pass\nB, C = 1, 2\n__all__ = ["A", "B", "C"]\n',
    ],
)
def test_each_lawful_way_to_bind_a_listed_name_passes(text):
    assert sc.judge_init(text) == []


def test_a_listed_submodule_is_bound_by_its_file(tmp_path):
    _put(tmp_path, "pkg/__init__.py", '__all__ = ["sub", "folder"]\n')
    _put(tmp_path, "pkg/sub.py", "")
    _put(tmp_path, "pkg/folder/__init__.py", "__all__ = []\n")
    text = (tmp_path / "pkg/__init__.py").read_text(encoding="utf-8")
    assert sc.judge_init(text, str(tmp_path / "pkg")) == []
    assert sc.judge_init(text) != [], "without the folder the names are unbound"


def test_a_run_over_no_python_file_exits_13_with_its_own_message(tmp_path, capsys):
    _put(tmp_path, "lib/readme.txt", "no code\n")
    code, out, err = _run(tmp_path, ["lib"], capsys)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "no Python file found" in err and out == "", (out, err)


def test_a_run_over_python_with_no_init_exits_13_with_its_own_message(tmp_path, capsys):
    _put(tmp_path, "lib/tool.py", _MOD)
    code, out, err = _run(tmp_path, ["lib"], capsys)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "no __init__.py to judge" in err, err
    assert "no Python file found" not in err, err


def test_a_missing_root_and_a_root_outside_the_repository_exit_2(tmp_path, capsys):
    _bare(tmp_path / "repo", _CLEAN)
    _put(tmp_path, "outside/pkg/__init__.py", _CLEAN)
    repo = tmp_path / "repo"
    for roots, phrase in (
        (["nope"], "is not a folder"),
        ([".."], "leaves the repository"),
    ):
        code = sc.main(["--root", str(repo), "--roots"] + roots)
        err = capsys.readouterr().err
        assert code == ExitCode.USAGE and phrase in err, (roots, err)


def test_a_dot_folder_and_a_cache_folder_are_not_walked(tmp_path, capsys):
    roots = _bare(tmp_path, _CLEAN)
    _put(tmp_path, "lib/.venv/pkg/__init__.py", "")
    _put(tmp_path, "lib/__pycache__/x/__init__.py", "")
    code, out, _ = _run(tmp_path, roots, capsys)
    assert code == ExitCode.OK and "1 __init__.py file(s)" in out, out


def test_roots_default_to_the_repository_root(tmp_path, capsys):
    _bare(tmp_path, _CLEAN)
    assert sc.main(["--root", str(tmp_path)]) == ExitCode.OK
    assert "1 __init__.py file(s)" in capsys.readouterr().out


def _unreadable(path):
    """Make *path* unreadable and return its old mode, to restore in a finally."""
    mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(0)
    return mode


_NOT_ROOT = pytest.mark.skipif(
    os.geteuid() == 0,
    reason="root reads a mode-0 folder, so the unreadable-path case cannot be planted",
)


@_NOT_ROOT
def test_an_unreadable_folder_is_could_not_judge_never_a_pass(tmp_path, capsys):
    roots = _bare(tmp_path, _CLEAN)
    _put(tmp_path, "lib/secret/__init__.py", "__all__ = ['ghost']\n")
    hidden = tmp_path / "lib" / "secret"
    mode = _unreadable(hidden)
    try:
        code, out, err = _run(tmp_path, roots, capsys)
    finally:
        hidden.chmod(mode)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "lib/secret" in out and "could not read" in out, out
    assert "none failing" not in out, out
    assert "could not judge" in err, err


@_NOT_ROOT
def test_an_unreadable_init_is_could_not_judge_never_a_pass(tmp_path, capsys):
    roots = _bare(tmp_path, _CLEAN)
    _put(tmp_path, "lib/other/__init__.py", _CLEAN)
    target = tmp_path / "lib" / "other" / "__init__.py"
    mode = _unreadable(target)
    try:
        code, out, err = _run(tmp_path, roots, capsys)
    finally:
        target.chmod(mode)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "lib/other/__init__.py" in out and "could not read" in out, out
    assert "none failing" not in out, out


@_NOT_ROOT
def test_a_finding_still_fails_the_run_beside_an_unreadable_folder(tmp_path, capsys):
    roots = _bare(tmp_path, _FAULTS["unbound"][0])
    _put(tmp_path, "lib/secret/__init__.py", _CLEAN)
    hidden = tmp_path / "lib" / "secret"
    mode = _unreadable(hidden)
    try:
        code, out, err = _run(tmp_path, roots, capsys)
    finally:
        hidden.chmod(mode)
    assert code == ExitCode.FAILED, (out, err)
    assert "does not bind" in out and "lib/secret" in out, out


@pytest.mark.parametrize(
    "text",
    [
        '__all__ = ["f"]\ndef f():\n    __all__ = ["x"]\n    return __all__\n',
        '__all__ = ["f"]\ndef f(): pass\nclass K:\n    __all__ = ["y"]\n',
    ],
)
def test_a_local_all_is_not_the_modules_all(text):
    assert sc.judge_init(text) == []


def test_a_local_all_alone_leaves_the_module_with_no_all():
    messages = [m for _, m in sc.judge_init("def f():\n    __all__ = ['x']\n")]
    assert any("defines no __all__" in m for m in messages), messages


@pytest.mark.parametrize(
    "use",
    [
        '__all__.count("f")',
        '__all__.index("f")',
        "len(__all__)",
        'print("f" in __all__)',
        "sorted(__all__)",
        "x = [n for n in __all__]",
        "y = __all__[0]",
    ],
)
def test_reading_all_is_not_changing_it(use):
    text = '__all__ = ["f"]\ndef f(): pass\n%s\n' % use
    assert sc.judge_init(text) == []


@pytest.mark.parametrize(
    "change",
    [
        '__all__.extend(["g"])',
        '__all__.insert(0, "g")',
        '__all__.remove("f")',
        "__all__.pop()",
        "__all__.clear()",
        "__all__.sort()",
        "__all__.reverse()",
        '__all__[:] = ["f"]',
        "del __all__[0]",
        'def late():\n    __all__.append("g")',
        'def rebind():\n    global __all__\n    __all__ = ["g"]',
    ],
)
def test_each_mutation_of_all_is_a_change(change):
    text = '__all__ = ["f"]\ndef f(): pass\n%s\n' % change
    messages = [m for _, m in sc.judge_init(text)]
    assert any("changed after it is written" in m for m in messages), messages


def test_a_local_all_mutated_in_its_own_function_is_not_the_modules_all():
    text = '__all__ = ["f"]\ndef f():\n    __all__ = ["x"]\n    __all__.append("z")\n'
    assert sc.judge_init(text) == []


# text -> a phrase its finding holds: a name the tree cannot show bound at every point
_NOT_BOUND = {
    "bare annotation": ('ghost: int\n__all__ = ["ghost"]\n', "does not bind"),
    "if False": ('if False:\n    ghost = 1\n__all__ = ["ghost"]\n', "does not bind"),
    "if TYPE_CHECKING": (
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n    from .mod import ghost\n"
        '__all__ = ["ghost"]\n',
        "does not bind",
    ),
    "if typing.TYPE_CHECKING": (
        "import typing\n"
        "if typing.TYPE_CHECKING:\n    from .mod import ghost\n"
        '__all__ = ["ghost"]\n',
        "does not bind",
    ),
    "deleted": ('ghost = 1\ndel ghost\n__all__ = ["ghost"]\n', "does not bind"),
    "optional import": (
        "try:\n    from .mod import ghost\nexcept ImportError:\n    pass\n"
        '__all__ = ["ghost"]\n',
        "only some paths",
    ),
    "one branch": (
        'import os\nif os.name:\n    ghost = 1\n__all__ = ["ghost"]\n',
        "only some paths",
    ),
    "only the handler": (
        'try:\n    pass\nexcept ImportError:\n    ghost = 1\n__all__ = ["ghost"]\n',
        "only some paths",
    ),
    "loop target": (
        'for ghost in range(2):\n    pass\n__all__ = ["ghost"]\n',
        "only some paths",
    ),
}


@pytest.mark.parametrize("case", sorted(_NOT_BOUND))
def test_a_name_the_tree_cannot_show_bound_is_a_finding(case):
    text, phrase = _NOT_BOUND[case]
    messages = [m for _, m in sc.judge_init(text)]
    assert any(phrase in m and "'ghost'" in m for m in messages), messages


@pytest.mark.parametrize(
    "text",
    [
        '__all__: list\n__all__ = ["f"]\ndef f(): pass\n',
        'import os\nif os.name:\n    f = 1\nelse:\n    f = 2\n__all__ = ["f"]\n',
        "from typing import TYPE_CHECKING\n"
        'if TYPE_CHECKING:\n    f = 1\nelse:\n    f = 2\n__all__ = ["f"]\n',
        'try:\n    from .mod import f\nexcept ImportError:\n    raise\n__all__ = ["f"]\n',
        'try:\n    import fast as f\nexcept ImportError:\n    f = None\n__all__ = ["f"]\n',
        'try:\n    pass\nfinally:\n    f = 1\n__all__ = ["f"]\n',
        'with open("x") as f:\n    pass\n__all__ = ["f"]\n',
        'import os\nif os.name:\n    f = 1\nelse:\n    raise SystemExit\n__all__ = ["f"]\n',
    ],
)
def test_a_name_bound_on_every_path_passes(text):
    assert sc.judge_init(text) == []


@pytest.mark.parametrize(
    "text, phrase",
    [
        ('from .mod import *\n__all__ = ["f"]\n', "star import"),
        (
            '__all__ = ["f"]\ndef __getattr__(name):\n    raise AttributeError(name)\n',
            "module-level __getattr__",
        ),
    ],
)
def test_a_name_the_tree_cannot_judge_says_so_and_is_not_called_unbound(text, phrase):
    messages = [m for _, m in sc.judge_init(text)]
    assert len(messages) == 1, messages
    assert phrase in messages[0] and "cannot be judged" in messages[0], messages
    assert "does not bind" not in messages[0], messages


def test_a_star_import_or_getattr_leaves_a_bound_name_passing():
    text = 'from .mod import *\nimport os\ndef __getattr__(n): raise AttributeError(n)\n__all__ = ["os"]\n'
    assert sc.judge_init(text) == []


def test_check_d_reports_the_unparseable_init_that_check_c_skips(tmp_path, monkeypatch):
    _keel_shaped(tmp_path, "def broken(:\n")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set())
    monkeypatch.setattr(cs, "_PARSE_DEFERRED", set())
    monkeypatch.setattr(cs, "_declared_python_floor", lambda: None)
    cs.check_D()
    assert len(cs.errors) == 1, cs.errors
    assert "src/pkg/__init__.py" in cs.errors[0], cs.errors
    assert "cannot be parsed" in cs.errors[0], cs.errors
