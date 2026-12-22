"""
title: Unit — action server argument types
kind: tests
layer: backend
summary: Rejects wrong argument types before any doer call; only boolean true requests a write, and false or an omitted execute stays a dry run. A spy replaces the doer in every case.
"""

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "mcp"))

import action_server  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture()
def action(monkeypatch):
    doer = Mock(return_value=(0, "index preview", ""))
    monkeypatch.setattr(action_server, "_run_doer", doer)
    return action_server.build_action_server(), doer


@pytest.mark.parametrize("execute", ["false", "true", 1, 0, None, [], {}])
def test_execute_refuses_non_booleans_before_any_doer_call(action, execute):
    server, doer = action
    result = server.call_tool("rebuild_index", {"execute": execute})

    doer.assert_not_called()
    assert result["isError"] is True
    assert "execute" in result["content"][0]["text"]
    assert "boolean" in result["content"][0]["text"]


@pytest.mark.parametrize("out", [True, False, 1, 0, None, [], {}])
def test_out_refuses_non_strings_before_any_doer_call(action, out):
    server, doer = action
    result = server.call_tool("rebuild_index", {"out": out, "execute": True})

    doer.assert_not_called()
    assert result["isError"] is True
    assert "out" in result["content"][0]["text"]
    assert "string" in result["content"][0]["text"]


@pytest.mark.parametrize("arguments", [{}, {"execute": False}])
def test_false_or_missing_execute_only_previews(action, arguments):
    server, doer = action
    result = server.call_tool("rebuild_index", arguments)

    assert result["isError"] is False
    assert result["structuredContent"]["executed"] is False
    doer.assert_called_once_with(str(_ROOT), ["--out", "-"], None)


def test_true_execute_requests_the_write_after_the_preview(action):
    server, doer = action
    result = server.call_tool("rebuild_index", {"out": "index.md", "execute": True})

    assert result["isError"] is False
    assert result["structuredContent"]["executed"] is True
    assert doer.call_args_list == [
        ((str(_ROOT), ["--out", "-"], None), {}),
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
        ((str(root), ["--out", "-"], str(tmp_path / "limits")), {}),
        (
            (
                str(root),
                ["--out", str(root / "wiki/INDEX.md")],
                str(tmp_path / "limits"),
            ),
            {},
        ),
    ]
