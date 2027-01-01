"""
title: LangGraph runtime adapter
layer: backend
public_api: no
summary: One engine adapter -- compiles a neutral Plan into a LangGraph StateGraph with complete state-bag replacement, isolated fan-out bodies via Send, durability, HIL and streaming; resume identity and the per-invocation Plan step cap match the in-process engine, sharing its cap reader and validator.
"""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass
from typing import Annotated, TypedDict

from ._inprocess import INTERNAL, UNSET, EngineRun, configured_max_steps, public
from .contracts import END, WRITES, Pause, Runtime

__all__ = ["LangGraphRuntime"]


def _concat(old, new):
    """Append worker results, or clear them when a new dispatch writes None."""
    if new is None:
        return []
    return list(old or []) + list(new or [])


# Full plan state replaces the `bag` channel so a deletion stays deleted;
# only dispatch, ordinary nodes and gather publish it, never parallel workers.
# `collect` accumulates worker results (LangGraph Send) for ordered gathering.
# Defined at module scope so
# get_type_hints resolves it despite `from __future__ import annotations`.
class _PlanState(TypedDict):
    bag: dict
    collect: Annotated[list | None, _concat]
    items: list
    next_step: str


class _PauseSignal(Exception):
    """Internal: abort a LangGraph invoke when a step pauses."""

    def __init__(self, step, state, payload):
        super().__init__("paused")
        self.paused = (step, state, payload)


@dataclass(frozen=True)
class _ItemError:
    """Carry a raised item error without confusing it with a returned value."""

    error: Exception


# A graph a step body runs inherits the outer call's recursion limit, so a small
# plan cap must not lower it below the library's shipped default (10007). A
# higher default set through the library's environment variable does not reach
# such a nested graph; it passes its own limit in its config.
_NESTED_GRAPH_STEPS = 10_007


class LangGraphRuntime(Runtime):
    """Execute a Plan on LangGraph -- the vendor name is confined to THIS file.

    Compiles each Step into a ``StateGraph`` node and each Edge into an
    ``add_edge`` / ``add_conditional_edges`` transition, applying the IDENTICAL
    dry-run guard, durability, human-in-the-loop, and edge order as the
    in-process reference, so it changes execution and never the result. Fan-out
    steps dispatch via LangGraph's ``Send`` and are reassembled in item order.
    WRITES items share one sequential worker so a pause prevents later writes;
    other effects dispatch concurrently only on fresh invocations, so items after
    the one that pauses may already have run and spent model calls.
    Resume re-enters at the checkpoint cursor and serializes workers so one
    answer reaches the first interrupt.

    LangGraph is an optional dependency (``pip install -e '.[langgraph]'``)
    imported lazily here, so the default install and the pre-commit path pull
    nothing. Equivalence with the default engine is pinned by
    ``tests/unit/runtimes/test_runtime_equivalence.py``.
    """

    name = "langgraph"

    def __init__(self, max_steps=None, root=None):
        """Cap Plan steps per invocation, using the reference engine's config."""
        self.max_steps = configured_max_steps(root, max_steps=max_steps)

    def run(
        self,
        plan,
        state=None,
        *,
        execute=False,
        checkpointer=None,
        run_key="run",
        resume=UNSET,
        on_event=None,
        identity=None,
    ):
        """Compile ``plan`` to a StateGraph, invoke (or resume) it, return a RunResult.
        A resume continues only the request its snapshot records: *identity*
        must equal it, else ResumeRefused before any step."""
        from langgraph.graph import StateGraph

        engine_run = EngineRun(
            plan,
            state,
            execute=execute,
            checkpointer=checkpointer,
            run_key=run_key,
            resume=resume,
            on_event=on_event,
            identity=identity,
        )
        if engine_run.ended:
            return engine_run.complete()
        builder = StateGraph(_PlanState)
        # User names remain in state, traces and checkpoints; graph identifiers
        # occupy their own namespace so library syntax and helper nodes cannot
        # collide with any plan step.
        # Of two steps with one name the first runs, as Plan.step finds it.
        steps = {step.name: step for step in reversed(plan.steps)}
        node_names = {name: "_step_%d" % i for i, name in enumerate(steps)}
        for step in steps.values():
            if step.fan_out is None:
                builder.add_node(node_names[step.name], self._node(engine_run, step))
            else:
                self._add_fan_out(builder, engine_run, step, node_names[step.name])
        builder.set_entry_point(node_names[engine_run.cursor])
        _wire(builder, plan, node_names)
        graph = builder.compile()

        try:
            # One resume value belongs to the first interrupt in item order.
            # Serial workers keep scheduling from choosing which item gets it.
            # A Plan visit uses at most dispatch, worker and gather super-steps.
            # Leave room for the next visit to raise our cap error first.
            config = {
                "recursion_limit": max(3 * self.max_steps + 2, _NESTED_GRAPH_STEPS)
            }
            if engine_run.resumed:
                config["max_concurrency"] = 1
            graph.invoke({"bag": engine_run.state, "collect": []}, config=config)
        except _PauseSignal as signal:
            return engine_run.pause(*signal.paused)
        return engine_run.complete()

    def _node(self, run, step):
        """Wrap a normal Step as a LangGraph node (dry-run guard, HIL, checkpoint)."""

        def node(state):
            run.visit(self.max_steps)
            if run.skips(step):
                return _left(run, step, state["bag"], ran=False)
            local = {**state["bag"], "_interrupt": run.interrupt}
            try:
                update = step.run_update(local)
            except Pause as p:
                raise _PauseSignal(step, public(local), p.payload) from p
            local.update(update)
            return _left(run, step, public(local), ran=True)

        return node

    def _add_fan_out(self, builder, run, step, node_name):
        """Compile a fan-out Step into dispatch -> worker (Send) -> gather nodes."""
        from langgraph.types import Send

        worker_name = node_name + "__worker"
        gather_name = node_name + "__gather"

        def dispatch(state):
            run.visit(self.max_steps)
            # A visit owns its results even when it dispatches no workers.
            if run.skips(step):
                return {"bag": state["bag"], "collect": None, "items": []}
            local = {**state["bag"], "_interrupt": run.interrupt}
            try:
                items = list(step.fan_out(local))
            except Pause as p:
                raise _PauseSignal(step, public(local), p.payload) from p
            # Preserve the bag object's identity for an item that aliases the
            # items-function state; workers deepcopy state and item together.
            for key in INTERNAL:
                local.pop(key, None)
            return {"bag": local, "collect": None, "items": items}

        def body(bag, index, item):
            memo = {}
            own = deepcopy(bag, memo)
            own["item"] = deepcopy(item, memo)
            own["index"] = index
            return own

        def route(state):
            items = state["items"]
            if not items:
                return gather_name
            if step.effect == WRITES:
                # A pause or error must stop later bodies before they write.
                return [Send(worker_name, {"bag": state["bag"], "items": items})]
            return [
                Send(worker_name, {"bag": body(state["bag"], index, item)})
                for index, item in enumerate(items)
            ]

        def run_item(bag):
            bag["_interrupt"] = run.interrupt
            try:
                return step.run(bag)
            except Exception as error:  # noqa: BLE001 -- gather replays the first pause or error in item order
                return _ItemError(error)

        def worker(state):
            if step.effect != WRITES:
                bag = state["bag"]
                return {"collect": [[bag["index"], run_item(bag)]]}
            # Validate every copy before a body can spend or write externally.
            bodies = [
                body(state["bag"], index, item)
                for index, item in enumerate(state["items"])
            ]
            results = []
            for index, bag in enumerate(bodies):
                result = run_item(bag)
                results.append([index, result])
                if isinstance(result, _ItemError):
                    break
            return {"collect": results}

        def gather(state):
            bag = state["bag"]
            if run.skips(step):
                return _left(run, step, bag, ran=False)
            mine = sorted(state.get("collect", []), key=lambda pair: pair[0])
            results = [result for _, result in mine]
            for result in results:
                if isinstance(result, _ItemError):
                    if isinstance(result.error, Pause):
                        raise _PauseSignal(
                            step, public(bag), result.error.payload
                        ) from result.error
                    raise result.error
            return _left(run, step, public({**bag, step.name: results}), ran=True)

        builder.add_node(node_name, dispatch)
        builder.add_node(worker_name, worker)
        builder.add_node(gather_name, gather)
        builder.add_conditional_edges(
            node_name, route, {gather_name: gather_name, worker_name: worker_name}
        )
        builder.add_edge(worker_name, gather_name)
        # gather_name -> the step's normal successors is wired by _wire (it
        # re-homes the plan edges whose src == step.name onto the gather node).


def _left(run, step, bag, *, ran):
    """Leave *step*, and the graph state the next node starts from."""
    run.leave(step, bag, ran=ran)
    return {"bag": bag, "next_step": run.cursor}


def _ends(name):
    """Whether *name* ends the run where a step's name would go: END, and the
    empty name, at which the in-process walk stops too."""
    return not name or name == END


def _wire(builder, plan, node_names):
    """Translate plan edges into LangGraph (conditional) edges, by source.

    An edge from no step is never followed. An edge to no step is an error only
    in the run that takes it, as in the in-process engine: the router raises it.

    A fan-out step's outgoing edges are re-homed onto its private gather node, so
    routing after the fan-out sees the collected results.
    """
    from langgraph.graph import END as LG_END

    fan_names = {s.name for s in plan.steps if s.fan_out is not None}
    by_src = OrderedDict()
    for edge in plan.edges:
        if edge.src not in node_names:
            continue
        src = node_names[edge.src]
        if edge.src in fan_names:
            src += "__gather"
        by_src.setdefault(src, []).append(edge)
    for src, edges in by_src.items():
        targets = _dest_map(edges, LG_END, node_names)
        if len(edges) == 1 and edges[0].when is None and edges[0].dst in targets:
            builder.add_edge(src, targets[edges[0].dst])
        else:
            builder.add_conditional_edges(src, _router(plan), targets)


def _router(plan):
    """Reuse the successor already chosen for the current step result."""

    def route(state):
        name = state["next_step"]
        if not _ends(name):
            plan.step(name)  # raises the reference engine's KeyError
        return name

    return route


def _dest_map(edges, lg_end, node_names):
    """Map each router result that names a step or the end to its target."""
    dest = {}
    for edge in edges:
        if _ends(edge.dst):
            dest[edge.dst] = lg_end
        elif edge.dst in node_names:
            dest[edge.dst] = node_names[edge.dst]
    dest[END] = lg_end  # fallback when no edge matched
    return dest
