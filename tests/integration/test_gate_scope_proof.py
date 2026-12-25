"""
title: Integration — the gate-scope readers catches each planted fault
kind: tests
layer: n/a
summary: The self-test of tests/integration/test_gate_scope.py, kept in the template (docs/adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md): what the interpreter-floor, folded-node, silent-skip and installed-package readers accept and refuse, on made-up sources, Makefiles and requirements. It imports the readers it proves from that file, which ships. Not a writer: it writes only under pytest's tmp_path.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))
import test_gate_scope as gate  # noqa: E402
from test_gate_scope import (  # noqa: E402
    _brought_by,
    _floor_exempt,
    _floor_message,
    _floor_report,
    _folded_ast_uses,
    _imported_names,
    _old_python_safe,
    _silent_skip_calls,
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
