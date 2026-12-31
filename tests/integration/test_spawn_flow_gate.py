"""
title: Integration — module-local child environment flow
kind: tests
layer: n/a
summary: Scans a nonempty source inventory for bound receivers and local parent-to-extra parameter flow through the expiring tier. Methods as forwarders, factories, computed names and cross-module calls remain unseen.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import child_env_copy  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402

import source_tree  # noqa: E402

pytestmark = pytest.mark.integration


def test_module_local_child_environments_are_allowlisted():
    manifest = config_loader.read(str(_ROOT), "config/project.json")
    names = child_env_copy.derived_names(child_env_copy.inspect(str(_ROOT), manifest))
    findings = []
    scanned = 0
    for path in source_tree.python_files(_ROOT):
        if cs.spawn_left_out_folder(path) is None:
            scanned += 1
            source = (_ROOT / path).read_text(encoding="utf-8-sig")
            findings.extend(cs.spawn_flow_findings(source, path, names))
    assert scanned > 0, "spawn-flow scanned zero files"
    red = expiring_tier.apply("spawn-flow", findings, str(_ROOT))
    assert not red, "\n".join(red)
