"""
title: Model backend contract
layer: backend
public_api: yes
summary: The class every model adapter implements, and the errors it raises: ModelError for a call that gave no usable answer, ModelUnavailable for a backend that is absent.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

__all__ = [
    "IncompleteReply",
    "ModelBackend",
    "ModelError",
    "ModelStartError",
    "ModelUnavailable",
]


class ModelError(RuntimeError):
    """The backend is here and the call gave no usable answer; the message says
    how. An adapter raises this or a subclass for every such failure, so a
    command line reports it in one line. A doer reports it and fails, never
    skips. A RuntimeError, so a caller that catches that keeps working."""


class IncompleteReply(ModelError):
    """The model did not finish its answer; the message names the reason."""


class ModelStartError(ModelError):
    """The model process failed to start for a reason other than absence."""


class ModelUnavailable(RuntimeError):
    """The backend cannot run HERE: its binary is not on PATH, its endpoint is
    unreachable. Absent, not broken — distinct from a run that failed, so a
    caller can say "no model, skipping" (exit 0) instead of tracing back.
    Raised by adapters; caught by the doers that call them."""


class ModelBackend(ABC):
    """A runnable model. Agents depend on THIS, not on a provider."""

    name: str

    @abstractmethod
    def run(self, prompt: str, **opts) -> str:
        """Run the prompt on the model and return the text response."""
        raise NotImplementedError
