"""
title: Integration — imports flow up the configured layer order
kind: tests
layer: n/a
summary: A tree-wide gate over every Python file tests/source_tree.py `python_files` lists (the walk check_structure uses, so vendored and installed code stay out). config/project.json `import_layers.order` lists the layers bottom to top, each a list of path prefixes; a file sits in the layer of its longest prefix, matched by whole path segments (`models` never matches `models_extra/`). Every import `import_edges` resolves through `import_layers.search_roots` must point at the same or a lower layer: an edge into a higher layer is a finding naming the file, the line, both layers and the fix. A file no prefix places, a prefix that is on disk but places no file (stale; a prefix whose path is absent, such as a transport copier pruned, is skipped), a malformed block and a walk that resolved no edge are each red, never a pass. The layer-edge reader cannot see an import made through importlib, `__import__`, or a `sys.path` entry no search root names: such a name is external to it. An import under `TYPE_CHECKING` or inside `try/except ImportError` still counts as an edge. Not a check_* letter: the letters A to Z are taken. docs/adr/keel/K-0021-imports-flow-up-a-configured-layer-order.md is the decision. The cases that plant each fault are in tests/integration/test_import_layers_gate_proof.py, which stays in the template.

The dual-import gate uses one site reader for statements and literal calls to
importlib.import_module, import_module imported from importlib, and __import__.
The name and package parameters accept positional or keyword string literals,
including f-strings without placeholders. Relative import_module(".x", "scripts")
names scripts.x. A non-literal name or package is not judged, including in
scripts/, tests/integration/ or evals/ files
that also name a scripts/ module: its runtime value cannot be resolved statically
without executing arbitrary code, so guessing could invent or miss an import.
"""

import ast
import importlib.util
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

_CONFIG = st.CONFIG
_FIX = (
    "imports flow up config/project.json import_layers.order, so move the shared "
    "code down or invert the dependency"
)


def placement(relpath, order):
    """(layer index, prefix) of the longest prefix in *order* that holds
    *relpath* by whole path segments, or None."""
    best = None
    for index, layer in enumerate(order):
        for prefix in layer:
            holds = relpath == prefix or relpath.startswith(prefix + "/")
            if holds and (best is None or len(prefix) > len(best[1])):
                best = (index, prefix)
    return best


def _name(order, index):
    return "layer %d (%s)" % (index + 1, ", ".join(order[index]))


def layer_findings(root):
    """{files, edges, findings} for the tree at *root*: one finding per
    upward edge, unplaced file and stale prefix."""
    policy = st.import_layers(root)
    roots, order = policy["search_roots"], policy["order"]
    files = st.python_files(root)
    if not files:
        raise st.SourceTreeError("%s: no Python file to judge -- zero items" % root)
    findings = []
    placed = {}
    for relpath in files:
        where = placement(relpath, order)
        if where is None:
            findings.append(
                "%s:1: no prefix in config/project.json import_layers.order holds "
                "it; add its directory to the layer it belongs in" % relpath
            )
        else:
            placed[relpath] = where
    used = {prefix for _index, prefix in placed.values()}
    findings.extend(
        "%s: import_layers.order names `%s`, which places no Python file; delete "
        "the entry or move it to the files it means" % (_CONFIG, prefix)
        for layer in order
        for prefix in layer
        if prefix not in used and (Path(str(root)) / prefix).exists()
    )
    edges = st.import_edges(root, files, roots)
    for importer, lineno, imported in edges:
        if importer not in placed or imported not in placed:
            continue
        low, high = placed[importer][0], placed[imported][0]
        if high > low:
            findings.append(
                "%s:%d: %s imports %s in the higher %s; %s"
                % (
                    importer,
                    lineno,
                    _name(order, low),
                    imported,
                    _name(order, high),
                    _FIX,
                )
            )
    return {"files": len(files), "edges": len(edges), "findings": sorted(findings)}


# --- the tree itself -------------------------------------------------------------

_RESULT = {}


def _tree_result():
    if not _RESULT:
        _RESULT.update(layer_findings(_ROOT))
    return _RESULT


def test_the_walk_saw_edges():
    result = _tree_result()
    assert result["files"] > 0 and result["edges"] > 0, result


def test_no_import_points_up_the_layer_order():
    findings = [f for f in _tree_result()["findings"] if " imports " in f]
    assert not findings, "\n".join(findings)


def test_every_owned_file_has_a_layer():
    findings = [f for f in _tree_result()["findings"] if "no prefix" in f]
    assert not findings, "\n".join(findings)


def test_every_layer_entry_matches_a_file():
    findings = [f for f in _tree_result()["findings"] if "places no Python file" in f]
    assert not findings, "\n".join(findings)


def src_to_scripts(root):
    """`file:line: imports scripts/x.py` for each import a file under src/ makes
    of one under scripts/. The layer order alone allows it, because the shared
    scripts sit in the bottom layer, yet only src/ is packaged: such an import
    works in the checkout and fails once the project is installed."""
    edges = st.import_edges(
        root, st.python_files(root), st.import_layers(root)["search_roots"]
    )
    return [
        "%s:%d: imports %s, which no installed project has; take it as an argument"
        % edge
        for edge in sorted(edges, key=lambda e: e[:2])
        if edge[0].startswith("src/") and edge[2].startswith("scripts/")
    ]


# A generated project may run its own src/ only from the checkout, where the
# import works and the layer order it owns allows it, so the rule binds the
# src/ keel ships and never fails a project's own code.
@pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="not a copier template -- this is a generated project",
)
def test_the_src_keel_ships_imports_nothing_from_scripts():
    findings = src_to_scripts(_ROOT)
    assert not findings, "\n".join(findings)


def _literal_argument(node: ast.Call, position: int, parameter: str) -> str | None:
    """Read a positional or keyword parameter only when its string is literal."""
    value = (
        node.args[position]
        if len(node.args) > position
        else next((kw.value for kw in node.keywords if kw.arg == parameter), None)
    )
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    if isinstance(value, ast.JoinedStr):
        parts = []
        for part in value.values:
            if not isinstance(part, ast.Constant) or not isinstance(part.value, str):
                return None
            parts.append(part.value)
        return "".join(parts)
    return None


def _import_names(node: ast.AST, importer: str, calls: set[str]) -> list[str]:
    """Absolute module spellings a statement or literal import call can load."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.Call):
        function = ast.unparse(node.func)
        if function not in calls:
            return []
        name = _literal_argument(node, 0, "name")
        if name is None:
            return []
        if name.startswith("."):
            package = _literal_argument(node, 1, "package")
            if function == "__import__" or not package:
                return []
            try:
                name = importlib.util.resolve_name(name, package)
            except ImportError:  # noqa: DROP001 -- an invalid relative name cannot load a module at runtime
                return []
        return [name]
    if not isinstance(node, ast.ImportFrom):
        return []
    parts = (node.module or "").split(".") if node.module else []
    if node.level:
        parts = importer.split("/")[: -node.level] + parts
    module = ".".join(parts)
    return [module] + [module + "." + alias.name for alias in node.names]


def _import_sites(tree: ast.Module, importer: str) -> list[tuple[str, int]]:
    """Read statements and calls in one walk, resolving imported call bindings."""
    calls = {"__import__"}
    nodes: list[ast.Import | ast.ImportFrom | ast.Call] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Call)):
            nodes.append(node)
        if isinstance(node, ast.Import):
            calls.update(
                (alias.asname or "importlib") + ".import_module"
                for alias in node.names
                if alias.name == "importlib"
                or (alias.name.startswith("importlib.") and not alias.asname)
            )
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == "importlib"
            and not node.level
        ):
            calls.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == "import_module"
            )
    # Delay name resolution so nested calls can use bindings elsewhere in the file.
    return [
        (name, node.lineno)
        for node in nodes
        for name in _import_names(node, importer, calls)
    ]


def _calls_registration(tree: ast.Module, *, is_helper: bool = False) -> bool:
    """Recognize the helper's imported binding, including aliases."""
    functions = {"register_module"} if is_helper else set()
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in (
            "module_identity",
            "scripts.module_identity",
        ):
            functions.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == "register_module"
            )
        if isinstance(node, ast.Import):
            modules.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name in ("module_identity", "scripts.module_identity")
            )
    # Definitions do not register the module until called at module scope.
    for node in st.scope_nodes(tree):
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)
        if name in functions or name in {m + ".register_module" for m in modules}:
            return [ast.unparse(arg) for arg in node.args] == ["__name__", "__file__"]
    return False


def dual_import_findings(root: Path) -> list[str]:
    """Find dual-imported scripts without registration, naming both sites."""
    trees: dict[str, ast.Module] = {
        path: st.parse(root, path) for path in st.python_files(root)
    }
    scripts = {
        path[8:-3].replace("/", "."): path
        for path in trees
        if path.startswith("scripts/") and not path.endswith("/__init__.py")
    }
    sites: dict[str, str] = {}
    for path, tree in trees.items():
        for name, lineno in _import_sites(tree, path):
            sites.setdefault(name, "%s:%d" % (path, lineno))
    findings = []
    for name, path in scripts.items():
        dotted = "scripts." + name
        if (
            name in sites
            and dotted in sites
            and not _calls_registration(
                trees[path], is_helper=path == "scripts/module_identity.py"
            )
        ):
            findings.append(
                "%s: call module_identity.register_module(__name__, __file__); "
                "%s imported at %s; %s imported at %s"
                % (path, name, sites[name], dotted, sites[dotted])
            )
    return sorted(findings)


def test_dual_imported_scripts_register_one_module() -> None:
    # This belongs beside import layers because both judge the same source walk.
    findings = dual_import_findings(_ROOT)
    assert not findings, "\n".join(findings)
