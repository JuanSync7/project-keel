"""
title: Unit — agent runtime checkout limits
kind: tests
layer: backend
summary: Every planning agent builds and calls its model under the requested checkout's model limits.
"""

import json

import pytest
from agents.doc_reviewer import review
from agents.index_enforcer import enforce
from agents.practice_refactor import refactor
from agents.wiki_navigator import answer
from runtimes import READ_ONLY, Edge, Plan, Step

pytestmark = pytest.mark.unit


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
