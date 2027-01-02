"""
title: Triage brain
layer: backend
public_api: no
summary: Fills prompt.md with the event payload and (only when authorized) runs it on a model, held to the approved count of model calls (models.CountedModel) when it builds the backend itself. Blank replies raise models.IncompleteReply.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from models import CountedModel, IncompleteReply, ModelBackend, get_model

__all__ = ["Triage", "triage"]

_SLOT = "{payload}"


@dataclass(frozen=True)
class Triage:
    """What a triage run gives back."""

    text: str  # the model's reply; in a dry run, the prompt that WOULD be sent
    dry_run: bool


def _system_prompt() -> str:
    with open(
        os.path.join(os.path.dirname(__file__), "prompt.md"), encoding="utf-8"
    ) as fh:
        return fh.read()


def _prompt(payload: str) -> str:
    """prompt.md with *payload* in its one slot. Any other number of slots is a
    ValueError: filling it would drop the payload, or send it twice."""
    parts = _system_prompt().split(_SLOT)
    if len(parts) != 2:
        raise ValueError(
            "agents/triage/prompt.md must hold %s exactly once, found %d"
            % (_SLOT, len(parts) - 1)
        )
    return parts[0] + payload + parts[1]


def triage(
    payload: str,
    *,
    execute: bool = False,
    model: str | None = None,
    backend: ModelBackend | None = None,
    max_model_calls: int | None = None,
) -> Triage:
    """Triage an event payload into a short summary.

    The agent holds only reasoning/policy: it builds the prompt and asks
    ``models/`` for a backend by name — it never hardcodes a provider. Per
    the repo rules a model-calling action defaults to a dry run: with
    ``execute=False`` (the default) the result carries the prompt that
    would be sent and no model is called. Pass ``execute=True`` to actually run.

    ``backend`` hands in an already-built backend instead of a name, so the
    eval harness can drive this real prompt through a recording backend
    (replay) or a counted, capped one (live). Pass ``model`` or ``backend``,
    not both: ValueError.

    ``max_model_calls`` is the approved count, held by a
    ``models.CountedModel``, so a count of 0 raises ``models.CallCapReached``
    with no call made. An execute run on a ``model`` needs it (ValueError
    without); a caller handing in ``backend`` holds that backend to its own
    count, as the eval harness does. A blank reply raises ``IncompleteReply``.
    """
    if model is not None and backend is not None:
        raise ValueError("pass model or backend, not both")
    prompt = _prompt(payload)
    if not execute:
        return Triage(text=prompt, dry_run=True)
    if backend is None and max_model_calls is None:
        raise ValueError(
            "triage(execute=True) on a model needs max_model_calls, the approved count"
        )
    chosen = backend or get_model(model)
    if max_model_calls is not None:
        chosen = CountedModel(chosen, max_model_calls)
    reply = chosen.run(prompt)
    if not reply.strip():
        raise IncompleteReply("triage reply is blank")  # practice-ok: models' own type
    return Triage(text=reply, dry_run=False)
