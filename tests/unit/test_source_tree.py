"""
title: Unit — project imports require Python tree evidence
kind: tests
layer: n/a
summary: A directory name alone does not own an installed import; modules, regular packages and directories holding project Python files own unresolved imports. Unreadable directory evidence raises a named refusal.
"""

import ast
import os

import pytest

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


# --- env_scan: every spelling of an environment read ---------------------------------


def _scan(source):
    reads, unjudged = st.env_scan(ast.parse(source))
    return reads, unjudged


def _reads(source):
    return [name for _line, name in _scan(source)[0]]


def _unjudged(source):
    return _scan(source)[1]


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.environ['A']",
        "import os\nos.environ.get('A')",
        "import os\nos.environ.pop('A', None)",
        "import os\nos.environ.setdefault('A', 'x')",
        "import os\n'A' in os.environ",
        "import os\n'A' not in os.environ",
        "import os\nos.getenv('A')",
        "import os\nos.getenv(key='A')",
        "from os import getenv\ngetenv('A')",
        "from os import getenv as g\ng('A')",
        "from os import getenv as g\ng(key='A')",
        "from os import environ\nenviron['A']",
        "from os import environ as E\nE['A']",
        "from os import environ as E\nE.get('A')",
        "from os import environ as E\n'A' not in E",
        "import os\ne = os.environ\ne.get('A')",
        "import os\ne = os.environ\nf = e\nf['A']",
        "from os import environ\ne = environ\n'A' in e",
        "import os\nOTHER = os.environ\nOTHER['A']",
        "import os\nos.environb[b'A']",
        "import os\nos.getenvb(b'A')",
        "from os import environb\nb = environb\nb.get(b'A')",
        "def f():\n    from os import environ as E\n    return E['A']",
        "import os\nNAME = 'A'\nos.environ[NAME]",
        "import os\nNAME = 'A'\nos.environ.get(NAME)",
        # a getter held in a name
        "import os\ng = os.getenv\ng('A')",
        "import os\ng = os.getenvb\ng(b'A')",
        "import os\ng = os.environ.get\ng('A')",
        "from os import getenv\ng = getenv\nh = g\nh('A')",
        # a mapping or getter unpacked from a tuple
        "import os\n(e,) = (os.environ,)\ne['A']",
        "import os\ne, g = os.environ, os.getenv\ng('A')",
        "import os\n[e] = [os.environ]\ne['A']",
        # a name given to getattr as a constant
        "import os\ngetattr(os, 'environ').get('A')",
        "import os\ngetattr(os, 'environ')['A']",
        "import os\ngetattr(os, 'getenv')('A')",
        "import os\ne = getattr(os, 'environ')\n'A' in e",
        "import os\ngetattr(os.environ, 'get')('A')",
        # the module imported under another name, or inside a function
        "import os as o\no.environ['A']",
        "def f():\n    import os\n    return os.getenv('A')",
        # a constant held in the function that reads it
        "import os\ndef f():\n    N = 'A'\n    return os.environ[N]",
        # an alias made in one scope and read in a nested one
        "import os\ndef f():\n    e = os.environ\n    def g():\n        return e['A']\n    return g",
        # a name declared global
        "import os\ndef f():\n    global e\n    e = os.environ\ndef g():\n    return e['A']",
        # a parameter called environ or getenv is the one handed in
        "def f(environ):\n    return environ['A']",
        "def f(getenv):\n    return getenv('A')",
        "f = lambda environ: environ.get('A')",
        "def f(environ):\n    return g(environ), dict(environ)\n    environ['A']",
        # an augmented subscript reads before it writes
        "import os\nos.environ['A'] += 'x'",
    ],
)
def test_env_scan_finds_every_spelling_of_a_read(source):
    assert _reads(source) == ["A"]
    assert _unjudged(source) == []


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.environ['A'] = 'x'",
        "import os\ndel os.environ['A']",
        "import os\ngetenv = lambda k: k\nx = 1",
        "environ = {}\nx = 1",
        "from os import environ\nenviron.update(B='1')",
        "from os import environ\nenviron.clear()",
        "e = {'A': 1}\ne['A']",
        "other = {'A': 1}\n'A' in other",
        # a name that is only called environ or getenv
        "def f():\n    environ = {}\n    return environ['A']",
        "getenv = lambda k: k\ngetenv('A')",
        "class C:\n    environ = {}\n    x = environ['A']",
        # an alias of the environment made in one scope is not one in another
        "import os\ndef f():\n    e = os.environ\n    return 1\ndef g(e):\n    return e['A']",
        "import os\ne = os.environ\ndef g():\n    e = {}\n    return e['A']",
        "import os\ndef f():\n    g = os.getenv\ndef h(g):\n    return g('A')",
        # an import in one function does not bind the name in another
        "def f():\n    from os import environ\ndef g():\n    return environ['A']",
        # a class body's name is not visible to its methods
        "import os\nclass C:\n    e = os.environ\n    def m(self, e):\n        return e['A']",
        # an attribute that is not the os module's
        "def f(self):\n    return self.environ['A']",
        "import config\nconfig.environ['A']",
    ],
)
def test_env_scan_does_not_invent_a_read(source):
    assert _scan(source) == ([], [])


def test_an_alias_of_something_else_is_not_environ():
    assert _reads("import os\ne = os.path\ne['A']") == []
    assert _reads("e = {}\nf = e\nf['A']") == []


@pytest.mark.parametrize(
    "source, line",
    [
        ("import os\ndef f(name):\n    return os.environ.get(name)", 3),
        ("import os\ndef f(name):\n    return os.environ[name]", 3),
        ("import os\ndef f(name):\n    return name in os.environ", 3),
        ("import os\ndef f(name):\n    return os.getenv(name)", 3),
        ("import os\ndef f(name):\n    return os.getenv(key=name)", 3),
        ("import os\ndef f(name):\n    return os.environ.pop(name, None)", 3),
        ("import os\ndef f(*a):\n    return os.environ.get(*a)", 3),
        ("import os\nos.environ.get('A' + 'B')", 2),
        ("def f(environ, n):\n    return environ[n]", 2),
        ("def f(environ, n):\n    return n in environ", 2),
        ("def f(getenv, n):\n    return getenv(n)", 2),
        ("def f(environ, n):\n    return environ.get(n)", 2),
        ("import os\nfor k in ('A', 'B'):\n    os.environ[k]", 3),
        ("import os\nNAME = 'A'\nNAME = 'B'\nos.environ[NAME]", 4),
        ("import os\nfrom m import NAME\nos.environ[NAME]", 3),
        # a name held in a name that is rebound is no constant
        ("import os\ndef f(n):\n    N = n\n    return os.environ[N]", 4),
        # the raw bytes of a name that is not UTF-8 have no spelling
        ("import os\nos.environb[b'\\xff']", 2),
        ("import os\ng = os.getenv\ng()", 3),
        ("import os\ng = os.getenv\ndef f(name):\n    return g(name)", 4),
    ],
)
def test_a_name_the_finder_cannot_spell_is_an_unjudged_site(source, line):
    assert _reads(source) == []
    assert _unjudged(source) == [(line, "dynamic-key")]


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.environ | {}",
        "import os\n{} | os.environ",
        "import os\ndict(os.environ)",
        "import os\ndict(os.environ, A='1')",
        "import os\nlist(os.environ)",
        "import os\nsorted(os.environ)",
        "import os\nos.environ.copy()",
        "import os\nos.environ.items()",
        "import os\nos.environ.keys()",
        "import os\nos.environ.values()",
        "import os\nfor k in os.environ:\n    pass",
        "import os\n[k for k in os.environ]",
        "import os\n{**os.environ}",
        "import os\n[*os.environ]",
        "import os\nf(*os.environ)",
        "from os import environ\ndict(environ)",
        "import os\ne = os.environ\ne.copy()",
        "import os\ne = os.environ\nfor k in e:\n    pass",
        "import os\nos.environb.copy()",
        "import os\ngetattr(os.environ, 'copy')()",
        "import os\nos.environ == {}",
        "import os\nlen(os.environ)",
    ],
)
def test_a_whole_environment_read_is_an_unjudged_site(source):
    reads, unjudged = _scan(source)
    assert reads == []
    assert [kind for _line, kind in unjudged] == ["whole-environment"], unjudged


@pytest.mark.parametrize(
    "source",
    [
        "import os\ndef f(e):\n    pass\nf(os.environ)",
        "import os\ndef f(env=None):\n    pass\nf(env=os.environ)",
        "import os\nf(**os.environ)",
        "import os\nsubprocess.run(['x'], env=os.environ)",
        "import os\ndef f():\n    return os.environ",
        "import os\nclass C:\n    def __init__(self):\n        self.env = os.environ",
        "import os\ne = os.environ or {}\ne['A']",
        "import os\ne = os.environ if x else {}\ne['A']",
        "import os\nx = [os.environ]",
        "import os\nx = {'k': os.environ}",
        "import os\ndef f(env=os.environ):\n    pass",
        "import os\nmap(os.getenv, ['A'])",
        "import os\nf(os.getenv)",
        "import os\nself.get = os.getenv",
        "import os\nf(os.environ.get)",
        "from os import environ\nf(environ)",
        "import os\n(e, f) = (os.environ, 1, 2)\ne['A']",
        "import os\ne, = os.environ\n",
        "import os\ndef f(**kw):\n    pass\nf(env=os.environ)",
        "import os\nprint(os.environ)",
        "import os\nbool(os.environ) or not os.environ",
    ],
)
def test_an_environment_handed_on_is_an_unjudged_site(source):
    reads, unjudged = _scan(source)
    assert reads == []
    assert unjudged, source
    assert {kind for _line, kind in unjudged} <= {"handoff", "whole-environment"}
    assert "handoff" in {kind for _line, kind in unjudged}, unjudged


def test_the_lines_of_a_read_and_of_an_unjudged_site_are_sorted():
    source = (
        "import os\n"
        "def f(n):\n"
        "    os.environ[n]\n"
        "    os.environ['B']\n"
        "    dict(os.environ)\n"
        "    os.getenv('A')\n"
    )
    reads, unjudged = _scan(source)
    assert reads == [(4, "B"), (6, "A")]
    assert unjudged == [(3, "dynamic-key"), (5, "whole-environment")]


def test_python_env_reads_returns_the_names_and_the_unjudged_sites(tmp_path):
    path = tmp_path / "m.py"
    path.write_text(
        "import os\n"
        "def f(n):\n"
        "    return os.environ.get(n), os.environ.get('A')\n"
        "dict(os.environ)\n",
        encoding="utf-8",
    )
    names, unjudged = st.python_env_reads(path)
    assert names == {"A"}
    assert unjudged == [(3, "dynamic-key"), (4, "whole-environment")]
