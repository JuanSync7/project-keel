"""
title: Unit — an agent's run is capped by the checkout it works on
kind: tests
layer: n/a
summary: Tests that an agent working on another checkout is held to that checkout's `runtimes.max_steps`, on both engines, and calls its model under that checkout's model limits.
@covers agents/tree_runtime.py

A checkout with no manifest takes this one's limit, and a refused manifest raises. The
wiki navigator refuses an unreadable manifest through its retrieval child, which names
the checkout.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from agents import gated_edits  # noqa: E402
from agents.doc_reviewer import review  # noqa: E402
from agents.index_enforcer import enforce  # noqa: E402
from agents.practice_refactor import refactor  # noqa: E402
from agents.tree_runtime import runtime_for  # noqa: E402
from agents.wiki_navigator import answer  # noqa: E402
from runtimes import READ_ONLY, Edge, Plan, Step, get_runtime  # noqa: E402
from scripts import config_loader  # noqa: E402

pytestmark = pytest.mark.unit

_CAPPED = "exceeded 1 steps"


def _checkout(tmp_path, text='{"runtimes": {"max_steps": 1}}'):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(text, encoding="utf-8")
    return str(tmp_path)


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
def test_the_cap_is_the_given_checkouts(tmp_path, engine):
    assert runtime_for(engine, _checkout(tmp_path)).max_steps == 1


def test_a_checkout_with_no_manifest_takes_this_ones_cap(tmp_path):
    assert runtime_for(None, str(tmp_path)).max_steps == get_runtime().max_steps


@pytest.mark.parametrize("text", ["{", '{"runtimes": {"max_steps": 0}}'])
def test_a_refused_manifest_raises_and_is_not_replaced_by_this_ones(tmp_path, text):
    with pytest.raises(config_loader.ConfigError):
        runtime_for(None, _checkout(tmp_path, text))


def test_the_wiki_navigator_runs_under_its_roots_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "agents.wiki_navigator._brain._run", lambda *a, **k: (0, "[]", "")
    )
    with pytest.raises(RuntimeError, match=_CAPPED):
        answer("alpha", root=_checkout(tmp_path))


def test_the_wiki_navigator_leaves_an_unreadable_manifest_to_its_retrieval(tmp_path):
    root = _checkout(tmp_path, "{")
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / "corpus.json").write_text('{"nodes": {}}', encoding="utf-8")
    with pytest.raises(RuntimeError) as refused:
        answer("alpha", root=root)
    assert tmp_path.name in str(refused.value)
    assert "cannot be read as JSON" in str(refused.value)


def test_the_index_enforcer_runs_under_its_roots_cap(tmp_path, monkeypatch):
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(json.dumps({"nodes": []}), encoding="utf-8")
    monkeypatch.setattr(
        "agents.index_enforcer._brain._run", lambda args, root: (0, "[]", "")
    )
    with pytest.raises(RuntimeError, match=_CAPPED):
        enforce(root=_checkout(tmp_path))


def test_the_gated_loop_runs_under_its_roots_cap(tmp_path):
    plan = gated_edits.loop_plan(
        "a_loop",
        (Step("review", READ_ONLY, lambda state: {"chunks": []}),),
        baseline=lambda state: {"baseline_green": True},
        propose=lambda state: pytest.fail("nothing to propose"),
        apply=lambda state: pytest.fail("nothing to apply"),
    )
    with pytest.raises(RuntimeError, match=_CAPPED):
        gated_edits.run_loop(
            plan,
            {"root": _checkout(tmp_path), "execute": False, "model": None},
            identity={},
            runtime=None,
            checkpointer=None,
            run_key="job",
            max_model_calls=None,
            check_saved=lambda saved, where: None,
        )


@pytest.mark.parametrize(
    "agent, call, args",
    [
        ("doc_reviewer", review, ()),
        ("index_enforcer", enforce, ()),
        ("practice_refactor", refactor, ("test-practice",)),
        ("wiki_navigator", answer, ("question",)),
    ],
)
def test_requested_checkout_supplies_model_limits(
    tmp_path, monkeypatch, agent, call, args
):
    from models import ModelBackend, limits, registry
    from runtimes import END

    seen = []

    class CapProbe(ModelBackend):
        name = "cap-probe"

        def __init__(self):
            seen.append(limits.max_reply_bytes())

        def run(self, prompt, **opts):
            seen.append(limits.max_reply_bytes())
            return "reply"

    monkeypatch.setitem(registry._REGISTRY, "cap-probe", CapProbe)

    def plan(meter, *_rest):
        def ask(state):
            meter.backend().inner.run("prompt")
            return {}

        return Plan(
            name="model-limit",
            entry="ask",
            steps=(Step("ask", READ_ONLY, ask),),
            edges=(Edge("ask", END),),
        )

    monkeypatch.setattr("agents." + agent + "._brain._plan", plan)
    for folder, cap in (("first", 13), ("second", 29)):
        root = tmp_path / folder
        (root / "config").mkdir(parents=True)
        (root / "config/practices.json").write_text('{"practices": []}')
        (root / "config/project.json").write_text(
            json.dumps({"models": {"max_reply_bytes": cap}})
        )
        seen.clear()
        call(*args, root=str(root), model="cap-probe")
        assert seen == [cap, cap]
