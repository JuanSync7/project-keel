"""
title: Integration — every governed document is stamped no earlier than its last commit's author date
kind: tests
layer: n/a
summary: Fails a document whose `updated:` date is older than its last commit, or not today's when the file has uncommitted changes. The author date counts, so a commit that is only cherry-picked later does not make a document stale.

The rule lives in scripts/jobs/review_docs.py. It is no check_* letter, because
check_structure.py never calls git (ADR K-0009). With no git or no repository it skips
and says so.
"""

import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "tests"))

import expiring_tier  # noqa: E402
import review_docs  # noqa: E402

pytestmark = pytest.mark.integration


def test_requirement_coverage_has_no_hand_register():
    findings = []
    if (_ROOT / "test-docs" / "coverage" / "register.md").exists():
        findings.append(
            "test-docs/coverage/register.md:1: hand coverage register duplicates generated coverage"
            " — remove it; make trace derives .evidence/traceability/matrix.json"
        )
    red = expiring_tier.apply("hand-coverage-register", findings, str(_ROOT))
    assert not red, "\n".join(red)


def test_every_governed_document_is_fresh():
    """A stale `updated:` is a document lying about itself to every reader and
    to the corpus that ranks by recency (CONVENTIONS §1). The remedy is one
    line: set `updated:` to today in the change that touches the file, which
    `make restamp-docs` (scripts/jobs/restamp_docs.py) does for every finding."""
    records = review_docs.collect(str(_ROOT))
    if records is None:
        pytest.skip("no git repository -- freshness cannot be compared")
    # The judge's own clock, so this gate and `make check-docs` (and the writer,
    # `make restamp-docs`) agree on what today is under a pinned build too.
    today = review_docs.resolve_today(None, os.environ).isoformat()
    stale = review_docs.stale_findings(records, today)
    assert not stale, "%d stale document(s):\n%s" % (
        len(stale),
        "\n".join("  %s: %s" % (f["path"], f["reason"]) for f in stale),
    )
