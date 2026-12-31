"""
title: Integration — the child-environment refusal gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate test_child_env_exit_gate.py can fail: an entry block that can reach an environment builder unprotected is reported. The gate itself, test_child_env_exit_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))


from test_child_env_exit_gate import (  # noqa: E402
    _TOOL,
    refusal_findings,
)

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("body", "escapes"),
    [
        ("return child()", True),
        (
            "try:\n        return child()\n    except ChildEnvError:\n        return 14",
            False,
        ),
        (
            "try:\n        pass\n    except ChildEnvError:\n        return 14\n    return child()",
            True,
        ),
        (
            "try:\n        return child()\n    except ChildEnvError:\n        raise",
            True,
        ),
        (
            "try:\n        return child()\n    except ChildEnvError as exc:\n        raise exc",
            True,
        ),
        (
            "try:\n        return child()\n    except ChildEnvError:\n        raise\n"
            "    except Exception:\n        return 14",
            True,
        ),
        (
            "try:\n        return child()\n    except Exception:\n        return 14\n"
            "    except BaseException:\n        raise",
            False,
        ),
        (
            "try:\n        return child()\n    except BaseException:\n        raise\n"
            "    except Exception:\n        return 14",
            True,
        ),
    ],
)
def test_gate_follows_a_new_entry_through_a_library(
    tmp_path, monkeypatch, body, escapes
):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    sources = {
        "scripts/child_env.py": "def build_child_env(): pass\nclass ChildEnvError(Exception): pass\n",
        "scripts/library.py": "from child_env import build_child_env as env\ndef child(): return env()\n",
        "scripts/future.py": (
            "from library import child\nfrom child_env import ChildEnvError\n"
            "def main():\n    "
            + body
            + "\nif __name__ == '__main__':\n    finish(main())\n"
        ),
    }
    for path, text in sources.items():
        (tmp_path / path).write_text(text, encoding="utf-8")
    monkeypatch.setattr(st, "python_files", lambda root: list(sources))
    monkeypatch.setattr(
        st, "import_layers", lambda root: {"search_roots": ["scripts/"]}
    )
    findings = refusal_findings(tmp_path)
    assert bool(findings) is escapes
    if findings:
        assert "scripts/future.py:" in findings[0]


_ENTRY = "if __name__ == '__main__':\n    finish(main())\n"


_COPY = "src/product/runner/"


@pytest.mark.parametrize(
    ("sources", "entry"),
    [
        (
            {
                "mcp/server.py": "from child_env import build_child_env\n"
                "def main(): return build_child_env()\n" + _ENTRY
            },
            "mcp/server.py",
        ),
        (
            {
                "models/adapter.py": "from child_env import build_child_env\n"
                "def child(): return build_child_env()\n",
                "scripts/job.py": "from models.adapter import child\n"
                "def main(): return child()\n" + _ENTRY,
            },
            "scripts/job.py",
        ),
        (
            {
                _COPY + "scripts/child_env.py": "def build_child_env(): pass\n",
                _COPY + "__init__.py": "from .scripts.child_env import "
                "build_child_env as env\n",
                "src/product/cli.py": "from product.runner import env\n"
                "def main(): return env()\n" + _ENTRY,
            },
            "src/product/cli.py",
        ),
        (
            {
                "ops/run.py": "helper = load_by_path()\n"
                "def main(): return helper.build_child_env()\n" + _ENTRY
            },
            "ops/run.py",
        ),
        (
            {
                "api/run.py": "def main():\n"
                "    from child_env import build_child_env as env\n"
                "    return env()\n" + _ENTRY
            },
            "api/run.py",
        ),
        (
            {
                "demo/run.py": "from child_env import build_child_env\n"
                "if __name__ == '__main__':\n    build_child_env()\n"
            },
            "demo/run.py",
        ),
        (
            {
                "scripts/library.py": "from child_env import build_child_env\n"
                "def child(): return build_child_env()\n",
                "scripts/job.py": "import scripts.library\n"
                "def main(): return scripts.library.child()\n" + _ENTRY,
            },
            "scripts/job.py",
        ),
        (
            {
                "models/adapter.py": "from child_env import build_child_env\n"
                "def child(): return build_child_env()\n",
                "scripts/job.py": "def main():\n    import models.adapter\n"
                "    return models.adapter.child()\n" + _ENTRY,
            },
            "scripts/job.py",
        ),
        (
            {
                "models/other.py": "from child_env import build_child_env\n"
                "def child(): return build_child_env()\n",
                "models/adapter.py": "def other(): pass\n",
                "scripts/job.py": "import models.other\n"
                "def main():\n    import models.adapter\n"
                "    return models.other.child()\n" + _ENTRY,
            },
            "scripts/job.py",
        ),
    ],
    ids=[
        "mcp-root",
        "library-root",
        "packaged",
        "by-path",
        "local-import",
        "no-main",
        "dotted-import",
        "dotted-local-import",
        "local-sibling-of-a-module-import",
    ],
)
def test_gate_judges_every_form_of_entry(tmp_path, monkeypatch, sources, entry):
    sources = {
        "scripts/child_env.py": "def build_child_env(): pass\n",
        **sources,
    }
    for path, text in sources.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    monkeypatch.setattr(st, "python_files", lambda root: list(sources))
    monkeypatch.setattr(
        st, "import_layers", lambda root: {"search_roots": ["", "scripts/", "src/"]}
    )
    findings = refusal_findings(tmp_path)
    assert len(findings) == 1 and findings[0].startswith(entry + ":"), findings


def test_a_local_import_taints_no_other_function(tmp_path, monkeypatch):
    sources = {
        "scripts/child_env.py": "def build_child_env(): pass\n",
        "api/run.py": "def other():\n"
        "    from child_env import build_child_env as env\n"
        "def main(env=None): return env\n" + _ENTRY,
    }
    for path, text in sources.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    monkeypatch.setattr(st, "python_files", lambda root: list(sources))
    monkeypatch.setattr(
        st, "import_layers", lambda root: {"search_roots": ["scripts/"]}
    )
    assert refusal_findings(tmp_path) == []


_SERVED = (
    "from protocol import Tool\nfrom child_env import build_child_env\n"
    "def build():\n    def handle(args): return build_child_env()\n"
    "    %s\n"
    "def main(): return %s\n" + _ENTRY
)


@pytest.mark.parametrize(
    ("use", "main", "escapes"),
    [
        ("return Tool(handler=handle)", "build()", False),
        ("handle({})\n    return Tool(handler=handle)", "build()", True),
        ("return handle", "build()", True),
        ("return Other(handler=handle)", "build()", True),
        ("return Tool(handler=handle)", "build().handler({})", True),
    ],
)
def test_gate_knows_the_tool_server_boundary(tmp_path, monkeypatch, use, main, escapes):
    sources = {
        "scripts/child_env.py": "def build_child_env(): pass\n",
        "mcp/protocol.py": "class Tool: pass\n",
        "mcp/server.py": _SERVED % (use, main),
    }
    for path, text in sources.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    monkeypatch.setattr(st, "python_files", lambda root: list(sources))
    monkeypatch.setattr(
        st, "import_layers", lambda root: {"search_roots": ["scripts/", "mcp/"]}
    )
    assert bool(refusal_findings(tmp_path)) is escapes


@pytest.mark.parametrize(
    ("reader", "escapes"),
    [
        ("def run(cfg): return cfg.handler.level\n", False),
        ("from protocol import Tool\ndef run(tool): return tool.handler({})\n", True),
        ("from server import build\ndef run(): return build().handler({})\n", True),
        ("def run():\n import server\n return server.build().handler({})\n", True),
    ],
    ids=["unrelated", "tool-class", "through-a-server", "imported-in-a-function"],
)
def test_only_a_file_that_can_hold_a_tool_ends_its_containment(
    tmp_path, monkeypatch, reader, escapes
):
    sources = {
        "scripts/child_env.py": "def build_child_env(): pass\n",
        "mcp/protocol.py": "class Tool: pass\n",
        "mcp/server.py": _SERVED % ("return Tool(handler=handle)", "build()"),
        "mcp/reader.py": reader,
    }
    for path, text in sources.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    monkeypatch.setattr(st, "python_files", lambda root: list(sources))
    monkeypatch.setattr(
        st, "import_layers", lambda root: {"search_roots": ["scripts/", "mcp/"]}
    )
    assert bool(refusal_findings(tmp_path)) is escapes


def test_the_tool_server_turns_a_handler_refusal_into_a_result(monkeypatch):
    if not (_ROOT / _TOOL[0]).is_file():
        pytest.skip("this project has no MCP transport")
    monkeypatch.syspath_prepend(str(_ROOT / "mcp"))
    import protocol
    from child_env import ChildEnvError

    def refuse(args):
        raise ChildEnvError("refused")

    tool = protocol.Tool("t", "d", {"type": "object"}, refuse)
    assert protocol.ToolServer("s", (tool,)).call_tool("t", {})["isError"]
