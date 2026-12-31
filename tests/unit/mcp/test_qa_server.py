"""title: Checkout roots and model limits of the Q&A MCP server
kind: test
layer: unit
summary: A blank checkout root is refused before the server reads a cap or a limit, and an omitted one is this checkout. The session-counted backend reads its limits from the corpus checkout, or the explicit limits_root, and still refuses questions past the session budget.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "mcp"))

import qa_server  # noqa: E402
from models import ModelBackend, limits, registry  # noqa: E402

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


@pytest.mark.parametrize("explicit_limits", [False, True])
def test_counted_model_uses_the_answers_limits_root(
    tmp_path, monkeypatch, explicit_limits
):
    observed = []

    class Probe(ModelBackend):
        name = "limits-probe"

        def __init__(self):
            observed.append(
                (limits.timeout_seconds(self.name), limits.max_reply_bytes())
            )

        def run(self, prompt, **opts):
            observed.append(
                (limits.timeout_seconds(self.name), limits.max_reply_bytes())
            )
            return "A cited answer."

    monkeypatch.setitem(registry._REGISTRY, Probe.name, Probe)
    monkeypatch.setattr(
        "agents.wiki_navigator._brain._run",
        lambda *a, **k: (
            0,
            json.dumps(
                [{"node_id": "guide", "path": "guide.md", "visibility": "public"}]
            ),
            "",
        ),
    )
    for folder, timeout, cap in (("first", 7, 13), ("second", 11, 29)):
        root = tmp_path / folder
        (root / "config").mkdir(parents=True)
        (root / "config/project.json").write_text(
            json.dumps(
                {
                    "models": {
                        "timeout_seconds": {Probe.name: timeout},
                        "max_reply_bytes": cap,
                    }
                }
            ),
            encoding="utf-8",
        )
        (root / "wiki").mkdir()
        (root / "wiki/corpus.json").write_text("{}", encoding="utf-8")
    selected = tmp_path / "second" if explicit_limits else None
    server = qa_server.build_qa_server(
        model=Probe.name,
        corpus=str(tmp_path / "first/wiki/corpus.json"),
        limits_root=str(selected) if selected else None,
        max_model_calls=1,
        max_session_model_calls=1,
    )
    result = server.call_tool("wiki_answer", {"question": "What is documented?"})
    assert result["isError"] is False, result
    expected = (11, 29) if explicit_limits else (7, 13)
    assert observed == [expected, expected]
    assert result["structuredContent"]["citations"][0]["node_id"] == "guide"
    refused = server.call_tool("wiki_answer", {"question": "Another question?"})
    assert refused["isError"] is True
    assert "agents.max_session_model_calls" in refused["content"][0]["text"]
    assert observed == [expected, expected]
