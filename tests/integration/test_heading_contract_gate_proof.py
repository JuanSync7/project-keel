"""
title: Integration — the heading-contract gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate on required document headings catches each planted fault: a heading that is missing, hidden or out of order, and a skeleton that no longer matches. It also tests the cutoff for older decision records.

The gate itself, test_heading_contract_gate.py, ships to projects; its proof stays in
the template (ADR K-0033).
"""

import datetime
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402
from document_kinds_data import DOCUMENT_KINDS  # noqa: E402
from test_heading_contract_gate import (  # noqa: E402
    _findings,
    _skeleton,
)

pytestmark = pytest.mark.integration


def _project(root: Path, cutoff: object = 5) -> None:
    (root / "config").mkdir(exist_ok=True)
    (root / "config/project.json").write_text(
        json.dumps(
            {
                "expiring_tier": {
                    "baseline": "config/gate-baseline.json",
                    "expires": "2027-01-31",
                },
                "adr": {
                    "project_dir": "docs/adr",
                    "template_dir": "docs/adr/keel",
                    "template_prefix": "K-",
                    "number_digits": 4,
                    "template_adrs": [],
                    "template_contract_from": cutoff,
                },
            }
        ),
        encoding="utf-8",
    )


def _doc(root: Path, path: str, kind: str, body: str) -> None:
    full = root / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text("---\nkind: %s\n---\n%s" % (kind, body), encoding="utf-8")


def _adr_body() -> str:
    return (
        "## Context\n\n## Decision\n\n## Consequences\n\n## Alternatives considered\n"
    )


def _template(root: Path) -> None:
    _project(root)
    (root / "copier.yml").write_text("", encoding="utf-8")


def test_only_the_template_owes_the_root_readme_headings(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "README.md", "readme", "# Project\n")
    # A README held to nothing is no document judged.
    assert "zero documents" in "\n".join(_findings(tmp_path))
    _doc(tmp_path, "docs/adr/keel/K-0005-held.md", "adr", _adr_body())
    assert _findings(tmp_path) == []
    _template(tmp_path)
    assert "README.md:" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize("number,red", [(4, False), (5, True), (6, True)])
def test_template_cutoff_boundary(tmp_path: Path, number: int, *, red: bool) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/keel/K-%04d-choice.md" % number, "adr", "## Context\n")
    findings = "\n".join(_findings(tmp_path))
    assert ("Alternatives considered" in findings) is red


@pytest.mark.parametrize("cutoff", [1, 5, 9999])
def test_project_first_adr_has_no_cutoff(tmp_path: Path, cutoff: int) -> None:
    _project(tmp_path, cutoff)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "body",
    [_adr_body(), "## Extra\n" + _adr_body().replace("## Decision", "## Decision ##")],
)
def test_complete_ordered_contract_passes(tmp_path: Path, body: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", body)
    assert _findings(tmp_path) == []


def test_consequences_and_alternatives_take_either_order(tmp_path: Path) -> None:
    _project(tmp_path)
    head = "## Context\n## Decision\n"
    tail = "## Alternatives considered\n## Consequences\n"
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", head + tail)
    assert _findings(tmp_path) == []
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", tail + head)
    assert "move ##" in "\n".join(_findings(tmp_path))


def test_order_is_judged(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(
        tmp_path,
        "docs/adr/0001-choice.md",
        "adr",
        "## Decision\n## Context\n## Consequences\n## Alternatives considered\n",
    )
    assert "order" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "wrapper", ["```markdown\n%s```\n", "~~~markdown\n%s~~~\n", "<!--\n%s-->\n"]
)
def test_hidden_headings_do_not_count(tmp_path: Path, wrapper: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", wrapper % _adr_body())
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_zero_documents_fails(tmp_path: Path) -> None:
    _project(tmp_path)
    assert "zero documents" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize("cutoff", [0, -1, True, "5", None])
def test_invalid_cutoff_fails_as_config(tmp_path: Path, cutoff: object) -> None:
    _project(tmp_path, cutoff)
    assert "config/project.json:1:" in "\n".join(_findings(tmp_path))


def test_skeleton_drift_is_red(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(
        tmp_path,
        "docs/adr/README.md",
        "doc",
        "<!-- heading-contract: adr -->\n```markdown\n## Context\n```\n",
    )
    assert "skeleton" in "\n".join(_findings(tmp_path))


def test_roster_heading_is_not_judged(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(
        tmp_path, "docs/adr/0001-choice.md", "adr", _adr_body() + "## What ships here\n"
    )
    assert _findings(tmp_path) == []


def test_design_defence_is_not_judged_twice(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/design/choice.md", "design", "# Choice\n")
    _doc(tmp_path, "docs/design/README.md", "doc", _skeleton("design"))
    assert _findings(tmp_path) == []


@pytest.mark.parametrize("missing", DOCUMENT_KINDS["readme"]["headings"])
def test_each_root_heading_is_required(tmp_path: Path, missing: str) -> None:
    _template(tmp_path)
    body = "".join(
        "## %s\n" % name
        for name in DOCUMENT_KINDS["readme"]["headings"]
        if name != missing
    )
    _doc(tmp_path, "README.md", "readme", body)
    assert missing in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "kind,folder",
    [("adr", "docs/adr"), ("spec", "docs/specs"), ("design", "docs/design")],
)
def test_exact_registry_skeleton_passes(tmp_path: Path, kind: str, folder: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, folder + "/README.md", "doc", _skeleton(kind))
    assert _findings(tmp_path) == []


@pytest.mark.parametrize(
    "kind,folder",
    [("adr", "docs/adr"), ("spec", "docs/specs"), ("design", "docs/design")],
)
def test_missing_registry_skeleton_fails(
    tmp_path: Path, kind: str, folder: str
) -> None:
    _project(tmp_path)
    _doc(tmp_path, folder + "/README.md", "doc", "# Folder\n")
    assert kind + " skeleton" in "\n".join(_findings(tmp_path))


def test_cutoff_does_not_exempt_an_adr_outside_the_template_space(
    tmp_path: Path,
) -> None:
    _project(tmp_path, 9999)
    _doc(tmp_path, "docs/adr/K-0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_cutoff_does_not_exempt_another_template_prefix(tmp_path: Path) -> None:
    _project(tmp_path, 9999)
    manifest = config_loader.read(str(tmp_path))
    manifest["adr"]["template_prefix"] = "T-"
    (tmp_path / "config/project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    _doc(tmp_path, "docs/adr/keel/T-0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_adr_policy_accepts_optional_cutoff_and_keeps_default(tmp_path: Path) -> None:
    _project(tmp_path, 9)
    manifest = config_loader.read(str(tmp_path))
    policy, errors = cs.adr_policy(manifest)
    assert not errors and policy["template_contract_from"] == 9
    del manifest["adr"]["template_contract_from"]
    policy, errors = cs.adr_policy(manifest)
    assert not errors and policy["template_contract_from"] == 5


def test_generated_project_finding_needs_a_baseline_before_it_warns(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", "## Context\n")
    findings = _findings(tmp_path)
    day = datetime.date(2026, 12, 23)
    assert expiring_tier.judge("heading-contract", findings, str(tmp_path), day).red
    baseline = {
        "checks": {
            "heading-contract": [expiring_tier.identity(line) for line in findings]
        },
        "commit": "fixture",
    }
    (tmp_path / "config/gate-baseline.json").write_text(
        json.dumps(baseline), encoding="utf-8"
    )
    verdict = expiring_tier.judge("heading-contract", findings, str(tmp_path), day)
    assert not verdict.red and verdict.warned == findings


def test_generated_project_contracts_pass_without_template_marker(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    _doc(
        tmp_path,
        "README.md",
        "readme",
        "".join("## %s\n" % name for name in DOCUMENT_KINDS["readme"]["headings"]),
    )
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", _adr_body())
    for kind in ("adr", "spec", "design"):
        folder = DOCUMENT_KINDS[kind]["homes"][0]
        _doc(tmp_path, folder + "/README.md", "doc", _skeleton(kind))
    assert _findings(tmp_path) == []


def test_a_valid_skeleton_does_not_hide_a_second_drifted_copy(tmp_path: Path) -> None:
    _project(tmp_path)
    body = _skeleton("adr") + "\n" + _skeleton("adr").replace("## Decision\n", "")
    _doc(tmp_path, "docs/adr/README.md", "doc", body)
    assert "adr skeleton" in "\n".join(_findings(tmp_path))


def test_the_root_readme_twin_is_judged(tmp_path: Path) -> None:
    _template(tmp_path)
    body = "".join("## %s\n" % name for name in DOCUMENT_KINDS["readme"]["headings"])
    _doc(tmp_path, "README.md", "readme", body)
    _doc(tmp_path, "README.md.jinja", "readme", body)
    assert _findings(tmp_path) == []
    _doc(tmp_path, "README.md.jinja", "readme", body.replace("Quickstart", "Start"))
    findings = _findings(tmp_path)
    assert len(findings) == 1
    assert findings[0].startswith("README.md.jinja:1:") and "Quickstart" in findings[0]


def test_a_k_name_under_another_template_prefix_is_judged(tmp_path: Path) -> None:
    _project(tmp_path, 9999)
    manifest = config_loader.read(str(tmp_path))
    manifest["adr"]["template_prefix"] = "T-"
    (tmp_path / "config/project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    _doc(tmp_path, "docs/adr/keel/K-0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_a_document_held_to_no_contract_does_not_count(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/x.md", "doc", "# Plain\n")
    assert "zero documents" in "\n".join(_findings(tmp_path))


def test_a_skeleton_with_text_on_its_closing_fence_is_not_exact(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/design/README.md", "doc", _skeleton("design") + "\n")
    assert _findings(tmp_path) == []
    longer = _skeleton("design") + "oops\n## Stale\n" + chr(96) * 3 + "\n"
    _doc(tmp_path, "docs/design/README.md", "doc", longer)
    findings = _findings(tmp_path)
    assert len(findings) == 1 and "restore the design skeleton" in findings[0]
