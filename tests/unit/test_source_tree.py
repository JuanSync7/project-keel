"""
title: Unit — project imports require Python tree evidence
kind: tests
layer: n/a
summary: A directory name alone does not own an installed import; modules, regular packages and directories holding project Python files own unresolved imports. Unreadable directory evidence raises a named refusal.
"""

import ast
import os
from pathlib import Path

import pytest

import optional_deps
import source_tree as st

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("head", ["mcp", "docs"])
@pytest.mark.parametrize(
    "statement", ["import {head}.types", "from {head}.types import Item"]
)
def test_directory_alone_does_not_own_an_external_import(tmp_path, head, statement):
    (tmp_path / head).mkdir()
    (tmp_path / "caller.py").write_text(statement.format(head=head), encoding="utf-8")
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == []
    assert st.import_edges(tmp_path, ["caller.py"], [""]) == []


@pytest.mark.parametrize("head", ["mcp", "docs"])
def test_a_regular_package_owns_a_missing_import(tmp_path, head):
    (tmp_path / head).mkdir()
    (tmp_path / head / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "caller.py").write_text(
        f"from {head}.missing import Item", encoding="utf-8"
    )
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == [
        ("caller.py", 1, f"{head}.missing.Item")
    ]


@pytest.mark.parametrize("head", ["mcp", "docs"])
def test_a_resolved_namespace_module_is_a_project_import(tmp_path, head):
    (tmp_path / head).mkdir()
    (tmp_path / head / "local.py").write_text("", encoding="utf-8")
    (tmp_path / "caller.py").write_text(f"import {head}.local", encoding="utf-8")
    assert st.import_edges(tmp_path, ["caller.py"], [""]) == [
        ("caller.py", 1, f"{head}/local.py")
    ]
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == []


@pytest.mark.parametrize("sibling", ["sibling.py", "nested/sibling.py"])
@pytest.mark.parametrize("importer", ["caller.py", "scripts/a.py"])
def test_a_namespace_directory_owns_missing_submodules(tmp_path, sibling, importer):
    head = tmp_path / "scripts"
    (head / sibling).parent.mkdir(parents=True)
    (head / sibling).write_text("", encoding="utf-8")
    (tmp_path / importer).write_text(
        "from scripts import gone\nimport scripts.gone2\n", encoding="utf-8"
    )
    assert st.unresolved_imports(tmp_path, [importer], ["", "scripts/"]) == [
        (importer, 1, "scripts.gone"),
        (importer, 2, "scripts.gone2"),
    ]


def test_a_docs_only_directory_does_not_own_an_external_import(tmp_path):
    (tmp_path / "docs" / "guides").mkdir(parents=True)
    (tmp_path / "docs" / "guides" / "intro.md").write_text("Guide", encoding="utf-8")
    (tmp_path / "caller.py").write_text("import docs.external", encoding="utf-8")
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == []
    assert st.import_edges(tmp_path, ["caller.py"], [""]) == []


def test_unreadable_directory_evidence_refuses_naming_the_head(tmp_path, monkeypatch):
    head = tmp_path / "scripts"
    head.mkdir()
    (tmp_path / "caller.py").write_text("import scripts.gone", encoding="utf-8")
    scandir = os.scandir

    def unreadable(path):
        if os.fspath(path) == str(head):
            raise PermissionError(13, "cannot scan", str(head))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", unreadable)
    with pytest.raises(st.SourceTreeError, match=r"scripts.*cannot classify"):
        st.unresolved_imports(tmp_path, ["caller.py"], [""])


# --- env_scan: closed literal grammar ----------------------------------------------


def test_optional_dependency_policy_exposes_its_literal_environment_key():
    assert optional_deps.ENV_VAR == "KEEL_REQUIRED_EXTRAS"
    names, unjudged = st.python_env_reads(Path(optional_deps.__file__))
    assert names == {"KEEL_REQUIRED_EXTRAS"}
    assert unjudged == []


def _scan(source):
    return st.env_scan(ast.parse(source))


@pytest.mark.parametrize(
    "expression",
    [
        "ENV['A']",
        "ENV.get('A')",
        "ENV.get('A', None)",
        "ENV.pop('A')",
        "ENV.pop('A', None)",
        "ENV.setdefault('A')",
        "ENV.setdefault('A', 'x')",
        "'A' in ENV",
        "ENV['A'] = 'x'",
        "del ENV['A']",
    ],
)
@pytest.mark.parametrize(
    "prefix, mapping",
    [
        ("import os", "os.environ"),
        ("import os as o", "o.environ"),
        ("from os import environ", "environ"),
        ("from os import environ as E", "E"),
    ],
)
def test_judged_mapping_shapes(expression, prefix, mapping):
    assert _scan(prefix + "\n" + expression.replace("ENV", mapping)) == ([(2, "A")], [])


@pytest.mark.parametrize("arguments", ["'A'", "'A', None"])
@pytest.mark.parametrize(
    "prefix, getter",
    [
        ("import os", "os.getenv"),
        ("import os as o", "o.getenv"),
        ("from os import getenv", "getenv"),
        ("from os import getenv as g", "g"),
    ],
)
def test_judged_getter_shapes(arguments, prefix, getter):
    assert _scan(prefix + "\n" + getter + "(" + arguments + ")") == ([(2, "A")], [])


@pytest.mark.parametrize(
    "source, sites",
    [
        # The four reviewer following holes are refused at the source reference.
        ("import os\nattr = input()\ngetattr(os, attr)['A']", [(3, "handoff")]),
        ("import os\nclass C:\n    e = os.environ\nC.e['A']", [(3, "handoff")]),
        (
            "import os\nK = 'B'\nclass C:\n    x = os.environ[K]\n    K = 'A'",
            [(4, "dynamic-key")],
        ),
        (
            "import os\ndef f(environ):\n    environ = os.environ\n    return environ['A']",
            [(3, "handoff")],
        ),
        ("import os\nos.environ[key]", [(2, "dynamic-key")]),
        ("import os\nos.environ.get(key)", [(2, "dynamic-key")]),
        ("import os\nos.getenv(key)", [(2, "dynamic-key")]),
        ("import os\nkey in os.environ", [(2, "dynamic-key")]),
        ("import os\n'A' not in os.environ", [(2, "dynamic-key")]),
        ("import os\nK = 'A'\nos.environ[K]", [(3, "dynamic-key")]),
        ("import os\nos.environ[b'A']", [(2, "dynamic-key")]),
        ("import os\nos.getenv(key='A')", [(2, "dynamic-key")]),
        ("import os\nos.environ.get(*args)", [(2, "dynamic-key")]),
        ("import os\nos.environ.get('A', **kw)", [(2, "dynamic-key")]),
        ("import os\nos.environ['A'] += 'x'", [(2, "dynamic-key")]),
        ("import os\nos.environb[b'A']", [(2, "handoff")]),
        ("import os\nos.getenvb(b'A')", [(2, "handoff")]),
        ("import os\nos.putenv('A', 'x')", [(2, "handoff")]),
        ("import os\nos.unsetenv('A')", [(2, "handoff")]),
        ("import os\ngetattr(os, 'environ')['A']", [(2, "handoff")]),
        ("import os\ngetattr(os, 'path')", [(2, "handoff")]),
        ("import os\ne = os.environ\ne['A']", [(2, "handoff")]),
        ("import os\ng = os.getenv\ng('A')", [(2, "handoff")]),
        ("import os\ne, g = os.environ, os.getenv", [(2, "handoff"), (2, "handoff")]),
        ("import os\nf(os.environ)", [(2, "handoff")]),
        ("import os\nf(os.getenv)", [(2, "handoff")]),
        ("import os\nf(os.environ.get)", [(2, "handoff")]),
        ("import os\ndef f():\n    return os.environ", [(3, "handoff")]),
        ("import os\nos.environ", [(2, "handoff")]),
        ("import os\nos.environ.copy()", [(2, "whole-environment")]),
        ("import os\nos.environ.items()", [(2, "whole-environment")]),
        ("import os\nos.environ.keys()", [(2, "whole-environment")]),
        ("import os\nos.environ.values()", [(2, "whole-environment")]),
        ("import os\nos.environ.update(A='1')", [(2, "whole-environment")]),
        ("import os\nos.environ.clear()", [(2, "whole-environment")]),
        ("import os\ndict(os.environ)", [(2, "whole-environment")]),
        ("import os\nfor k in os.environ:\n    pass", [(2, "whole-environment")]),
        ("import os\n[k for k in os.environ]", [(2, "whole-environment")]),
        ("import os\n{**os.environ}", [(2, "whole-environment")]),
        ("import os\nos.environ | {}", [(2, "whole-environment")]),
        ("import os\nos.environ == {}", [(2, "whole-environment")]),
        ("def f():\n    import os as o\n    return o.environ['A']", [(3, "handoff")]),
        ("from os import environb as E\nE[b'A']", [(2, "handoff")]),
        ("import os as o\no = other\no.environ['A']", [(3, "handoff")]),
        ("from os import environ as E\nE = {}\nE['A']", [(3, "handoff")]),
    ],
)
def test_unjudged_shapes(source, sites):
    assert _scan(source) == ([], sites)


@pytest.mark.parametrize(
    "source",
    [
        "def f(environ):\n    return environ['A']",
        "def f(getenv):\n    return getenv('A')",
        "f = lambda environ: environ.get('A')",
        "environ = {}\nenviron['A']",
        "getenv = lambda key: key\ngetenv('A')",
        "import config\nconfig.environ['A']",
        "def f(self):\n    return self.environ['A']",
    ],
)
def test_unrelated_names_are_not_environment_references(source):
    assert _scan(source) == ([], [])


def test_literal_empty_key_is_judged():
    assert _scan("import os\nos.environ['']") == ([(2, "")], [])


def test_python_env_reads_returns_names_and_sites(tmp_path):
    path = tmp_path / "m.py"
    path.write_text(
        "import os\nos.environ[key]\nos.getenv('A')\ndict(os.environ)\n",
        encoding="utf-8",
    )
    assert st.python_env_reads(path) == (
        {"A"},
        [(2, "dynamic-key"), (4, "whole-environment")],
    )
