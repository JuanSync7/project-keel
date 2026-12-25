"""
title: Integration — whole-value regex checks consume the entire input
kind: tests
layer: n/a
summary: Scans check_structure.CODE_ROOTS except tests/ for match calls on literal regexes with whole-value end anchors, directly or through a scoped compiled pattern or class attribute, including byte patterns and MULTILINE flags. Synthetic modules prove the gate reports the unsafe forms and accepts fullmatch, prefix matches, escaped dollars and search/finditer scans. Dynamic patterns and cross-module bindings are outside this syntactic gate.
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
    # One entry per open group, the whole pattern first: whether it is a
    # lookaround, whether every finished alternative held an end anchor, and
    # whether the current one does. A group with an unanchored alternative
    # scans for a boundary.
    groups = [[False, True, False]]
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
            groups.append([look, True, False])
        elif char == ")" and len(groups) > 1:
            look, earlier, anchored = groups.pop()
            groups[-1][2] |= anchored and earlier and not look
        elif char == "|" and len(groups) > 1:
            groups[-1][1] &= groups[-1][2]
            groups[-1][2] = False
        elif char == "$":
            groups[-1][2] = True
    # A bracket inside a (?#...) or verbose comment misleads the walk above, so
    # a pattern whose last character is an unescaped $ always counts.
    body = text[:-1]
    slashes = len(body) - len(body.rstrip("\\"))
    return groups[0][2] or (text.endswith("$") and slashes % 2 == 0)


_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _local_names(function):
    """The names local to *function*, which a `nonlocal` below it can bind.
    A comprehension's targets are its own, so none of them is one."""
    args = function.args
    every = args.posonlyargs + args.args + args.kwonlyargs
    names = {arg.arg for arg in [*every, args.vararg, args.kwarg] if arg}
    declared = set()
    for node in st.scope_nodes(function):
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            declared.update(node.names)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names.add(node.id)
        elif isinstance(
            node, (*_SCOPES, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)
        ):
            names.add(node.name)
        elif isinstance(node, ast.MatchMapping):
            names.add(node.rest)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(a.asname or a.name.split(".")[0] for a in node.names)
    return names - declared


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

    def declared_names(scope, statement):
        """The names *scope* declares with *statement*."""
        return {
            name
            for node in st.scope_nodes(scope)
            if isinstance(node, statement)
            for name in node.names
        }

    def declared_writes(scope, statement):
        """The patterns *scope* binds to a name it declares with *statement*."""
        declared = declared_names(scope, statement)
        return {
            name: unsafe
            for name, unsafe in compiled_bindings(scope).items()
            if name in declared
        }

    def merge(found, more):
        for name, unsafe in more.items():
            found[name] = found.get(name, False) or unsafe

    def nonlocal_writes(scope):
        """The `nonlocal` writes made in or below *scope* that bind a name
        above it. Each stops at the nearest function the name is local to; a
        class body is passed, because its names are no closure's."""
        found = declared_writes(scope, ast.Nonlocal)
        own = set() if isinstance(scope, ast.ClassDef) else _local_names(scope)
        for child in st.scope_nodes(scope):
            if isinstance(child, _SCOPES):
                writes = nonlocal_writes(child)
                merge(found, {n: u for n, u in writes.items() if n not in own})
        return found

    def outer_bindings(scope):
        """Patterns a nested scope binds to a name *scope* reads: through
        `global` for the module, and through `nonlocal` for a name that is
        local to a function or that the scope itself declares `nonlocal`."""
        found = {}
        if scope is tree:
            for node in ast.walk(tree):
                if isinstance(node, _SCOPES):
                    merge(found, declared_writes(node, ast.Global))
        else:
            own = declared_names(scope, ast.Nonlocal)
            if not isinstance(scope, ast.ClassDef):
                own |= _local_names(scope)
            for child in st.scope_nodes(scope):
                if isinstance(child, _SCOPES):
                    writes = nonlocal_writes(child)
                    merge(found, {n: u for n, u in writes.items() if n in own})
        return found

    # What a `global` declaration reads, filled when the module is judged.
    module = {}

    def read_declarations(scope, inherited, compiled):
        """*compiled* with each name *scope* declares read from its owner: a
        `nonlocal` from the function that binds it, a `global` from the module
        and from no enclosing function."""
        for name in declared_names(scope, ast.Nonlocal):
            merge(compiled, {n: u for n, u in inherited.items() if n == name})
        declared = declared_names(scope, ast.Global)

        def split(found, *, wanted):
            """The entries of *found* whose first name is in `declared` or not."""
            return {
                n: u
                for n, u in found.items()
                if (n.split(".")[0] in declared) is wanted
            }

        return {**split(compiled, wanted=False), **split(module, wanted=True)}

    def judge(scope, inherited):
        compiled = dict(inherited)
        compiled.update(compiled_bindings(scope))
        merge(compiled, outer_bindings(scope))
        if scope is not tree:
            compiled = read_declarations(scope, inherited, compiled)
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
        if scope is tree:
            module.update(compiled)
        shadowed = st.shadowed_calls(scope)
        for node in scope_nodes(scope):
            if not isinstance(node, ast.Call) or node in shadowed:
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
    roots = tuple(name + "/" for name in cs.CODE_ROOTS if name != "tests")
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
        "import re\nre.match(r'^(?:x$|y$)', value)",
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


# Each row is the head of a module whose `RX` starts as a prefix scan, and ends
# in the match that reads it.
_PREFIX = "import re\nRX = re.compile('prefix')\n"
_UNSAFE = "import re\nRX = re.compile('^x$')\n"
_WRITE = "nonlocal RX\n   RX = re.compile('^x$')\n"


@pytest.mark.parametrize(
    "body",
    [
        # The write stops at p, so the RX that o reads is the module's.
        "def o():\n def p():\n  RX = None\n  def i():\n   " + _WRITE + " RX.match(v)",
        "def o():\n RX = re.compile('prefix')\n def p():\n  RX = None\n  def i():\n   "
        + _WRITE
        + " RX.match(v)",
        "def o():\n def p(RX):\n  def i():\n   " + _WRITE + " RX.match(v)",
        "def o():\n def p():\n  RX = None\n  class C:\n   " + _WRITE + " RX.match(v)",
        "def o():\n def p():\n  [(RX := w) for w in ws]\n  def i():\n   "
        + _WRITE
        + " RX.match(v)",
        "RX = re.compile('^x$')\n[RX.match(v) for RX in patterns]",
    ],
    ids=[
        "doubly-nested",
        "outer-has-its-own",
        "parameter-owns",
        "class-body-declares",
        "comprehension-walrus-owns",
        "comprehension-target",
    ],
)
def test_a_write_to_an_inner_name_leaves_the_outer_name_alone(body):
    compile(_PREFIX + body, "<row>", "exec")
    assert _match_lines(ast.parse(_PREFIX + body)) == []


@pytest.mark.parametrize(
    "body",
    [
        "def o():\n RX = None\n def p():\n  def i():\n   " + _WRITE + " RX.match(v)",
        "def o():\n RX = None\n def p():\n  nonlocal RX\n  def i():\n   "
        + _WRITE
        + " RX.match(v)",
        "def o():\n RX = None\n class C:\n  RX = None\n  def m(self):\n   "
        + _WRITE
        + " RX.match(v)",
        "def o():\n RX = None\n class C:\n  nonlocal RX\n  RX = re.compile('^x$')\n RX.match(v)",
        "def o():\n RX = None\n def p():\n  [RX for RX in ws]\n  def i():\n   "
        + _WRITE
        + " RX.match(v)",
        "class C:\n global RX\n RX = re.compile('^x$')\nRX.match(v)",
        "def o():\n RX = None\n def p():\n  nonlocal RX\n  RX = re.compile('prefix')\n"
        "  def i():\n   " + _WRITE + "  RX.match(v)",
        "def o():\n RX = None\n class C:\n  nonlocal RX\n  RX = re.compile('prefix')\n"
        "  def i():\n   " + _WRITE + "  RX.match(v)",
    ],
    ids=[
        "passes-a-function",
        "passes-a-nonlocal",
        "passes-a-class-body",
        "written-in-a-class-body",
        "comprehension-target-owns-nothing",
        "global-in-a-class-body",
        "read-where-declared-nonlocal",
        "read-in-a-class-body-that-declares-it",
    ],
)
def test_a_write_that_reaches_an_outer_name_is_judged(body):
    source = _PREFIX + body
    compile(source, "<row>", "exec")
    assert _match_lines(ast.parse(source)) == [len(source.splitlines())]


@pytest.mark.parametrize(
    "source",
    [
        _PREFIX + "def init():\n global RX\n RX = re.compile('^x$')\n"
        "def o():\n RX = re.compile('prefix')\n def i():\n  global RX\n  RX.match(v)",
        _UNSAFE
        + "def o():\n RX = re.compile('prefix')\n def i():\n  global RX\n  RX.match(v)",
        _UNSAFE + "def o():\n RX = re.compile('prefix')\n def p():\n  global RX\n"
        "  def i():\n   RX.match(v)",
        _UNSAFE
        + "def o():\n RX = re.compile('prefix')\n class C:\n  global RX\n  RX.match(v)",
        # A class body's declaration leaves its methods reading the function's name.
        _PREFIX + "def o():\n RX = re.compile('^x$')\n class C:\n  global RX\n"
        "  def m(self):\n   RX.match(v)",
        "import re\nclass C:\n RX = re.compile('^x$')\ndef o():\n class C:\n"
        "  RX = re.compile('prefix')\n def i():\n  global C\n  C.RX.match(v)",
        "import re\ndef o():\n RX = re.compile('^x$')\n def p():\n  nonlocal RX\n"
        "  RX.match(v); RX = re.compile('prefix')",
    ],
    ids=[
        "global-written-by-an-initializer",
        "global-bound-by-the-module",
        "global-passed-to-a-nested-function",
        "global-in-a-class-body",
        "method-under-a-global-class-body",
        "global-class-name",
        "nonlocal-read-and-rebound",
    ],
)
def test_a_declared_name_is_read_where_it_is_bound(source):
    compile(source, "<row>", "exec")
    assert _match_lines(ast.parse(source)) == [len(source.splitlines())]


@pytest.mark.parametrize(
    "source",
    [
        _PREFIX
        + "def o():\n RX = re.compile('^x$')\n def i():\n  global RX\n  RX.match(v)",
        "import re\ndef o():\n RX = re.compile('^x$')\n def i():\n  global RX\n  RX.match(v)",
        "import re\nclass C:\n RX = re.compile('prefix')\ndef o():\n class C:\n"
        "  RX = re.compile('^x$')\n def i():\n  global C\n  C.RX.match(v)",
    ],
    ids=["module-scans", "module-never-binds", "global-class-name"],
)
def test_a_global_read_takes_nothing_from_an_enclosing_function(source):
    compile(source, "<row>", "exec")
    assert _match_lines(ast.parse(source)) == []
