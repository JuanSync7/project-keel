"""
title: Unit — trace requirement schema depth
kind: tests
layer: n/a
summary: The matrix schema reader accepts the shared depth limit and refuses the next container through its existing read error.
"""

import json
from pathlib import Path

import config_loader
import pytest
import trace_requirements
import traceability

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("extra", [0, 1])
def test_trace_schema_json_depth_boundary(tmp_path, extra):
    root = Path(__file__).resolve().parents[3]
    manifest = json.loads((root / "config/project.json").read_text())
    policy = traceability.load_policy(manifest)
    schema = json.loads((root / policy.matrix_schema).read_text())
    pad = 0
    for _ in range(config_loader.JSON_MAX_DEPTH - 1 + extra):
        pad = [pad]
    schema["pad"] = pad
    path = tmp_path / policy.matrix_schema
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(schema))
    if extra:
        with pytest.raises(traceability.TraceError) as caught:
            trace_requirements._read_bounds(str(tmp_path), policy)
        assert (
            str(caught.value)
            == "config/project.json `traceability.matrix_schema` %r cannot be read (RecursionError)"
            % policy.matrix_schema
        )
    else:
        assert trace_requirements._read_bounds(
            str(tmp_path), policy
        ) == traceability.read_bounds(schema)
