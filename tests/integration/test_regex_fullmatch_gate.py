"""
title: Integration — whole-value regex checks consume the entire input
kind: tests
layer: n/a
summary: Scans check_structure.code_roots except tests/ for match calls on literal regexes with whole-value end anchors, directly or through a scoped compiled pattern or class attribute, including byte patterns and MULTILINE flags. Synthetic modules prove the gate reports the unsafe forms and accepts fullmatch, prefix matches, escaped dollars and search/finditer scans. Dynamic patterns and cross-module bindings are outside this syntactic gate.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


def _regex_names(tree):
    """Resolve re imports, including aliases, without importing judged code."""
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "re":
                    names[alias.asname or alias.name] = "re"
        elif isinstance(node, ast.ImportFrom) and node.module == "re":
            for alias in node.names:
                names[alias.asname or alias.name] = "re." + alias.name
    return names


def _name(node, names):
    if isinstance(node, ast.Name):
        return names.get(node.id, "")
    if isinstance(node, ast.Attribute):
        return _name(node.value, names) + "." + node.attr
    return ""


def _unsafe_pattern(call):
    """Whether a literal regex has a whole-value end anchor.

    End-of-input alternatives inside prefix boundaries and lookarounds are
    scans, rather than a whole-value validation claim.
    """
    pattern = call.args[0] if call.args else None
    for keyword in call.keywords:
        if keyword.arg == "pattern":
            pattern = keyword.value
    if not isinstance(pattern, ast.Constant) or not isinstance(
        pattern.value, (str, bytes)
    ):
        return False
    text = pattern.value
    if isinstance(text, bytes):
        text = text.decode("latin1")
    escaped, class_start = False, None
    # One [excused, holds an end anchor] pair per open group, the whole
    # pattern first. A lookaround or an alternation excuses a group.
    groups = [[False, False]]
    for index, char in enumerate(text):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif class_start is not None:
            # A `]` that opens a class, after any `^`, is one of its members.
            if char == "]" and text[class_start + 1 : index] not in ("", "^"):
                class_start = None
        elif char == "[":
            class_start = index
        elif char == "(":
            look = text[index:].startswith(("(?=", "(?!", "(?<=", "(?<!"))
            groups.append([look, False])
        elif char == ")" and len(groups) > 1:
            excused, anchored = groups.pop()
            groups[-1][1] |= anchored and not excused
        elif char == "|" and len(groups) > 1:
            groups[-1][0] = True
        elif char == "$":
            groups[-1][1] = True
    # A bracket inside a (?#...) or verbose comment misleads the walk above, so
    # a pattern whose last character is an unescaped $ always counts.
    body = text[:-1]
    slashes = len(body) - len(body.rstrip("\\"))
    return groups[0][1] or (text.endswith("$") and slashes % 2 == 0)


def _match_lines(tree):
    """Unsafe match-call lines, retaining bindings within their lexical scope."""
    names = _regex_names(tree)
    lines = []

    def scope_nodes(scope):
        for node in st.scope_nodes(scope):
            yield node
            if isinstance(node, ast.Lambda):
                for expression in [*node.args.defaults, node.body]:
                    yield from ast.walk(expression)
                continue
            # Defaults, decorators and class bases execute in the enclosing scope.
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                expressions = node.decorator_list + node.args.defaults
                expressions += [
                    value for value in node.args.kw_defaults if value is not None
                ]
            elif isinstance(node, ast.ClassDef):
                expressions = node.decorator_list + node.bases
                expressions += [keyword.value for keyword in node.keywords]
            else:
                continue
            for expression in expressions:
                yield from ast.walk(expression)

    def compiled_bindings(scope):
        found = {}
        for node in scope_nodes(scope):
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            value = node.value
            if (
                not isinstance(value, ast.Call)
                or _name(value.func, names) != "re.compile"
            ):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                name = ast.unparse(target)
                found[name] = found.get(name, False) or _unsafe_pattern(value)
        return found

    def outer_bindings(scope):
        """Patterns a nested function binds to a name of *scope*, through
        `global` for the module and `nonlocal` for a function."""
        found = {}
        statement = ast.Global if scope is tree else ast.Nonlocal
        for function in ast.walk(scope):
            if function is scope or not isinstance(
                function, (ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                continue
            declared = {
                name
                for node in st.scope_nodes(function)
                if isinstance(node, statement)
                for name in node.names
            }
            for name, unsafe in compiled_bindings(function).items():
                if name in declared:
                    found[name] = found.get(name, False) or unsafe
        return found

    def judge(scope, inherited):
        compiled = dict(inherited)
        compiled.update(compiled_bindings(scope))
        for name, unsafe in outer_bindings(scope).items():
            compiled[name] = compiled.get(name, False) or unsafe
        # A method sees no bare name its class body binds.
        visible = dict(inherited) if isinstance(scope, ast.ClassDef) else compiled
        children = [
            node
            for node in scope_nodes(scope)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        for child in children:
            if isinstance(child, ast.ClassDef):
                for name, unsafe in compiled_bindings(child).items():
                    compiled[child.name + "." + name] = unsafe
                    visible[child.name + "." + name] = unsafe
        for node in scope_nodes(scope):
            if not isinstance(node, ast.Call):
                continue
            if _name(node.func, names) == "re.match":
                if _unsafe_pattern(node):
                    lines.append(node.lineno)
            elif isinstance(node.func, ast.Attribute) and node.func.attr == "match":
                receiver = node.func.value
                if compiled.get(ast.unparse(receiver)) or (
                    isinstance(receiver, ast.Call)
                    and _name(receiver.func, names) == "re.compile"
                    and _unsafe_pattern(receiver)
                ):
                    lines.append(node.lineno)
        for child in children:
            child_bindings = dict(visible)
            if isinstance(child, ast.ClassDef):
                for name, unsafe in compiled_bindings(child).items():
                    child_bindings["self." + name] = unsafe
                    child_bindings["cls." + name] = unsafe
                # Initializers bind instance patterns used by sibling methods.
                for method in st.scope_nodes(child):
                    if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    for name, unsafe in compiled_bindings(method).items():
                        if name.startswith(("self.", "cls.")):
                            child_bindings[name] = (
                                child_bindings.get(name, False) or unsafe
                            )
            judge(child, child_bindings)

    judge(tree, {})
    return sorted(set(lines))


def match_findings(root):
    """File:line findings for unsafe match calls in the owned source roots."""
    roots = tuple(name + "/" for name in cs.code_roots(str(root)) if name != "tests")
    files = [path for path in st.python_files(root) if path.startswith(roots)]
    if not files:
        raise st.SourceTreeError("no Python source to judge -- zero items")
    return [
        "%s:%d: use fullmatch for a whole-value check ending in $" % (path, line)
        for path in files
        for line in _match_lines(st.parse(root, path))
    ]


def test_whole_value_checks_use_fullmatch():
    findings = match_findings(_ROOT)
    assert not findings, "\n".join(findings)


@pytest.mark.parametrize(
    "function, pattern, value",
    [
        ("_guard_form", "_GUARD_PLAIN_LEAD", "override "),
        ("_guard_definitions", "_GUARD_PLAIN_LEAD", "override "),
        ("_guard_definitions", "_RULE_HEAD", "deploy:"),
    ],
)
def test_guard_whole_value_sites_refuse_a_trailing_newline(function, pattern, value):
    """Exercise the bound matcher each site uses before line normalization."""
    import check_structure as cs

    tree = ast.parse((_ROOT / "scripts/check_structure.py").read_text("utf-8"))
    owner = next(node for node in tree.body if getattr(node, "name", None) == function)
    calls = [
        node.func
        for node in ast.walk(owner)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == pattern
    ]
    assert len(calls) == 1, calls
    matcher = getattr(getattr(cs, pattern), calls[0].attr)
    assert matcher(value), (function, pattern, value)
    assert matcher(value + "\n") is None, (function, pattern, value)


@pytest.mark.parametrize(
    "source",
    [
        "import re\nTOKEN = re.compile(r'^word$')\nTOKEN.match(value)\n",
        "import re\nre.match(r'^word$', value)\n",
        "import re as rx\nrx.compile(r'^word$').match(value)\n",
        "from re import compile as regex\nTOKEN = regex(r'^word$')\nTOKEN.match(value)\n",
        "from re import match as start\nstart(pattern=r'^word$', string=value)\n",
        "import re\nTOKEN: object = re.compile(r'^word$', re.I)\nTOKEN.match(value)\n",
        "import re\nre.match(r'word\\\\$', value)\n",
        "import re\nTOKEN = re.compile(r'^word$', re.MULTILINE)\nTOKEN.match(value)\n",
        "import re\nre.match(r'^word$', value, flags=re.I | re.M)\n",
        "import re\nre.match(r'(?m)^word$', value)\n",
        "from re import match, M\nmatch(r'^word$', value, M)\n",
        "import re\nre.match(r'^word$', value, 8)\n",
    ],
)
def test_a_synthetic_module_with_an_unsafe_match_fails_the_gate(tmp_path, source):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "bad.py").write_text(source, encoding="utf-8")
    findings = match_findings(tmp_path)
    assert findings == [
        "scripts/bad.py:%d: use fullmatch for a whole-value check ending in $"
        % len(source.splitlines())
    ]


@pytest.mark.parametrize(
    "source",
    [
        "import re\nre.fullmatch(r'^word$', value)\n",
        "import re\nTOKEN = re.compile(r'^word$')\nTOKEN.fullmatch(value)\n",
        "import re\nre.match(r'^word', value)\n",
        "import re\nre.match(r'word\\$', value)\n",
        "import re\nre.search(r'^word$', value, re.M)\n",
        "import re\nre.compile(r'^word$', re.M).finditer(value)\n",
        "other.match(value)\n",
    ],
)
def test_full_matches_prefixes_and_multiline_scans_are_allowed(source):
    assert _match_lines(ast.parse(source)) == []


def test_an_empty_source_tree_cannot_pass(tmp_path):
    with pytest.raises(st.SourceTreeError, match="zero items"):
        match_findings(tmp_path)


@pytest.mark.parametrize(
    "source",
    [
        "import re\nclass C:\n RX = re.compile('^x$')\n def check(self):\n  self.RX.match(value)",
        "import re\nclass C:\n RX = re.compile('^x$')\nC.RX.match(value)",
        "import re\nclass C:\n def __init__(self):\n  self.RX = re.compile('^x$')\n def check(self):\n  self.RX.match(value)",
        "import re\nre.match(rb'^x$', value)",
        "import re\nre.match(r'(^x$)', value)",
        "import re\nRX = re.compile('^x$')\ndef f(value=RX.match(text)): pass",
        "import re\nre.match('^x$|^y', value)",
        "import re\nRX = re.compile('^x$')\ndef f():\n RX = re.compile('prefix')\nRX.match(value)",
        "import re\ncheck = lambda value: re.match('^x$', value)",
        "import re\nRX = re.compile('^x$')\ncheck = lambda value: RX.match(value)",
        "import re\ndef load():\n global RX\n RX = re.compile('^x$')\ndef f():\n RX.match(value)",
        "import re\nRX = re.compile('prefix')\ndef load():\n global RX\n RX = re.compile('^x$')\nRX.match(value)",
        "import re\nRX = re.compile('^x$')\nclass C:\n RX = re.compile('prefix')\n def f(self):\n  RX.match(value)",
        "import re\nre.match(r'(?:(x$))', value)",
        "import re\nre.match(r'(?#[)x$', value)",
        "import re\nre.match('(?x) a  # see (\\n$', value)",
        "import re\ndef o():\n RX = None\n def i():\n  nonlocal RX\n  RX = re.compile('^x$')\n i()\n RX.match(value)",
    ],
)
def test_qualified_bytes_and_shadowed_patterns_are_judged(source):
    assert _match_lines(ast.parse(source)) == [len(source.splitlines())]


@pytest.mark.parametrize("home", ["api", "mcp", "runtimes", "evals", "demo"])
def test_every_code_home_is_judged(tmp_path, home):
    (tmp_path / home).mkdir()
    (tmp_path / home / "probe.py").write_text(
        "import re\nre.match('^x$', value)\n", encoding="utf-8"
    )
    assert match_findings(tmp_path) == [
        home + "/probe.py:2: use fullmatch for a whole-value check ending in $"
    ]


@pytest.mark.parametrize(
    "source",
    [
        "import re\nRX = re.compile('prefix')\ndef f():\n RX = re.compile('^x$')\nRX.match(value)",
        "import re\nre.match(r'[$]', value)",
        "import re\nre.match(r'word(?:\\s|$)', value)",
        "import re\nre.match(r'word(?=\\s|$)', value)",
        "import re\nre.match(r'word(?:$|\\s)', value)",
        "import re\nre.match(r'word((?:x$)|y)', value)",
        "import re\nre.match(r'[]$]', value)",
        "import re\nre.match(r'[^]$]', value)",
        "import re\nRX = re.compile('prefix')\nclass C:\n RX = re.compile('^x$')\n def f(self):\n  RX.match(value)",
    ],
)
def test_scopes_and_prefix_boundaries_do_not_become_whole_value_checks(source):
    assert _match_lines(ast.parse(source)) == []
