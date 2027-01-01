"""
title: Integration — the pattern-allowlist gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gate on regular expressions catches each planted fault: every way a file can come to use one, and an allowed count that grows, shrinks or goes stale.

The gate itself, test_pattern_allowlist_gate.py, ships to projects; its proof stays in
the template (ADR K-0033). It also holds the counts keel ships to its own files.
"""

import datetime
import json
import sys
from pathlib import Path
from typing import Mapping

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))
import child_env_copy  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402
from exit_codes import ExitCode  # noqa: E402
from test_pattern_allowlist_gate import (  # noqa: E402
    _FILE_CEILING,
    _SITE_CEILING,
    _judged,
    _pattern_inventory,
    reference_sites,
)

import script_copy  # noqa: E402
import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "partial",
    [
        {"showcase": True, "frontend_stack": "astro"},
        {"showcase": True, "frontend_stack": "react-vite"},
        {"showcase": False, "frontend_stack": "react-vite"},
        {"showcase": False, "frontend_stack": "none"},
    ],
)
@pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="not a copier template — this is a generated project",
)
def test_template_records_exactly_the_shipped_exceptions(
    partial: dict[str, object],
) -> None:
    import jinja2
    from test_doc_drift import copier_inventory
    from test_reference_drift import complete_answers, copier_questions, excluded

    inventory = copier_inventory(_ROOT)
    questions = copier_questions(_ROOT)
    answers = complete_answers(questions, partial)
    source = (_ROOT / "config/project.json.jinja").read_text(encoding="utf-8")
    rendered = json.loads(
        jinja2.Environment(undefined=jinja2.StrictUndefined)
        .from_string(source)
        .render(**answers)
    )
    original = config_loader.read(str(_ROOT))["pattern_allowlist"]["allowed"]
    expected = {
        path: entry
        for path, entry in original.items()
        if not excluded(path, inventory["exclude_conditions"], answers)
    }
    assert rendered["pattern_allowlist"]["allowed"] == expected


def pattern_findings(root: Path) -> list[str]:
    """Return all exact-count violations, without changing their tier."""
    additional, stale = _pattern_inventory(root)
    return sorted(additional + stale)


def _project(
    tmp_path: Path,
    sources: dict[str, str],
    allowed: Mapping[str, object] | None = None,
    *,
    template: bool = True,
) -> Path:
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    manifest = {
        "pattern_allowlist": {"allowed": {} if allowed is None else allowed},
        "import_layers": {
            "search_roots": ["", "src/"],
            "order": [["src", "tests", "scripts"]],
        },
        "expiring_tier": {
            "baseline": "config/gate-baseline.json",
            "expires": "2027-01-31",
        },
    }
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")
    if template:
        (root / "copier.yml").write_text("", encoding="utf-8")
    for path, text in sources.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    "text, lines",
    [
        ("import re\nre.search('x', 'y')\n", [2]),
        ("import re as rx\nrx.search('x', 'y', rx.I)\n", [2, 2]),
        ("from re import search as s\ns('x', 'y')\n", [2]),
        ("import re\nrx = re\ns = rx.search\ns('x', 'y')\n", [2, 3, 4]),
        ("from re import search\nf = search\nmap(f, [])\n", [2, 3]),
        ("import re\ndef f():\n    return re.search('x', 'y')\n", [3]),
        ("import re\nclass C:\n    x = re.I\n    re = None\n", [3]),
        ("import re\nclass C:\n    re = None\n    x = re.I\n", []),
        ("import re\nclass C:\n    if flag:\n        re = None\n    x = re.I\n", [5]),
        (
            "import re\nclass C:\n    re = None\n    if flag:\n        re = 1\n"
            "    x = re.I\n",
            [],
        ),
        (
            "import re\nclass C:\n    if flag:\n        def re(): pass\n    x = re.I\n",
            [5],
        ),
        (
            "import re\nclass C:\n    if flag:\n        class re: pass\n    x = re.I\n",
            [5],
        ),
        ("import re\nclass C:\n    flag and (re := 1)\n    x = re.I\n", [4]),
        ("import re\nclass C:\n    re = 1\n    del re\n    x = re.I\n", [5]),
        (
            "import re\nclass C:\n    match flag:\n        case 1:\n"
            "            re = None\n    x = re.I\n",
            [6],
        ),
        (
            "import re\nclass C:\n    try:\n        import fast as re\n"
            "    except ImportError:\n        x = re.I\n",
            [6],
        ),
        (
            "import re\nclass C:\n    re = None\n    def f(self):\n        return re.I\n",
            [5],
        ),
        ("class C:\n    import re\n    def f(self):\n        return re.I\n", []),
        (
            "class C:\n    import re as rx\n"
            "    def f(self, flag=rx.I):\n        return rx.I\n",
            [3],
        ),
        (
            "import re\nclass C:\n    re = None\n    f = lambda: re.I\n"
            "    xs = [re.I for _ in []]\n",
            [4, 5],
        ),
        (
            "def outer():\n    import re\n    class C:\n        re = None\n"
            "        class D:\n            value = re.I\n"
            "        def f(self):\n            return re.I\n",
            [6, 8],
        ),
        ("def f():\n    import re as rx\n    return rx.I\n", [3]),
        ("def f(re):\n    return re.I\n", []),
        ("import re\ndef f(re):\n    return re.I\n", []),
        ("import re\ndef f():\n    re = object()\n    return re.I\n", []),
        ("x = 'import re; re.search(x)'\n# re.match\n", []),
        ("import re\ndef f(x: re.Pattern) -> re.Match:\n    pass\n", [2, 2]),
        (
            "import re\na, b = re.search, re.match\na('x','y'); b('x','y')\n",
            [2, 2, 3, 3],
        ),
        ("import re\ndef f(rx=re):\n    return rx.I\n", [2, 3]),
        ("import re\nf = lambda *, rx=re: rx.I\n", [2, 2]),
        ("import re\nrx = re if flag else object()\nrx.I\n", [2, 3]),
        ("import re\nrx = flag and re\nrx.I\n", [2, 3]),
        ("from re import *\n", []),
        ("from re import *\nsearch('x','y')\nmatch('x','y')\n", [2, 3]),
        ("from re._compiler import compile as c\nc('x', 0)\n", [2]),
        ("import re\nf = lambda re: re.I\n", []),
        ("import re\nf = lambda: re.I\n", [2]),
        ("import re\nx = [re.I for re in []]\nre.I\n", [3]),
        ("import re\nx = [v for v in re.findall('x','y')]\n", [2]),
    ],
)
def test_static_references_count_once_per_use(
    tmp_path: Path, text: str, lines: list[int]
) -> None:
    root = _project(tmp_path, {"src/mod.py": text})
    assert (
        reference_sites(root, ["src/mod.py"], ["", "src/"]).get("src/mod.py", [])
        == lines
    )


@pytest.mark.parametrize(
    "consumer",
    [
        "from pkg import rx\nrx.search('x','y')\n",
        "import pkg\npkg.rx.search('x','y')\n",
        "import pkg as p\np.rx.search('x','y')\n",
        "from pkg import search as s\ns('x','y')\n",
        "from pkg.bridge import s\ns('x','y')\n",
        "import pkg.bridge\npkg.bridge.s('x','y')\n",
        "from pkg.bridge import *\ns('x','y')\n",
    ],
)
def test_reexports_and_aliases_follow_project_imports(
    tmp_path: Path, consumer: str
) -> None:
    sources = {
        "src/pkg/__init__.py": "import re as rx\nfrom re import search\n",
        "src/pkg/bridge.py": "from . import search as s\n",
        "src/consumer.py": consumer,
    }
    root = _project(tmp_path, sources)
    found = reference_sites(root, sorted(sources), ["", "src/"])
    assert found["src/consumer.py"] == [2]


@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_exact_count_refuses_growth_and_requires_shrink(
    tmp_path: Path, count: int
) -> None:
    root = _project(
        tmp_path,
        {"src/mod.py": "import re\n" + "re.search('x','y')\n" * count},
        {"src/mod.py": {"reason": "recognises a token grammar", "sites": 2}},
    )
    findings = pattern_findings(root)
    if count == 2:
        assert findings == []
    elif count > 2:
        assert len(findings) == count
        for line, finding in zip(range(2, count + 2), findings, strict=True):
            assert f"src/mod.py:{line}:" in finding
            assert "beyond its recorded count" in finding
            assert "replace text matching" in finding
    else:
        assert len(findings) == 1 and f"re count is {count}" in findings[0]
        assert "lower" in findings[0]


def test_new_files_are_not_covered_by_another_files_allowance(tmp_path: Path) -> None:
    root = _project(tmp_path, {"src/new.py": "import re\nre.I\n"})
    assert pattern_findings(root)[0].startswith("src/new.py:2:")


def test_removed_and_out_of_scope_entries_are_stale(tmp_path: Path) -> None:
    allowed = {
        path: {"reason": "token grammar", "sites": 1}
        for path in ("src/gone.py", "notes/mod.py")
    }
    root = _project(tmp_path, {"src/live.py": "x = 1\n"}, allowed)
    assert len(pattern_findings(root)) == 2
    assert all("delete the entry" in line for line in pattern_findings(root))


@pytest.mark.parametrize(
    "entry",
    [
        None,
        "reason",
        {},
        {"reason": " ", "sites": 1},
        {"reason": "grammar", "sites": 0},
        {"reason": "grammar", "sites": True},
        {"reason": "grammar", "sites": 1.5},
    ],
)
def test_bad_entries_fail_closed(tmp_path: Path, entry: object) -> None:
    root = _project(tmp_path, {"src/mod.py": "x = 1\n"}, {"src/mod.py": entry})
    with pytest.raises(config_loader.ConfigError, match="pattern_allowlist"):
        pattern_findings(root)


def test_empty_and_unparseable_walks_fail_closed(tmp_path: Path) -> None:
    root = _project(tmp_path, {})
    with pytest.raises(st.SourceTreeError, match="zero items"):
        pattern_findings(root)
    (root / "src").mkdir()
    (root / "src/bad.py").write_text("def broken(\n", encoding="utf-8")
    with pytest.raises(st.SourceTreeError, match="src/bad.py"):
        pattern_findings(root)


def test_inventory_cannot_exceed_its_reviewed_ceiling(tmp_path: Path) -> None:
    root = _project(
        tmp_path,
        {"src/mod.py": "x = 1\n"},
        {"src/mod.py": {"reason": "token grammar", "sites": _SITE_CEILING + 1}},
    )
    with pytest.raises(st.SourceTreeError, match="ceiling"):
        pattern_findings(root)


def test_inventory_cannot_exceed_its_reviewed_file_ceiling(tmp_path: Path) -> None:
    root = _project(
        tmp_path,
        {"src/mod.py": "x = 1\n"},
        {
            f"src/mod{index}.py": {"reason": "token grammar", "sites": 1}
            for index in range(_FILE_CEILING + 1)
        },
    )
    with pytest.raises(st.SourceTreeError, match="file/site ceiling"):
        pattern_findings(root)


def test_generated_project_records_findings_in_the_existing_tier(
    tmp_path: Path,
) -> None:
    import datetime

    root = _project(
        tmp_path, {"api/mod.py": "import re\nre.search('x','y')\n"}, template=False
    )
    findings = pattern_findings(root)
    (root / "config/gate-baseline.json").write_text(
        json.dumps(
            {
                "commit": "template-version",
                "checks": {
                    "pattern-allowlist": [
                        expiring_tier.identity(line) for line in findings
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    before = expiring_tier.judge(
        "pattern-allowlist", findings, str(root), datetime.date(2027, 1, 1)
    )
    assert before.warned == findings and not before.red
    after = expiring_tier.judge(
        "pattern-allowlist", findings, str(root), datetime.date(2027, 1, 31)
    )
    assert after.red and not after.warned
    assert expiring_tier.judge(
        "pattern-allowlist", findings * 2, str(root), datetime.date(2027, 1, 1)
    ).red
    assert expiring_tier.judge(
        "pattern-allowlist", [], str(root), datetime.date(2027, 1, 1)
    ).red


@pytest.mark.parametrize(
    "count, recorded, warned, red, stale",
    [(2, 0, 2, 1, 0), (4, 0, 3, 1, 0), (3, 2, 3, 0, 0)],
    ids=["removed-use", "added-use", "changed-shipped-count"],
)
def test_baseline_identity_survives_count_changes(
    tmp_path: Path, count: int, recorded: int, warned: int, red: int, stale: int
) -> None:
    import datetime

    source = "import re\n" + "re.I\n" * 3
    allowed = (
        {"api/mod.py": {"reason": "recognises a token grammar", "sites": 1}}
        if recorded
        else None
    )
    root = _project(tmp_path, {"api/mod.py": source}, allowed, template=False)
    findings, _ = _pattern_inventory(root)
    (root / "config/gate-baseline.json").write_text(
        json.dumps(
            {
                "commit": "template-version",
                "checks": {
                    "pattern-allowlist": [
                        expiring_tier.identity(line) for line in findings
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    (root / "api/mod.py").write_text("import re\n" + "re.I\n" * count, encoding="utf-8")
    if recorded:
        manifest = config_loader.read(str(root))
        manifest["pattern_allowlist"]["allowed"]["api/mod.py"] = {
            "reason": "recognises a token grammar",
            "sites": recorded,
        }
        (root / "config/project.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
    additional, stale_entries = _pattern_inventory(root)
    verdict = expiring_tier.judge(
        "pattern-allowlist", additional, str(root), datetime.date(2027, 1, 1)
    )
    assert len(verdict.warned) == warned
    assert len(verdict.red) == red
    assert len(stale_entries) == stale
    if count == 2:
        assert "which no finding matches; delete the entry" in verdict.red[0]
    elif count == 4:
        assert verdict.red[0].startswith("api/mod.py:5:")
        assert "does not record it" in verdict.red[0]


def test_a_missing_policy_is_refused(tmp_path: Path) -> None:
    root = _project(tmp_path, {"src/mod.py": "x = 1\n"})
    (root / "config/project.json").write_text("{}", encoding="utf-8")
    with pytest.raises(config_loader.ConfigError, match="pattern_allowlist"):
        pattern_findings(root)


def test_reexport_cycles_converge_without_dropping_provenance(tmp_path: Path) -> None:
    sources = {
        "src/a.py": "from b import rx\nrx.I\n",
        "src/b.py": "from a import rx\nimport re as rx\n",
    }
    root = _project(tmp_path, sources)
    assert reference_sites(root, sorted(sources), ["", "src/"])["src/a.py"] == [2]


def test_a_filename_cannot_move_a_stale_count_into_the_grace_tier(
    tmp_path: Path,
) -> None:
    path = "src/uses re beyond.py"
    root = _project(
        tmp_path,
        {path: "x = 1\n"},
        {path: {"reason": "token grammar", "sites": 1}},
    )
    additional, stale = _pattern_inventory(root)
    assert additional == [] and len(stale) == 1
    assert "delete the entry" in stale[0]


@pytest.mark.parametrize(
    "consumer",
    [
        "from bridge import search\nsearch('x','y')\n",
        "from bridge import *\nsearch('x','y')\n",
    ],
)
def test_wildcard_reexports_retain_regex_provenance(
    tmp_path: Path, consumer: str
) -> None:
    sources = {"src/bridge.py": "from re import *\n", "src/use.py": consumer}
    root = _project(tmp_path, sources)
    assert reference_sites(root, sorted(sources), ["", "src/"])["src/use.py"] == [2]


_USES = "import re\nre.I\nre.M\n"


def test_a_project_s_own_src_is_not_judged_and_the_template_s_is(
    tmp_path: Path,
) -> None:
    sources = {"src/mod.py": _USES}
    project = _project(tmp_path / "project", sources, template=False)
    assert pattern_findings(project) == []
    assert len(pattern_findings(_project(tmp_path / "template", sources))) == 2


def test_a_row_under_src_is_still_held_to_its_count(tmp_path: Path) -> None:
    row = {"src/mod.py": {"reason": "token grammar", "sites": 1}}
    root = _project(tmp_path, {"src/mod.py": _USES}, row, template=False)
    assert len(pattern_findings(root)) == 2


def test_a_project_is_told_the_row_that_turns_the_gate_green(tmp_path: Path) -> None:
    root = _project(tmp_path, {"api/mod.py": _USES}, template=False)
    red = _judged(root)
    assert "only shrinks" not in "\n".join(red)
    row = json.loads("{%s}" % red[-1][red[-1].index('"api/mod.py"') :])
    manifest = config_loader.read(str(root))
    manifest["pattern_allowlist"]["allowed"].update(row)
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert _judged(root) == []


def test_the_template_is_told_no_row(tmp_path: Path) -> None:
    red = _judged(_project(tmp_path, {"api/mod.py": _USES}))
    assert len(red) == 2 and "only shrinks" in red[0]


def test_the_reviewed_ceilings_bind_the_template_alone(tmp_path: Path) -> None:
    rows = {"api/mod.py": {"reason": "token grammar", "sites": 2}}
    rows.update(
        {
            "api/m%d.py" % n: {"reason": "token grammar", "sites": 2}
            for n in range(_FILE_CEILING)
        }
    )
    sources = dict.fromkeys(rows, _USES)
    assert (
        pattern_findings(_project(tmp_path / "project", sources, rows, template=False))
        == []
    )
    with pytest.raises(st.SourceTreeError, match="ceiling"):
        pattern_findings(_project(tmp_path / "template", sources, rows))


def test_a_use_an_earlier_keel_recorded_still_only_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(expiring_tier, "run_today", lambda _root: datetime.date.min)
    root = _project(tmp_path, {"api/mod.py": _USES}, template=False)
    entry = (
        "api/mod.py: uses re beyond its recorded count — replace text matching with "
        "a parser or string operation; the allowlist only shrinks"
    )
    (root / "config/gate-baseline.json").write_text(
        json.dumps({"commit": "v1", "checks": {"pattern-allowlist": [entry] * 2}}),
        encoding="utf-8",
    )
    with pytest.warns(expiring_tier.ExpiringTierWarning) as said:
        assert _judged(root) == []
    assert "only shrinks" not in str(said[0].message)


def _copied_project(tmp_path):
    """The three helpers, the live manifest declaring a packaged copy, and the
    copy the writer made of them. It is a template checkout, whose src/ is judged."""
    root = tmp_path / "copied"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "copier.yml").write_text("", encoding="utf-8")
    script_copy.copy_with_imports(
        root,
        _ROOT,
        [
            "scripts/child_env.py",
            "scripts/config_loader.py",
            "scripts/module_identity.py",
        ],
    )
    manifest = json.loads((_ROOT / "config/project.json").read_text("utf-8"))
    manifest["packaged_child_env"]["path"] = "src/prod/kce"
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert child_env_copy.main([], root=str(root)) == ExitCode.OK
    return root, manifest


def _spoil(root, how):
    """Break the copy's standing: edit it, leave it behind its source, or place
    another file in its folder."""
    if how == "extra":
        (root / "src/prod/kce/scripts/placed.py").write_text(_PLACED, encoding="utf-8")
    else:
        base = "src/prod/kce/" if how == "edited" else ""
        with open(root / (base + "scripts/child_env.py"), "ab") as fh:
            fh.write(b"# one more line\n")


_PLACED = "import re\nre.search('x', 'y')\n"


@pytest.mark.parametrize("how", [None, "edited", "stale", "extra"])
def test_a_packaged_copy_takes_its_sources_allowance_only_while_current(
    tmp_path: Path, how: str | None
) -> None:
    root, _manifest = _copied_project(tmp_path)
    if how:
        _spoil(root, how)
    additional, stale = _pattern_inventory(root)
    in_copy = {line.split(":")[0] for line in additional if line.startswith("src/")}
    want = set()
    if how:
        want = {
            "src/prod/kce/scripts/child_env.py",
            "src/prod/kce/scripts/config_loader.py",
        }
    if how == "extra":
        want.add("src/prod/kce/scripts/placed.py")
    assert in_copy == want, additional
    assert not [line for line in stale if line.startswith("src/prod/")], stale
