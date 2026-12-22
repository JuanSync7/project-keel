"""
title: Unit — shared runtime checkpoint and fan-out contract
kind: tests
layer: backend
summary: Each engine refuses invalid checkpoint keys before execution and follows the reference fan-out visit and approval semantics; only optional-engine cases skip when its dependency is absent.
"""

from collections.abc import Iterator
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


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("answer", [True, False, None])
def test_fan_out_items_pause_and_resume_before_running_every_item(
    engine: Runtime, effect: str, *, answer: bool | None
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "select-items"}
    payload = {"question": "select these items?"}
    selections: list[bool | None] = []
    calls: list[int] = []
    events: list[dict[str, Any]] = []

    def items(state: dict[str, Any]) -> list[str]:
        selections.append(interrupt(state, payload))
        return cast(list[str], state["items"])

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["index"])
        return {"item": state["item"]}

    plan = Plan(
        "select-items",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: {"items": ["c", "a", "b"]}),
            Step("map", effect, body, fan_out=items),
        ),
        (Edge("seed", "map"), Edge("map", END)),
    )
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, on_event=events.append
    )
    assert (paused.status, paused.interrupt, paused.state) == (
        PAUSED,
        payload,
        {"items": ["c", "a", "b"]},
    )
    assert [entry.step for entry in paused.trace] == ["seed"]
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "map"
    assert snapshot["state"] == paused.state
    assert snapshot["trace"] == [["seed", READ_ONLY, True, ""]]
    assert calls == selections == []
    assert [event["step"] for event in events] == ["seed"]

    resumed = engine.run(
        plan,
        execute=True,
        checkpointer=cp,
        identity=identity,
        resume=answer,
        on_event=events.append,
    )
    assert resumed.status == COMPLETED
    assert resumed.state == {
        "items": ["c", "a", "b"],
        "map": [{"item": item} for item in ["c", "a", "b"]],
    }
    assert selections == [answer]
    assert sorted(calls) == [0, 1, 2]
    if effect == WRITES:
        assert calls == [0, 1, 2]
    assert [entry.step for entry in resumed.trace] == ["seed", "map"]
    assert [event["step"] for event in events] == ["seed", "map"]
    assert cp.load("run") is None


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("second_pause", ["items", "body"])
def test_fan_out_items_resume_can_pause_again(
    engine: Runtime, effect: str, second_pause: str
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "select-and-approve"}
    answers: list[Any] = []
    calls: list[int] = []
    events: list[dict[str, Any]] = []

    def items(state: dict[str, Any]) -> list[str]:
        answers.append(interrupt(state, {"where": "selection"}))
        if second_pause == "items":
            interrupt(state, {"where": second_pause})
        return ["a", "b", "c"]

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["index"])
        if state["index"] == 1:
            interrupt(state, {"where": "body"})
        return {"item": state["item"]}

    plan = Plan(
        "select-and-approve",
        "map",
        (Step("map", effect, body, fan_out=items),),
        (Edge("map", END),),
    )
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, on_event=events.append
    )
    assert (paused.status, paused.interrupt) == (PAUSED, {"where": "selection"})
    assert calls == []
    for answer in (True, None):
        paused = engine.run(
            plan,
            execute=True,
            checkpointer=cp,
            identity=identity,
            resume=answer,
            on_event=events.append,
        )
        assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
            PAUSED,
            {"where": second_pause},
            {},
            (),
        )
        snapshot = cp.load("run")
        assert snapshot is not None
        assert (snapshot["cursor"], snapshot["state"], snapshot["trace"]) == (
            "map",
            {},
            [],
        )
    assert answers == [True, None]
    assert events == []
    if second_pause == "items":
        assert calls == []
    elif effect == WRITES:
        assert calls == [0, 1, 0, 1]


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
def test_fan_out_items_interrupt_obeys_the_dry_run_guard(
    engine: Runtime, effect: str
) -> None:
    calls: list[str] = []

    def items(state: dict[str, Any]) -> list[str]:
        calls.append("items")
        interrupt(state, {"question": "select?"})
        return ["a"]

    def body(state: dict[str, Any]) -> None:
        calls.append("body")

    plan = Plan(
        "dry-selection",
        "map",
        (Step("map", effect, body, fan_out=items),),
        (Edge("map", END),),
    )
    result = engine.run(plan)
    assert result.state == {}
    if effect == READ_ONLY:
        assert (result.status, result.interrupt, result.trace, calls) == (
            PAUSED,
            {"question": "select?"},
            (),
            ["items"],
        )
    else:
        assert result.status == COMPLETED
        assert calls == []
        assert [
            (entry.step, entry.ran, entry.skipped_reason) for entry in result.trace
        ] == [("map", False, "dry-run")]


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("outcome", ["complete", "pause", "error"])
def test_fan_out_items_state_writes_survive_selection(
    engine: Runtime, effect: str, outcome: str
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "preparation"}
    calls: list[int] = []
    preparations: list[Any] = []
    error = ValueError("selection failed")

    def items(state: dict[str, Any]) -> list[int]:
        preparations.append(state.get("prep"))
        state["prep"] = 10
        if outcome == "error":
            raise error
        if outcome == "pause":
            interrupt(state, {"prep": state["prep"]})
        return [1, 2]

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["item"])
        return {"value": state["prep"] + state["item"]}

    plan = Plan(
        "preparation",
        "map",
        (Step("map", effect, body, fan_out=items),),
        (Edge("map", END),),
    )
    if outcome == "error":
        with pytest.raises(ValueError, match="selection failed") as raised:
            engine.run(plan, execute=True, checkpointer=cp, identity=identity)
        assert raised.value is error
        assert calls == []
        assert cp.load("run") is None
        return

    result = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    if outcome == "pause":
        assert (result.status, result.interrupt, result.state, result.trace) == (
            PAUSED,
            {"prep": 10},
            {"prep": 10},
            (),
        )
        snapshot = cp.load("run")
        assert snapshot is not None
        assert (snapshot["cursor"], snapshot["state"], snapshot["trace"]) == (
            "map",
            {"prep": 10},
            [],
        )
        assert calls == []
        result = engine.run(
            plan, execute=True, checkpointer=cp, identity=identity, resume=True
        )
        assert preparations == [None, 10]
    assert result.status == COMPLETED
    assert result.state == {"prep": 10, "map": [{"value": 11}, {"value": 12}]}
    assert sorted(calls) == [1, 2]
    assert cp.load("run") is None


def test_writes_fan_out_materializes_items_before_any_body(engine: Runtime) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "late-selection"}
    calls: list[int] = []
    answers: list[Any] = []

    def items(state: dict[str, Any]) -> Iterator[int]:
        yield 1
        yield 2
        answers.append(interrupt(state, {"question": "select?"}))

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["item"])
        return {"item": state["item"]}

    plan = Plan(
        "late-selection",
        "map",
        (Step("map", WRITES, body, fan_out=items),),
        (Edge("map", END),),
    )
    paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
        PAUSED,
        {"question": "select?"},
        {},
        (),
    )
    assert calls == []
    resumed = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume=False
    )
    assert resumed.status == COMPLETED
    assert resumed.state == {"map": [{"item": 1}, {"item": 2}]}
    assert calls == [1, 2]
    assert answers == [False]
    assert cp.load("run") is None


def test_fan_out_cycle_asks_again_after_a_paused_selection(engine: Runtime) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "select-each-visit"}
    questions: list[int] = []
    answers: list[Any] = []
    calls: list[tuple[int, int]] = []

    def items(state: dict[str, Any]) -> list[int]:
        questions.append(state["visit"])
        answers.append(interrupt(state, {"visit": state["visit"]}))
        return [1, 2]

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append((state["visit"], state["item"]))
        return {"item": state["item"]}

    plan = Plan(
        "select-each-visit",
        "map",
        (
            Step("map", WRITES, body, fan_out=items),
            Step("advance", READ_ONLY, lambda state: {"visit": state["visit"] + 1}),
        ),
        (
            Edge("map", "advance"),
            Edge("advance", "map", when=lambda state: state["visit"] < 2),
            Edge("advance", END),
        ),
    )
    paused = engine.run(
        plan, {"visit": 0}, execute=True, checkpointer=cp, identity=identity
    )
    assert (paused.status, paused.interrupt) == (PAUSED, {"visit": 0})
    assert calls == []
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume="first"
    )
    assert (paused.status, paused.interrupt, paused.state) == (
        PAUSED,
        {"visit": 1},
        {"visit": 1, "map": [{"item": 1}, {"item": 2}]},
    )
    assert [entry.step for entry in paused.trace] == ["map", "advance"]
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "map"
    assert snapshot["state"] == paused.state
    assert calls == [(0, 1), (0, 2)]
    assert answers == ["first"]
    completed = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume="second"
    )
    assert completed.status == COMPLETED
    assert completed.state == {"visit": 2, "map": [{"item": 1}, {"item": 2}]}
    assert calls == [(0, 1), (0, 2), (1, 1), (1, 2)]
    assert questions == [0, 0, 1, 1]
    assert answers == ["first", "second"]
    assert cp.load("run") is None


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
