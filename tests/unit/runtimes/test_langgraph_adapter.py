"""
title: Unit — compiled runtime callbacks
kind: tests
layer: backend
summary: Exercises the adapter's real node callbacks without the optional graph runner: pause causes survive, each fan-out visit starts fresh, returned exceptions remain values, and write bodies run in order only through the first pause or error.
"""

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Callable, cast

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from runtimes import (  # noqa: E402
    END,
    MODEL_CALL,
    READ_ONLY,
    WRITES,
    Edge,
    Pause,
    Plan,
    Step,
    get_runtime,
    interrupt,
)
from runtimes.langgraph_adapter import _concat  # noqa: E402

pytestmark = pytest.mark.unit

# No `importorskip("langgraph")` on purpose: the adapter imports LangGraph
# lazily inside `run()`, and the node wrapper exercised here is pure Python.
# This test must therefore hold on a default install too.

_PAYLOAD = {"q": "approve?", "gaps": ["g1"]}


def _fire_pause_node() -> tuple[Exception, dict[str, Any]]:
    """Drive the adapter's node wrapper through a human-in-the-loop pause.

    Returns ``(raised, holder)``. The pause -> internal-signal conversion is the
    one `raise` inside an `except` clause in this adapter, and it is unreachable
    from `Runtime.run` (the signal is always swallowed into a PAUSED RunResult),
    so the wrapper is driven directly — via the *public* runtime object.
    """
    holder: dict[str, Any] = {}
    step = Step(
        name="ask", effect=READ_ONLY, run=lambda state: interrupt(state, _PAYLOAD)
    )
    node = cast(Any, get_runtime("langgraph"))._node(
        None, step, None, "run", None, {"has": False, "value": None}, holder
    )
    with pytest.raises(Exception) as excinfo:  # noqa: PT011 - signal type is private
        node({"bag": {"_execute": True}})
    return excinfo.value, holder


def test_the_pause_signal_keeps_the_pause_as_its_explicit_cause() -> None:
    """`raise ... from p`: the Pause that triggered the abort stays attached.

    Without it the signal escaping (holder never set — the bug path this
    diagnostic exists for) reaches the operator stripped of the step that
    paused, which is exactly what the `exception-chaining` practice forbids.
    """
    raised, _ = _fire_pause_node()
    assert isinstance(raised.__cause__, Pause), (
        "the adapter's pause signal dropped its cause: __cause__=%r "
        "(exception-chaining is a gate-tier practice; use `raise ... from p`)"
        % (raised.__cause__,)
    )
    assert raised.__cause__.payload == _PAYLOAD


def test_the_pause_signal_still_hands_the_pause_to_the_caller() -> None:
    """Non-regression: chaining must not disturb the PAUSED hand-off."""
    _, holder = _fire_pause_node()
    assert holder["paused"] is True
    assert holder["payload"] == _PAYLOAD
    assert holder["cursor"] == "ask"


@pytest.fixture
def fan_nodes(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Capture the adapter's real node callables without the optional graph runner."""
    module = ModuleType("langgraph.types")
    monkeypatch.setattr(
        module, "Send", lambda name, state: (name, state), raising=False
    )
    monkeypatch.setitem(sys.modules, "langgraph.types", module)
    nodes: dict[str, Any] = {}
    builder = SimpleNamespace(
        add_node=lambda name, node: nodes.__setitem__(name, node),
        add_conditional_edges=lambda name, route, *_: nodes.__setitem__("route", route),
        add_edge=lambda *args: None,
    )

    def compile_step(
        step: Step,
        resume_box: dict[str, Any] | None = None,
        holder: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        plan = Plan("fan", step.name, (step,), (Edge(step.name, END),))
        cast(Any, get_runtime("langgraph"))._add_fan_out(
            builder,
            plan,
            step,
            None,
            "run",
            None,
            {"has": False, "value": None} if resume_box is None else resume_box,
            {} if holder is None else holder,
        )
        return nodes

    return compile_step


def test_fan_out_visits_keep_only_their_own_results(fan_nodes: Any) -> None:
    concat = cast(Callable[[Any, Any], list[Any]], _concat)
    step = Step("map", READ_ONLY, lambda state: state["item"], fan_out=lambda state: [])
    nodes = fan_nodes(step)
    state: dict[str, Any] = {"bag": {}, "collect": []}
    for items in ([{"old": True}], [], [None, {}, {"new": True}]):
        dispatch = nodes["map"](state)
        if "collect" in dispatch:
            state["collect"] = concat(state["collect"], dispatch["collect"])
        for index, item in enumerate(items):
            update = nodes["map__worker"]({"bag": {"item": item, "index": index}})
            state["collect"] = concat(state["collect"], update["collect"])
        state["bag"].update(nodes["map__gather"](state)["bag"])
        assert state["bag"]["map"] == items


def test_only_writes_items_share_one_worker(fan_nodes: Any) -> None:
    """A pause can stop later writes only when one worker holds every item."""
    sent = {}
    for effect in (WRITES, MODEL_CALL):
        step = Step("map", effect, lambda state: None, fan_out=lambda state: [7, 8, 9])
        nodes = fan_nodes(step)
        sent[effect] = nodes["route"]({"bag": {"_execute": True}, "collect": []})
    assert [state["items"] for _, state in sent[WRITES]] == [[7, 8, 9]]
    assert [state["bag"]["item"] for _, state in sent[MODEL_CALL]] == [7, 8, 9]


def test_fan_out_worker_has_a_runtime_interrupt_hook(fan_nodes: Any) -> None:
    step = Step(
        "ask",
        READ_ONLY,
        lambda state: {"approved": interrupt(state, _PAYLOAD)},
        fan_out=lambda state: ["item"],
    )
    nodes = fan_nodes(step)
    update = nodes["ask__worker"]({"bag": {"item": "item", "index": 0}})
    paused = update["collect"][0][2].error
    assert isinstance(paused, Pause)
    assert paused.payload == _PAYLOAD


def test_fan_out_gather_pauses_at_the_first_item_without_committing(
    fan_nodes: Any,
) -> None:
    holder: dict[str, Any] = {}
    step = Step(
        "ask",
        READ_ONLY,
        lambda state: interrupt(state, {"index": state["index"]}),
        fan_out=lambda state: [],
    )
    nodes = fan_nodes(step, holder=holder)
    first = nodes["ask__worker"]({"bag": {"index": 0}})["collect"][0][2]
    last = nodes["ask__worker"]({"bag": {"index": 2}})["collect"][0][2]
    with pytest.raises(Exception) as raised:  # noqa: PT011 -- signal type is private
        nodes["ask__gather"](
            {
                "bag": {"kept": True, "_trace": []},
                "collect": [["ask", 2, last], ["ask", 1, {}], ["ask", 0, first]],
            }
        )
    assert raised.value.__cause__ is first.error
    assert holder == {
        "paused": True,
        "payload": {"index": 0},
        "cursor": "ask",
        "state": {"kept": True},
        "trace": [],
    }


def test_fan_out_resume_consumes_one_answer_in_item_order(fan_nodes: Any) -> None:
    step = Step(
        "ask",
        READ_ONLY,
        lambda state: {"approved": interrupt(state, {"index": state["index"]})},
        fan_out=lambda state: ["a", "b"],
    )
    nodes = fan_nodes(step, resume_box={"has": True, "value": False})
    first = nodes["ask__worker"]({"bag": {"item": "a", "index": 0}})
    second = nodes["ask__worker"]({"bag": {"item": "b", "index": 1}})
    assert first["collect"][0][2] == {"approved": False}
    assert isinstance(second["collect"][0][2].error, Pause)
    assert second["collect"][0][2].error.payload == {"index": 1}


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize(
    "value", [ValueError("returned value"), cast(Any, Pause)(_PAYLOAD)]
)
def test_fan_out_keeps_returned_exceptions_as_values(
    fan_nodes: Any, effect: str, value: Exception
) -> None:
    calls: list[int] = []

    def body(state: dict[str, Any]) -> Any:
        calls.append(state["index"])
        return state["item"]

    items = [value, {"later": True}]
    step = Step("map", effect, body, fan_out=lambda state: items)
    holder: dict[str, Any] = {}
    nodes = fan_nodes(step, holder=holder)
    bag = {"_execute": True}
    if effect == WRITES:
        collected = nodes["map__worker"]({"bag": bag, "items": items})["collect"]
    else:
        collected = [
            nodes["map__worker"]({"bag": {**bag, "index": index, "item": item}})[
                "collect"
            ][0]
            for index, item in enumerate(items)
        ]
    result = nodes["map__gather"]({"bag": bag, "collect": collected})
    assert result["bag"]["map"] == items
    assert result["bag"]["map"][0] is value
    assert calls == [0, 1]
    assert holder == {}


@pytest.mark.parametrize(
    ("outcome", "stop_index"),
    [
        ("complete", 2),
        *[(kind, index) for kind in ("pause", "error") for index in range(3)],
    ],
)
def test_writes_worker_runs_items_in_order_and_stops_at_the_first_failure(
    fan_nodes: Any, outcome: str, stop_index: int
) -> None:
    items = ["c", "a", "b"]
    calls: list[tuple[int, str]] = []
    error = ValueError("item failed")
    holder: dict[str, Any] = {}

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append((state["index"], state["item"]))
        if state["index"] == stop_index:
            if outcome == "pause":
                interrupt(state, _PAYLOAD)
            if outcome == "error":
                raise error
        return {"item": state["item"]}

    nodes = fan_nodes(
        Step("map", WRITES, body, fan_out=lambda state: items), holder=holder
    )
    state: dict[str, Any] = {
        "bag": {"_execute": True, "kept": True},
        "items": items,
    }
    state.update(nodes["map__worker"](state))
    assert calls == list(enumerate(items))[: stop_index + 1]
    assert [row[1] for row in state["collect"]] == list(range(stop_index + 1))
    if outcome == "complete":
        result = nodes["map__gather"](state)
        assert result["bag"]["map"] == [{"item": item} for item in items]
        assert holder == {}
    elif outcome == "error":
        with pytest.raises(ValueError, match="item failed") as raised:
            nodes["map__gather"](state)
        assert raised.value is error
        assert holder == {}
    else:
        with pytest.raises(Exception) as paused:  # noqa: PT011 -- signal type is private
            nodes["map__gather"](state)
        assert isinstance(paused.value.__cause__, Pause)
        assert holder == {
            "paused": True,
            "payload": _PAYLOAD,
            "cursor": "map",
            "state": {"kept": True},
            "trace": [],
        }
