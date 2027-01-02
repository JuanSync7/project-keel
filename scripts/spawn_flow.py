"""
title: spawn_flow — what environment a Python module starts each child process with
summary: Resolves the names of one parsed Python module, scope by scope, and returns a finding for each child process it starts without the allowlisted environment. It opens no file, parses nothing and reports to nobody.

check_X in scripts/check_structure.py is the reporter: it finds and parses the
files, calls this module and reports what comes back. Other checks there use
`nodes` and `Module` alone. Nothing here imports check_structure.
"""

# 3.6-safe and stdlib-only: the pre-commit hook runs check_structure, which
# imports this, under whatever interpreter the machine has.
import ast
import os
import sys
import weakref
from typing import List, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import child_env_copy

# {tree: every node under it}. A tree that nothing else holds takes its list along.
_NODES: "weakref.WeakKeyDictionary[ast.AST, List[ast.AST]]" = (
    weakref.WeakKeyDictionary()
)


# Fields that hold a context, an operator or a plain string: a third of the nodes
# of a module are the first two, they hold nothing, and no reader asks for one.
_FIELDS_LEFT_OUT = frozenset(("ctx", "op", "ops", "id", "attr", "kind"))


def _child_nodes(node):
    """ast.iter_child_nodes(*node*) as a list, without contexts and operators.
    One list for each node takes half the time of the two generators ast runs."""
    out = []
    for name in node._fields:
        if name in _FIELDS_LEFT_OUT:
            continue
        value = getattr(node, name, None)
        if isinstance(value, ast.AST):
            out.append(value)
        elif isinstance(value, list):
            out.extend([item for item in value if isinstance(item, ast.AST)])
    return out


def nodes(tree, *kinds):
    """ast.walk(*tree*) without contexts and operators, in the same order: every
    node, or those whose class is one of *kinds*. Listed once for as long as
    *tree* lives: every reader of Python here asks for the nodes of a module many
    times. The caller changes neither *tree* nor its nodes afterwards."""
    below = _NODES.get(tree)
    if below is None:
        below = _child_nodes(tree)
        for node in below:  # grows as it is read, which is ast.walk's queue
            below.extend(_child_nodes(node))
        # Without *tree* itself, or the entry would keep its own key alive.
        _NODES[tree] = below
    if kinds:
        return [node for node in [tree] + below if node.__class__ in kinds]
    return [tree] + below


# Every node class that binds a name; the match patterns exist from 3.10 on.
BINDERS = frozenset(
    (ast.Name, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import)
    + (ast.ImportFrom, ast.arg, ast.ExceptHandler, ast.Global, ast.Nonlocal)
    + tuple(
        getattr(ast, name)
        for name in ("MatchAs", "MatchStar", "MatchMapping")
        if hasattr(ast, name)
    )
)


def literal_str(node):
    """The str a literal node holds, else None. Handles BOTH ast.Str (the 3.6
    pre-commit interpreter, where this file must still run) and ast.Constant
    (3.8+); reading only one of them is how a detector silently finds nothing on
    the very interpreter the gate runs under."""
    if node.__class__.__name__ == "Str":  # 3.6/3.7; removed as a name in 3.12
        return node.s
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_scalar_literal(node):
    """True for a literal constant node: a string, bytes, number, bool, None or
    `...`. Tested by class name because 3.6 spells these Str/Bytes/Num/
    NameConstant/Ellipsis, 3.8+ spells them Constant, and the old names stop
    existing as ast attributes in 3.14."""
    return node.__class__.__name__ in (
        "Constant",
        "Str",
        "Bytes",
        "Num",
        "NameConstant",
        "Ellipsis",
    )


# module -> the calls on it that start a process and take env=.
_SPAWN_NEEDS_ENV = {
    "asyncio": ("create_subprocess_exec", "create_subprocess_shell"),
    "subprocess": ("Popen", "call", "check_call", "check_output", "run"),
}
# module -> {call: index}: the calls that start a process and take the
# environment as a positional argument at that index (or as env=), which this
# check reads as it reads env=. A re-exec under the allowlist is one
# (scripts/child_exec.py).
_SPAWN_ENV_POSITION = {
    "os": {
        "execve": 2,
        "execvpe": 2,
        "posix_spawn": 2,
        "posix_spawnp": 2,
        "spawnve": 3,
        "spawnvpe": 3,
    },
}
# module -> the calls that start a process the helper cannot reach: they take no
# environment at all, or one this check could not tell from os.environ (a
# variadic os.execle/os.execlpe puts it last, after any number of arguments).
_SPAWN_NO_ENV = {
    "os": ("forkpty", "popen", "system"),
    "pty": ("spawn",),
    "subprocess": ("getoutput", "getstatusoutput"),
}
_SPAWN_NO_ENV_PREFIXES = {"os": ("exec", "spawn")}
_HELPER = "build_child_env"
# The two names the helper is imported under (child_env_copy holds them, and
# refuses a packaged copy declared under either, so copy_modules never holds one).
_HELPER_MODULES = child_env_copy.HELPER_MODULES
# What a use of the bound dict may do besides being a spawn's env=: read it. Any
# other use (a call argument, an alias, a mutating method) lets a value the check
# cannot follow reach the child, so it fails closed.
_READS = ("copy", "get", "items", "keys", "values")
# The dict, list and set methods that put an argument in their receiver.
_FILLS = ("add", "append", "extend", "insert", "setdefault", "update")
_PARENT_ENV = ("os.environ", "os.environb", "os.getenv", "os.getenvb")
ADR_0012 = "docs/adr/keel/K-0012-child-process-environment-allowlist.md"
ADR_0031 = "docs/adr/keel/K-0031-a-packaged-copy-of-the-child-environment-helper.md"
# build_child_env(credentials_for, extra, root, *, repo_context): the index of root.
_ROOT_POSITION = 2

# The nodes Python gives their own names: a def, a lambda, a class body and (in
# Python 3) a comprehension, whose loop variable does not leak.
_FUNCTION_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_SCOPES = _FUNCTION_SCOPES + (ast.ClassDef,) + _COMPREHENSIONS
# `x := v` is 3.8+; the gate also parses under 3.6, where no such node exists.
_NAMED_EXPR = tuple(t for t in [getattr(ast, "NamedExpr", None)] if t)
_LOOPS = (ast.For, ast.AsyncFor, ast.comprehension)
# Pattern captures (3.10+) bind a plain-string name; read by type name for 3.6.
_MATCH_NAME = ("MatchAs", "MatchStar")


def _scope_nodes(scope):
    """Every node in scope's own body, not inside a nested scope (a def, lambda,
    class or comprehension); definition headers belong to the enclosing scope.
    The nested scope's own node is included so its name is bound there."""
    out = []
    if isinstance(scope, _FUNCTION_SCOPES):
        args = scope.args
        params = list(getattr(args, "posonlyargs", [])) + args.args + args.kwonlyargs
        params += [a for a in (args.vararg, args.kwarg) if a is not None]
        todo = params + ([scope.body] if isinstance(scope, ast.Lambda) else scope.body)
    elif isinstance(scope, ast.ClassDef):
        todo = list(scope.body)
    else:
        todo = _child_nodes(scope)
    while todo:
        node = todo.pop()
        out.append(node)
        if isinstance(node, _SCOPES):
            if isinstance(node, _FUNCTION_SCOPES):
                args = node.args
                todo.extend(args.defaults)
                todo.extend(d for d in args.kw_defaults if d is not None)
                params = (
                    list(getattr(args, "posonlyargs", [])) + args.args + args.kwonlyargs
                )
                params += [a for a in (args.vararg, args.kwarg) if a is not None]
                todo.extend(a.annotation for a in params if a.annotation is not None)
                returns = getattr(node, "returns", None)
                if returns is not None:
                    todo.append(returns)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                todo.extend(node.decorator_list)
            if isinstance(node, ast.ClassDef):
                todo.extend(node.bases)
                todo.extend(node.keywords)
            if isinstance(node, _COMPREHENSIONS):
                # Python evaluates the outermost iterable before binding loop names.
                todo.append(node.generators[0].iter)
            continue
        if isinstance(node, ast.arg):
            continue
        if isinstance(scope, _COMPREHENSIONS) and node is scope.generators[0]:
            todo.extend([node.target] + node.ifs)
            continue
        todo.extend(_child_nodes(node))
    return out


class _Scope(object):
    """One Python scope: its node, the scope it nests in, its own nodes, and
    every name bound in it with the import origin of each binding ("" for a
    binding that is not an import: a def, an assignment, a parameter)."""

    def __init__(self, node, parent):
        self.node = node
        self.parent = parent
        self.nodes = _scope_nodes(node)
        self.declared_global = set()
        self.declared_nonlocal = set()
        self.origins = {}
        self.binds = {}


class Module(object):
    """A parsed module whose names checks D, J, V and X resolve per scope:
    a name bound anywhere in a function is that function's, a class body is
    skipped by the scopes nested in it, and `global`/`nonlocal` redirect a
    binding. A name bound by an import AND another way in one scope is
    ambiguous: the check cannot know which a call means."""

    def __init__(self, tree, helper_modules, *, unread=False):
        self.tree = tree
        # True when config/project.json is refused: the packaged copy it may
        # declare is unknown, so a name it could declare is taken for one here and
        # check_X counts the spawns that rest on that.
        self.unread = unread
        # The names the helper is imported under: the two fixed ones, and a packaged
        # copy's derived names when check_X has verified that copy.
        self.helper_modules = _HELPER_MODULES + tuple(helper_modules)
        # Only the copy's derived names: a call through one is judged for `root`.
        self.copy_modules = tuple(m for m in helper_modules if m not in _HELPER_MODULES)
        self.scopes = []
        self.owner = {}  # id(node) -> its innermost _Scope
        self.parents = {}  # id(node) -> the node that holds it
        for node in nodes(tree):
            for child in _child_nodes(node):
                self.parents[id(child)] = node
        self.top = self._visit(tree, None)
        for scope in self.scopes:
            for node in scope.nodes:
                if isinstance(node, ast.Global):
                    scope.declared_global.update(node.names)
                elif isinstance(node, ast.Nonlocal):
                    scope.declared_nonlocal.update(node.names)
        for scope in self.scopes:
            self._collect(scope)
        # Every name an import binds in some scope. lookup() answers nothing for
        # any other name, and most names a chain opens with are such.
        self.imported = {
            name
            for s in self.scopes
            for name, origins in s.origins.items()
            if any(origins)
        }
        self._tainted: Optional[Set[Tuple[int, str]]] = None

    def _visit(self, node, parent):
        top = _Scope(node, parent)
        todo = [top]
        while todo:
            scope = todo.pop()
            self.scopes.append(scope)
            for child in scope.nodes:
                self.owner[id(child)] = scope
            todo.extend(
                _Scope(child, scope)
                for child in reversed(scope.nodes)
                if isinstance(child, _SCOPES)
            )
        return top

    def scope_of(self, node):
        scope = self.owner.get(id(node), self.top)
        if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load):
            return scope
        # A class body reads the enclosing binding until its own name is bound;
        # unlike a function, a later class assignment does not make it local.
        if isinstance(scope.node, ast.ClassDef) and node.id in scope.binds:
            position = (node.lineno, node.col_offset)
            pending = set()
            child: ast.AST = node
            ancestor = self.parents.get(id(child))
            while ancestor is not None and ancestor is not scope.node:
                targets = []
                if isinstance(ancestor, ast.Assign) and ancestor.value is child:
                    targets = ancestor.targets
                elif (
                    isinstance(ancestor, (ast.AnnAssign, ast.AugAssign) + _NAMED_EXPR)
                    and ancestor.value is child
                ) or (
                    isinstance(ancestor, (ast.For, ast.AsyncFor))
                    and ancestor.iter is child
                ):
                    targets = [ancestor.target]
                elif isinstance(ancestor, ast.withitem) and (
                    ancestor.context_expr is child
                    and ancestor.optional_vars is not None
                ):
                    targets = [ancestor.optional_vars]
                elif isinstance(
                    ancestor, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    pending.add(id(ancestor))
                for target in targets:
                    pending.update(id(n) for n in ast.walk(target))
                child = ancestor
                ancestor = self.parents.get(id(child))
            if all(
                (event.lineno, event.col_offset) > position or id(event) in pending
                for event in scope.binds[node.id]
            ):
                scope = self._enclosing(scope) or self.top
        return scope

    def _enclosing(self, scope):
        """Where a nested scope's free names resolve: class bodies are skipped."""
        up = scope.parent
        while up is not None and isinstance(up.node, ast.ClassDef):
            up = up.parent
        return up

    @staticmethod
    def _binds_here(scope, name):
        for node in scope.nodes:
            if isinstance(node, ast.Name) and node.id == name:
                if not isinstance(node.ctx, ast.Load):
                    return True
            elif (isinstance(node, ast.arg) and node.arg == name) or (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node.name == name
            ):
                return True
        return False

    def _bind(self, scope, name, origin, node):
        if name in scope.declared_global:
            scope = self.top
        elif name in scope.declared_nonlocal:
            home = self._enclosing(scope)
            up = home
            while up is not None and isinstance(up.node, _FUNCTION_SCOPES):
                if name not in up.declared_nonlocal and self._binds_here(up, name):
                    home = up
                    break
                up = self._enclosing(up)
            scope = home or self.top
        scope.origins.setdefault(name, set()).add(origin)
        scope.binds.setdefault(name, []).append(node)

    def _collect(self, scope):
        loop_vars = set()
        if isinstance(scope.node, _COMPREHENSIONS):
            for gen in scope.node.generators:
                loop_vars.update(id(n) for n in ast.walk(gen.target))
        for node in scope.nodes:
            if node.__class__ not in BINDERS:
                continue
            if isinstance(node, ast.Import):
                for a in node.names:
                    head = a.name.split(".")[0]
                    origin = a.name if a.asname else head
                    self._bind(scope, a.asname or head, origin, node)
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if a.name == "*":
                        continue
                    origin = (
                        "." * node.level
                        + (node.module + "." if node.module else "")
                        + a.name
                    )
                    self._bind(scope, a.asname or a.name, origin, node)
            elif isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                self._bind(scope, node.name, "", node)
            elif isinstance(node, ast.arg):
                self._bind(scope, node.arg, "", node)
            elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                home = scope
                if (
                    isinstance(scope.node, _COMPREHENSIONS)
                    and id(node) not in loop_vars
                ):
                    # `x := v` inside a comprehension binds in the enclosing scope.
                    while isinstance(home.node, _COMPREHENSIONS):
                        home = home.parent
                self._bind(home, node.id, "", node)
            elif (isinstance(node, ast.ExceptHandler) and node.name) or (
                type(node).__name__ in _MATCH_NAME and getattr(node, "name", None)
            ):
                self._bind(scope, node.name, "", node)
            elif type(node).__name__ == "MatchMapping" and getattr(node, "rest", None):
                self._bind(scope, node.rest, "", node)

    def home(self, name, scope):
        """The scope whose binding of `name` a use in `scope` reads, else None."""
        s = scope
        while s is not None:
            if name in s.declared_global:
                return self.top if name in self.top.origins else None
            if name in s.origins:
                return s
            s = self._enclosing(s)
        return None

    def source_bindings(self, node):
        """Whether every binding proves a local definition, and possible imports.

        Assignments and conditional bindings cannot prove a writer lookalike or
        an owned exception. Keep enclosing imports as candidates in those cases.
        Relative imports retain their origin but never prove a local definition.
        """
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return False, []
        home = self.home(node.id, self.scope_of(node))
        origins = set()
        first = True
        while home is not None:
            events = home.binds[node.id]
            local = all(
                isinstance(
                    event,
                    (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.arg),
                )
                and (
                    isinstance(event, ast.arg)
                    or (
                        self.parents.get(id(event)) is home.node
                        and (
                            not isinstance(home.node, (ast.Module, ast.ClassDef))
                            or (event.lineno, event.col_offset)
                            < (node.lineno, node.col_offset)
                        )
                    )
                )
                for event in events
            )
            if local:
                return first, sorted(origins)
            origins.update(origin for origin in home.origins[node.id] if origin)
            first = False
            home = self.home(node.id, self._enclosing(home))
        suffix = "".join("." + part for part in reversed(parts))
        return False, sorted(origin + suffix for origin in origins)

    def lookup(self, name, scope):
        """('origin', dotted) / ('ambiguous', (dotted, ...)) / (None, None)."""
        home = self.home(name, scope)
        if home is None:
            return None, None
        origins = home.origins[name]
        imports = tuple(sorted(o for o in origins if o))
        if not imports:
            return None, None
        if len(imports) == 1 and "" not in origins:
            return "origin", imports[0]
        return "ambiguous", imports

    def _only_except_fallbacks(self, name, scope):
        """Non-import bindings are scalar literal assignments in except bodies.

        Used only by D; X keeps treating mixed bindings as ambiguous.
        """
        home = self.home(name, scope)
        for event in home.binds[name]:
            if isinstance(event, ast.Import) or (
                isinstance(event, ast.ImportFrom) and not event.level
            ):
                continue
            if not isinstance(event, ast.Name) or not isinstance(event.ctx, ast.Store):
                return False
            assignment = self.parents.get(id(event))
            if not isinstance(assignment, (ast.Assign, ast.AnnAssign)):
                return False
            if not _is_scalar_literal(assignment.value):
                return False
            ancestor = self.parents.get(id(assignment))
            while ancestor is not None and not isinstance(
                ancestor, (ast.ExceptHandler,) + _SCOPES
            ):
                ancestor = self.parents.get(id(ancestor))
            if not isinstance(ancestor, ast.ExceptHandler):
                return False
        return True

    def _chain(self, node, *, except_fallbacks=False):
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name) or node.id not in self.imported:
            return None, None, ""
        scope = self.scope_of(node)
        kind, value = self.lookup(node.id, scope)
        if (
            except_fallbacks
            and kind == "ambiguous"
            and len(value) == 1
            and self._only_except_fallbacks(node.id, scope)
        ):
            kind, value = "origin", value[0]
        return kind, value, "".join("." + p for p in reversed(parts))

    def dotted(self, node, *, except_fallbacks=False):
        """The dotted origin of a Name/Attribute chain through the imports, else None."""
        kind, value, rest = self._chain(node, except_fallbacks=except_fallbacks)
        return value + rest if kind == "origin" else None

    def candidates(self, node):
        """Every dotted origin an ambiguous Name/Attribute chain may mean, else []."""
        kind, value, rest = self._chain(node)
        return [v + rest for v in value] if kind == "ambiguous" else []

    def spawn_api(self, call):
        origin = self.dotted(call.func)
        kind = _spawn_kind(origin)
        return (kind, origin) if kind else None

    def is_helper_call(self, node):
        """True when node is a call of build_child_env imported from the helper;
        under an unread manifest, also from any module an absolute import names
        that a packaged copy could be declared as (no live helper file's name)."""
        if not isinstance(node, ast.Call):
            return False
        origin = self.dotted(node.func) or ""
        module, _, name = origin.rpartition(".")
        if name != _HELPER or not module or origin.startswith("."):
            return False
        if module in self.helper_modules:
            return True
        return self.unread and module not in child_env_copy.LIVE_NAMES

    def is_copy_call(self, node):
        """True when node is a call of build_child_env through a packaged copy's
        derived name, never through the live names."""
        return isinstance(node, ast.Call) and self.dotted(node.func) in [
            m + "." + _HELPER for m in self.copy_modules
        ]

    # --- the parent's environment, followed through names -------------------------

    def _key(self, node):
        """(id(home), name) for a Name that is not an import, else None."""
        if not isinstance(node, ast.Name):
            return None
        scope = self.scope_of(node)
        home = self.home(node.id, scope)
        if home is None or any(home.origins[node.id]):
            return None  # unbound here, or a module/import: never data
        return id(home), node.id

    def parent_env_in(self, expr):
        """Sorted descriptions of every read of the parent's environment in expr:
        a direct os.environ/os.getenv, or a name bound from one."""
        found = set()
        for sub in ast.walk(expr):
            d = self.dotted(sub)
            if d in _PARENT_ENV:
                found.add(d)
            elif (
                isinstance(sub, ast.Name)
                and isinstance(sub.ctx, ast.Load)
                and self._key(sub) in self.tainted
            ):
                found.add("`%s` (bound from the parent's environment)" % sub.id)
        return sorted(found)

    def _writes(self, node: ast.AST) -> List[Tuple[ast.AST, ast.AST]]:
        """[(target, value)] for every value a statement binds to a target."""
        pairs: List[Tuple[ast.AST, ast.AST]] = []
        if isinstance(node, ast.Assign):
            pairs = [(t, node.value) for t in node.targets]
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign) + _NAMED_EXPR):
            if node.value is not None:
                pairs = [(node.target, node.value)]
        elif isinstance(node, _LOOPS):
            pairs = [(node.target, node.iter)]
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            pairs = [(node.optional_vars, node.context_expr)]
        return pairs

    def _fed(self, node):
        """The targets a node writes a parent-environment value into."""
        if isinstance(node, ast.Call) and not self.is_helper_call(node):
            # A call handed the parent's environment may copy it into any name it
            # is also handed, or into its receiver (`d.update(os.environ)`,
            # `dict.update(d, os.environ)`).
            args = list(node.args) + [k.value for k in node.keywords]
            if any(self.parent_env_in(a) for a in args):
                outs = [a for a in args if isinstance(a, ast.Name)]
                if isinstance(node.func, ast.Attribute):
                    outs.append(node.func.value)
                return outs
        return [t for t, v in self._writes(node) if self.parent_env_in(v)]

    def names_read(self, expr: ast.AST) -> Set[Tuple[int, str]]:
        """The key of every name *expr* reads that is not an import."""
        keys = (self._key(node) for node in ast.walk(expr))
        return {key for key in keys if key is not None}

    def copies(self) -> List[Tuple[Tuple[int, str], ast.AST]]:
        """[(key, value)] for every value written into a name or its container.

        A container method that writes (`_FILLS`) puts its arguments in its
        receiver. An argument is never read as written into another one:
        `log(d, p)` is ordinary code, and reading it as a copy would report it.
        """
        out = []
        for node in nodes(self.tree):
            pairs = self._writes(node)
            if isinstance(node, _LOOPS) and _elements(node.iter) is not None:
                # Each turn binds the target to one element, never to the whole.
                pairs = [(node.target, e) for e in _elements(node.iter) or ()]
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _FILLS
            ):
                values = list(node.args) + [k.value for k in node.keywords]
                if node.func.attr == "insert":
                    values = values[1:]  # the first says where, and is not kept
                pairs = [(node.func.value, value) for value in values]
            pairs = _matched(pairs)
            pairs += [pair for target, _ in pairs for pair in _keys_written(target)]
            for target, value in pairs:
                for name in _written_names(target):
                    key = self._key(name)
                    if key is not None:
                        out.append((key, value))
        return out

    @property
    def tainted(self):
        """{(id(home scope), name)} holding the parent's environment, followed
        on the first question: only check_X asks, and only about an argument of
        build_child_env."""
        if self._tainted is None:
            self._tainted = set()
            self._taint(self._tainted)
        return self._tainted

    def _taint(self, tainted):
        grew = True
        while grew:
            grew = False
            for scope in self.scopes:
                for node in scope.nodes:
                    for target in self._fed(node):
                        for sub in _written_names(target):
                            key = self._key(sub)
                            if key is not None and key not in tainted:
                                tainted.add(key)
                                grew = True

    # --- a name bound to the helper's result -----------------------------------

    def _reads_only(self, node):
        """True when a Load of the bound name is a spawn's env= or a read."""
        up = self.parents.get(id(node))
        if isinstance(up, ast.keyword) and up.arg == "env":
            call = self.parents.get(id(up))
            api = self.spawn_api(call) if isinstance(call, ast.Call) else None
            return bool(api) and api[0] == "env"
        if isinstance(up, ast.Call) and up.func is not node:
            api = self.spawn_api(up)
            pos = _env_position(api[1]) if api and api[0] == "env" else None
            return pos is not None and pos < len(up.args) and up.args[pos] is node
        if isinstance(up, ast.Subscript) and up.value is node:
            return isinstance(up.ctx, ast.Load)
        if isinstance(up, ast.Attribute) and up.value is node:
            return up.attr in _READS
        return isinstance(up, ast.Compare)

    def name_is_helper_built(self, name, scope):
        """True when every binding of `name` in scope is `name = <helper call>`
        (a sole target, never a parameter, a loop variable or a `nonlocal`
        rebinding from a nested def) and every use of it, in scope and in the
        defs nested in it, is a spawn's env= or a read (`_READS`, `[k]`, `in`)."""
        if self.home(name, scope) is not scope:
            return False  # a free, global or unbound name: not built here
        for event in scope.binds.get(name, []):
            stmt = self.parents.get(id(event))
            if not (
                isinstance(event, ast.Name)
                and isinstance(event.ctx, ast.Store)
                and (
                    (isinstance(stmt, ast.Assign) and stmt.targets == [event])
                    or (isinstance(stmt, ast.AnnAssign) and stmt.target is event)
                )
                and self.is_helper_call(stmt.value)
            ):
                return False
        for other in self.scopes:
            for node in other.nodes:
                if (
                    isinstance(node, ast.Name)
                    and node.id == name
                    and isinstance(node.ctx, ast.Load)
                    and self.home(name, other) is scope
                    and not self._reads_only(node)
                ):
                    return False
        return True

    # --- a spawn API used as a value --------------------------------------------

    def _type_positions(self):
        """ids of every node in an annotation or an isinstance/issubclass call,
        where naming subprocess.Popen is a type, not a spawn."""
        out = set()
        roots = []
        for node in nodes(self.tree):
            if isinstance(node, ast.arg) and node.annotation is not None:
                roots.append(node.annotation)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.returns is not None:
                    roots.append(node.returns)
            elif isinstance(node, ast.AnnAssign):
                roots.append(node.annotation)
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("isinstance", "issubclass")
            ):
                roots.extend(node.args[1:])
        for root in roots:
            out.update(id(n) for n in ast.walk(root))
        return out

    def references(self):
        """[(lineno, origin)] for every spawn API named without being called."""
        found = []
        for node in nodes(self.tree, ast.Name, ast.Attribute):
            if not isinstance(node.ctx, ast.Load):
                continue
            up = self.parents.get(id(node))
            if isinstance(up, ast.Call) and up.func is node:
                continue
            if isinstance(up, ast.Attribute):
                continue  # the middle of a longer chain (`subprocess.run.__doc__`)
            origin = self.dotted(node)
            if _spawn_kind(origin):
                found.append((node, origin))
        typed = self._type_positions() if found else ()
        return [(n.lineno, origin) for n, origin in found if id(n) not in typed]


def _elements(node: ast.AST) -> Optional[List[ast.AST]]:
    """What iterating a literal gives, a dict's keys included; None for any
    other expression."""
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return list(node.elts)
    if isinstance(node, ast.Dict):
        # `{**d}` has no key of its own: what it holds comes from d.
        return [node.values[i] if k is None else k for i, k in enumerate(node.keys)]
    return None


def _keys_written(target: ast.AST) -> List[Tuple[ast.AST, ast.AST]]:
    """[(container, k)] for every `container[k]` an assignment target writes:
    a dict keeps its key as well as its value."""
    out: List[Tuple[ast.AST, ast.AST]] = []
    todo = [target]
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.Tuple, ast.List)):
            todo.extend(node.elts)
        elif isinstance(node, (ast.Starred, ast.Subscript, ast.Attribute)):
            todo.append(node.value)
            if isinstance(node, ast.Subscript):
                out.append((node.value, node.slice))
    return out


def _matched(
    pairs: List[Tuple[ast.AST, ast.AST]],
) -> List[Tuple[ast.AST, ast.AST]]:
    """*pairs* with `a, b = x, y` read as `a = x` and `b = y`, and
    `a, *b = x, y, z` as `a = x`, `b = y` and `b = z`.

    A bare name or a starred value unpacked into several is left out, in an
    assignment or a loop: nothing says which of them holds the value.
    """
    out = []
    todo = list(pairs)
    while todo:
        target, value = todo.pop()
        if isinstance(target, (ast.Tuple, ast.List)):
            # A set, and a dict with `**d` in it, give no order to match by.
            ordered = not isinstance(value, ast.Set) and None not in getattr(
                value, "keys", ()
            )
            values = _elements(value) if ordered else None
            if isinstance(value, ast.Name) or any(
                isinstance(v, ast.Starred) for v in values or ()
            ):
                continue
            if values is not None:
                extra = len(values) - len(target.elts)
                for one in target.elts:
                    # A starred target takes what the others leave.
                    size = extra + 1 if isinstance(one, ast.Starred) else 1
                    todo.extend((one, v) for v in values[:size])
                    values = values[size:]
                continue
        out.append((target, value))
    return out


def _written_names(target):
    """The Names an assignment target writes into: each element of a tuple or
    list target, and the container of `d[k] = v` or `d.x = v` (never `k`)."""
    out = []
    todo = [target]
    while todo:
        node = todo.pop()
        if isinstance(node, ast.Name):
            out.append(node)
        elif isinstance(node, (ast.Tuple, ast.List)):
            todo.extend(node.elts)
        elif isinstance(node, (ast.Starred, ast.Subscript, ast.Attribute)):
            todo.append(node.value)
    return out


def _env_position(origin):
    """The index of the positional environment argument of the spawn *origin*,
    or None when it takes the environment only as env=."""
    module, _, name = origin.rpartition(".")
    return _SPAWN_ENV_POSITION.get(module, {}).get(name)


def _spawn_kind(origin):
    """'env' / 'no-env' for a dotted origin that starts a process, else None."""
    if not origin or "." not in origin:
        return None
    module, name = origin.rsplit(".", 1)
    if name in _SPAWN_NEEDS_ENV.get(module, ()) or name in _SPAWN_ENV_POSITION.get(
        module, {}
    ):
        return "env"
    if name in _SPAWN_NO_ENV.get(module, ()) or any(
        name.startswith(p) for p in _SPAWN_NO_ENV_PREFIXES.get(module, ())
    ):
        return "no-env"
    return None


def _can_pass_root(call):
    """True when a build_child_env call can hand it `root`: the keyword, a third
    positional argument, or a * or ** splat that may carry either."""
    return (
        any(kw.arg in (None, "root") for kw in call.keywords)
        or len(call.args) > _ROOT_POSITION
        or any(isinstance(a, ast.Starred) for a in call.args)
    )


def spawn_module_findings(mod, relpath, calls=None, *, references=True):
    """The direct rule, also used to judge resolved receiver calls."""
    found = []
    for lineno, origin in mod.references() if references else []:
        found.append(
            (
                lineno,
                "%s:%d: `%s` is referenced, not called, so the env= the child is "
                "eventually started with cannot be read -- call it directly with "
                "env=build_child_env() from scripts/child_env.py (%s)"
                % (relpath, lineno, origin, ADR_0012),
            )
        )
    for node in nodes(mod.tree, ast.Call) if calls is None else calls:
        where = "%s:%d: " % (relpath, node.lineno)
        if mod.is_copy_call(node) and _can_pass_root(node):
            found.append(
                (
                    node.lineno,
                    where + "build_child_env is called through the packaged copy "
                    "with an argument that can be `root` (root=, a third "
                    "positional argument, *args or **kwargs): without root the "
                    "copy reads the frozen file beside it, which verification "
                    "holds equal to the live policy, but a call that passes root "
                    "makes it read the config/project.json at that root, an "
                    "allowlist nothing verified -- remove the argument (%s)" % ADR_0031,
                )
            )
        if mod.is_helper_call(node):
            leaks = sorted(
                {d for a in node.args + node.keywords for d in mod.parent_env_in(a)}
            )
            if leaks:
                found.append(
                    (
                        node.lineno,
                        where + "build_child_env is handed %s, which copies the "
                        "parent's environment past the allowlist -- declare the name "
                        "in config/project.json child_env.names, or an adapter's "
                        "credential in models.credential_env (%s)"
                        % (", ".join(leaks), ADR_0012),
                    )
                )
            continue
        api = mod.spawn_api(node)
        if api is None:
            spawns = [c for c in mod.candidates(node.func) if _spawn_kind(c)]
            if spawns:
                found.append(
                    (
                        node.lineno,
                        where + "the name called here is bound both by an import "
                        "of `%s` and another way in one scope, so this check cannot "
                        "tell whether it starts a process -- rename one binding (%s)"
                        % ("`, `".join(spawns), ADR_0012),
                    )
                )
            continue
        kind, origin = api
        if kind == "no-env":
            found.append(
                (
                    node.lineno,
                    where + "`%s` cannot take an allowlisted environment the gate "
                    "can verify -- start the child with subprocess.run(..., "
                    "env=build_child_env()) from scripts/child_env.py (%s)"
                    % (origin, ADR_0012),
                )
            )
            continue
        if any(kw.arg is None for kw in node.keywords):
            found.append(
                (
                    node.lineno,
                    where + "`%s` is passed **kwargs, so the env= it starts the "
                    "child with cannot be read -- pass env=build_child_env() "
                    "explicitly (%s)" % (origin, ADR_0012),
                )
            )
            continue
        pos = _env_position(origin)
        if pos is not None and any(
            isinstance(a, ast.Starred) for a in node.args[: pos + 1]
        ):
            found.append(
                (
                    node.lineno,
                    where + "`%s` is passed *args, so the environment it starts the "
                    "child with cannot be read -- pass build_child_env() as its "
                    "argument %d explicitly (%s)" % (origin, pos + 1, ADR_0012),
                )
            )
            continue
        env = [kw.value for kw in node.keywords if kw.arg == "env"]
        if pos is not None and pos < len(node.args):
            env.append(node.args[pos])
        if not env:
            found.append(
                (
                    node.lineno,
                    where + "`%s` passes no env=, so the child inherits every "
                    "credential this process holds -- pass env=build_child_env() "
                    "from scripts/child_env.py (%s)" % (origin, ADR_0012),
                )
            )
            continue
        # Both spellings at once is a TypeError at run time; each is judged.
        ok = all(
            mod.is_helper_call(value)
            or (
                isinstance(value, ast.Name)
                and mod.name_is_helper_built(value.id, mod.scope_of(node))
            )
            for value in env
        )
        if not ok:
            found.append(
                (
                    node.lineno,
                    where + "`%s` passes an environment (env=) that is not built by "
                    "scripts/child_env.py build_child_env (directly, or through a "
                    "name every assignment in this function binds to it and that "
                    "is only ever read, never mutated, aliased or handed on) -- the "
                    "child may inherit what the allowlist leaves out (%s)"
                    % (origin, ADR_0012),
                )
            )
    return [m for _, m in sorted(found)]


class _SpawnAliases(object):
    """Resolve unique assignments iteratively, memoising AST dependencies."""

    def __init__(self, mod):
        self.mod, self.cache, self.attrs = mod, {}, {}
        for scope in mod.scopes:
            for node in scope.nodes:
                if isinstance(node, ast.Attribute):
                    key = self.key(node)
                elif isinstance(node, ast.Name) and isinstance(
                    scope.node, ast.ClassDef
                ):
                    key = (id(scope.node), node.id)
                else:
                    continue
                if key is not None and not isinstance(node.ctx, ast.Load):
                    stmt = mod.parents.get(id(node))
                    value = (
                        stmt.value
                        if isinstance(stmt, (ast.Assign, ast.AnnAssign))
                        else None
                    )
                    self.attrs.setdefault(key, []).append(value)

    def key(self, node):
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return None
        home = self.mod.home(node.id, self.mod.scope_of(node))
        events = home.binds.get(node.id, []) if home else []
        if len(events) == 1 and isinstance(events[0], ast.ClassDef):
            key = (id(events[0]),)
        elif node.id == "self" and home and isinstance(home.node, _FUNCTION_SCOPES):
            key = (id(home.parent.node) if home.parent else None,)
        else:
            key = (id(home), node.id)
        return key + tuple(reversed(parts))

    def origin(self, root, **unused):
        todo, visiting = [(root, False)], set()
        while todo:
            node, ready = todo.pop()
            if id(node) in self.cache:
                continue
            direct, dep, suffix = self.mod.dotted(node), None, ""
            if isinstance(node, ast.Name):
                home = self.mod.home(node.id, self.mod.scope_of(node))
                events = home.binds[node.id] if home else []
                if len(events) == 1:
                    stmt = self.mod.parents.get(id(events[0]))
                    if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                        dep = stmt.value
            elif isinstance(node, ast.Attribute):
                assigned = self.attrs.get(self.key(node), [])
                if len(assigned) == 1:
                    dep = assigned[0]
                elif not assigned:
                    dep, suffix = node.value, "." + node.attr
            elif isinstance(node, ast.Call):
                name = self.mod.dotted(node.func)
                builtin = (
                    node.func.id
                    if isinstance(node.func, ast.Name)
                    and self.mod.home(node.func.id, self.mod.scope_of(node)) is None
                    else None
                )
                if (name == "builtins.getattr" or builtin == "getattr") and len(
                    node.args
                ) == 2:
                    literal = literal_str(node.args[1])
                    if literal is not None:
                        attr = ast.Attribute(
                            value=node.args[0], attr=literal, ctx=ast.Load()
                        )
                        assigned = self.attrs.get(self.key(attr), [])
                        if len(assigned) == 1:
                            dep = assigned[0]
                        elif not assigned:
                            dep, suffix = node.args[0], "." + literal
                elif (
                    name in ("importlib.import_module", "builtins.__import__")
                    or builtin == "__import__"
                ):
                    args = node.args or [
                        k.value for k in node.keywords if k.arg == "name"
                    ]
                    literal = literal_str(args[0]) if args else None
                    direct = literal if isinstance(literal, str) else None
            if direct or dep is None:
                self.cache[id(node)] = direct
            elif ready:
                value = self.cache.get(id(dep))
                self.cache[id(node)] = value + suffix if value else None
            elif id(node) in visiting:
                self.cache[id(node)] = None
            else:
                visiting.add(id(node))
                todo.extend([(node, True), (dep, False)])
        return self.cache.get(id(root))


def spawn_flow_module(mod, relpath):
    """Add receiver findings and parent-to-extra parameter reachability only.
    What it leaves unseen is stated once, on check_structure's spawn_flow_findings."""
    calls = nodes(mod.tree, ast.Call)
    aliases = _SpawnAliases(mod)
    resolved = [
        c for c in calls if not mod.spawn_api(c) and _spawn_kind(aliases.origin(c.func))
    ]
    proxy = object.__new__(Module)
    proxy.__dict__ = dict(mod.__dict__)
    proxy.dotted = aliases.origin
    # The checks share *mod*; what it found under its own names is not the proxy's.
    proxy._tainted = None
    found = [
        # The path may hold the same characters, so only the text after it changes.
        relpath + m[len(relpath) :].replace(": `", ": X-FLOW — `", 1)
        for m in spawn_module_findings(proxy, relpath, resolved, references=False)
    ]
    functions, parameters, defaults, scope_ids = {}, {}, {}, {}
    stable_parameters, positional_only = {}, {}
    for scope in mod.scopes:
        fn = scope.node
        if (
            not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            or fn.decorator_list
            or isinstance(scope.parent.node, ast.ClassDef)
        ):
            continue
        functions[id(fn)], scope_ids[id(fn)] = fn, id(scope)
        leading = list(getattr(fn.args, "posonlyargs", []))
        positional_only[id(fn)] = {a.arg for a in leading}
        positional = leading + fn.args.args
        parameters[id(fn)] = [a.arg for a in positional]
        stable_parameters[id(fn)] = {
            name
            for name, events in scope.binds.items()
            if len(events) == 1 and isinstance(events[0], ast.arg)
        }
        names = parameters[id(fn)]
        paired = zip(names[len(names) - len(fn.args.defaults) :], fn.args.defaults)  # noqa: B905 -- strict= is unavailable on 3.6
        defaults[id(fn)] = dict(paired)
        defaults[id(fn)].update(
            (a.arg, v)
            for a, v in zip(fn.args.kwonlyargs, fn.args.kw_defaults)  # noqa: B905 -- 3.6 has no strict= keyword
            if v is not None
        )
    edges, marked, bindings = {}, set(), []
    dependencies, parent_values = {}, {}
    for call in calls:
        home = (
            mod.home(call.func.id, mod.scope_of(call.func))
            if isinstance(call.func, ast.Name)
            else None
        )
        events = home.binds[call.func.id] if home else []
        fn = events[0] if len(events) == 1 and id(events[0]) in functions else None
        values = dict(defaults[id(fn)]) if fn else {}
        if fn:
            for name, value in zip(parameters[id(fn)], call.args):  # noqa: B905 -- 3.6 has no strict= keyword
                if isinstance(value, ast.Starred):
                    # Expansion changes every subsequent positional index.
                    for remaining in parameters[id(fn)][
                        parameters[id(fn)].index(name) :
                    ]:
                        values.pop(remaining, None)
                    break
                values[name] = value
            values.update(
                (k.arg, k.value)
                for k in call.keywords
                if k.arg in stable_parameters[id(fn)] - positional_only[id(fn)]
            )
            values = {
                name: value
                for name, value in values.items()
                if name in stable_parameters[id(fn)]
            }
            bindings.append((call, fn, values))
        elif mod.is_helper_call(call):
            values = {k.arg: k.value for k in call.keywords if k.arg == "extra"}
            # extra is build_child_env's second parameter; a star before it
            # leaves its position unknown.
            leading = call.args[:2]
            if len(leading) == 2 and not any(
                isinstance(value, ast.Starred) for value in leading
            ):
                values["extra"] = leading[1]
        else:
            continue
        for name, value in values.items():
            # Defaults are shared AST nodes: callers reuse their dependency proof.
            if id(value) not in dependencies:
                dependencies[id(value)] = mod.names_read(value)
            if fn:
                target = (scope_ids[id(fn)], name)
                edges.setdefault(target, set()).update(dependencies[id(value)])
            else:
                marked.update(dependencies[id(value)])
    if marked and bindings:
        for target, value in mod.copies():
            if id(value) not in dependencies:
                dependencies[id(value)] = mod.names_read(value)
            edges.setdefault(target, set()).update(dependencies[id(value)])
    todo = list(marked)
    while todo:
        for source in edges.get(todo.pop(), ()):
            if source not in marked:
                marked.add(source)
                todo.append(source)
    for call, fn, values in bindings:
        bad = False
        for name, value in values.items():
            if (scope_ids[id(fn)], name) not in marked:
                continue
            if id(value) not in parent_values:
                parent_values[id(value)] = bool(mod.parent_env_in(value))
            if parent_values[id(value)]:
                bad = True
                break
        if bad:
            found.append(
                "%s:%d: X-FLOW — parent environment reaches build_child_env(extra=...) through a local parameter -- declare copied names in child_env.names (%s)"
                % (relpath, call.lineno, ADR_0012)
            )
    return sorted(
        found, key=lambda message: int(message[len(relpath) + 1 :].split(":", 1)[0])
    )
