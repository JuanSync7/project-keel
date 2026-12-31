"""
title: In-process runtime
layer: backend
public_api: no
summary: The default engine that runs an agent's plan, with no dependency. The other engines are held to its behaviour for dry runs, resume after a crash, human approval, fan-out and streaming.

A run over its step cap (`max_steps`, else config/project.json `runtimes.max_steps`)
is a RuntimeError naming the plan. A resume for another request, or one with no
recorded identity, is a ResumeRefused before any step, and the snapshot is kept.
"""

from __future__ import annotations

import os
from copy import deepcopy

from scripts import config_loader

from ._checkpoint import (
    check_result_saved,
    initial_context,
    save_boundary,
)
from ._identity import check_resume, stamp
from .contracts import (
    COMPLETED,
    END,
    MODEL_CALL,
    PAUSED,
    WRITES,
    Pause,
    RunResult,
    Runtime,
    TraceEntry,
)

__all__ = ["InProcessRuntime"]

_GATED = (WRITES, MODEL_CALL)
_MAX_STEPS = ("runtimes", "max_steps")
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNSET = object()
INTERNAL = ("_interrupt", "_execute", "_trace")


def configured_max_steps(root=None, *, max_steps=None):
    """Resolve and validate a step cap, preferring an explicit argument.

    None reads config/project.json `runtimes.max_steps` of *root* (this
    checkout when None) through scripts/config_loader.py. Invalid config
    raises config_loader.WrongValue; an invalid argument raises ValueError.
    """
    if max_steps is not None:
        # bool is an int to isinstance, and `True` steps is a typo, not a cap.
        if (
            isinstance(max_steps, bool)
            or not isinstance(max_steps, int)
            or max_steps < 1
        ):
            raise ValueError("max_steps must be an integer >= 1, not %r" % max_steps)
        return max_steps
    loaded = config_loader.read(_REPO if root is None else root)
    values = config_loader.resolve(
        loaded, config_loader.rows(_MAX_STEPS), config_loader.CONFIG_FILE
    )
    return values[_MAX_STEPS]


def public(state):
    """Return state without engine-internal keys (e.g. the interrupt hook)."""
    return {k: v for k, v in state.items() if k not in INTERNAL}


class EngineRun:
    """One run as every engine does it: where it starts, the answer a resume
    carries, what a step leaves behind, and how the run pauses or ends. An
    engine decides only how the step bodies are run."""

    def __init__(
        self,
        plan,
        state,
        *,
        execute,
        checkpointer,
        run_key,
        resume,
        on_event,
        identity,
    ):
        """Start *plan* from *state*, or from the snapshot under *run_key* when
        *resume* is given. A resume whose *identity* differs from the one the
        snapshot records is a ResumeRefused before any step."""
        if checkpointer is not None:
            # A rejected key must not be discovered after a step has spent.
            checkpointer.where(run_key)
        self.plan = plan
        self.execute = execute
        self.resumed = resume is not UNSET
        self.trace = []
        self._store = stamp(checkpointer, identity)
        self._key = run_key
        self._on_event = on_event
        self._answer = resume
        self._answer_waits = False
        self.visits = 0
        step_done = False
        if self.resumed:
            snap = self._saved(identity)
            self.state = dict(snap["state"])
            self.trace = [TraceEntry(*row) for row in snap["trace"]]
            self.cursor = snap["cursor"]
            self._answer_waits = snap.get("paused_step") == self.cursor
            if self._answer_waits and self.skips(plan.step(self.cursor)):
                raise RuntimeError(
                    "paused step %r requires execute=True to resume" % self.cursor
                )
            step_done = snap.get("step_done", False)
        else:
            self.state = dict(state or {})
            self.cursor = plan.entry
        for key in INTERNAL:
            if key in self.state:
                raise ValueError("reserved state key %r; use a different key" % key)
        self._initial = {} if self._store is None else initial_context(self.state)
        if step_done:
            # Routing may fail repeatedly; completed effects must not replay.
            plan.step(self.cursor)
            self.cursor = plan.next_from(self.cursor, self.state)
            if self.cursor != END:
                self._store.save(run_key, self._snapshot(self.state))

    def _saved(self, identity):
        """The snapshot this run resumes, once *identity* may resume it."""
        if self._store is None:
            raise RuntimeError("resume requires a checkpointer")
        snap = self._store.load(self._key)
        if snap is None:
            raise RuntimeError("no checkpoint to resume for run_key %r" % self._key)
        where = self._store.where(self._key)
        check_resume(snap, identity, where)
        check_result_saved(snap, where, self.plan.name)
        return snap

    def _snapshot(self, state, **more):
        rows = [[t.step, t.effect, t.ran, t.skipped_reason] for t in self.trace]
        return {"cursor": self.cursor, "state": dict(state), "trace": rows, **more}

    @property
    def ended(self):
        """Whether the cursor ends the run: at END, or where no step is named."""
        return not self.cursor or self.cursor == END

    def interrupt(self, payload):
        """The hook a step asks for input through: the resume's answer, once."""
        if self._answer_waits:
            self._answer_waits = False
            return self._answer
        raise Pause(payload)

    def skips(self, step):
        """Whether a dry run leaves *step*'s body out."""
        return step.effect in _GATED and not self.execute

    def visit(self, max_steps):
        """Count a visit to a step before its effects, up to *max_steps*."""
        if self.visits >= max_steps:
            raise RuntimeError(
                "plan %r exceeded %d steps (cyclic plan with no exit?); "
                "raise config/project.json `runtimes.max_steps` if the plan "
                "is meant to run longer" % (self.plan.name, max_steps)
            )
        self.visits += 1

    def leave(self, step, state, *, ran):
        """Record and stream the visit to *step* that left *state*, choose its
        successor once and save the boundary. Every step is saved, though only a
        writes or model-call one needs it: a resume then skips cheap steps too."""
        reason = "" if ran else "dry-run"
        self.state = state
        self.trace.append(
            TraceEntry(step.name, step.effect, ran=ran, skipped_reason=reason)
        )
        if self._on_event is not None:
            self._on_event(
                {
                    "step": step.name,
                    "effect": step.effect,
                    "ran": ran,
                    "skipped_reason": reason,
                }
            )
        # A conditional approval that was not asked cannot answer another
        # step (including another visit to the same step through a cycle).
        self._answer_waits = False
        self.cursor = step.name
        try:
            self.cursor = self.plan.next_from(step.name, state)
        except BaseException as routing_error:
            self._save_boundary(step, error=routing_error, step_done=True)
            raise
        if self.cursor != END:
            self._save_boundary(step)

    def _save_boundary(self, step, *, error=None, **more):
        if self._store is not None:
            save_boundary(
                self._store,
                self._key,
                step,
                self._snapshot(self.state, **more),
                self._initial,
                executed=self.execute,
                prior_in_run=self.resumed or self.visits > 1,
                error=error,
            )

    def pause(self, step, state, payload):
        """Keep the run at *step*, which asked for input with *payload*."""
        self.cursor = step.name
        if self._store is not None:
            self._store.save(self._key, self._snapshot(state, paused_step=step.name))
        return RunResult(
            state=state, trace=tuple(self.trace), status=PAUSED, interrupt=payload
        )

    def complete(self):
        """Drop the snapshot of a run that reached its end."""
        if self._store is not None:
            self._store.clear(self._key)
        return RunResult(state=self.state, trace=tuple(self.trace), status=COMPLETED)


def _run_step(step, state, interrupt_hook):
    """Run a Step. A fan-out step runs its body per item (in order) and collects
    the per-item results, in item order, under ``state[step.name]``."""
    if step.fan_out is None:
        return step.run(state)
    items = list(step.fan_out(state))
    # Selection's reserved-key writes must not enter body state or copying.
    for key in INTERNAL:
        state.pop(key, None)
    bodies = []
    for index, item in enumerate(items):
        memo = {}
        sub = deepcopy(state, memo)
        sub["item"] = deepcopy(item, memo)
        sub["index"] = index
        # Selection may clear or replace the hook in its own state bag.
        sub["_interrupt"] = interrupt_hook
        bodies.append(sub)
    # A later uncopyable item must fail before an earlier body can spend.
    return {step.name: [step.run(sub) for sub in bodies]}


class InProcessRuntime(Runtime):
    """Walk a Plan's edges in pure Python -- no dependencies, runs anywhere.

    This is the DEFAULT runtime and the *reference semantics* every other engine
    must match: a ``writes``/``model-call`` step is skipped unless
    ``execute=True``; the first matching outgoing edge is followed until END;
    a ``checkpointer`` snapshots state at each step boundary (durable resume);
    ``interrupt`` suspends for human input; ``fan_out`` maps a step over items;
    ``on_event`` streams per-step progress. Pure stdlib -- runs under CI,
    pre-commit, and the app with no install.
    """

    name = "inprocess"

    def __init__(self, max_steps=None, root=None):
        """*max_steps* caps the steps of one run; None reads
        `runtimes.max_steps` from *root*'s config (this checkout when None)."""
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
        """Execute (or resume) the plan; return final state, trace, and status.
        A resume continues only the request its snapshot records: *identity*
        must equal it, else ResumeRefused before any step."""
        run = EngineRun(
            plan,
            state,
            execute=execute,
            checkpointer=checkpointer,
            run_key=run_key,
            resume=resume,
            on_event=on_event,
            identity=identity,
        )
        while not run.ended:
            run.visit(self.max_steps)
            step = plan.step(run.cursor)
            if run.skips(step):
                run.leave(step, run.state, ran=False)
                continue
            # Each step owns a public bag; clearing it cannot erase the
            # hook needed by the next step or change engine controls.
            local = {**run.state, "_interrupt": run.interrupt}
            try:
                update = _run_step(step, local, run.interrupt)
            except Pause as p:
                return run.pause(step, public(local), p.payload)
            local.update(update or {})
            run.leave(step, public(local), ran=True)
        return run.complete()
