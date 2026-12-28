"""
title: Model backend contract
layer: backend
public_api: yes
summary: The class every model adapter implements, and the errors it raises: ModelFailed for a call that gave no usable answer, ModelUnavailable for a backend that is absent.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

__all__ = [
    "IncompleteReply",
    "ModelBackend",
    "ModelFailed",
    "ModelStartError",
    "ModelUnavailable",
]


class ModelFailed(RuntimeError):
    """A call that ran and gave no usable answer. An adapter raises this or a
    subclass for every such failure, so a command line reports it in one line."""


class IncompleteReply(ModelFailed):
    """The model did not finish its answer; the message names the reason."""


class ModelStartError(ModelFailed):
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
