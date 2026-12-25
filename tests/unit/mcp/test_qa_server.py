"""title: Checkout roots of the Q&A MCP server
kind: test
layer: unit
summary: A blank checkout root is refused before the server reads a cap or a limit, and an omitted one is this checkout.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "mcp"))

import qa_server  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("root", ["", " ", "\t\n"])
@pytest.mark.parametrize("kind", ["cap", "session_cap"])
def test_blank_root_is_refused_before_reading_caps(monkeypatch, root, kind):
    from scripts.corpus_level import NotACheckout

    reader = Mock(return_value=7)
    monkeypatch.setattr(qa_server, "approved_" + kind, reader)
    with pytest.raises(NotACheckout, match="root named is empty"):
        getattr(qa_server, "configured_" + kind)(root)
    reader.assert_not_called()


@pytest.mark.parametrize("root", ["", " ", "\t\n"])
def test_main_refuses_blank_root_before_reading_settings(monkeypatch, capsys, root):
    limits = Mock()
    serve = Mock()
    monkeypatch.setattr(qa_server, "tool_limits", limits)
    monkeypatch.setattr(qa_server, "run_stdio_server", serve)
    monkeypatch.setattr(qa_server, "configured_cap", lambda root: 0)
    monkeypatch.setattr(qa_server, "configured_session_cap", lambda root: 0)
    assert qa_server.main(root) is qa_server.ExitCode.USAGE
    assert "root named is empty" in capsys.readouterr().err
    limits.assert_not_called()
    serve.assert_not_called()


@pytest.mark.parametrize("root", ["", "   "])
def test_blank_limits_root_is_refused_before_server_construction(monkeypatch, root):
    from scripts.corpus_level import NotACheckout

    server = Mock(side_effect=AssertionError("server reached"))
    monkeypatch.setattr(qa_server, "ToolServer", server)
    with pytest.raises(NotACheckout, match="root named is empty"):
        qa_server.build_qa_server(limits_root=root)
    server.assert_not_called()


@pytest.mark.parametrize("root", [None, ".", " project "])
@pytest.mark.parametrize("kind", ["cap", "session_cap"])
def test_cap_root_defaults_only_for_none(tmp_path, monkeypatch, root, kind):
    monkeypatch.chdir(tmp_path)
    reader = Mock(return_value=7)
    monkeypatch.setattr(qa_server, "approved_" + kind, reader)
    assert getattr(qa_server, "configured_" + kind)(root) == 7
    expected = _ROOT if root is None else tmp_path / root
    reader.assert_called_once_with(str(expected))
