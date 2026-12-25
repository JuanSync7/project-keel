"""
title: Integration — the settings reference and feature catalogue gate catches each planted fault
kind: tests
layer: n/a
summary: The self-test of tests/integration/test_reference_drift.py, kept in the template (docs/adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md): a size unit, a missing section, a key listed twice or not at all, an unjudged environment read and a feature row that names nothing. It imports the readers it proves from that file, which ships. Not a writer: it writes only under pytest's tmp_path.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(_ROOT / "tests"))
import test_reference_drift as gate  # noqa: E402
from test_doc_drift import (  # noqa: E402
    entry_policy,
)
from test_reference_drift import (  # noqa: E402
    _ALWAYS,
    _COLUMNS,
    _FEATURE_KEY,
    _JSON_SUFFIX,
    _LIST_ELEMENT,
    _MAKE_HEADING,
    _MAKE_KEY,
    _SIZE_UNITS,
    _all_rows,
    _feature_rows,
    _first_span,
    _is_template,
    env_unjudged,
    feature_findings,
    gate_tests,
    json_configs,
    json_heading_findings,
    json_key_paths,
    json_row_findings,
    section_rows,
    shared_script_modules,
    size_unit_findings,
)

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

derived = gate.derived
features = gate.features
inventory = gate.inventory
manifest = gate.manifest
sections = gate.sections
settings = gate.settings


# Every spelling of a size unit, the plural before its singular.
_UNIT_WORDS = [
    unit
    for long, short in (
        ("kibibyte", "KiB"),
        ("mebibyte", "MiB"),
        ("gibibyte", "GiB"),
        ("kilobyte", "KB"),
        ("megabyte", "MB"),
        ("gigabyte", "GB"),
    )
    for unit in (long + "s", long, short)
]


@pytest.mark.parametrize(
    ("suffix", "binary", "decimal"),
    [
        ("_kb", "kibibytes", "kilobytes"),
        ("_kb", "KiB", "KB"),
        ("_mb", "mebibytes", "megabytes"),
        ("_mb", "MiB", "MB"),
        ("_gb", "gibibytes", "gigabytes"),
        ("_gb", "GiB", "GB"),
    ],
)
def test_a_size_row_with_a_decimal_or_missing_unit_is_one_finding(
    settings, sections, suffix, binary, decimal
):
    doc, _text = settings
    rows, errs = _all_rows(doc, sections)
    victim = next(row for row in rows if row["key"].endswith(tuple(_SIZE_UNITS)))
    assert not errs, errs
    # Mutate a real row's cells, so the proof also exercises the table reader.
    good = {}
    for col in _COLUMNS:
        good[col] = victim[col]
        for unit in _UNIT_WORDS:
            good[col] = good[col].replace(unit, "")
    key = victim["key"][:-3] + suffix
    good["Key"] = "`%s`" % key
    good["Valid values"] = binary
    table = "\n".join(
        [
            "| " + " | ".join(_COLUMNS) + " |",
            "| " + " | ".join("---" for _ in _COLUMNS) + " |",
            "| " + " | ".join(good[col] for col in _COLUMNS) + " |",
        ]
    )
    baseline = {"size settings": table}
    assert size_unit_findings(doc, baseline) == []
    for unit in (
        decimal,
        "",
        "MiB" if suffix != "_mb" else "GiB",
        binary + " and " + decimal,
    ):
        planted = {
            heading: body.replace(binary, unit) for heading, body in baseline.items()
        }
        findings = size_unit_findings(doc, planted)
        assert len(findings) == 1, findings
        assert key in findings[0]


def test_a_json_config_without_its_section_is_one_finding(settings, sections):
    doc, _text = settings
    configs = json_configs()
    # Measured from the findings already there, so a real drift fails the
    # coverage test alone.
    base = len(json_heading_findings(doc, sections, configs))
    victim = next(c for c in reversed(configs) if c in sections)
    dropped = {h: b for h, b in sections.items() if h != victim}
    assert len(json_heading_findings(doc, dropped, configs)) == base + 1
    extra = dict(sections, **{"config/unread%s" % _JSON_SUFFIX: ""})
    assert len(json_heading_findings(doc, extra, configs)) == base + 1


def test_a_settings_key_listed_twice_is_one_finding(settings, sections):
    doc, _text = settings
    body = sections[_MAKE_HEADING]
    rows, findings = section_rows(doc, sections, _MAKE_HEADING)
    assert rows, findings
    line = _row_line(body, rows[-1]["key"])
    # The copy goes first, so a dict that kept the last row would keep the
    # real one and judge nothing wrong.
    copy = line.replace(rows[-1]["Default"], " `changed` ", 1)
    planted = body.replace(line, copy + "\n" + line, 1)
    got, found = section_rows(doc, {_MAKE_HEADING: planted}, _MAKE_HEADING)
    assert len(found) == len(findings) + 1, found
    assert [r["key"] for r in got] == [r["key"] for r in rows]


def _row_line(text, key):
    return next(
        ln
        for ln in text.split("\n")
        if ln.startswith("|") and _first_span(ln.split("|")[1]) == key
    )


def _single_leaf_path(paths, keys):
    """A path of two or more segments, listed by a row of its own literal key,
    that is its parent's only child of that depth, so a `<name>` row beside it
    overlaps it and nothing else."""
    for path in sorted(paths):
        if len(path) < 2 or _LIST_ELEMENT in path or ".".join(path) not in keys:
            continue
        siblings = [p for p in paths if len(p) == len(path) and p[:-1] == path[:-1]]
        if siblings == [path]:
            return path
    return None


def test_an_unlisted_or_doubly_listed_key_is_one_finding(settings, sections):
    doc, _text = settings
    candidates = []
    for heading in json_configs():
        if (_ROOT / heading).is_file():
            paths = json_key_paths(
                json.loads((_ROOT / heading).read_text(encoding="utf-8"))
            )
            rows, _ = section_rows(doc, sections, heading)
            victim = _single_leaf_path(paths, {row["key"] for row in rows})
            if victim:
                candidates.append((heading, paths, victim))
    assert candidates, "no key path to plant against -- zero items"
    heading, paths, victim = candidates[0]
    rows, _ = section_rows(doc, sections, heading)
    assert json_row_findings(doc, heading, rows, paths, exhaustive=True) == []
    key = ".".join(victim)
    line = _row_line(sections[heading], key)
    planted = {
        "dropped": sections[heading].replace(line + "\n", ""),
        "overlapped": sections[heading].replace(
            line,
            line
            + "\n"
            + line.replace("`%s`" % key, "`%s.<name>`" % ".".join(victim[:-1]), 1),
        ),
        "unknown": sections[heading].replace(
            line, line + "\n" + line.replace("`%s`" % key, "`%s.nope`" % victim[0], 1)
        ),
    }
    for label, section in planted.items():
        got, errs = section_rows(doc, {heading: section}, heading)
        findings = errs + json_row_findings(doc, heading, got, paths, exhaustive=True)
        assert len(findings) == 1, (label, findings)


def test_an_unjudged_use_of_the_environment_is_a_finding_unless_its_file_is_excused(
    tmp_path,
):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "child.py").write_text(
        "import os\nenv = dict(os.environ)\n", encoding="utf-8"
    )
    (tmp_path / "scripts" / "named.py").write_text(
        "import os\nh = os.environ.get('HOME')\n", encoding="utf-8"
    )
    found = env_unjudged(tmp_path, {})
    assert len(found) == 1, found
    assert found[0].startswith("scripts/child.py:2: "), found
    assert "whole-environment" in found[0], found
    excused = {
        "config_reads": {
            "generic": {"scripts/child.py": {"reason": "builds an env", "sites": 1}}
        }
    }
    assert env_unjudged(tmp_path, excused) == []


def test_a_feature_dropped_invented_or_mislabelled_is_one_finding(
    features, derived, manifest, inventory
):
    doc, _text = features
    readers, labels, _counts = derived
    rows, _ = _feature_rows(features)
    exhaustive = _is_template(inventory)
    # Each twin is measured from the findings the catalogue already has, so a
    # project's own drift fails the catalogue test alone, not this one too.
    base = len(feature_findings(doc, rows, readers, labels, exhaustive))
    victim = _MAKE_KEY % entry_policy(manifest)["gate_target"]
    assert victim in readers, "the gate target %s is no annotated target" % victim
    dropped = [r for r in rows if r["key"] != victim]
    assert len(feature_findings(doc, dropped, readers, labels, exhaustive)) == base + 1
    row = next(r for r in rows if r["key"] == victim)
    invented = _MAKE_KEY % ("%s-undeclared" % entry_policy(manifest)["gate_target"])
    assert invented not in readers
    extra = dict(row, key=invented, Ships=_ALWAYS)
    assert (
        len(feature_findings(doc, [*rows, extra], readers, labels, exhaustive))
        == base + 1
    )
    # Twin: in a generated project a row Ships prunes is not a finding; in the
    # template every derived-shaped row must name something. The strict judge is
    # measured as a delta: a generated project already holds rows its answers
    # pruned, which the strict judge counts and the project's own judge does not.
    pruned = dict(extra, Ships="when x")
    assert (
        feature_findings(doc, [*rows, pruned], readers, labels, exhaustive=False) == []
    )
    strict = len(feature_findings(doc, rows, readers, labels, exhaustive=True))
    assert (
        len(feature_findings(doc, [*rows, pruned], readers, labels, exhaustive=True))
        == strict + 1
    )
    label = labels[victim]
    other = "[local]" if label != "[local]" else "[tree]"
    flipped = [
        dict(r, Feature=r[_FEATURE_KEY].replace("`%s`" % label, "`%s`" % other))
        if r is row
        else r
        for r in rows
    ]
    assert len(feature_findings(doc, flipped, readers, labels, exhaustive)) == base + 1


def _write(root, relpath, text):
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_gate_tests_and_shared_script_modules_are_derived(tmp_path):
    # A planted tree: one module a script imports, one a non-script module
    # imports by its dotted name, one only a test imports, one nobody imports,
    # and gate-shaped test files inside and outside the gate directory.
    _write(
        tmp_path,
        st.CONFIG,
        json.dumps(
            {
                st.LAYERS_BLOCK: {
                    "search_roots": ["", "scripts/", "tests/"],
                    "order": [["scripts"], ["models"], ["tests"]],
                }
            }
        ),
    )
    _write(tmp_path, "scripts/lib.py", "X = 1\n")
    _write(tmp_path, "scripts/user.py", "import lib\n")
    _write(tmp_path, "scripts/kernel.py", "Y = 1\n")
    _write(tmp_path, "models/adapter.py", "from scripts import kernel\n")
    _write(tmp_path, "scripts/test_only.py", "Z = 1\n")
    _write(tmp_path, "tests/unit/test_x.py", "import test_only\n")
    _write(tmp_path, "scripts/alone.py", "W = 1\n")
    _write(tmp_path, "tests/integration/test_a_gate.py", "\n")
    _write(tmp_path, "tests/integration/test_b.py", "\n")
    _write(tmp_path, "tests/integration/sub/test_c_gate.py", "\n")
    _write(tmp_path, "tests/unit/test_d_gate.py", "\n")
    assert gate_tests(tmp_path) == {"tests/integration/test_a_gate.py"}
    assert shared_script_modules(tmp_path) == {"scripts/lib.py", "scripts/kernel.py"}


@pytest.mark.parametrize("sites", [1, 3])
def test_settings_generic_site_count_drift_is_red(tmp_path, sites):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "child.py").write_text(
        "import os\nos.environ[first]\nos.environ[second]\n", encoding="utf-8"
    )
    manifest = {
        "config_reads": {
            "generic": {"scripts/child.py": {"reason": "builds env", "sites": sites}}
        }
    }
    found = env_unjudged(tmp_path, manifest)
    assert len(found) == 2, found
    assert "scripts/child.py:2:" in found[0]
    assert "scripts/child.py:3:" in found[1]
