"""
title: Integration — no agent or MCP module starts a child outside the bounded runner
kind: tests
layer: backend
summary: Fails any file under agents/ or mcp/ that imports subprocess, so a tool child cannot start without the time and output limits of config/project.json `agents`.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "mcp"))
sys.path.insert(0, str(_ROOT / "tests"))


import source_tree  # noqa: E402

pytestmark = pytest.mark.integration


def _imports_subprocess(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        if any(name.split(".")[0] == "subprocess" for name in names):
            return True
    return False


def agent_and_mcp_files(root):
    """Every Python file under agents/ and mcp/ of the checkout *root*, less the
    trees its config/project.json declares left out."""
    root = Path(root)
    return sorted(
        source_tree.outside_left_out(
            root,
            [
                p
                for top in ("agents", "mcp")
                if (root / top).is_dir()
                for p in (root / top).rglob("*.py")
            ],
        )
    )


def test_no_agent_or_mcp_module_starts_a_child_outside_the_bounded_runner():
    files = agent_and_mcp_files(_ROOT)
    assert files, "no Python file under agents/ or mcp/: the scan judged nothing"
    offenders = [str(p.relative_to(_ROOT)) for p in files if _imports_subprocess(p)]
    assert offenders == [], (
        "these import subprocess; start a tool child through "
        "scripts/resource_limits.py run_tool so agents.tool_timeout_seconds "
        "bounds it: %s" % offenders
    )
