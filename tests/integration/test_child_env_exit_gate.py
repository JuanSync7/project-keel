"""
title: Child environment refusals stop at entry boundaries
summary: Follows project function references from each entry block to a child-environment builder and fails an unhandled refusal, including references through imported libraries. Static analysis never executes an entry script.

test_child_env_exit_gate_proof.py plants each fault and stays in the template.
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


def _catches(handler):
    names = (
        {
            node.id if isinstance(node, ast.Name) else node.attr
            for node in ast.walk(handler.type)
            if isinstance(node, (ast.Name, ast.Attribute))
        }
        if handler.type is not None
        else set()
    )
    return bool(names & {"ChildEnvError", "Exception", "BaseException"})


_BUILDER = ("scripts/child_env.py", "build_child_env")
_TOOL = ("mcp/protocol.py", "Tool")
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def refusal_findings(root, *, protect=True):  # noqa: C901
    """Find entry blocks with an unprotected path to an environment builder.

    A builder is any function named build_child_env, or an unresolved reference
    by that name. protect=False ignores every boundary: what the gate judges.
    References include callbacks and class bodies, conservatively. Dynamic
    getattr and cross-module object dispatch are outside this static check.
    A handler that re-raises cannot establish a refusal boundary.
    A `.handler` read outside the tool server, in a file whose imports reach
    the tool class, ends every closure's containment, so the finding can name a
    server far from that read.
    A first matching handler of the refusal, or of Exception, that does not
    re-raise is trusted to report it.
    A rule that also judged each handler's body flagged twelve handlers on
    entry paths and no hidden refusal.
    Each of the twelve translates the refusal to its script's own error,
    returns it through the script's refusal helper, or records the run red.
    tests/integration/test_swallowed_error_gate.py fails a handler whose body
    only drops the error or returns a fixed value.
    tests/integration/test_exit_gate.py fails a literal that main returns.
    """
    files = st.python_files(root)
    roots = st.import_layers(root)["search_roots"]
    # check_X's scope, so each file whose spawns it judges is judged here.
    trees = {
        path: st.parse(root, path)
        for path in files
        if cs.spawn_left_out_folder(path) is None
    }
    definitions = {}
    imports = {}
    for path, tree in trees.items():
        imports[path] = st.bindings(root, path, tree, roots)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                definitions[path, node.name] = node

    def resolve(path, name, local=None, seen=frozenset()):
        """What `name` means in `path`; `local` holds the enclosing scopes' imports."""
        local = local or {}
        key = (path, name)
        if key in seen:
            return None
        parts = name.split(".")
        head = parts[0]
        shadowed = any(bound.split(".")[0] == head for bound in local)
        if not shadowed and (key in definitions or key == _BUILDER):
            return key
        scope = imports.get(path, {})
        if shadowed:
            # A local `import a.b` adds to the module's `a`; it does not hide it.
            added = local.get(head) == scope.get(head)
            scope = {**scope, **local} if added else local
        # `import a.b` binds `a.b` as well as `a`: the longest one bound wins.
        for size in range(len(parts), 0, -1):
            target = scope.get(".".join(parts[:size]))
            if target is not None:
                module, symbol = target
                rest = ".".join(filter(None, (symbol, *parts[size:])))
                return resolve(module, rest, seen=seen | {key})
        return None

    linked = {
        path: {
            module
            for scope in ast.walk(tree)
            if isinstance(scope, (ast.Module, *_SCOPES))
            for module, _ in st.bindings(root, path, scope, roots).values()
        }
        for path, tree in trees.items()
    }
    holders = {_TOOL[0]}
    while more := {p for p in linked if linked[p] & holders} - holders:
        holders |= more
    # Only the tool server calls a handler behind its boundary. A read of one
    # in another file whose imports reach the tool class may run it outside, so
    # then no closure counts as contained.
    handed = any(
        isinstance(node, ast.Attribute)
        and node.attr == "handler"
        and isinstance(node.ctx, ast.Load)
        for path, tree in trees.items()
        if path in holders - {_TOOL[0]}
        for node in ast.walk(tree)
    )
    contained = set()
    for path, tree in {} if handed else trees.items():
        for function in ast.walk(tree):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            served = {
                keyword.value.id
                for call in ast.walk(function)
                if isinstance(call, ast.Call)
                and resolve(
                    path,
                    ast.unparse(call.func),
                    st.bindings(root, path, function, roots),
                )
                == _TOOL
                for keyword in call.keywords
                if keyword.arg == "handler" and isinstance(keyword.value, ast.Name)
            }
            used = [n.id for n in ast.walk(function) if isinstance(n, ast.Name)]
            # A closure that only serves a tool runs behind ToolServer.call_tool.
            contained.update(
                child
                for child in ast.walk(function)
                if isinstance(child, ast.FunctionDef)
                and child.name in served
                and used.count(child.name) == 1
            )

    def references(path, node, local=None):
        local = local or {}
        if protect and node in contained:
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            local = {**local, **st.bindings(root, path, node, roots)}
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and protect
            and any(
                resolve(path, ast.unparse(decorator), local)
                == ("scripts/child_env_entry.py", "child_env_errors")
                for decorator in node.decorator_list
            )
        ):
            return
        if isinstance(node, ast.Try):
            # Python enters the first handler that matches and no other.
            handlers = [h for h in node.handlers if _catches(h)][:1]
            protected = protect and any(
                not any(
                    isinstance(n, ast.Raise)
                    and (
                        n.exc is None
                        or isinstance(n.exc, ast.Name)
                        and n.exc.id == h.name
                    )
                    for n in ast.walk(h)
                )
                for h in handlers
            )
            bodies = node.orelse + node.finalbody + node.handlers
            if not protected:
                bodies += node.body
            for child in bodies:
                yield from references(path, child, local)
            return
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = ast.unparse(node)
            target = resolve(path, name, local)
            if target is not None:
                yield target
            elif name.split(".")[-1] == "build_child_env":
                yield _BUILDER
        for ast_child in ast.iter_child_nodes(node):
            yield from references(path, ast_child, local)

    edges = {
        key: set(references(key[0], node)) - {key} for key, node in definitions.items()
    }
    unsafe = {_BUILDER} | {key for key in definitions if key[1] == _BUILDER[1]}
    while True:
        found = {key for key, targets in edges.items() if targets & unsafe}
        if found <= unsafe:
            break
        unsafe |= found
    return sorted(
        "%s:%d: ChildEnvError can escape main; report CONFIG before finish(main())"
        % (path, getattr(definitions.get((path, "main")), "lineno", node.lineno))
        for path, tree in trees.items()
        for node in tree.body
        if isinstance(node, ast.If)
        and "__main__" in ast.unparse(node.test)
        and set(references(path, node)) & unsafe
    )


def test_entry_refusals_are_reported():
    findings = refusal_findings(_ROOT)
    assert not findings, "\n".join(findings)


def test_the_tree_holds_an_entry_that_reaches_the_builder():
    assert refusal_findings(_ROOT, protect=False), "zero entries judged"
