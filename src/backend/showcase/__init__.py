"""
title: Showcase
layer: backend
public_api: yes
summary: Read model that presents THIS project as a product (overview, features, checks, corpus).
"""

from __future__ import annotations

from ._data import (
    CHECKS,
    CONVENTIONS,
    FEATURES,
    PRINCIPLES,
    SETUP_STEPS,
    SUMMARY_TEMPLATE,
    TAGLINE,
)
from ._models import (
    Check,
    DocGroup,
    Feature,
    Layer,
    Link,
    ModelAdapter,
    NodeDetail,
    NodeRef,
    Overview,
    PracticeItem,
    Principle,
    ProfileState,
    SearchHit,
    Stats,
    Step,
    Transport,
    to_jsonable,
)
from ._repo import Showcase, load_showcase
from .contracts import ConfigRules, LevelRules

__all__ = [
    # facade + loader
    "Showcase",
    "load_showcase",
    # what a caller of the loader passes in
    "ConfigRules",
    "LevelRules",
    # value objects
    "Overview",
    "Layer",
    "Transport",
    "ModelAdapter",
    "PracticeItem",
    "ProfileState",
    "Stats",
    "Feature",
    "Principle",
    "Check",
    "Step",
    "Link",
    "NodeRef",
    "DocGroup",
    "NodeDetail",
    "SearchHit",
    "to_jsonable",
    # curated constants (re-exported for direct use/tests)
    "FEATURES",
    "PRINCIPLES",
    "CHECKS",
    "SETUP_STEPS",
    "CONVENTIONS",
    "TAGLINE",
    "SUMMARY_TEMPLATE",
]
