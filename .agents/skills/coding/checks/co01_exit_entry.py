#!/usr/bin/env python3
"""CO-01 exit entry: a python program ends in the one fixed block, and its exit table starts with the base (R-CODE-6,
R-CODE-31).

A changed python file that has an `if __name__ == "__main__":` block is a program. That block must be the file's last
statement and hold one call, `exits.run(prog, main, TABLE)`. TABLE (the third argument, or `table=`; absent means the
base table alone) must start with `exits.CONVENTION`: the name itself, `exits.CONVENTION + [...]`, `[*exits.CONVENTION,
...]`, or a module-level name assigned one of these. A table typed out in full, with a program's own meanings for 0, 1
or 2, is CO01-TABLE-NOT-BASE; a table the check cannot follow (a call, an import, a name with no single assignment) is
CO01-TABLE-UNKNOWN, because unknown is not a pass. Any other statement that runs code only when the file is started is a
main block too, and CO01-MAIN-BLOCK: another spelling, a `while`, a bare `and` or `or`, a name the same scope sets to the
comparison, or to a `not` or `bool()` of it. A name with an annotation, another name for `__name__`, a `match` and a
comprehension are not followed. An extra one
that holds only a call of `exits.run`, a program that stops early on a condition, passes when its table does. A block
that runs only on import (`!=`, each `not` counted) is the library's. A file with no main block is a library: judged, nothing found.
Threat model: this is a conformance check on code an agent writes, not a sandbox against a hostile author. It makes an
ordinary program route its exits through the shared table: it follows the static routes to the table and to `exits`
(assignments, imports, aliases, calls, item and attribute stores), and it refuses by default every reflective or dynamic
construct it cannot prove harmless (CO01-DYNAMIC). That is a deny list by class, not by example: any attribute whose
name starts and ends with two underscores, except `__name__`, `__init__` and `__class__`; any attribute named like a
module registry or a frame (`modules`, `importlib`, `builtins`, `imp`, `runpy`, `pkgutil`, `sys`, `f_globals`, `gi_frame`
and kin) on any object; the module sys, through any name it is bound to, except as one of the plain members `argv`, `exit`, `stdin`, `stdout`,
`stderr`, `path`, `executable`, `platform`, `version_info`, `maxsize` and `maxunicode` (the registries, the frames and the
hooks `modules`, `_getframe`, `exc_info`, `meta_path`, `settrace` are not on it);
globals, locals, eval, exec, compile, `__import__` and `builtins` as a value in any position; vars, getattr, setattr and
delattr anywhere but called in their one plain form (vars of a fresh call result, getattr with a literal safe name); and
the import of importlib, imp, runpy, pkgutil, builtins, inspect, gc, ctypes, operator, types and a few more reflective
modules. A file with a main block that uses any of these is refused outright, because it could fetch the real `exits`
back or build code at run time. Importing sys for `sys.argv`, `sys.exit` or its streams is fine. Residual routes known and not
closed: an operand whose own `__radd__` or `__iter__` method (defined in the file) mutates the table when `+` or `*`
reads it, a mutation done in a module the program imports, and state changed from another process. A deliberately
hostile author can find more; the review of the change is the control for that.
EMPTY when the change holds no python file; INPUT when a changed file does not parse.
Usage: co01_exit_entry.py --head DIR --base-tree DIR --diff FILE --commits FILE --refs FILE --settings FILE --out DIR
"""
import ast
import sys

import _common as C

CHECK = "CO-01"
HELPER, RUN, BASE = "exits", "run", "CONVENTION"
TABLE_POSITION, TABLE_KEYWORD = 2, "table"
PARAMS = ("prog", "main", "table", "bug")  # exits.run(prog, main, table=CONVENTION, bug=1)
REQUIRED = 2
COPIES = ("list", "tuple")  # a call that only copies its one argument
HELPER_CALLS = ("run", "describe", "check_table")  # the only members of exits a program may call
DYNAMIC = ("globals", "locals", "exec", "eval", "compile", "__import__", "builtins", "__builtins__")  # reach any name unseen: refused in any position
REFLECT = ("vars", "getattr", "setattr", "delattr")  # refused as a value; allowed only called in the plain forms read_call checks
DYNAMIC_MODULES = ("importlib", "imp", "runpy", "pkgutil", "builtins", "inspect", "gc", "ctypes", "operator", "types",
                   "code", "codeop", "pickle", "marshal", "zipimport")  # a way to fetch a module by name or to reach objects and frames
DYNAMIC_ATTRS = ("modules", "importlib", "builtins", "imp", "runpy", "pkgutil", "sys", "f_globals", "f_builtins",
                 "f_locals", "f_back", "gi_frame", "cr_frame", "ag_frame", "tb_frame")  # a registry, a module or a frame, on any object
ALLOWED_DUNDER = ("__name__", "__init__", "__class__")  # the only double-underscore attributes a program needs
SYS_USES = ("argv", "exit", "stdin", "stdout", "stderr", "path", "executable", "platform", "version_info", "maxsize",
            "maxunicode", "getfilesystemencoding")  # the only members of sys a program may touch: arguments, exit, the streams, plain facts
SYS = "sys"


def literal_text(node):
    """-> the text of a string literal, else None. Python 3.6 reads it as Str, later ones as Constant."""
    kind = type(node).__name__
    value = node.value if kind == "Constant" else node.s if kind == "Str" else None
    return value if isinstance(value, str) else None


def is_main_guard(node):
    """True for `if __name__ == "__main__":` (the one spelling the house block uses)."""
    t = node.test if isinstance(node, ast.If) else None
    if not (isinstance(t, ast.Compare) and len(t.ops) == 1 and isinstance(t.ops[0], ast.Eq)):
        return False
    pair = [t.left] + t.comparators
    names = [n for n in pair if isinstance(n, ast.Name) and n.id == "__name__"]
    consts = [n for n in pair if literal_text(n) == "__main__"]
    return len(names) == 1 and len(consts) == 1


def names_main(node):
    """True when an expression holds both `__name__` and `"__main__"`, however it compares them."""
    parts = list(ast.walk(node))
    return any(isinstance(n, ast.Name) and n.id == "__name__" for n in parts) and \
        any(literal_text(n) == "__main__" for n in parts)


def is_plain_test(node):
    """True for the comparison itself, or a `not` or `bool()` of it: what makes a name stand for "the file is started"."""
    while isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) or is_bool_call(node):
        node = node.operand if isinstance(node, ast.UnaryOp) else node.args[0]
    return isinstance(node, ast.Compare) and names_main(node)


def is_bool_call(node):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "bool" and len(node.args) == 1


def at_start(node, wanted, held):
    """What `node` being `wanted` (true or false) says of the file: True when it can be so in a file that is started,
    False when only in one that is imported, None when it does not ask. `held` maps a name to what it says when true."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return at_start(node.operand, not wanted, held)
    if is_bool_call(node):
        return at_start(node.args[0], wanted, held)
    if isinstance(node, ast.NamedExpr):
        return at_start(node.value, wanted, held)
    if isinstance(node, ast.Name) and node.id in held:
        return held[node.id] == wanted
    if isinstance(node, ast.BoolOp):
        return joined([at_start(v, wanted, held) for v in node.values], isinstance(node.op, ast.And) == wanted)
    if isinstance(node, ast.Compare) and names_main(node):
        return isinstance(node.ops[0], (ast.NotEq, ast.NotIn, ast.IsNot)) != wanted
    return True if names_main(node) else None


def joined(said, every):
    """Several answers of `at_start` as one: all of them hold (`every`), or one is enough."""
    if every:
        return False if False in said else True if True in said else None
    return True if True in said else None if False not in said else None in said


def scopes(tree):
    """-> for the module and each function and class in it, the nodes that run in that scope."""
    inner = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
    for root in [n for n in ast.walk(tree) if n is tree or isinstance(n, inner)]:
        own, left = [], list(ast.iter_child_nodes(root))
        while left:
            node = left.pop(0)
            own.append(node)
            left += [] if isinstance(node, inner) else ast.iter_child_nodes(node)
        yield own


def runs_at_start(node, held):
    """True for a statement that runs code only when the file is started: a branch of an `if` or a `while`, or what a
    bare `and`, `or` or conditional goes on to."""
    if isinstance(node, (ast.If, ast.While)):
        return at_start(node.test, True, held) is True or bool(node.orelse) and at_start(node.test, False, held) is True
    value = node.value if isinstance(node, ast.Expr) else None
    if isinstance(value, ast.BoolOp):
        goes_on = isinstance(value.op, ast.And)
        return joined([at_start(v, goes_on, held) for v in value.values[:-1]], True) is True
    if isinstance(value, ast.IfExp):
        return any(at_start(value.test, wanted, held) is True and not isinstance(branch, ast.Constant)
                   for wanted, branch in ((True, value.body), (False, value.orelse)))
    return False


def main_blocks(tree):
    """-> every statement that runs code only when the file is started (see `runs_at_start`), by the test itself or by a
    name its scope sets to the test. A block that runs only on import is the library's."""
    found = []
    for own in scopes(tree):
        held = dict((t.id, at_start(n.value, True, {})) for n in own if isinstance(n, ast.Assign) and is_plain_test(n.value)
                    for t in n.targets if isinstance(t, ast.Name))
        found += [n for n in own if runs_at_start(n, held)]
    return found


def is_exits_attr(node, attr):
    return (isinstance(node, ast.Attribute) and node.attr == attr and isinstance(node.value, ast.Name)
            and node.value.id == HELPER)


def chain_root(node):
    """-> (the Name at the root of an attribute/subscript chain such as `T[0].x`, the attributes crossed) or (None, 0)."""
    depth = 0
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        depth += isinstance(node, ast.Attribute)
        node = node.value
    return (node.id, depth) if isinstance(node, ast.Name) else (None, 0)


class Facts(object):
    """Every way a name is bound, changed or handed on anywhere in the file, in any scope. A name is followable only
    when this shows nothing but its one module-level assignment; anything else is not provable, so not a pass."""

    def __init__(self, tree, main_call):
        self.bound = {}  # name -> every node that binds it: an assignment target, import, def, class, argument, handler
        self.mutated = set()  # names whose value is changed in place: item/attribute store or delete, method call
        self.exits_imports = 0  # imports of a module called exits, in any form and any scope
        self.opaque = False  # a star import: names can change where the check cannot see
        self.dynamic = False  # code reaches a module or runs code by a route the check does not analyse
        self.parents = {id(c): n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        self.sys_names = {SYS}  # every name the module sys is bound to by an import, whatever it is called
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.sys_names.update(a.asname or a.name for a in node.names if a.name == SYS)
            elif isinstance(node, ast.ImportFrom):
                self.sys_names.update(a.asname or a.name for a in node.names if a.name == SYS)
        for node in ast.walk(tree):
            self.read(node, main_call)

    def bind(self, name, node):
        self.bound.setdefault(name, []).append(node)

    def read(self, node, main_call):
        if isinstance(node, ast.Attribute) and self.refused_attr(node.attr):
            self.dynamic = True
        if type(node).__name__ == "MatchClass":
            self.dynamic |= any(self.refused_attr(k) for k in node.kwd_attrs)
        if isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Load):
                self.bind(node.id, node)
            elif node.id in DYNAMIC:
                self.dynamic = True
            elif node.id in REFLECT:
                up = self.parents.get(id(node))
                self.dynamic |= not (isinstance(up, ast.Call) and up.func is node and self.plain_reflect(up))
            elif node.id in self.sys_names:
                up = self.parents.get(id(node))
                # sys may only be read as one of its plain members: handed on, aliased, or any other member is refused
                self.dynamic |= not (isinstance(up, ast.Attribute) and up.value is node and up.attr in SYS_USES)
        elif isinstance(node, ast.arg):
            self.bind(node.arg, node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self.bind(node.name, node)
        elif type(node).__name__ in ("MatchAs", "MatchStar") and getattr(node, "name", None):
            self.bind(node.name, node)  # `case TABLE:`, `case [*TABLE]:` (python 3.10 and later)
        elif type(node).__name__ == "MatchMapping" and getattr(node, "rest", None):
            self.bind(node.rest, node)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            self.bind(node.name, node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == HELPER:
                self.exits_imports += 1
            roots = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            self.dynamic |= any(r.split(".")[0] in DYNAMIC_MODULES for r in roots)
            self.dynamic |= isinstance(node, ast.ImportFrom) and node.module == SYS \
                and any(a.name not in SYS_USES and a.name != "*" for a in node.names)
            for alias in node.names:
                self.exits_imports += alias.name.split(".")[0] == HELPER and isinstance(node, ast.Import)
                if alias.name == "*":
                    self.opaque = True
                else:
                    self.bind(alias.asname or alias.name.split(".")[0], node)
        elif isinstance(node, ast.Attribute) and node.attr.startswith("_") and chain_root(node)[0] == HELPER:
            self.mutated.add(HELPER)  # exits.__dict__, exits.__setattr__: a way round every check here
        elif isinstance(node, (ast.Attribute, ast.Subscript)) and not isinstance(node.ctx, ast.Load):
            self.mutated.add(chain_root(node)[0])
        elif isinstance(node, ast.Call):
            self.read_call(node, main_call)

    def read_call(self, node, main_call):
        root, depth = chain_root(node.func) if isinstance(node.func, ast.Attribute) else (None, 0)
        listed = isinstance(node.func, ast.Attribute) and depth == 1 and node.func.attr in HELPER_CALLS
        if root is not None and not (root == HELPER and listed):
            self.mutated.add(root)  # TABLE.append(...), exits.__setattr__(...), exits.CONVENTION.clear(): only the listed calls are safe

    @staticmethod
    def refused_attr(name):
        """True for an attribute name the check refuses on any object: a double-underscore name that is not on the
        short allowed list, or a registry, module or frame name."""
        return name in DYNAMIC_ATTRS or (name.startswith("__") and name.endswith("__") and name not in ALLOWED_DUNDER)

    @staticmethod
    def plain_reflect(call):
        """True for the one form of vars/getattr/setattr/delattr that cannot reach a namespace: vars of a fresh call
        result, or getattr/setattr/delattr with a string literal for the name that is itself not refused."""
        func, args = call.func.id, call.args
        if call.keywords or any(isinstance(a, ast.Starred) for a in args):
            return False
        if func == "vars":
            return len(args) == 1 and isinstance(args[0], ast.Call)
        name = literal_text(args[1]) if len(args) > 1 else None
        return name is not None and not Facts.refused_attr(name) and name != HELPER

    def one_module_binding(self, tree, name):
        """-> the module-level Assign/Import that is the only thing binding `name`, else None."""
        nodes = self.bound.get(name, [])
        if len(nodes) != 1 or name in self.mutated or self.opaque or self.dynamic or self.exits_imports > 1:
            return None
        return next((n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign, ast.Import))
                     and (name in module_names(n))), None)


def module_names(node):
    """-> the names a module-level statement binds when it is a plain `NAME = ...`, `NAME: T = ...` or `import NAME`."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        return [node.targets[0].id]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
        return [node.target.id]
    if isinstance(node, ast.Import) and len(node.names) == 1 and node.names[0].asname in (None, node.names[0].name):
        return [node.names[0].name] if "." not in node.names[0].name else []
    return []


def exits_is_the_module(tree, facts):
    """True only when `exits` is bound once, by a module-level `import exits`, and never changed in place."""
    return isinstance(facts.one_module_binding(tree, HELPER), ast.Import) and facts.exits_imports == 1


def followable(tree, facts, name):
    """-> the value assigned to `name` when it is assigned once at module level and nothing else changes it, else None."""
    node = facts.one_module_binding(tree, name)
    return node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None


def starts_with_base(expr, tree, facts, chain, used):
    """-> True when `expr` provably starts with exits.CONVENTION, False when it provably does not (a table typed
    out), None when the check cannot tell. `chain` collects the names followed on the way and `used` the nodes the
    table is built from: the only references to the table or the base that are not strays."""
    used.add(id(expr))
    if is_exits_attr(expr, BASE):
        return True
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return starts_with_base(expr.left, tree, facts, chain, used)
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id in COPIES \
            and len(expr.args) == 1 and not expr.keywords and expr.func.id not in facts.bound:
        return starts_with_base(expr.args[0], tree, facts, chain, used)
    if isinstance(expr, (ast.List, ast.Tuple)):
        first = expr.elts[0] if expr.elts else None
        if isinstance(first, ast.Starred):
            return starts_with_base(first.value, tree, facts, chain, used)
        return False
    if isinstance(expr, ast.Name) and expr.id not in chain:
        chain.append(expr.id)
        value = followable(tree, facts, expr.id)
        return None if value is None else starts_with_base(value, tree, facts, chain, used)
    return None


def copied(node, parents, facts):
    """True when `node` is only read to build a new list: an operand of `+`, spread into a list or tuple display, or the
    one argument of list() or tuple() (builtins, not rebound). Such a read cannot be used to change the original."""
    up = parents.get(id(node))
    if isinstance(up, ast.BinOp) and isinstance(up.op, ast.Add):
        return True
    if isinstance(up, ast.Starred) and isinstance(parents.get(id(up)), (ast.List, ast.Tuple)):
        return True
    return (isinstance(up, ast.Call) and isinstance(up.func, ast.Name) and up.func.id in COPIES
            and up.func.id not in facts.bound and up.args == [node] and not up.keywords)


def has_strays(tree, facts, chain, used, call):
    """True when the table or the base table is referenced anywhere but where the table is built and passed: another
    name holding it, a wrapper, a return, an argument, `exits.CONVENTION` read elsewhere, `exits` itself passed on."""
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[id(child)] = node
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and id(node) not in used:
            up = parents.get(id(node))
            if node.id in chain and not copied(node, parents, facts):
                return True
            if node.id == HELPER and not (isinstance(up, ast.Attribute) and up.value is node):
                return True
        elif is_exits_attr(node, BASE) and id(node) not in used and not copied(node, parents, facts):
            return True
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == HELPER \
                and node.attr != BASE and not (node.attr in HELPER_CALLS and isinstance(parents.get(id(node)), ast.Call)
                                               and parents[id(node)].func is node):
            return True  # exits.NAME read but not called: it could be handed on
    return False


def run_call_shape(call):
    """-> a problem with the call's arguments against exits.run(prog, main, table=..., bug=...), or None."""
    filled = len(call.args)
    names = [k.arg for k in call.keywords]
    if filled > len(PARAMS):
        return "it has %d positional arguments, and exits.run takes at most %d" % (filled, len(PARAMS))
    taken = list(PARAMS[:filled]) + names
    unknown = [n for n in names if n not in PARAMS]
    if unknown:
        return "it passes %s, which exits.run does not take" % ", ".join(unknown)
    if len(set(taken)) != len(taken):
        return "it gives the same argument twice"
    if not set(PARAMS[:REQUIRED]) <= set(taken):
        return "it lacks the program name or main"
    return None


def ends_in_helper(block):
    """True when a block holds one call `exits.run(...)` and nothing else."""
    call = block.body[0].value if len(block.body) == 1 and isinstance(block.body[0], ast.Expr) else None
    return not block.orelse and isinstance(call, ast.Call) and is_exits_attr(call.func, RUN)


def judge_program(path, tree):
    """-> the findings for one file; a file with no main block has none."""
    guards = main_blocks(tree)  # anywhere: a guard inside `if True:` still runs
    early = []
    if any(is_main_guard(n) for n in guards):  # an earlier stop on a condition, through the same helper, is no fault
        early = [n for n in guards if not is_main_guard(n) and ends_in_helper(n)]
        guards = [n for n in guards if n not in early]
    if not guards:
        return []
    top = [n for n in tree.body if n in guards]
    block = top[-1] if top else guards[0]
    found = []
    if tree.body[-1] is not block or len(guards) > 1:
        found.append({"id": "CO01-MAIN-NOT-LAST", "message": "%s: the `__main__` block must be the one top-level "
                      "statement at the end of the file; move code above it and do not nest it." % path})
    if not is_main_guard(block) or not ends_in_helper(block):
        found.append({"id": "CO01-MAIN-BLOCK", "message": "%s line %d: the block must be `if __name__ == \"__main__\":` and the one call "
                      "`exits.run(\"<name>\", main, TABLE)` and nothing else; put other work in main()."
                      % (path, block.lineno)})
        return found
    return found + judge_calls(path, tree, [n.body[0].value for n in early + [block]])


def judge_calls(path, tree, calls):
    """-> the findings for the file's calls of `exits.run`, each with the table it is given."""
    facts = Facts(tree, calls[-1])
    if facts.dynamic:
        return [{"id": "CO01-DYNAMIC", "message": "%s line %d: the file reaches a module or runs code by a dynamic "
                 "route (importlib, imp, runpy, pkgutil, __import__, sys.modules, eval, exec, compile, "
                 "globals() or locals()), and the check does not analyse those; use a plain import."
                 % (path, calls[-1].lineno)}]
    found, judged, used = [], [], set()
    for call in calls:
        unknown = {"id": "CO01-TABLE-UNKNOWN", "message": "%s line %d: the check cannot see that the exit table "
                   "starts with exits.CONVENTION; assign it once in this file as `TABLE = exits.CONVENTION + [...]` and "
                   "pass it by name, with no star arguments, star imports or later changes." % (path, call.lineno)}
        if facts.opaque or any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            return found + [unknown]
        problem = run_call_shape(call)
        if problem or not exits_is_the_module(tree, facts):
            return found + [{"id": "CO01-MAIN-BLOCK", "message": "%s line %d: %s; `exits` must be the vault's module, bound "
                             "once by a module-level `import exits`, never reassigned or changed, and the call must be "
                             "`exits.run(prog, main, table)`." % (path, call.lineno, problem or "`exits` is not that module")}]
        keyed = [k.value for k in call.keywords if k.arg == TABLE_KEYWORD]
        table = call.args[TABLE_POSITION] if len(call.args) > TABLE_POSITION else (keyed[0] if keyed else None)
        chain = []
        judged.append((call, unknown, chain, True if table is None else starts_with_base(table, tree, facts, chain, used)))
    for call, unknown, chain, verdict in judged:  # after every table is read: the calls may share one
        if verdict is True and has_strays(tree, facts, chain, used, call):
            verdict = None
        if verdict is False:
            found.append({"id": "CO01-TABLE-NOT-BASE", "message": "%s line %d: the exit table is typed out, not built "
                          "on exits.CONVENTION; write `exits.CONVENTION + [(3, \"NAME\", \"meaning\")]` so 0, 1 and 2 "
                          "keep the base meanings." % (path, call.lineno)})
        elif verdict is None:
            found.append(unknown)
    return found


def judge(args):
    cfg = C.defaults()
    paths = C.changed_sources(args, cfg)
    findings = []
    for path in paths:
        findings.extend(judge_program(path, C.parse(args.head, path)))
    return len(paths), findings


if __name__ == "__main__":
    sys.exit(C.run(CHECK, judge, sys.argv[1:]))
