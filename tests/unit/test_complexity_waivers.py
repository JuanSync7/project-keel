"""
title: Unit — the functions excused from the complexity limit
kind: tests
layer: n/a
summary: Holds every `# noqa: C901` in keel to a recorded function, so the list of functions over ruff's max-complexity can only shrink. Ruff's RUF100 fails a waiver a function no longer needs.
"""

import ast
import sys
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # before 3.11; pytest itself depends on tomli there
    import tomli as tomllib

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.unit

_LIMIT = 25
# Take a function out when it is split; none is put in.
_OVER = {
    "scripts/apply_refactor.py": {"main", "plan_edits"},
    "scripts/check_structure.py": {
        "_effect_findings",
        "_make_readings",
        "_recipe_commands",
        "check_H",
        "check_X",
        "check_Y",
        "make_targets_policy",
        "parse",
    },
    "scripts/child_env.py": {"child_env_policy"},
    "scripts/config_loader.py": {"refusal_value"},
    "scripts/gate_evidence.py": {"main"},
    "scripts/jobs/check_corpus.py": {"validate"},
    "scripts/jobs/restamp_docs.py": {"main"},
    "scripts/markdown_reader.py": {"_fence_scan"},
    "scripts/run_make_target.py": {"run_target"},
    "scripts/spawn_flow.py": {"spawn_flow_module"},
    "scripts/standard_checks.py": {"_first_edit", "visit_scope"},
    "src/backend/showcase/_content.py": {"_fence_scan"},
    "tests/assertion_quality.py": {"_index", "_literal"},
    "tests/integration/test_child_env_exit_gate.py": {"refusal_findings"},
    "tests/integration/test_exit_gate.py": {"exit_form_findings", "run"},
    "tests/integration/test_gate_scope.py": {"_too_new_lines"},
    "tests/integration/test_script_copy.py": {"_definitions"},
    "tests/integration/test_test_package_imports.py": {"_scope_bindings"},
    "tests/integration/test_work_trailers.py": {"trailer_findings"},
    "tests/source_tree.py": {"_config_path_reads", "visit"},
    "tests/unit/scripts/test_manifest_refusals.py": {"_manifest_readers", "walk"},
}


def waived(root):
    """{path: names of its functions whose `def` line waives C901} below *root*."""
    found = {}
    for relpath in st.python_files(root):
        waivers = st.noqa_reasons(root, relpath)
        lines = {n for n, (codes, _reason) in waivers.items() if "C901" in codes}
        if lines:
            found[relpath] = {
                node.name
                for node in ast.walk(st.parse(root, relpath))
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.lineno in lines
            }
    return found


def test_the_functions_over_the_complexity_limit_only_get_fewer():
    found = waived(str(_ROOT))
    extra = {f: names - _OVER.get(f, set()) for f, names in found.items()}
    assert not {f: n for f, n in extra.items() if n}, "split these; waive none"
    gone = {f: names - found.get(f, set()) for f, names in _OVER.items()}
    assert not {f: n for f, n in gone.items() if n}, "take these out of _OVER"


def test_the_complexity_limit_is_not_raised():
    config = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["tool"]["ruff"]["lint"]["mccabe"]["max-complexity"] <= _LIMIT


def test_a_waiver_is_read_from_the_line_that_defines_the_function(tmp_path):
    (tmp_path / "m.py").write_text(
        "def big():  # noqa: C901\n    return 1\n\n\ndef small():\n    return 2\n",
        encoding="utf-8",
    )
    assert waived(str(tmp_path)) == {"m.py": {"big"}}
