"""
title: Unit — fixed-point proof cases must run under pytest collection rules
kind: tests
layer: n/a
summary: Renamed, replaced, switched-off and unconditionally skipped proof cases cannot certify a writer.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))

import test_idempotence as proof

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "source",
    [
        'def helper():\n    """@covers scripts/writer.py"""\n',
        'def test_writer():\n    """@covers scripts/writer.py"""\ntest_writer = None\n',
        'import pytest\n@pytest.mark.skip(reason="disabled")\ndef test_writer():\n    """@covers scripts/writer.py"""\n',
        'def test_writer():\n    """@covers scripts/writer.py"""\ntest_writer.__test__ = False\n',
        'import pytest\n@pytest.mark.skipif(True, reason="disabled")\ndef test_writer():\n    """@covers scripts/writer.py"""\n',
        'import pytest\npytestmark = pytest.mark.skip(reason="disabled")\ndef test_writer():\n    """@covers scripts/writer.py"""\n',
        'import pytest\ndef test_writer():\n    """@covers scripts/writer.py"""\n    pytest.skip("disabled")\n',
        # A condition pytest evaluates at run time may skip the case.
        "import pytest\n@pytest.mark.skipif('False', reason='expression')\n"
        'def test_writer():\n    """@covers scripts/writer.py"""\n',
        'from pytest import skip as stop\ndef test_writer():\n    """@covers scripts/writer.py"""\n    stop("disabled")\n',
    ],
)
def test_a_nonrunning_case_is_not_a_proof(tmp_path, source):
    path = tmp_path / "test_proof.py"
    path.write_text(source, encoding="utf-8")
    assert proof._covered_here(str(path)) == set()


@pytest.mark.parametrize(
    "decorator",
    [
        "",
        "import pytest\n@pytest.mark.skipif(False, reason='conditional')\n",
    ],
)
def test_a_collected_case_is_a_proof(tmp_path, decorator):
    path = tmp_path / "test_proof.py"
    path.write_text(
        decorator + 'def test_writer():\n    """@covers scripts/writer.py"""\n',
        encoding="utf-8",
    )
    assert proof._covered_here(str(path)) == {"scripts/writer.py"}


def test_the_projects_collection_names_decide_which_case_is_a_proof(
    tmp_path, monkeypatch
):
    path = tmp_path / "test_proof.py"
    path.write_text(
        'def proof_writer():\n    """@covers scripts/writer.py"""\n', encoding="utf-8"
    )
    rule = proof.pytest_markers.CollectionRule(
        ("proof_",), ("Test",), ("test_*.py",), ()
    )
    monkeypatch.setattr(
        proof.pytest_markers, "collection_rule_from_ini", lambda *args: rule
    )
    assert proof._covered_here(str(path)) == {"scripts/writer.py"}
