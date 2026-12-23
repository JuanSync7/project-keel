"""
title: Unit — action server argument types
kind: tests
layer: backend
summary: Rejects wrong argument types before any doer call; only boolean true requests a write, and false or an omitted execute stays a dry run. A spy replaces the doer in every case.
"""

import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "mcp"))

import action_server  # noqa: E402
from protocol import handle_message  # noqa: E402
from scripts.jobs import rebuild_index as index_job  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture()
def action(monkeypatch):
    doer = Mock(return_value=(0, "index preview", ""))
    monkeypatch.setattr(action_server, "_run_doer", doer)
    return action_server.build_action_server(), doer


@pytest.mark.parametrize("execute", ["false", "true", 1, 0, None, [], {}])
def test_execute_refuses_non_booleans_before_any_doer_call(action, execute):
    server, doer = action
    response = handle_message(
        server,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "rebuild_index", "arguments": {"execute": execute}},
        },
    )

    doer.assert_not_called()
    assert response["error"]["code"] == -32602
    assert "execute" in response["error"]["message"]
    assert "boolean" in response["error"]["message"]


@pytest.mark.parametrize("out", [True, False, 1, 0, None, [], {}])
def test_out_refuses_non_strings_before_any_doer_call(action, out):
    server, doer = action
    response = handle_message(
        server,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "rebuild_index",
                "arguments": {"out": out, "execute": True},
            },
        },
    )

    doer.assert_not_called()
    assert response["error"]["code"] == -32602
    assert "out" in response["error"]["message"]
    assert "string" in response["error"]["message"]


@pytest.mark.parametrize("arguments", [{}, {"execute": False}])
def test_false_or_missing_execute_only_previews(action, arguments):
    server, doer = action
    result = server.call_tool("rebuild_index", arguments)

    assert result["isError"] is False
    assert result["structuredContent"]["executed"] is False
    doer.assert_called_once_with(
        str(_ROOT), ["--out", "-", "--link-base", str(_ROOT / "wiki")], None
    )


def test_true_execute_requests_the_write_after_the_preview(action):
    server, doer = action
    result = server.call_tool("rebuild_index", {"out": "index.md", "execute": True})

    assert result["isError"] is False
    assert result["structuredContent"]["executed"] is True
    assert doer.call_args_list == [
        ((str(_ROOT), ["--out", "-", "--link-base", str(_ROOT)], None), {}),
        ((str(_ROOT), ["--out", str(_ROOT / "index.md")], None), {}),
    ]


def test_relative_root_is_bound_to_callers_directory(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(tmp_path)
    doer = Mock(return_value=(0, "index preview", ""))
    monkeypatch.setattr(action_server, "_run_doer", doer)
    server = action_server.build_action_server(root="project", limits_root="limits")
    # A library caller can change directory after constructing the server.
    monkeypatch.chdir(root)
    result = server.call_tool("rebuild_index", {"execute": True})
    assert result["isError"] is False
    assert doer.call_args_list == [
        (
            (
                str(root),
                ["--out", "-", "--link-base", str(root / "wiki")],
                str(tmp_path / "limits"),
            ),
            {},
        ),
        (
            (
                str(root),
                ["--out", str(root / "wiki/INDEX.md")],
                str(tmp_path / "limits"),
            ),
            {},
        ),
    ]


@pytest.mark.parametrize("out", ["wiki/INDEX.md", "wiki/generated/INDEX.md"])
def test_preview_and_byte_count_match_executed_index(tmp_path, monkeypatch, out):
    (tmp_path / "README.md").write_text("---\ntitle: Café\n---\n", encoding="utf-8")

    def run_doer(root, args, limits_root):
        stdout = StringIO()
        with redirect_stdout(stdout):
            rc = index_job.main(["--root", root] + args)
        return rc, stdout.getvalue(), ""

    monkeypatch.setattr(action_server, "_run_doer", run_doer)
    server = action_server.build_action_server(root=str(tmp_path))
    dry_run = server.call_tool("rebuild_index", {"out": out})
    assert dry_run["isError"] is False
    preview = dry_run["structuredContent"]
    assert not (tmp_path / out).exists()
    executed = server.call_tool("rebuild_index", {"out": out, "execute": True})
    assert executed["isError"] is False
    content = (tmp_path / out).read_bytes()
    assert preview["preview"] == content.decode("utf-8")[:200]
    assert preview["bytes"] == executed["structuredContent"]["bytes"] == len(content)
