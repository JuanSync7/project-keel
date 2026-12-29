"""
title: Integration — the writers that claim a fixed point reach one
kind: tests
layer: n/a
summary: Proves that a script which claims to be safe to run twice really is: it runs each one a second time and fails if anything changed. Add your own writer's case here, following the shipped example.

The list comes from the scripts' own headers. A writer that says `rerun: fixed-point`
and names this file as its `rerun_proof:` but has no case here fails: the declaration
exists to prevent a proof that silently covers nothing. check_V can only prove that the
claim was made.

The cases of keel's other writers are in test_idempotence_keel.py, which stays in the
template (ADR K-0033).
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import pytest_markers  # noqa: E402
import traceability  # noqa: E402

# This file, as a `rerun_proof:` names it.
_THIS_PROOF = "test:tests/integration/test_idempotence.py"
_HEADER = cs._module_header_policy(
    config_loader.read(str(_ROOT), "config/project.json")
)[0]

# What reading and parsing a module header can raise.
_UNJUDGEABLE = (OSError, SyntaxError, ValueError)


# --- the worklist, derived from the declarations --------------------------------


def _modules_proved_here(proof: str = _THIS_PROOF) -> set[str]:
    """Every module whose header points its fixed-point claim at *proof*, THIS
    file unless the caller names its own."""
    claimed = set()
    for wroot in cs.WRITER_ROOTS:
        base = _ROOT / wroot
        if not base.is_dir():
            continue
        # The gate's own walk: the fixed IGNORE_DIRS names by relative path (a
        # checkout under a directory named `venv` or `build` hides no writer)
        # and the trees the checkout declares left out.
        paths = [
            Path(dirpath) / name
            for dirpath, _dirnames, filenames in cs.walk(str(base))
            for name in filenames
            if name.endswith(".py")
        ]
        for path in paths:
            try:
                doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8-sig")))
            except _UNJUDGEABLE:  # noqa: DROP001 -- a file that does not read or parse has no header to judge
                continue
            if not doc:
                continue
            meta = cs._module_meta(doc, _HEADER)
            if meta.get("rerun_proof") == proof:
                claimed.add(path.relative_to(_ROOT).as_posix())
    return claimed


def _covered_here(path: str = __file__) -> set[str]:
    """Every module a case of *path*, this file by default, actually re-runs,
    read from its own `@covers` marks so the two lists cannot drift apart
    silently. A case that may be skipped is no proof, so it covers nothing."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    rule = pytest_markers.collection_rule_from_ini(str(_ROOT), "tests")
    owed = traceability.load_policy(config_loader.read(str(_ROOT))).owed

    def conftest(rel: str) -> ast.Module | None:
        above = _ROOT / rel
        return ast.parse(above.read_text("utf-8")) if above.is_file() else None

    rel = "tests/integration/" + Path(path).name
    skippable = pytest_markers.skippable_tests(tree, rule, rel, owed, conftest)
    proofs: dict[int, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    # A virtual marker lets the shared collection reader retain each source
    # definition's identity, including definitions shadowed by later statements.
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            marker = ast.parse("pytest.mark.covers()", mode="eval").body
            assert isinstance(marker, ast.Call)
            node.decorator_list.append(marker)
            proofs[id(marker)] = node
    collected = pytest_markers.marked_tests(tree, "covers", rule)
    covered = set()
    for identity, node in proofs.items():
        if not set(collected.get(identity, [])) - set(skippable):
            continue
        doc = ast.get_docstring(node) or ""
        for line in doc.splitlines():
            if line.strip().startswith("@covers "):
                covered.add(line.strip()[len("@covers ") :].strip())
    return covered


def test_every_writer_that_names_this_file_as_its_proof_is_actually_run():
    """The anti-silent-green guard. check_V proves a `rerun_proof:` RESOLVES; only
    this proves the file it resolves to does any work for that module."""
    claimed, covered = _modules_proved_here(), _covered_here()
    assert claimed, (
        "no module names this file as its proof -- has the key been renamed?"
    )
    assert claimed <= covered, (
        "these modules claim `rerun: fixed-point` with this file as the proof, and "
        "no case here that always runs re-runs them (a case that may be skipped is "
        "no proof): %s" % sorted(claimed - covered)
    )


def test_no_case_here_covers_a_module_that_stopped_claiming_it():
    """The reverse drift: a case kept running a module whose header moved on.

    Judged only over modules that are still PRESENT: the case of a removed one
    fails by itself.
    """
    claimed, covered = _modules_proved_here(), _covered_here()
    present = {path for path in covered if (_ROOT / path).is_file()}
    assert present <= claimed, (
        "these cases re-run a module that no longer names this file as its proof: %s"
        % sorted(present - claimed)
    )


def _run(script: str, *args: str, env: dict[str, str] | None = None) -> str:
    """Run one of this repo's scripts with the test interpreter; fail loudly.

    A separate PROCESS on purpose, not an import: string-hash order is fixed per
    process, so two in-process runs share it and cannot see a set-iteration
    dependency. `env` overlays the inherited environment (PYTHONHASHSEED below).
    """
    proc = subprocess.run(
        [sys.executable, str(_ROOT / script), *args],
        capture_output=True,
        text=True,
        cwd=str(_ROOT),
        timeout=600,
        env={**os.environ, **(env or {})},
    )
    assert proc.returncode == 0, "%s failed: %s%s" % (script, proc.stdout, proc.stderr)
    return proc.stdout


def _snapshot(path: Path) -> dict[str, bytes]:
    """Every file under *path*, by relative path -> bytes."""
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def _assert_second_run_changes_nothing(out: Path, run) -> None:
    run()
    first = _snapshot(out)
    assert first, "the first run wrote nothing -- this proves nothing about the second"
    run()
    second = _snapshot(out)
    assert set(first) == set(second), "the second run changed which files exist"
    differing = sorted(k for k in first if first[k] != second[k])
    assert not differing, "the second run rewrote: %s" % differing


# --- the cases ------------------------------------------------------------------


def test_rebuild_index_is_a_fixed_point(tmp_path):
    """@covers scripts/jobs/rebuild_index.py"""
    out = tmp_path / "out"
    out.mkdir()
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/rebuild_index.py",
            "--root",
            str(_ROOT / "docs"),
            "--out",
            str(out / "index.md"),
        ),
    )


def test_no_writer_is_left_undeclared():
    """The gate's own finding, asserted from the suite as well: `make check` runs
    check_V, but a project that only ever runs `pytest` still learns about an
    undeclared writer."""
    saved_errors, saved_warnings = cs.errors, cs.warnings
    cs.errors, cs.warnings = [], []
    try:
        cs.check_V()
        found = list(cs.errors)
    finally:
        cs.errors, cs.warnings = saved_errors, saved_warnings
    assert found == [], found


def test_the_declared_vocabulary_is_the_one_the_guide_documents():
    """One vocabulary, two places it is written down: the check and the guide an
    agent is sent to. Drift here is how a rule stops being followable."""
    guide = (_ROOT / "docs" / "guides" / "idempotency.md").read_text(encoding="utf-8")
    for value in _HEADER.reruns:
        assert "`%s`" % value in guide, value
    for value in _HEADER.effects:
        assert "`%s`" % value in guide, value
