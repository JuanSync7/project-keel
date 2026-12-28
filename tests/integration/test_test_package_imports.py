"""
title: Integration — test packages cannot shadow project imports
summary: Fail when a test package shadows a module or package in scripts, src or a root a test module or conftest adds to sys.path; unresolved path expressions fail with their source location.

The cases that plant each fault are in test_test_package_imports_proof.py, which stays
in the template.
"""

import ast
from itertools import product
from pathlib import Path

import pytest

import source_tree

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]


def _dotted(node, aliases):
    """Return an attribute chain with its imported leading name expanded."""
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return _dotted(node.value, aliases) + "." + node.attr
    return ""


# Sentinel bindings: a name written by something the gate cannot evaluate. Each
# is its own node so a refusal can say why the name has no readable value.
_PARAMETER = ast.Constant(None)
_OTHER_WRITE = ast.Constant(None)
_UNREADABLE = {
    _PARAMETER: (
        "it is a parameter of the enclosing function or lambda, and the gate never "
        "reads a value a caller passes"
    ),
    _OTHER_WRITE: (
        "its value comes from a write the gate does not evaluate (an import, def, "
        "class, a for, with, except or match target, unpacking, an augmented or "
        "annotation-only write, or del), or from an assignment in only one branch "
        "of an if"
    ),
}

# One row per form _path_values resolves: what the refusal prints, and a
# source statement the table test proves resolves.
_RESOLVED_FORMS = (
    ("string and integer literals", 'sys.path.append("a")'),
    (
        "names assigned a resolvable value in the same or an enclosing scope",
        'root = "a"\nsys.path.append(root)',
    ),
    ("__file__", "sys.path.append(__file__)"),
    ("the / operator on paths", 'sys.path.append(Path("a") / "b")'),
    (".parent and .parents[n]", "sys.path.append(Path(__file__).parents[0])"),
    (".resolve() and .absolute()", "sys.path.append(Path(__file__).resolve())"),
    (
        "str(), pathlib.Path(), os.path.abspath(), os.path.dirname() and os.path.join()",
        'sys.path.append(os.path.join(os.path.dirname(__file__), str(Path("b"))))',
    ),
    (
        "a conditional expression whose branches resolve",
        'sys.path.append("a" if __file__ else "b")',
    ),
)
_TEMPORARY_FORM = (
    "monkeypatch.syspath_prepend(tmp_path), optionally wrapping the path in str() "
    "and joining nonempty literal child names (no separators, drives or '..') "
    "with /, when both names are parameters of the "
    "same enclosing function and neither is rebound before the call "
    "(pytest restores this fresh per-test path; it contributes no root)"
)


def _path_values(node, bindings, aliases, resolving=()):
    """Evaluate path syntax only; never execute a test module or its calls."""
    if node in _UNREADABLE:
        # A sentinel is reached only through a binding, so the innermost name
        # being resolved is the one it stands for.
        raise ValueError(
            "name %r has no value the gate can read: %s"
            % (resolving[-1], _UNREADABLE[node])
        )
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, int)):
        return [node.value]
    if isinstance(node, ast.Name) and node.id in bindings:
        if node.id in resolving:
            raise ValueError("cyclic path binding: " + node.id)
        alternatives = [
            _path_values(value, bindings, aliases, (*resolving, node.id))
            for value in bindings[node.id]
        ]
        # A later write cannot stand in for the value live at an earlier call.
        keys = [
            {
                Path(value).resolve() if isinstance(value, (str, Path)) else value
                for value in values
            }
            for values in alternatives
        ]
        if len(keys) > 1 and (
            any(key != keys[0] for key in keys[1:]) or len(keys[0]) != 1
        ):
            raise ValueError("ambiguous path binding: " + node.id)
        return alternatives[0]
    if isinstance(node, ast.IfExp):
        return _path_values(node.body, bindings, aliases, resolving) + _path_values(
            node.orelse, bindings, aliases, resolving
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return [
            Path(left) / right
            for left, right in product(
                _path_values(node.left, bindings, aliases, resolving),
                _path_values(node.right, bindings, aliases, resolving),
            )
        ]
    if isinstance(node, ast.Attribute) and node.attr in {"parent", "parents"}:
        return [
            Path(value).parent if node.attr == "parent" else Path(value).parents
            for value in _path_values(node.value, bindings, aliases, resolving)
        ]
    if isinstance(node, ast.Subscript):
        return [
            value[index]
            for value, index in product(
                _path_values(node.value, bindings, aliases, resolving),
                _path_values(node.slice, bindings, aliases, resolving),
            )
        ]
    if isinstance(node, ast.Call) and not node.keywords:
        name = _dotted(node.func, aliases)
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr in {"resolve", "absolute"}
            and not node.args
        ):
            return [
                Path(value).resolve()
                for value in _path_values(node.func.value, bindings, aliases, resolving)
            ]
        values = []
        for args in product(
            *[_path_values(arg, bindings, aliases, resolving) for arg in node.args]
        ):
            if name == "str" and len(args) == 1:
                values.append(str(args[0]))
            elif name == "pathlib.Path" and len(args) == 1:
                values.append(Path(args[0]))
            elif name == "os.path.abspath" and len(args) == 1:
                values.append(Path(args[0]).absolute())
            elif name == "os.path.dirname" and len(args) == 1:
                values.append(str(Path(args[0]).parent))
            elif name == "os.path.join" and args:
                values.append(str(Path(*args)))
            else:
                raise ValueError("unsupported path call: " + ast.unparse(node))
        return values
    raise ValueError("unsupported path expression: " + ast.unparse(node))


def _scope_bindings(node, before=None):
    """Collect writes without replacing earlier or mutually exclusive values."""
    bindings = {}

    def bind(target, value):
        if isinstance(target, ast.Name):
            bindings.setdefault(target.id, []).append(value)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                # Unpacking needs execution semantics; an unknown write must mask globals.
                bind(element, _OTHER_WRITE)
        elif isinstance(target, ast.Starred):
            bind(target.value, _OTHER_WRITE)

    def collect(child):
        if before is not None and (
            getattr(child, "lineno", 0),
            getattr(child, "col_offset", 0),
        ) >= (before.lineno, before.col_offset):
            return
        if isinstance(child, ast.Lambda):
            return
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bind(ast.Name(child.name), _OTHER_WRITE)
            return
        if isinstance(child, (ast.Import, ast.ImportFrom)):
            for alias in child.names:
                name = alias.asname or alias.name.split(".")[0]
                bind(ast.Name(name), _OTHER_WRITE)
            return
        if isinstance(child, ast.ExceptHandler) and child.name:
            bind(ast.Name(child.name), _OTHER_WRITE)
        if isinstance(child, (ast.MatchAs, ast.MatchStar)) and child.name:
            bind(ast.Name(child.name), _OTHER_WRITE)
        if isinstance(child, ast.MatchMapping) and child.rest:
            bind(ast.Name(child.rest), _OTHER_WRITE)
        if isinstance(child, ast.If):
            branches = [
                _scope_bindings(ast.Module(body=body), before)
                for body in (child.body, child.orelse)
            ]
            for name in branches[0].keys() | branches[1].keys():
                left = branches[0].get(name, [_OTHER_WRITE])
                right = branches[1].get(name, [_OTHER_WRITE])
                if len(left) == len(right) == 1:
                    bindings.setdefault(name, []).append(
                        ast.IfExp(child.test, left[0], right[0])
                    )
                else:
                    # Sequential writes inside a branch remain ambiguous.
                    bindings.setdefault(name, []).extend([*left, *right])
            collect(child.test)
            return
        if isinstance(child, ast.Assign):
            for target in child.targets:
                bind(target, child.value)
            collect(child.value)
            return
        if isinstance(child, (ast.AnnAssign, ast.NamedExpr)):
            bind(child.target, child.value or _OTHER_WRITE)
            if child.value is not None:
                collect(child.value)
            return
        if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
            bind(child, _OTHER_WRITE)
        for descendant in ast.iter_child_nodes(child):
            collect(descendant)

    for child in ast.iter_child_nodes(node):
        collect(child)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        for arg in (
            *node.args.posonlyargs,
            *node.args.args,
            *node.args.kwonlyargs,
            *([node.args.vararg] if node.args.vararg else []),
            *([node.args.kwarg] if node.args.kwarg else []),
        ):
            bindings.setdefault(arg.arg, []).append(_PARAMETER)
    return bindings


def _sys_path_target(node, aliases):
    """Recognize sys.path and item targets, including destructured assignments."""
    if isinstance(node, (ast.Tuple, ast.List)):
        return any(_sys_path_target(element, aliases) for element in node.elts)
    if isinstance(node, (ast.Subscript, ast.Starred)):
        return _sys_path_target(node.value, aliases)
    return _dotted(node, aliases) == "sys.path"


def _pytest_tmp_path_prepend(node, scope):
    """Judge only direct fixture parameters and literal per-test path joins."""
    if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    if not (
        isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "monkeypatch"
        and node.func.attr == "syspath_prepend"
        and len(node.args) == 1
        and not node.keywords
    ):
        return False
    parameters = {
        arg.arg
        for arg in (*scope.args.posonlyargs, *scope.args.args, *scope.args.kwonlyargs)
    }
    bindings = _scope_bindings(scope, before=node)
    if not all(
        name in parameters and bindings.get(name) == [_PARAMETER]
        for name in ("monkeypatch", "tmp_path")
    ):
        return False
    value = node.args[0]
    if (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "str"
        and len(value.args) == 1
        and not value.keywords
    ):
        value = value.args[0]
    while isinstance(value, ast.BinOp) and isinstance(value.op, ast.Div):
        if not (
            isinstance(value.right, ast.Constant) and isinstance(value.right.value, str)
        ):
            return False
        component = value.right.value
        # A child name cannot reset the root or traverse a parent on either OS.
        if (
            not component
            or component == ".."
            or any(character in component for character in "/\\:")
        ):
            return False
        value = value.left
    return isinstance(value, ast.Name) and value.id == "tmp_path"


def _sys_path_roots(path, root):
    """Resolve static roots; direct pytest fixture prepends contribute no root.

    Only monkeypatch/tmp_path parameters in the same function qualify, without
    prior rebinding, using tmp_path or str(tmp_path) with literal child-name joins.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                aliases[alias.asname or alias.name] = node.module + "." + alias.name

    roots = set()

    def scan(node, bindings, scope=None):
        if isinstance(
            node,
            (
                ast.Module,
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
                ast.Lambda,
            ),
        ):
            bindings = bindings | _scope_bindings(node)
            scope = node
        try:
            targets = []
            if isinstance(node, (ast.Assign, ast.Delete)):
                targets = node.targets
            elif isinstance(
                node, (ast.AnnAssign, ast.AugAssign, ast.For, ast.AsyncFor)
            ):
                targets = [node.target]
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                targets = [item.optional_vars for item in node.items]
            elif isinstance(
                node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
            ):
                targets = [generator.target for generator in node.generators]
            if any(_sys_path_target(target, aliases) for target in targets):
                raise ValueError(
                    "unsupported sys.path assignment: " + ast.unparse(node)
                )
            if isinstance(node, ast.Call):
                if _pytest_tmp_path_prepend(node, scope):
                    return
                name = _dotted(node.func, aliases)
                if name in {"sys.path.insert", "sys.path.append"} or name.endswith(
                    ".syspath_prepend"
                ):
                    index = 1 if name == "sys.path.insert" else 0
                    if node.keywords or len(node.args) != index + 1:
                        raise ValueError(
                            "unsupported sys.path call: " + ast.unparse(node)
                        )
                    try:
                        values = _path_values(node.args[index], bindings, aliases)
                    except (ValueError, TypeError, IndexError) as exc:
                        raise ValueError(
                            "`%s`: %s. The gate resolves: %s"
                            % (
                                ast.unparse(node.args[index]),
                                exc,
                                "; ".join(
                                    [form for form, _ in _RESOLVED_FORMS]
                                    + [_TEMPORARY_FORM]
                                ),
                            )
                        ) from exc
                    for value in values:
                        resolved = (root / value).resolve()
                        if resolved.is_relative_to(root):
                            roots.add(resolved)
                elif name.startswith("sys.path.") and name.rsplit(".", 1)[1] not in {
                    # These methods cannot introduce a root that shadows imports.
                    "copy",
                    "count",
                    "index",
                    "pop",
                    "remove",
                    "clear",
                    "reverse",
                    "sort",
                }:
                    raise ValueError(
                        "unsupported sys.path mutation: " + ast.unparse(node)
                    )
        except (ValueError, TypeError, IndexError) as exc:
            raise AssertionError(
                "%s:%s: cannot resolve sys.path root: %s"
                % (path.relative_to(root), node.lineno, exc)
            ) from exc
        for child in ast.iter_child_nodes(node):
            scan(child, bindings, scope)

    scan(tree, {"__file__": [ast.Constant(str(path))]})
    return roots


def _import_names(roots, root=_ROOT):
    import_names = set()
    for code_root in roots:
        if not code_root.is_dir():
            continue
        for path in source_tree.glob_outside_left_out(root, code_root, "*"):
            name = path.stem if path.is_file() else path.name
            if name == "__pycache__" or not name.isidentifier():
                continue
            if path.is_dir() or (
                path.is_file() and path.suffix == ".py" and path.stem != "__init__"
            ):
                import_names.add(name)
    return import_names


def _test_files(root, pattern):
    """Every file under the checkout *root* tests/ that matches *pattern*, sorted."""
    return source_tree.glob_outside_left_out(root, root / "tests", "**/" + pattern)


def test_test_packages_do_not_shadow_project_imports():
    test_roots = set()
    for path in _test_files(_ROOT, "*.py"):
        if path.name == "conftest.py" or path.name.startswith("test_"):
            test_roots.update(_sys_path_roots(path, _ROOT))
    assert test_roots, "No sys.path roots found in test modules or conftest files"
    import_names = _import_names({_ROOT / "scripts", _ROOT / "src"} | test_roots)
    assert import_names, "No project import names found in the derived import roots"
    collisions = sorted(
        str(init.parent.relative_to(_ROOT))
        for init in _test_files(_ROOT, "__init__.py")
        if init.parent.name in import_names
    )
    assert not collisions, (
        "Test packages shadow project imports; remove their __init__.py and use "
        "flat mirror tests instead:\n" + "\n".join(collisions)
    )
