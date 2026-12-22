"""
title: Unit — shared runtime checkpoint and fan-out contract
kind: tests
layer: backend
summary: Each engine refuses invalid checkpoint keys before execution and follows the reference fan-out visit and approval semantics; only optional-engine cases skip when its dependency is absent.
"""

from pathlib import Path
from typing import Any, Callable, cast

import pytest
from runtimes import (
    COMPLETED,
    END,
    MODEL_CALL,
    PAUSED,
    READ_ONLY,
    WRITES,
    Checkpointer,
    Edge,
    FileCheckpointer,
    MemoryCheckpointer,
    Pause,
    Plan,
    Runtime,
    Step,
    get_runtime,
    interrupt,
)

pytestmark = pytest.mark.unit


@pytest.fixture(params=["inprocess", "langgraph"])
def engine(request: pytest.FixtureRequest) -> Runtime:
    if request.param == "langgraph":
        pytest.importorskip("langgraph")
    return get_runtime(str(request.param))


@pytest.mark.parametrize("key", ["a b", "../run", "Job", "", "x" * 129])
@pytest.mark.parametrize("fan_out", [False, True])
def test_invalid_checkpoint_key_is_refused_before_any_step(
    engine: Runtime, key: str, tmp_path: Path, *, fan_out: bool
) -> None:
    calls: list[str] = []
    events: list[dict[str, Any]] = []

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append("body")
        return {"spent": True}

    def items(state: dict[str, Any]) -> list[int]:
        calls.append("items")
        return [1]

    plan = Plan(
        "key-validation",
        "spend",
        (Step("spend", MODEL_CALL, body, fan_out=items if fan_out else None),),
        (Edge("spend", END),),
    )
    with pytest.raises(ValueError, match="checkpoint key"):
        engine.run(
            plan,
            execute=True,
            checkpointer=FileCheckpointer(str(tmp_path / "checkpoints")),
            run_key=key,
            identity={"plan": plan.name},
            on_event=events.append,
        )
    assert calls == []
    assert events == []


@pytest.mark.parametrize("visits", [[[3, 1], [4, 2]], [[3], []], [[], [5]]])
def test_fan_out_revisit_replaces_the_previous_results(
    engine: Runtime, visits: list[list[int]]
) -> None:
    events: list[dict[str, Any]] = []

    def advance(state: dict[str, Any]) -> dict[str, Any]:
        visit = state["visit"]
        assert state["map"] == [{"value": item} for item in visits[visit]]
        return {"visit": visit + 1}

    plan = Plan(
        "revisit",
        "map",
        (
            Step(
                "map",
                READ_ONLY,
                lambda state: {"value": state["item"]},
                fan_out=lambda state: visits[state["visit"]],
            ),
            Step("advance", READ_ONLY, advance),
        ),
        (
            Edge("map", "advance"),
            Edge("advance", "map", when=lambda state: state["visit"] < len(visits)),
            Edge("advance", END),
        ),
    )
    result = engine.run(plan, {"visit": 0}, on_event=events.append)
    assert result.status == COMPLETED
    assert result.state["map"] == [{"value": item} for item in visits[-1]]
    assert [entry.step for entry in result.trace] == ["map", "advance"] * len(visits)
    assert [event["step"] for event in events] == [entry.step for entry in result.trace]


@pytest.mark.parametrize("ask_index", [0, 1])
@pytest.mark.parametrize("answer", [True, False, None])
def test_fan_out_approval_pauses_and_restarts_the_step(
    engine: Runtime, ask_index: int, *, answer: bool | None
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "approval-map"}
    events: list[dict[str, Any]] = []
    payload = {"question": "approve?", "index": ask_index}

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if state["index"] == ask_index:
            return {"approved": interrupt(state, payload)}
        return {"item": state["item"]}

    plan = Plan(
        "approval-map",
        "map",
        (Step("map", MODEL_CALL, body, fan_out=lambda state: ["a", "b"]),),
        (Edge("map", END),),
    )
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, on_event=events.append
    )
    assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
        PAUSED,
        payload,
        {},
        (),
    )
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "map"
    assert snapshot["state"] == {}
    assert events == []
    resumed = engine.run(
        plan,
        execute=True,
        checkpointer=cp,
        identity=identity,
        resume=answer,
        on_event=events.append,
    )
    expected: list[dict[str, Any]] = [{"item": "a"}, {"item": "b"}]
    expected[ask_index] = {"approved": answer}
    assert resumed.status == COMPLETED
    assert resumed.state == {"map": expected}
    assert [entry.step for entry in resumed.trace] == ["map"]
    assert [event["step"] for event in events] == ["map"]
    assert cp.load("run") is None


def test_fan_out_resume_answers_only_the_first_interrupt(engine: Runtime) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "multiple-approvals"}
    plan = Plan(
        "multiple-approvals",
        "map",
        (
            Step(
                "map",
                MODEL_CALL,
                lambda state: {"approved": interrupt(state, {"index": state["index"]})},
                fan_out=lambda state: ["a", "b"],
            ),
        ),
        (Edge("map", END),),
    )
    paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    assert (paused.status, paused.interrupt) == (PAUSED, {"index": 0})
    for answer in (True, False):
        paused = engine.run(
            plan, execute=True, checkpointer=cp, identity=identity, resume=answer
        )
        assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
            PAUSED,
            {"index": 1},
            {},
            (),
        )


def test_fan_out_preserves_empty_item_results(engine: Runtime) -> None:
    plan = Plan(
        "empty-results",
        "map",
        (
            Step(
                "map",
                READ_ONLY,
                lambda state: state["item"],
                fan_out=lambda state: [None, {}, {"value": 0}],
            ),
        ),
        (Edge("map", END),),
    )
    assert engine.run(plan).state == {"map": [None, {}, {"value": 0}]}


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize(
    "value", [ValueError("returned value"), cast(Any, Pause)({"q": "value"})]
)
def test_fan_out_collects_returned_exceptions_without_raising(
    engine: Runtime, effect: str, value: Exception
) -> None:
    items = [value, {"later": True}]
    plan = Plan(
        "exception-values",
        "map",
        (
            Step(
                "map", effect, lambda state: state["item"], fan_out=lambda state: items
            ),
        ),
        (Edge("map", END),),
    )
    result = engine.run(plan, execute=True)
    assert result.status == COMPLETED
    assert result.state["map"] == items
    assert result.state["map"][0] is value


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("pause_index", [0, 1])
def test_fan_out_replays_the_first_pause_or_error_in_item_order(
    engine: Runtime, effect: str, pause_index: int
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "ordered-outcomes"}
    error = ValueError("item failed")

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if state["index"] == pause_index:
            return {"approved": interrupt(state, {"index": pause_index})}
        raise error

    plan = Plan(
        "ordered-outcomes",
        "map",
        (Step("map", effect, body, fan_out=lambda state: ["a", "b"]),),
        (Edge("map", END),),
    )
    if pause_index == 0:
        paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
        assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
            PAUSED,
            {"index": 0},
            {},
            (),
        )
        snapshot = cp.load("run")
        assert snapshot is not None
        assert snapshot["cursor"] == "map"
        with pytest.raises(ValueError, match="item failed") as raised:
            engine.run(
                plan, execute=True, checkpointer=cp, identity=identity, resume=True
            )
    else:
        with pytest.raises(ValueError, match="item failed") as raised:
            engine.run(plan, execute=True, checkpointer=cp, identity=identity)
        assert cp.load("run") is None
    assert raised.value is error


@pytest.mark.parametrize("ask_index", [0, 1, 2])
def test_writes_fan_out_stops_body_calls_at_approval_and_replays_only_the_prefix(
    engine: Runtime, ask_index: int
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "write-approval"}
    calls: list[int] = []

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["index"])
        if state["index"] == ask_index:
            return {"approved": interrupt(state, {"index": ask_index})}
        return {"item": state["item"]}

    plan = Plan(
        "write-approval",
        "map",
        (Step("map", WRITES, body, fan_out=lambda state: ["a", "b", "c"]),),
        (Edge("map", END),),
    )
    paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    assert (paused.status, paused.interrupt) == (PAUSED, {"index": ask_index})
    assert calls == list(range(ask_index + 1))
    resumed = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume=True
    )
    assert resumed.status == COMPLETED
    expected: list[dict[str, Any]] = [{"item": "a"}, {"item": "b"}, {"item": "c"}]
    expected[ask_index] = {"approved": True}
    assert resumed.state == {"map": expected}
    assert calls == list(range(ask_index + 1)) + [0, 1, 2]
