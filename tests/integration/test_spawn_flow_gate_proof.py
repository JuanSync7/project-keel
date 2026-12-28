"""
title: Integration — the spawn-flow gate goes red on each planted fault
kind: tests
layer: n/a
summary: Proves that a recorded child environment flow only warns until its expiry, that one more call fails, and that a scan of zero files fails. The gate itself, test_spawn_flow_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import datetime
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402
import expiring_tier  # noqa: E402
import expiring_tier_data  # noqa: E402
import test_spawn_flow_gate as gate  # noqa: E402

import source_tree  # noqa: E402

pytestmark = pytest.mark.integration


def test_a_recorded_flow_warns_until_expiry_and_an_additional_call_is_red(tmp_path):
    source = "import subprocess\nsp = subprocess\nsp.run([])\n"
    findings = cs.spawn_flow_findings(source, "src/worker.py")
    assert len(findings) == 1
    config = tmp_path / "config"
    config.mkdir()
    (config / "project.json").write_text(
        json.dumps(
            {
                "expiring_tier": {
                    "baseline": "config/gate-baseline.json",
                    "expires": "2027-01-15",
                }
            }
        ),
        encoding="utf-8",
    )
    identities = {name: [] for name in expiring_tier_data.CHECKS}
    identities["spawn-flow"] = [expiring_tier.identity(findings[0])]
    (config / "gate-baseline.json").write_text(
        json.dumps({"checks": identities, "commit": "fixture"}), encoding="utf-8"
    )
    before = datetime.date(2027, 1, 14)
    verdict = expiring_tier.judge("spawn-flow", findings, str(tmp_path), today=before)
    assert verdict.warned == findings and not verdict.red
    expired = expiring_tier.judge(
        "spawn-flow", findings, str(tmp_path), today=datetime.date(2027, 1, 15)
    )
    assert len(expired.red) == 1 and findings[0] in expired.red[0]
    assert "ended on 2027-01-15" in expired.red[0] and not expired.warned
    additional = expiring_tier.judge(
        "spawn-flow", findings * 2, str(tmp_path), today=before
    )
    assert len(additional.red) == 1 and len(additional.warned) == 1


def test_scan_refuses_zero_files(monkeypatch):
    monkeypatch.setattr(source_tree, "python_files", lambda root: [])
    with pytest.raises(AssertionError, match="scanned zero files"):
        gate.test_module_local_child_environments_are_allowlisted()
