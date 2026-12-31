"""
title: Realness — what a test function replaces of the dependency it drives
summary: Judges how much of its real dependency a test replaces: it puts each test function in a tier from its imports and fixtures, without running it. tests/integration/test_realness_gate.py uses it to fail a test in the `mock` tier that config/project.json does not excuse.

The tiers are `mock` < `fake` < `in_process` < `real`, and a test gets the lowest among
its signals. `unknown` means no signal: whatever the test touched ran unreplaced.
tests/realness_data.py holds the tables. The method is pyverdex's static realness
classifier.

Fixtures are resolved as pytest resolves them: the module first, then each `conftest.py`
up to the root, nearest first. An autouse fixture counts for every test under it,
because it replaces the dependency for them all. A control such as `tmp_path` or
`caplog` never lowers a tier, and a fixture nothing here defines adds nothing.

A class-level `usefixtures`, a `pytest_plugins` module and a fixture defined in a class
are not read. Nor are `client = support.client`, `self.helper()`, an imported helper,
`pytestmark +=`, a computed fixture name or the names a `*` import brings into a
function body.

A `*` import from a project module brings in its fixtures. A module-level `pytestmark`
usefixtures and a literal `request.getfixturevalue` name are read. A test that depends
on a `*` import with a non-literal `__all__` is refused. It writes nothing.
"""

import ast
import os
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

_SCRIPTS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"
)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import config_loader  # noqa: E402

import assertion_quality  # noqa: E402
import realness_data  # noqa: E402
import source_tree  # noqa: E402

__all__ = [
    "EXEMPT",
    "FAILING_TIER",
    "Policy",
    "ROOTS",
    "Tiered",
    "UNKNOWN",
    "policy",
    "scan",
    "test_files",
    "verdict",
]

ROOTS = ("test_quality", "realness", "roots")
EXEMPT = ("test_quality", "realness", "exempt")

# The one tier the gate fails: a fake or an in-process app is a working
# substitute, a programmed double is an assumption about the dependency.
FAILING_TIER = "mock"
UNKNOWN = "unknown"

_CONFTEST = "conftest.py"
_SELF_NAMES = ("self", "cls")
_FIXTURE = "fixture"
_USEFIXTURES = "usefixtures"
_ALL = "__all__"

test_files = assertion_quality.test_files

_Function = ast.FunctionDef | ast.AsyncFunctionDef


class _Signal(NamedTuple):
    label: str
    tier: str
    origin: Tuple[str, str]


class Tiered(NamedTuple):
    """One test function's tier and the signals at that tier."""

    path: str
    line: int
    test: str
    tier: str
    signals: Tuple[str, ...]

    @property
    def node_id(self) -> str:
        """The function-level pytest node id `test_quality.realness.exempt`
        is keyed by."""
        return "%s::%s" % (self.path, self.test)

    def __str__(self) -> str:
        return "%s:%d: %s: %s: %s" % (
            self.path,
            self.line,
            self.test,
            self.tier,
            ", ".join(self.signals),
        )


class Policy(NamedTuple):
    """The gate's two settings, as config/project.json holds them."""

    roots: Tuple[str, ...]
    exempt: Dict[str, str]


def policy(root: str) -> Policy:
    """config/project.json `test_quality.realness` under *root*. Raises
    config_loader.ConfigError, naming the key, for a value the loader
    refuses."""
    values = config_loader.resolve(
        config_loader.read(root),
        config_loader.rows(ROOTS, EXEMPT),
        config_loader.CONFIG_FILE,
    )
    return Policy(tuple(values[ROOTS]), dict(values[EXEMPT]))


def _library_tier(dotted: str) -> Optional[str]:
    """The tier of the longest prefix of *dotted* `LIBRARIES` names."""
    parts = dotted.split(".")
    for end in range(len(parts), 0, -1):
        tier = realness_data.LIBRARIES.get(".".join(parts[:end]))
        if tier:
            return tier
    return None


def _dotted(node: ast.expr) -> Optional[str]:
    """`a.b.c` for a name or an attribute chain over one, else None."""
    parts: List[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _import_paths(tree: ast.Module | _Function) -> Dict[str, str]:
    """Each name an absolute import in this scope binds, mapped to the dotted
    path it stands for."""
    out: Dict[str, str] = {}
    for node in source_tree.scope_nodes(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    out[alias.asname] = alias.name
                else:
                    head = alias.name.split(".")[0]
                    out[head] = head
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                out[alias.asname or alias.name] = node.module + "." + alias.name
    return out


def _fixture(func: _Function) -> Optional[Tuple[Optional[str], bool]]:
    """`(its name= argument, autouse)` when *func* is a pytest fixture, else
    None. An `autouse` that is computed, or may arrive through `**`, counts as
    true. Without name=, it is requested by the name a module binds it to."""
    for decorator in func.decorator_list:
        call = decorator if isinstance(decorator, ast.Call) else None
        chain = _dotted(call.func if call else decorator)
        if chain is None or chain.rsplit(".", 1)[-1] != _FIXTURE:
            continue
        name: Optional[str] = None
        keywords = call.keywords if call else []
        # Static reading cannot rule these out, and missing one hides a mock.
        autouse = any(keyword.arg is None for keyword in keywords)
        for keyword in keywords:
            value = keyword.value
            if keyword.arg == "autouse":
                autouse = not isinstance(value, ast.Constant) or bool(value.value)
            elif keyword.arg == "name" and isinstance(value, ast.Constant):
                name = value.value if isinstance(value.value, str) else name
        return name, autouse
    return None


def _usefixtures(node: ast.AST) -> List[str]:
    """Literal fixture names in a usefixtures mark or a list of marks."""
    if isinstance(node, (ast.List, ast.Tuple)):
        return [name for item in node.elts for name in _usefixtures(item)]
    if not isinstance(node, ast.Call):
        return []
    chain = _dotted(node.func)
    if chain is None or chain.rsplit(".", 1)[-1] != _USEFIXTURES:
        return []
    return [
        a.value
        for a in node.args
        if isinstance(a, ast.Constant) and isinstance(a.value, str)
    ]


def _requested(func: _Function) -> List[str]:
    """The fixtures *func* requests: its parameters, and the names a
    `usefixtures` mark on it gives."""
    args = func.args
    names = [
        a.arg
        for a in args.posonlyargs + args.args + args.kwonlyargs
        if a.arg not in _SELF_NAMES
    ]
    for decorator in func.decorator_list:
        names.extend(_usefixtures(decorator))
    return names


def _dynamic(call: ast.Call) -> List[str]:
    """The literal name a `request.getfixturevalue` call requests."""
    if _dotted(call.func) != "request.getfixturevalue":
        return []
    values = call.args[:1] + [kw.value for kw in call.keywords if kw.arg == "argname"]
    return [
        a.value
        for a in values
        if isinstance(a, ast.Constant) and isinstance(a.value, str)
    ]


def _strings(node: Optional[ast.expr]) -> Optional[Set[str]]:
    """The items of a literal list or tuple of strings, else None."""
    if not isinstance(node, (ast.List, ast.Tuple)):
        return None
    values: Set[str] = set()
    for item in node.elts:
        if not (isinstance(item, ast.Constant) and isinstance(item.value, str)):
            return None
        values.add(item.value)
    return values


def _exports(tree: ast.Module, path: str) -> Tuple[Optional[Set[str]], Optional[str]]:
    """`(the names *tree*'s literal __all__ lists, None)`, the names None when
    it has none; `(None, why)` for an `__all__` built any other way, because
    what a `*` import of *path* binds cannot be read."""
    listed: Optional[Set[str]] = None
    plain = set()
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            written = [t for t in targets if _dotted(t) == _ALL]
            names = _strings(node.value) if written else None
            if names is not None:
                plain.update(map(id, written))
                kept = listed if isinstance(node, ast.AugAssign) else None
                listed = names | (kept or set())
    # A branch, a delete, a slice or a method call can each change what a star
    # import binds, so any other mention makes the list unreadable.
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == _ALL and id(node) not in plain:
            return None, (
                "%s:%d: __all__ is not a literal list or tuple of strings set at "
                "the top level" % (path, node.lineno)
            )
    return listed, None


class _Bound(NamedTuple):
    """A function a module binds: the module defining it, and why the binding
    cannot be read, None when it can."""

    owner: "_Module"
    func: _Function
    refusal: Optional[str]


class _Module:
    """One parsed file: the dotted paths its imports bind, its module-level
    functions and the fixtures its `pytestmark` uses."""

    def __init__(self, root: str, path: str) -> None:
        self.path = path
        self.tree = source_tree.parse(root, path)
        self.imports = _import_paths(self.tree)
        self.functions: Dict[str, _Function] = {}
        self.marks: List[str] = []
        for node in source_tree.scope_nodes(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.functions[node.name] = node
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                if node.value is not None and any(
                    isinstance(t, ast.Name) and t.id == "pytestmark" for t in targets
                ):
                    self.marks.extend(_usefixtures(node.value))

    def uses(self, func: _Function | ast.ClassDef) -> Tuple[List[_Signal], List[str]]:
        """The tiered names *func*'s decorators, defaults and body use, and
        those of the helpers it calls: the shortest chain an import binds to a
        `LIBRARIES` path, else a chain whose last part `NAMES` tiers. With
        them, the fixtures that code requests by literal name."""
        tiered: Dict[str, str] = {}
        requested: List[str] = []
        seen: Set[_Function] = set()

        def walk(
            node: ast.AST,
            imports: Dict[str, str],
            helpers: Dict[str, _Function],
            *,
            called: bool = False,
        ) -> None:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node in seen:
                    return
                seen.add(node)
                imports = dict(imports, **_import_paths(node))
                # Parameters and local bindings hide module-level helpers.
                hidden = set(_import_paths(node)) | {
                    arg.arg
                    for arg in node.args.posonlyargs
                    + node.args.args
                    + node.args.kwonlyargs
                }
                hidden.update(
                    arg.arg for arg in (node.args.vararg, node.args.kwarg) if arg
                )
                hidden.update(
                    child.id
                    for child in source_tree.scope_nodes(node)
                    if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)
                )
                hidden.update(
                    child.name
                    for child in source_tree.scope_nodes(node)
                    if isinstance(
                        child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    )
                )
                helpers = {k: v for k, v in helpers.items() if k not in hidden}
            if isinstance(node, ast.Call):
                requested.extend(_dynamic(node))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                helper = helpers.get(node.func.id)
                if helper is not None:
                    # A module helper closes over the module, not its caller.
                    walk(helper, self.imports, self.functions, called=True)
            # A called helper's annotations name types; calling it runs none.
            annotations = (
                (getattr(node, "annotation", None), getattr(node, "returns", None))
                if called
                else ()
            )
            for child in ast.iter_child_nodes(node):
                if child not in annotations:
                    walk(child, imports, helpers, called=called)
            if not isinstance(node, (ast.Name, ast.Attribute)):
                return
            chain = _dotted(node)
            if chain is None:
                return
            head, _sep, rest = chain.partition(".")
            path = imports.get(head)
            tier = _library_tier(path + ("." + rest if rest else "")) if path else None
            if tier is None:
                tier = realness_data.NAMES.get(chain.rsplit(".", 1)[-1])
            if tier:
                tiered[chain] = min(
                    tier, tiered.get(chain, tier), key=realness_data.RANKS.__getitem__
                )

        roots = func.decorator_list if isinstance(func, ast.ClassDef) else [func]
        for root in roots:
            walk(root, self.imports, self.functions)
        ranks = realness_data.RANKS
        signals = [
            _Signal("use:" + chain, tier, (self.path, "%d:%s" % (func.lineno, chain)))
            for chain, tier in sorted(tiered.items())
            # A shorter chain stands for this one unless it ranks higher.
            if not any(
                chain.startswith(other + ".") and ranks[tiered[other]] <= ranks[tier]
                for other in tiered
            )
        ]
        return signals, requested


class _Tierer:
    """Tiers the test functions of each file it is handed, sharing parsed
    modules across files."""

    def __init__(self, root: str, search_roots: List[str]) -> None:
        self.root = root
        self.search_roots = search_roots
        self.modules: Dict[str, _Module] = {}
        self.namespaces: Dict[str, Dict[str, _Bound]] = {}
        self.fixtures: Dict[Tuple[str, str], List[_Signal]] = {}
        self.cyclic: Set[Tuple[str, str]] = set()

    def module(self, path: str) -> _Module:
        if path not in self.modules:
            self.modules[path] = _Module(self.root, path)
        return self.modules[path]

    def roots(self, importer: str) -> List[str]:
        """Where a by-name import in *importer* looks: its own folder, which
        pytest puts first on the path, then the search roots."""
        directory = os.path.dirname(importer)
        beside = directory + "/" if directory else ""
        return [beside, *(root for root in self.search_roots if root != beside)]

    def namespace(self, module: _Module) -> Dict[str, _Bound]:
        """The functions bound in *module*, by the name it binds each to: its
        own, and those it imports by name or by `*`."""
        if module.path in self.namespaces:
            return self.namespaces[module.path]
        # Registered before it is filled: a cyclic import reads what is bound
        # so far, as Python does.
        bound: Dict[str, _Bound] = {}
        self.namespaces[module.path] = bound
        for node in source_tree.scope_nodes(module.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                bound[node.name] = _Bound(module, node, None)
            elif isinstance(node, ast.ImportFrom):
                self.imported(module, node, bound)
        return bound

    def imported(
        self,
        module: _Module,
        node: ast.ImportFrom,
        bound: Dict[str, _Bound],
    ) -> None:
        """Add to *bound* the functions the statement *node* of *module* binds."""
        if any(alias.name == "*" for alias in node.names):
            target = source_tree.star_import(
                self.root, module.path, node, self.search_roots
            )
            if target is None:
                return
            source = self.module(target)
            listed, refusal = _exports(source.tree, target)
            for name, item in list(self.namespace(source).items()):
                if refusal is None:
                    if not name.startswith("_") if listed is None else name in listed:
                        bound[name] = item
                elif _fixture(item.func) and (
                    name not in bound or bound[name].func is not item.func
                ):
                    # It may be bound or not: refused only if a test depends
                    # on it, which `_Tierer.fixture` sees.
                    bound[name] = item._replace(refusal=refusal)
            return
        found = source_tree.bindings(
            self.root,
            module.path,
            ast.Module(body=[node], type_ignores=[]),
            self.roots(module.path),
        )
        for name, (target, attribute) in found.items():
            if attribute is None:
                continue
            item = self.namespace(self.module(target)).get(attribute)
            if item is not None:
                bound[name] = item

    def registry(
        self, module: _Module
    ) -> Dict[str, Tuple[_Module, _Function, bool, Optional[str]]]:
        """*module*'s fixtures by the name pytest registers each under, with
        the defining module, the function, its autouse flag and why the binding
        cannot be read, None when it can."""
        out = {}
        # pytest reads a module's names in sorted order; the last one wins.
        for attribute, (owner, func, refusal) in sorted(self.namespace(module).items()):
            found = _fixture(func)
            if found:
                out[found[0] or attribute] = (owner, func, found[1], refusal)
        return out

    def scope(self, path: str) -> List[_Module]:
        """*path*'s module, then each `conftest.py` from its directory up to
        the root, nearest first: the order pytest looks a fixture up in."""
        out = [self.module(path)]
        directory = os.path.dirname(path)
        while True:
            conftest = os.path.join(directory, _CONFTEST) if directory else _CONFTEST
            if os.path.isfile(os.path.join(self.root, conftest)):
                out.append(self.module(conftest))
            if not directory:
                return out
            directory = os.path.dirname(directory)

    def fixture(
        self,
        name: str,
        scope: List[_Module],
        stack: Set[Tuple[str, str]],
        start: int = 0,
        done: Optional[Dict[Tuple[str, str], List[_Signal]]] = None,
    ) -> List[_Signal]:
        """The signals requesting fixture *name* brings, through every
        fixture it requests in turn; *stack* holds definition identities.
        A self-request starts at the next outer scope, as pytest overrides do.
        *done* expands each definition once per request, cycles included."""
        done = {} if done is None else done
        for index in range(start, len(scope)):
            module = scope[index]
            found = self.registry(module).get(name)
            if found is None:
                continue
            key = (module.path, name)
            if key in stack:
                # A cycle's partial result depends on the path into it, so it
                # must not become a complete cached result for another root.
                self.cyclic.update(stack)
                continue
            if key in self.fixtures:
                return self.fixtures[key]
            if key in done:
                if key in self.cyclic:
                    self.cyclic.update(stack)
                return done[key]
            defining_module, func, _autouse, refusal = found
            if refusal:
                raise source_tree.SourceTreeError(refusal)
            inner, dynamic = defining_module.uses(func)
            for dep in _requested(func) + dynamic:
                inner.extend(
                    self.fixture(
                        dep,
                        scope,
                        stack | {key},
                        index + 1 if dep == name else 0,
                        done,
                    )
                )
            # A diamond has exponentially many paths but only linearly many
            # signal sites. Keep one witness per site before adding a prefix.
            unique = {s.origin: s for s in reversed(inner)}
            result = [
                _Signal("fixture:%s->%s" % (name, s.label), s.tier, s.origin)
                for s in unique.values()
            ]
            done[key] = result
            if key not in self.cyclic:
                self.fixtures[key] = result
            return result
        tier = realness_data.PLUGIN_FIXTURES.get(name)
        return [_Signal("fixture:" + name, tier, ("plugin", name))] if tier else []

    def autouse(self, scope: List[_Module]) -> List[_Signal]:
        """The signals each autouse fixture over *scope* brings; a nearer
        definition supplies an outer autouse fixture's requested name too."""
        names = {
            name
            for module in scope
            for name, (_, _, autouse, _) in self.registry(module).items()
            if autouse
        }
        out: List[_Signal] = []
        for name in sorted(names):
            out.extend(
                _Signal("autouse:" + s.label, s.tier, s.origin)
                for s in self.fixture(name, scope, set())
            )
        return out

    def tier(self, path: str) -> List[Tiered]:
        # A conftest fixture's dependencies resolve against the test's scope.
        self.fixtures.clear()
        self.cyclic.clear()
        scope = self.scope(path)
        module = scope[0]
        ambient = self.autouse(scope)
        for name in module.marks:
            ambient.extend(self.fixture(name, scope, set()))
        out = []
        for qual, func, cls in assertion_quality.test_functions(
            self.root, path, self.roots(path)
        ):
            used, dynamic = module.uses(func)
            signals = used + ambient
            parent: ast.Module | ast.ClassDef = module.tree
            for name in cls.split("::") if cls else []:
                owner = next(
                    (
                        node
                        for node in source_tree.scope_nodes(parent)
                        if isinstance(node, ast.ClassDef) and node.name == name
                    ),
                    None,
                )
                if owner is None:
                    break

                def class_signals(
                    owner: ast.ClassDef,
                    seen: Set[str],
                    definitions: Dict[str, ast.ClassDef],
                ) -> List[_Signal]:
                    if owner.name in seen:
                        return []
                    seen.add(owner.name)
                    inherited = module.uses(owner)[0]
                    for base in owner.bases:
                        if not isinstance(base, ast.Name):
                            continue
                        definition = definitions.get(base.id)
                        if definition is not None:
                            inherited.extend(
                                class_signals(definition, seen, definitions)
                            )
                    return inherited

                definitions = {
                    node.name: node
                    for context in (module.tree, parent)
                    for node in source_tree.scope_nodes(context)
                    if isinstance(node, ast.ClassDef)
                }
                signals.extend(class_signals(owner, set(), definitions))
                parent = owner
            for name in _requested(func) + dynamic:
                signals.extend(self.fixture(name, scope, set()))
            tiers = [s.tier for s in signals]
            tier = min(tiers, key=realness_data.RANKS.__getitem__) if tiers else UNKNOWN
            labels = tuple(sorted({s.label for s in signals if s.tier == tier}))
            out.append(Tiered(path, func.lineno, qual, tier, labels))
        return out


def scan(root: str, files: List[str], search_roots: List[str]) -> List[Tiered]:
    """Every test function of *files* under *root*, tiered, sorted by file
    and line; *search_roots* resolve the imports that name a TestCase base,
    as tests/assertion_quality.py resolves them. Raises
    source_tree.SourceTreeError naming a file it cannot parse."""
    tierer = _Tierer(root, search_roots)
    out: List[Tiered] = []
    for path in files:
        out.extend(tierer.tier(path))
    return sorted(out)


def verdict(
    tiered: List[Tiered], exempt: Dict[str, str], roots: Tuple[str, ...]
) -> List[str]:
    """The gate's failures, one line each: no test function read under
    *roots*, each `mock` test *exempt* does not excuse, and each excuse whose
    test is not `mock`, which has gone stale."""
    if not tiered:
        return [
            "no test function was read under %s: a pass over zero tests is a "
            "failure; check config/project.json %s"
            % (", ".join(roots), ".".join(ROOTS))
        ]
    failed = [t for t in tiered if t.tier == FAILING_TIER]
    failed_ids = {t.node_id for t in failed}
    out = [str(t) for t in failed if t.node_id not in exempt]
    out.extend(
        "%s: stale: config/project.json %s excuses a test the gate does not "
        "fail; remove the entry" % (node_id, ".".join(EXEMPT))
        for node_id in sorted(exempt)
        if node_id not in failed_ids
    )
    return out
