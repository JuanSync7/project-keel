"""
title: Integration — the gate against shadowed project imports reads each sys.path form
kind: tests
layer: n/a
summary: Proves which sys.path roots the gate against shadowed project imports resolves, and that it refuses every other form by its source location and expression.

The gate itself, test_test_package_imports.py, ships to projects; its proof stays in the
template (ADR K-0033).
"""

import pytest
from test_test_package_imports import (
    _RESOLVED_FORMS,
    _TEMPORARY_FORM,
    _import_names,
    _sys_path_roots,
)

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "source, relative_root",
    [
        (
            'sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "jobs"))',
            "scripts/jobs",
        ),
        (
            'ROOT = Path(__file__).parent.parent\nsys.path.append(str(ROOT / "src"))',
            "src",
        ),
        (
            'ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\nsys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))',
            "scripts/hooks",
        ),
        (
            'def check():\n    local = Path(__file__).resolve().parents[1]\n    _sys.path.insert(0, str(local / "other"))',
            "other",
        ),
        ('sys.path.append("relative")', "relative"),
        ('monkeypatch.syspath_prepend("relative")', "relative"),
        ('patch.syspath_prepend(str(Path(__file__).parent.parent / "src"))', "src"),
        ('root = "src"\nsys.path.append(root)\nroot = "src"', "src"),
        ('root = "src"\nroot = "./src"\nsys.path.append(root)', "src"),
        (
            'root = "src"\ndef check():\n    root = "other"\n    sys.path.append(root)',
            "other",
        ),
        ('from sys import path as search_path\nsearch_path.append("src")', "src"),
    ],
)
def test_sys_path_roots_resolve_path_expressions(tmp_path, source, relative_root):
    path = tmp_path / "tests" / "test_paths.py"
    path.parent.mkdir()
    path.write_text(
        "import sys\nimport sys as _sys\nimport os\nfrom pathlib import Path\n"
        + source,
        encoding="utf-8",
    )
    assert _sys_path_roots(path, tmp_path) == {tmp_path / relative_root}


@pytest.mark.parametrize(
    "expression",
    [
        "tmp_path",
        "str(tmp_path)",
        'tmp_path / "src"',
        'str(tmp_path / "src")',
        'tmp_path / "src" / "nested"',
        'str(tmp_path / "src" / "nested")',
    ],
)
@pytest.mark.parametrize("static_root", [False, True])
def test_pytest_tmp_path_prepend_contributes_no_root(tmp_path, expression, static_root):
    path = tmp_path / "test_paths.py"
    path.write_text(
        "import sys\ndef test_it(monkeypatch, tmp_path):\n"
        "    monkeypatch.syspath_prepend(%s)\n"
        % expression
        + ('    sys.path.append("src")\n' if static_root else ""),
        encoding="utf-8",
    )
    assert _sys_path_roots(path, tmp_path) == (
        {tmp_path / "src"} if static_root else set()
    )


def test_pytest_tmp_path_prepend_before_a_later_rebinding(tmp_path):
    path = tmp_path / "test_paths.py"
    path.write_text(
        "def test_it(monkeypatch, tmp_path):\n"
        "    monkeypatch.syspath_prepend(tmp_path)\n"
        "    tmp_path = choose()\n",
        encoding="utf-8",
    )
    assert _sys_path_roots(path, tmp_path) == set()


@pytest.mark.parametrize("component", ["/abs/dir", "..", "a/../..", "", r"a\..\.."])
@pytest.mark.parametrize("wrapped", [False, True])
def test_pytest_tmp_path_prepend_refuses_unsafe_components(
    tmp_path, component, wrapped
):
    path = tmp_path / "test_paths.py"
    expression = "tmp_path / %r" % component
    if wrapped:
        expression = "str(%s)" % expression
    path.write_text(
        "def test_it(monkeypatch, tmp_path):\n"
        "    monkeypatch.syspath_prepend(%s)\n" % expression,
        encoding="utf-8",
    )
    with pytest.raises(
        AssertionError, match=r"test_paths\.py:2: cannot resolve sys.path root"
    ):
        _sys_path_roots(path, tmp_path)


@pytest.mark.parametrize(
    "source",
    [
        "def test_it(tmp_path):\n    sys.path.insert(0, tmp_path)",
        "def test_it(tmp_path):\n    sys.path.append(str(tmp_path))",
        "def test_it(tmp_path):\n    sys.path.extend([tmp_path])",
        "def test_it(monkeypatch, tmp_path):\n"
        "    renamed = tmp_path\n    monkeypatch.syspath_prepend(renamed)",
        "def test_it(monkeypatch, tmp_path):\n"
        "    monkeypatch.syspath_prepend(helper(tmp_path))",
        "def test_it(monkeypatch, tree):\n    monkeypatch.syspath_prepend(tree)",
        "def test_it(monkeypatch, tmp_path_factory):\n"
        "    monkeypatch.syspath_prepend(tmp_path_factory.mktemp('src'))",
        "def test_it(monkeypatch, tmp_path):\n"
        "    patch = monkeypatch\n    patch.syspath_prepend(tmp_path)",
        "def test_it(patch, tmp_path):\n    patch.syspath_prepend(tmp_path)",
        "check = lambda monkeypatch, tmp_path: monkeypatch.syspath_prepend(tmp_path)",
        "def test_it(monkeypatch, tmp_path):\n"
        "    check = lambda: monkeypatch.syspath_prepend(tmp_path)",
        "def test_it(monkeypatch, tmp_path, location):\n"
        "    monkeypatch.syspath_prepend(tmp_path / location)",
        "def test_it(monkeypatch, tmp_path):\n"
        "    monkeypatch.syspath_prepend(tmp_path.resolve())",
        "def test_it(monkeypatch, tmp_path):\n"
        "    monkeypatch.syspath_prepend(tmp_path if flag else tmp_path)",
        "def test_it(monkeypatch, tmp_path):\n"
        "    tmp_path = helper()\n    monkeypatch.syspath_prepend(tmp_path)",
        "def test_it(monkeypatch, tmp_path):\n"
        "    if flag:\n        tmp_path = helper()\n"
        "    monkeypatch.syspath_prepend(tmp_path)",
        "def test_it(monkeypatch, tmp_path):\n"
        "    monkeypatch = helper()\n    monkeypatch.syspath_prepend(tmp_path)",
        "def outer(monkeypatch, tmp_path):\n"
        "    def inner():\n        monkeypatch.syspath_prepend(tmp_path)",
        "def outer(monkeypatch):\n"
        "    def inner(tmp_path):\n        monkeypatch.syspath_prepend(tmp_path)",
        "def test_it(monkeypatch, **tmp_path):\n"
        "    monkeypatch.syspath_prepend(tmp_path)",
        "def test_it(*monkeypatch, tmp_path):\n"
        "    monkeypatch.syspath_prepend(tmp_path)",
        "monkeypatch.syspath_prepend(tmp_path)",
    ],
)
def test_other_temporary_sys_path_forms_stay_refused(tmp_path, source):
    path = tmp_path / "test_paths.py"
    path.write_text("import sys\n" + source, encoding="utf-8")
    with pytest.raises(
        AssertionError, match=r"test_paths\.py:\d+: cannot resolve sys.path root"
    ):
        _sys_path_roots(path, tmp_path)


@pytest.mark.parametrize(
    "source",
    [
        "sys.path.insert(0, choose_root())",
        "sys.path.append(unknown)",
        "root = root\nsys.path.append(root)",
        'root = "scripts"\ndef check(root):\n    sys.path.append(root)',
        'root = "first"\nsys.path.append(root)\nroot = "second"',
        'root = "first"\nroot = "second"\nsys.path.append(root)',
        'root = "first"\nalias = root\nsys.path.append(alias)\nroot = "second"',
        'root = "first"\nroot += "second"\nsys.path.append(root)',
        'root = "first"\nroot, other = choose()\nsys.path.append(root)',
        'root = "first"\n*root, other = choose()\nsys.path.append(root)',
        'root = "first"\nfor root in choices:\n    sys.path.append(root)',
        'root = "first"\ndef check(*root):\n    sys.path.append(root)',
        'root = "first"\ndef check(**root):\n    sys.path.append(root)',
        'root = "first"\ncheck = lambda root: sys.path.append(root)',
        'root = "first"\ntry:\n    work()\nexcept Exception as root:\n    sys.path.append(root)',
        'root = "first"\nmatch value:\n    case {"path": root}:\n        sys.path.append(root)',
        'root = "first"\nmatch value:\n    case [*root]:\n        sys.path.append(root)',
        'root = "first"\nmatch value:\n    case {**root}:\n        sys.path.append(root)',
        'root = "first"\nimport other as root\nsys.path.append(root)',
        'root = "first"\nif flag:\n    root = "second"\nsys.path.append(root)',
        'if flag:\n    root = "first"\n    root = "second"\nelse:\n    root = "second"\nsys.path.append(root)',
        'sys.path[:0] = ["first"]',
        'sys.path = ["first"] + sys.path',
        'sys.path.extend(["first"])',
        'sys.path += ["first"]',
        "monkeypatch.syspath_prepend(unknown)",
        'sys.path[0] = "first"',
        'sys.path[:] = ["first"]',
        'sys.path: list = ["first"]',
        'sys.path[:] += ["first"]',
        "sys.path *= 2",
        "sys.path[0] *= 2",
        'sys.path, other = ["first"], None',
        "del sys.path[:0]",
        "for sys.path in roots:\n    pass",
        "for sys.path[:] in roots:\n    pass",
        "with context() as sys.path:\n    pass",
        "[None for sys.path in roots]",
        "sys.path.insert(0, *roots)",
        'sys.path.append(root="first")',
        'import sys as _sys\n_sys.path[:0] = ["first"]',
        'from sys import path as search_path\nsearch_path.extend(["first"])',
    ],
)
def test_unresolved_sys_path_root_names_the_source_location(tmp_path, source):
    path = tmp_path / "test_paths.py"
    path.write_text("import sys\n" + source, encoding="utf-8")
    line = next(
        i
        for i, text in enumerate(source.splitlines(), 2)
        if any(
            form in text for form in ("sys.path", ".syspath_prepend", "search_path.")
        )
    )
    with pytest.raises(
        AssertionError, match=r"test_paths\.py:%s: cannot resolve" % line
    ):
        _sys_path_roots(path, tmp_path)


@pytest.mark.parametrize(
    "source, expression, name",
    [
        (
            "def make_root(base):\n    return base / 'src'\n"
            "def test_it(tmp_path):\n    sys.path.insert(0, str(make_root(tmp_path)))",
            "str(make_root(tmp_path))",
            "tmp_path",
        ),
        (
            "def test_it(tmp_path):\n    sys.path.insert(0, str(tmp_path / 'src'))",
            "str(tmp_path / 'src')",
            "tmp_path",
        ),
        (
            "def test_it(monkeypatch, tmp_path):\n"
            "    renamed = tmp_path\n"
            "    monkeypatch.syspath_prepend(str(renamed))",
            "str(renamed)",
            "tmp_path",
        ),
    ],
)
def test_unresolved_sys_path_root_quotes_the_expression_and_the_way_out(
    tmp_path, source, expression, name
):
    path = tmp_path / "test_paths.py"
    path.write_text("import sys\n" + source, encoding="utf-8")
    with pytest.raises(AssertionError) as raised:
        _sys_path_roots(path, tmp_path)
    message = str(raised.value)
    assert "test_paths.py:" in message
    assert "`%s`" % expression in message
    assert "name '%s' has no value the gate can read" % name in message
    assert "a parameter of the enclosing function" in message
    assert "The gate resolves: " in message
    assert "None" not in message


def test_resolved_forms_table_matches_what_the_gate_resolves(tmp_path):
    """Each form the refusal lists resolves, and the refusal prints every row."""
    for index, (description, example) in enumerate(_RESOLVED_FORMS):
        path = tmp_path / ("test_form_%d.py" % index)
        path.write_text(
            "import os\nimport sys\nfrom pathlib import Path\n" + example,
            encoding="utf-8",
        )
        assert _sys_path_roots(path, tmp_path), description
    path = tmp_path / "test_refused.py"
    path.write_text("import sys\nsys.path.append(choose())", encoding="utf-8")
    with pytest.raises(AssertionError) as raised:
        _sys_path_roots(path, tmp_path)
    assert all(description in str(raised.value) for description, _ in _RESOLVED_FORMS)
    assert _TEMPORARY_FORM in str(raised.value)


def test_unreadable_name_reasons_are_true_of_their_writes(tmp_path):
    """A name written by a non-assignment write says so, not that it is a parameter."""
    path = tmp_path / "test_paths.py"
    path.write_text(
        "import sys\nimport os as root\nsys.path.append(root)", encoding="utf-8"
    )
    with pytest.raises(AssertionError) as raised:
        _sys_path_roots(path, tmp_path)
    assert "name 'root' has no value the gate can read" in str(raised.value)
    assert "parameter" not in str(raised.value).split("The gate resolves")[0]


def test_a_root_python_itself_refuses_still_quotes_the_expression(tmp_path):
    """An index past the last parent raises IndexError, not the gate's own error."""
    path = tmp_path / "test_paths.py"
    path.write_text(
        "import sys\nfrom pathlib import Path\nsys.path.append(Path('a').parents[9])",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError) as raised:
        _sys_path_roots(path, tmp_path)
    assert "`Path('a').parents[9]`" in str(raised.value)
    assert "The gate resolves: " in str(raised.value)


@pytest.mark.parametrize(
    "source, relative_roots",
    [
        ("sys.path.pop(0)", set()),
        ('sys.path.remove("old")', set()),
        ("sys.path.clear()", set()),
        ("sys.path.reverse()", set()),
        ("sys.path.sort()", set()),
        (
            'if flag:\n    root = "first"\nelse:\n    root = "second"\nsys.path.append(root)',
            {"first", "second"},
        ),
        (
            'if flag:\n    root = "first"\nelse:\n    root = "second"\nsys.path.append(str(Path(root) / "nested"))',
            {"first/nested", "second/nested"},
        ),
        (
            'if flag:\n    root = "first"\nelif other:\n    root = "second"\nelse:\n    root = "third"\nsys.path.append(root)',
            {"first", "second", "third"},
        ),
        (
            'root = "first" if flag else "second"\nsys.path.append(root)',
            {"first", "second"},
        ),
        (
            'root = "first"\nroot = "first"\nsys.path.append(root)',
            {"first"},
        ),
        (
            'def first():\n    root = "first"\n    sys.path.append(root)\ndef second():\n    root = "second"\n    sys.path.append(root)',
            {"first", "second"},
        ),
    ],
)
def test_sys_path_roots_preserve_branches_and_scopes(tmp_path, source, relative_roots):
    path = tmp_path / "test_paths.py"
    path.write_text("import sys\nfrom pathlib import Path\n" + source, encoding="utf-8")
    assert _sys_path_roots(path, tmp_path) == {
        tmp_path / relative_root for relative_root in relative_roots
    }


def test_import_names_exclude_cache_and_nonidentifiers(tmp_path):
    for name in ("__pycache__", "not-a-package", "namespace"):
        (tmp_path / name).mkdir()
    for name in ("not-a-module.py", "module.py", "__init__.py", "readme.md"):
        (tmp_path / name).touch()
    assert _import_names({tmp_path}) == {"namespace", "module"}
