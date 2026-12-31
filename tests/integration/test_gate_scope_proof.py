"""
title: Integration — the gate-scope readers catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate on what the test gates cover catches each planted fault: code too new for the oldest Python, a test that skips in silence, and an imported package that installing `.[dev]` does not bring.

It also plants a frontend option hidden in a comment, a hook entry the gate cannot read
and a tool pin that is not an exact requirement.

The sources, Makefiles and requirements are made up. The gate itself,
test_gate_scope.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))
import test_gate_scope as gate  # noqa: E402
from test_gate_scope import (  # noqa: E402
    _brought_by,
    _dev_pins,
    _floor_exempt,
    _floor_message,
    _floor_report,
    _folded_ast_uses,
    _imported_names,
    _old_python3,
    _old_python_safe,
    _option,
    _python3_hook_commands,
    _ruff_hook_revs,
    _silent_skip_calls,
    _too_new_syntax,
)

import optional_deps  # noqa: E402

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "text,lines",
    [
        ("import ast\nx = ast.Str\n", [2]),
        ('import ast\nx = getattr(ast, "Str", ())\n', [2]),
        ('value = getattr(elt, "s", None)\n', [1]),
        ('hasattr(ast, "Num")\n', [1]),
        ("from ast import NameConstant\n", [1]),
        ('if type(node).__name__ == "Str":\n    x = node.s\n', []),
        ('x = getattr(node, "value", None)\n', []),
    ],
)
def test_the_folded_ast_scan_judges_code(text, lines):
    assert _folded_ast_uses(text, "sample.py") == lines


@pytest.mark.parametrize(
    "dependency, expected",
    [
        ("value = 1\n", True),
        ("from __future__ import annotations\nvalue = 1\n", False),
        ("import unavailable_backend\nvalue = 1\n", False),
        ("try:\n    import unavailable_backend\nexcept ImportError:\n    pass\n", True),
        (
            "try:\n    from unavailable_backend import value\n"
            "except ModuleNotFoundError:\n    pass\n",
            True,
        ),
        (
            "try:\n    import unavailable_backend\n"
            "except (ValueError, ImportError):\n    pass\n",
            True,
        ),
        (
            "try:\n    import unavailable_backend\n"
            "except (ValueError, ModuleNotFoundError):\n    pass\n",
            True,
        ),
        ("try:\n    import unavailable_backend\nexcept Exception:\n    pass\n", False),
        ("try:\n    import unavailable_backend\nexcept:\n    pass\n", False),
        (
            "try:\n    import unavailable_backend\nexcept builtins.ImportError:\n    pass\n",
            False,
        ),
        (
            "try:\n    if enabled:\n        import unavailable_backend\n"
            "except ImportError:\n    pass\n",
            False,
        ),
        (
            "try:\n    with context:\n        import unavailable_backend\n"
            "except ImportError:\n    pass\n",
            False,
        ),
        (
            "try:\n    def load():\n        import unavailable_backend\n"
            "except ImportError:\n    pass\n",
            False,
        ),
        (
            "try:\n    import unavailable_backend\nexcept ImportError:\n"
            "    try:\n        import fallback_backend\n    except ImportError:\n        pass\n",
            True,
        ),
        (
            "try:\n    import unavailable_backend\nexcept ImportError:\n"
            "    import fallback_backend\n",
            False,
        ),
        (
            "try:\n    pass\nexcept ImportError:\n    pass\n"
            "else:\n    import unavailable_backend\n",
            False,
        ),
        (
            "try:\n    pass\nexcept ImportError:\n    pass\n"
            "finally:\n    import unavailable_backend\n",
            False,
        ),
        (
            "try:\n    import unavailable_backend\nexcept ImportError:\n    pass\n"
            "if (value := 1):\n    pass\n",
            False,
        ),
    ],
)
def test_old_python_safety_follows_relative_siblings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dependency: str, *, expected: bool
) -> None:
    """Follow sibling syntax and allow only directly guarded optional imports."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    entry = scripts / "entry.py"
    entry.write_text("from .dependency import value\n", encoding="utf-8")
    (scripts / "dependency.py").write_text(dependency, encoding="utf-8")
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert _old_python_safe(entry) is expected


@pytest.mark.parametrize(
    "module, expected",
    [("value = 1\n", True), ("if (value := 1):\n    pass\n", False), (None, False)],
)
def test_old_python_safety_follows_a_module_of_a_folder(
    tmp_path, monkeypatch, module, expected
):
    """`from jobs import x` is followed into scripts/jobs/x.py; one no file
    holds is no keel module."""
    entry = tmp_path / "scripts" / "entry.py"
    (tmp_path / "scripts" / "jobs").mkdir(parents=True)
    entry.write_text("from jobs import dependency\n", encoding="utf-8")
    if module is not None:
        path = tmp_path / "scripts" / "jobs" / "dependency.py"
        path.write_text(module, encoding="utf-8")
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert _old_python_safe(entry) is expected


@pytest.mark.parametrize(
    "handler",
    ["raise", "sys.exit(1)", "raise RuntimeError('missing') from None"],
)
@pytest.mark.parametrize("exception", ["ImportError", "ModuleNotFoundError"])
def test_propagating_import_handler_does_not_exempt_the_floor(
    tmp_path, monkeypatch, handler, exception
):
    entry = tmp_path / "entry.py"
    entry.write_text(
        "import sys\ntry:\n    import unavailable_backend\n"
        "except %s:\n    %s\n" % (exception, handler),
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert ("unavailable_backend", False, False) in _imported_names(entry)
    assert not _old_python_safe(entry)
    assert _floor_exempt("python3 entry.py", set(), "python3 floor.py") is None


@pytest.mark.parametrize(
    "handler, expected",
    [
        ("pass", True),
        ("backend = None", True),
        ("backend = fallback", True),
        ("return", True),
        ("return None", True),
        (
            "try:\n    import fallback_backend\nexcept ImportError:\n    return None",
            True,
        ),
        (
            "try:\n    from fallback_backend import backend\n"
            "except ModuleNotFoundError:\n    backend = None",
            True,
        ),
        (
            "try:\n    import fallback_backend\nexcept ImportError:\n"
            "    try:\n        import last_backend\n"
            "    except ImportError:\n        return None",
            True,
        ),
        ("import fallback_backend", False),
        ("from fallback_backend import backend", False),
        ("handle_missing()", False),
        ("backend = handle_missing()", False),
        ("return handle_missing()", False),
        ("return fallback", False),
        ("backend.attr = None", False),
        ("for backend in backends:\n    pass", False),
        ("with context:\n    pass", False),
        ("if enabled:\n    pass", False),
        ("try:\n    import fallback_backend\nexcept ImportError:\n    raise", False),
        ("try:\n    import fallback_backend\nexcept Exception:\n    pass", False),
        (
            "try:\n    handle_missing()\n    import fallback_backend\n"
            "except ImportError:\n    pass",
            False,
        ),
        (
            "try:\n    import fallback_backend\nexcept ImportError:\n    pass\n"
            "else:\n    handle_missing()",
            False,
        ),
        (
            "try:\n    import fallback_backend\nexcept ImportError:\n    pass\n"
            "finally:\n    handle_missing()",
            False,
        ),
    ],
)
def test_optional_import_handler_uses_a_closed_recursive_grammar(
    tmp_path, monkeypatch, handler, *, expected
):
    entry = tmp_path / "entry.py"
    entry.write_text(
        "def load():\n    try:\n        import unavailable_backend\n"
        "    except ImportError:\n"
        + "".join("        " + line + "\n" for line in handler.splitlines()),
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert ("unavailable_backend", False, expected) in _imported_names(entry)
    assert _old_python_safe(entry) is expected
    assert (
        _floor_exempt("python3 entry.py", set(), "python3 floor.py") is not None
    ) is expected


def test_interpreter_floor_report_reads_nested_makefile_includes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "Makefile").write_text(
        "check-python:\n\t$(PY) floor.py\ninclude area.mk\n", encoding="utf-8"
    )
    (tmp_path / "area.mk").write_text("include nested.mk\n", encoding="utf-8")
    (tmp_path / "nested.mk").write_text(
        "unguarded:\n\t$(PY) -m pytest\nguarded: check-python\n\t$(PY) -m pytest\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    monkeypatch.setattr(gate, "_precommit_python3_commands", list)
    needy, _safe, missing = _floor_report()
    assert set(needy) == {"guarded", "unguarded"}
    assert missing == ["unguarded"]


def test_interpreter_floor_report_joins_a_target_split_across_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "Makefile").write_text(
        "check-python:\n\t$(PY) floor.py\nunit: other\nguarded: check-python\n"
        "other:\n\t@true\ninclude area.mk\n",
        encoding="utf-8",
    )
    (tmp_path / "area.mk").write_text(
        "unit:\n\t$(PY) -m pytest\nguarded:\n\t$(PY) -m pytest\n", encoding="utf-8"
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    monkeypatch.setattr(gate, "_precommit_python3_commands", list)
    needy, _safe, missing = _floor_report()
    assert set(needy) == {"guarded", "unit"}
    assert missing == ["unit"]


@pytest.mark.parametrize("include", ["absent.mk", "$(AREA)/rules.mk"])
def test_interpreter_floor_report_refuses_an_include_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, include: str
) -> None:
    (tmp_path / "Makefile").write_text(
        "check-python:\n\t$(PY) floor.py\ninclude " + include + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    monkeypatch.setattr(gate, "_precommit_python3_commands", list)
    with pytest.raises(AssertionError) as caught:
        _floor_report()
    assert include.rsplit("/")[0] in str(caught.value), str(caught.value)


@pytest.mark.parametrize("template", [False, True])
@pytest.mark.parametrize("target", ["new", "unit", "test", "new-test"])
def test_floor_message_branch_choice_without_make(tmp_path, template, target):
    if template:
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts/audit_project.py").touch()
    expected = (
        "template checkout"
        if target == "new" and not template
        else "requires Python >="
    )
    assert _floor_message(tmp_path, target) == expected


@pytest.mark.parametrize(
    "text,lines",
    [
        ('import pytest\npytest.importorskip("x")\n', [2]),
        ("sample = 'pytest.importorskip(\"x\")'\n", []),
        ('# pytest.importorskip("x")\n', []),
        ('from pytest import importorskip\nimportorskip("x")\n', [2]),
        ('from pytest import importorskip as s\ns("x")\n', [2]),
        ('import pytest\ns = pytest.importorskip\ns("x")\n', [3]),
        ('import pytest as p\np.importorskip("x")\n', [2]),
        ('import pytest\np = pytest\ns = p.importorskip\nt = s\nt("x")\n', [5]),
        ('import optional_deps\noptional_deps.importorskip("x", extra="dev")\n', []),
        ('import pytest\npytest.importorskip("x")  # langgraph\n', [2]),
        ('import pytest\npytest.importorskip("not_langgraph")\n', [2]),
        ('import pytest\npytest.importorskip("x", reason="langgraph")\n', [2]),
        ('import pytest\npytest.importorskip(\n    "x"\n)\n', [2]),
        ('import pytest\npytest.importorskip(modname="x")\n', [2]),
        ('import pytest\nf, g = pytest.importorskip, 1\nf("x")\n', [3]),
        ('import pytest\nfor s in (pytest.importorskip,):\n    s("x")\n', [3]),
        ('import pytest\ngetattr(pytest, "importorskip")("x")\n', [2]),
        ('import pytest\n(s := pytest.importorskip)("x")\n', [2]),
        ('from pytest import *\nimportorskip("x")\n', [2]),
        ('import pytest\n[s("x") for s in [pytest.importorskip]]\n', [2]),
    ],
)
def test_silent_skip_judges_code(text, lines):
    assert _silent_skip_calls(text, "sample.py") == lines


@pytest.mark.parametrize("module", sorted(optional_deps.DELIBERATELY_OPTIONAL))
@pytest.mark.parametrize("argument", ['"%s"', 'modname="%s"'])
def test_silent_skip_excuses_declared_optional_modules(module, argument):
    text = "import pytest\npytest.importorskip(%s)\n" % (argument % module)
    assert _silent_skip_calls(text, "optional.py") == []


def test_silent_skip_rejects_unparseable_modules():
    with pytest.raises(SyntaxError) as exc:
        _silent_skip_calls("def broken(\n", "broken_test.py")
    assert exc.value.filename == "broken_test.py"


def test_an_install_brings_what_its_requirements_require_and_nothing_else():
    """`template` is declared but not asked for, so what only it brings is not
    counted, installed or not; an extra asked of a requirement is."""
    project = {
        "name": "demo-proj",
        "dependencies": [],
        "optional-dependencies": {
            "dev": ["runner", "server[fast]", "old-toml; python_version < '3'"]
            + ["demo-proj[web]"],
            "web": ["Web.Kit"],
            "template": ["generator"],
        },
    }
    requires = {
        "runner": ["yaml-lib", "never; python_version < '3'"],
        "server": ["speedup; extra == 'fast'", "extra-only; extra == 'slow'"],
        "generator": ["templating"],
    }
    modules = {"yaml": ["Yaml_Lib"], "templating": ["templating"]}
    brought = _brought_by(
        project, ["dev"], lambda name: requires.get(name, []), modules
    )
    assert brought == {"runner", "yaml_lib", "yaml", "server", "speedup"} | {
        "old_toml",
        "web_kit",
    }


_NO_SUCH_PACKAGE = "keel_no_such_transport_package"


def _transports(enabled, extras):
    return {"transports": {"enabled": list(enabled), "extras": dict(extras)}}


def test_an_enabled_transports_surface_is_required_without_ci_declaring_it(
    monkeypatch,
):
    """A local `make verify` sets no KEEL_REQUIRED_EXTRAS, so the REST suites
    skipped there whenever FastAPI was missing, while config/project.json said
    the project serves REST. The enabled transport is the declaration: its
    extra's surface fails on a missing import, and a disabled one still skips."""
    monkeypatch.delenv(optional_deps.ENV_VAR, raising=False)
    served = _transports(["rest", "mcp"], {"rest": "transport"})
    unserved = _transports(["mcp"], {"rest": "transport"})
    assert optional_deps.required_extras(served) == {"transport"}
    assert optional_deps.required_extras(unserved) == set()
    with pytest.raises(ModuleNotFoundError):
        optional_deps.importorskip(_NO_SUCH_PACKAGE, extra="transport", loaded=served)
    with pytest.raises(pytest.skip.Exception):
        optional_deps.importorskip(_NO_SUCH_PACKAGE, extra="transport", loaded=unserved)
    with pytest.raises(pytest.fail.Exception):
        optional_deps.require_or_skip(
            available=False, extra="transport", reason="no server", loaded=served
        )
    with pytest.raises(pytest.skip.Exception):
        optional_deps.require_or_skip(
            available=False, extra="transport", reason="no server", loaded=unserved
        )


def test_a_transport_extra_outside_the_surface_vocabulary_is_an_error(monkeypatch):
    """A typo in transports.extras would quietly make the transport's tests
    skippable again, so it is refused the way a typo in CI's list is."""
    monkeypatch.delenv(optional_deps.ENV_VAR, raising=False)
    with pytest.raises(RuntimeError, match="tranport"):
        optional_deps.required_extras(_transports(["rest"], {"rest": "tranport"}))


def test_check_range_selection_respects_copier_exclusions(tmp_path, monkeypatch):
    import test_doc_drift
    import test_doc_drift_proof

    if not (_ROOT / "copier.yml").is_file():
        pytest.skip(test_doc_drift_proof._TEMPLATE_ONLY)
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    monkeypatch.setattr(
        test_doc_drift,
        "_git_listed",
        lambda root: [
            p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
        ],
    )
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "check_structure.py").write_text("def check_Z(): pass\n")
    (scripts / "README.md").write_text("checks A" + "-Z\n")
    private = tmp_path / "docs" / "private"
    private.mkdir(parents=True)
    record = private / "record.md"
    record.write_text("checks A" + "-M\n")
    config = tmp_path / "copier.yml"
    config.write_text('_exclude: ["docs/private/"]\n')
    assert record.is_file()
    gate.test_every_shipped_description_of_the_gate_names_the_real_check_range()
    config.write_text('_exclude: ["scripts/"]\n')
    with pytest.raises(AssertionError, match="record.md"):
        gate.test_every_shipped_description_of_the_gate_names_the_real_check_range()


@pytest.mark.parametrize("texts", [[], [("README.md", "No range here\n")]])
def test_check_range_scan_refuses_empty_sources_or_claims(tmp_path, monkeypatch, texts):
    import test_doc_drift

    (tmp_path / "copier.yml").touch()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/check_structure.py").write_text("def check_Z(): pass\n")
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    monkeypatch.setattr(test_doc_drift, "shipped_sources", lambda root: (texts, []))
    with pytest.raises(AssertionError, match="no .*sources|no .*claims"):
        gate.test_every_shipped_description_of_the_gate_names_the_real_check_range()


def test_check_range_scan_reads_labels_after_z(tmp_path, monkeypatch):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/check_structure.py").write_text(
        "def check_Z(): pass\ndef check_AA(): pass\n"
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert gate._highest_check_letter() == "AA"


@pytest.mark.parametrize(
    "source,key,expected",
    [
        ("// forbidOnly: true\nforbidOnly: false", "forbidOnly", "false"),
        (
            "/* passWithNoTests: false */ passWithNoTests: true",
            "passWithNoTests",
            "true",
        ),
        ("// forbidOnly: true", "forbidOnly", None),
        ("/* forbidOnly: true */", "forbidOnly", None),
        ('url: "http:///path/*literal*/", forbidOnly: true', "forbidOnly", "true"),
        ('testDir: "a//b", /* why */ forbidOnly: true', "testDir", '"a//b"'),
        (
            "a: `one\ntwo`, // forbidOnly: true\nforbidOnly: false",
            "forbidOnly",
            "false",
        ),
        (
            "a: 'one\\\ntwo', // forbidOnly: true\nforbidOnly: false",
            "forbidOnly",
            "false",
        ),
    ],
)
def test_frontend_options_ignore_comment_shadows(source, key, expected):
    assert _option(source, key) == expected


@pytest.mark.parametrize(
    "source",
    [
        "const r = /[\"']/\n// forbidOnly: true\nforbidOnly: false",
        "const r = /'/\n// forbidOnly: true\nforbidOnly: false",
        "name: 'unterminated",
        "name: `unterminated",
    ],
)
def test_an_unterminated_quote_in_a_frontend_config_fails_loudly(source):
    with pytest.raises(ValueError):
        _option(source, "forbidOnly")


@pytest.mark.parametrize(
    "hook",
    [
        '  entry: "python3 a.py"\n',
        "  entry: 'python3 a.py --check'\n",
        "- entry: python3 a.py\n",
        "  - {id: a, entry: python3 a.py, language: system}\n",
        "  entry:\n    python3 a.py\n",
        "  entry: >-\n    python3 a.py\n",
        "  entry: |  # why\n    python3 a.py\n",
        "  entry: python3\n    a.py\n",
        "  entry: python3 scripts/project_python.py\n    a.py\n",
        "  entry: python3 a.py\n    # a note\n\n    --check\n",
        "  entry: [python3, a.py]\n",
        "  entry:\n  - python3\n  - a.py\n",
        '  "entry": python3 a.py\n',
        "  entry: bash -c 'true # ' python3 a.py\n",
    ],
)
def test_a_python3_hook_the_gate_cannot_read_fails(hook):
    with pytest.raises(AssertionError, match="on one line"):
        _python3_hook_commands(hook)


def test_the_one_readable_python3_hook_form():
    text = (
        "# entry: python3 commented.py\n"
        "- id: python3-compat\n"
        "  args: [--target, python3]\n"
        "  files: ^python3/\n"
        "  entry: python3.11 b.py\n"
        "- id: a\n"
        "  name: runs under python3\n"
        "  entry: python3 a.py --check  # python3 here is a note\n"
        "  language_version: python3\n"
        "  language: system\n"
    )
    assert _python3_hook_commands(text) == [["python3", "a.py", "--check"]]


@pytest.mark.parametrize(
    "source",
    [
        "def f(x, /): pass\n",
        'x = 1\nprint(f"{x=}")\n',
        "match x:\n    case 1: pass\n",
        "with (open('a') as a, open('b') as b): pass\n",
        "value = {} | {}\n",
        "value = dict(a=1) | dict(b=2)\n",
        'value = f"{dict(a=1)=}"\n',
        "def f(a):\n    return 1, *a\n",
        "def f(a):\n    return *a,\n",
        "def f(a):\n    yield (1), *a\n",
        "for x in *a, *b:\n    pass\n",
        "for x in lambda a=1: a, *b:\n    pass\n",
        "def f(b):\n    return lambda a=1: a, *b\n",
        "@a[0]\ndef f(): pass\n",
        "@a().b\nclass C: pass\n",
        "for x in a:\n    try:\n        pass\n    finally:\n        continue\n",
        "while a:\n    try:\n        pass\n    finally:\n        if a:\n            continue\n",
    ],
)
def test_old_python_scan_rejects_later_grammar_and_literal_apis(tmp_path, source):
    path = tmp_path / "entry.py"
    path.write_text(source)
    assert _too_new_syntax(path), source


@pytest.mark.parametrize(
    "source",
    [
        "value = 1 | 2\n",
        "value = {1} | {2}\n",
        'value = "literal.removeprefix()"\n',
        "with (open('a')) as a: pass\n",
        "with (open('a')), open('b'): pass\n",
        'value = f"{dict(a=1)}"\n',
        'value = f"{1 == 2}"\n',
        'value = f"{1:1=2}"\n',
        "def f(a):\n    return (1, *a)\n",
        "def f(a):\n    return f(1, *a), [*a]\n",
        "def f(a):\n    x = yield\n    return x\n",
        "for x in (*a, *b):\n    y = x in a, *b\n",
        "@a.b\ndef f(): pass\n@a.b(c[0])\ndef g(): pass\n",
        "try:\n    pass\nfinally:\n    for x in a:\n        continue\n",
    ],
)
def test_old_python_scan_accepts_existing_operators_and_grouped_expressions(
    tmp_path, source
):
    path = tmp_path / "entry.py"
    path.write_text(source)
    assert _too_new_syntax(path) == []


@pytest.mark.parametrize(
    "version,at_least,found",
    [
        ("3 10", (), True),
        ("3 11", (), False),
        ("3 8", (3, 8), True),
        ("3 7", (3, 8), False),
    ],
)
def test_old_python_probe_uses_the_declared_project_minimum(
    tmp_path, monkeypatch, version, at_least, found
):
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.11"\n')
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    monkeypatch.setattr(os.path, "exists", lambda path: True)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args, 0, version + "\n", ""
        ),
    )
    assert (_old_python3(at_least) is not None) is found


@pytest.mark.parametrize(
    "items",
    [
        '# "mypy==2.1.0",\n"mypy>=1",',
        '"mypy>=1",  # was "mypy==2.1.0"',
        '"mypy==2.*",',
        '"mypy==2.1.0,<3",',
        '"mypy==2.1.0; python_version < \'3\'", "mypy>=1",',
    ],
    ids=["commented line", "trailing comment", "wildcard", "range", "marker"],
)
def test_a_pin_is_read_only_from_a_requirement(tmp_path, monkeypatch, items):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\n[project.optional-dependencies]\ndev = [\n'
        '"ruff==1.0",\n%s\n]\n' % items
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert _dev_pins() == {"ruff": "1.0"}


@pytest.mark.parametrize("ending", ["", "/", ".git", ".git/"])
def test_the_hook_rev_is_read_from_the_ruff_repository(tmp_path, monkeypatch, ending):
    (tmp_path / ".pre-commit-config.yaml").write_text(
        "repos:\n# ruff-pre-commit\n- repo: https://example.invalid/other\n"
        "  rev: v9\n- repo: https://example.invalid/ruff-pre-commit%s\n  rev: v1.0\n"
        % ending
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert _ruff_hook_revs() == ["1.0"]


@pytest.mark.parametrize(
    "statement, module",
    [
        ("from . import newer", "jobs/newer.py"),
        ("from .. import newer", "newer.py"),
        ("from ..pkg import newer", "pkg/newer.py"),
        ("import pkg.newer", "pkg/newer.py"),
        ("from pkg import newer", "pkg/__init__.py"),
        ("from pkg.newer import name", "pkg/newer.py"),
        ("import scripts.newer", "newer.py"),
    ],
)
def test_every_import_form_reaches_the_module_it_loads(
    tmp_path, monkeypatch, statement, module
):
    target = tmp_path / "scripts" / module
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("", encoding="utf-8")
    entry = tmp_path / "scripts/jobs/entry.py"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(statement + "\n", encoding="utf-8")
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    assert target in gate._local_imports(entry)


@pytest.mark.parametrize(
    "text",
    [
        "      entry: ./lint # replaces python3\n",
        "  - id: lint  # entry: python3 was here\n",
        '      entry: ./lint # "python3" was used\n',
        "      entry: ./lint\t# replaces python3\n",
    ],
)
def test_a_comment_does_not_make_a_python_hook(text):
    assert _python3_hook_commands(text) == []


@pytest.mark.parametrize(
    "entry", ["sh -c 'echo \" #\"; python3 x.py'", '"a \\" #b"; python3 x.py']
)
def test_a_hash_inside_quotes_hides_no_python3(entry):
    with pytest.raises(AssertionError, match="on one line"):
        _python3_hook_commands("      entry: %s\n" % entry)


@pytest.mark.parametrize("dots", [4, 100])
def test_an_import_from_above_the_root_reaches_nothing(tmp_path, monkeypatch, dots):
    (tmp_path / "newer.py").write_text("", encoding="utf-8")
    entry = tmp_path / "root/scripts/jobs/entry.py"
    entry.parent.mkdir(parents=True)
    entry.write_text("from %s import newer\n" % ("." * dots), encoding="utf-8")
    monkeypatch.setattr(gate, "_ROOT", tmp_path / "root")
    assert gate._local_imports(entry) == []
