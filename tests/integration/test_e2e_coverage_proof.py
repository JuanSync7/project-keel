"""
title: Integration — the end-to-end coverage gate catches each planted fault
kind: tests
layer: n/a
summary: Proves that the end-to-end coverage gate catches each planted fault: a route no scenario drives, a stale exemption or one without a reason, a marker on no collected test, and a server the gate cannot read.

Each case plants one fault and expects exactly one more finding. The gate itself,
test_e2e_coverage.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from scripts.pytest_markers import (
    CollectionRule,
    full_rule,
)

import live_server
import optional_deps
import source_tree

_ROOT = Path(__file__).resolve().parents[2]
import test_e2e_coverage as gate
from test_e2e_coverage import (
    _APP_DERIVERS,
    _MANIFEST,
    _UNATTACHED,
    GateError,
    _all_derived,
    _derived,
    _exempt,
    _judged,
    _mcp_servers,
    derive_endpoints,
    derive_mcp,
    derive_proto,
    id_errors,
    load_config,
    named_endpoints,
    route_form_errors,
    scan_markers,
    stale_findings,
    unnamed,
)

pytestmark = pytest.mark.integration

collect_rule = gate.collect_rule


def findings(endpoints, named, exempt, transports, unjudged=()):
    """Every finding, sorted: unnamed endpoints and stale, redundant or
    reasonless markers and exemptions."""
    return sorted(
        unnamed(endpoints, named, exempt)
        + stale_findings(endpoints, named, exempt, transports, unjudged)
    )


def _rest_endpoints():
    found, reason = _derived(str(_ROOT), "rest")
    if reason is not None:
        pytest.skip(reason)
    return set(found)


def _baseline(rule, endpoints=None, named=None, planted=None):
    """The findings over this tree, with *planted* exemptions added on top of
    the ones the project declares: a twin plants one fault, it does not wipe
    the project's own entries."""
    e2e, transports = load_config(_ROOT)
    endpoints = _all_derived(_ROOT)[0] if endpoints is None else endpoints
    named = named_endpoints(_ROOT, rule) if named is None else named
    exempt = dict(_exempt(e2e), **(planted or {}))
    return findings(endpoints, named, exempt, _judged(_ROOT, transports))


def _a_named_endpoint(endpoints, named):
    """One endpoint this tree serves and a scenario names, chosen from the tree
    rather than typed, so the twins hold in any project."""
    both = sorted(set(endpoints) & set(named))
    assert both, "no endpoint is both served and named -- zero items"
    return both[0]


def _write_config(root, mutate):
    data = json.loads((_ROOT / _MANIFEST).read_text(encoding="utf-8"))
    mutate(data)
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / _MANIFEST).write_text(json.dumps(data), encoding="utf-8")
    return root


def _shadow_root(tmp_path, copy):
    """A root that symlinks every top-level entry of the real one except the
    directory *copy* (a relative path), which it copies so a test can plant a
    fault in it without touching the tree."""
    shadow = tmp_path / "root"
    parts = Path(copy).parts
    here, real = shadow, _ROOT
    for depth, part in enumerate(parts):
        here.mkdir(parents=True, exist_ok=True)
        for entry in sorted(real.iterdir()):
            if entry.name in (part, ".git"):
                continue
            (here / entry.name).symlink_to(entry)
        here, real = here / part, real / part
        if depth == len(parts) - 1:
            shutil.copytree(
                str(real), str(here), ignore=shutil.ignore_patterns("__pycache__")
            )
    return shadow


def test_a_planted_route_with_no_scenario_is_exactly_one_more_finding(
    tmp_path, collect_rule
):
    rest = load_config(_ROOT)[1]["available"]["rest"]
    baseline = _baseline(collect_rule)
    shadow = _shadow_root(tmp_path, rest)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(
            '\n\n@app.get("/__planted__")\ndef planted() -> dict:\n'
            '    return {"planted": True}\n'
        )
    planted = derive_endpoints(shadow, "rest")
    endpoints = (_all_derived(_ROOT)[0] - _rest_endpoints()) | planted
    after = _baseline(collect_rule, endpoints=endpoints)
    added = sorted(set(after) - set(baseline))
    assert len(after) == len(baseline) + 1, after
    assert len(added) == 1 and "`rest GET /__planted__`" in added[0], added
    assert '@pytest.mark.endpoint("rest GET /__planted__")' in added[0], added


def test_a_stale_exemption_is_red(collect_rule):
    baseline = _baseline(collect_rule)
    after = _baseline(collect_rule, planted={"rest GET /no-such-route": "r"})
    added = sorted(set(after) - set(baseline))
    assert len(after) == len(baseline) + 1, after
    assert added[0].startswith("stale exemption `rest GET /no-such-route`"), added


def test_a_redundant_or_reasonless_exemption_is_red(collect_rule):
    endpoints = _rest_endpoints() | _all_derived(_ROOT)[0]
    named = named_endpoints(_ROOT, collect_rule)
    baseline = _baseline(collect_rule, endpoints=endpoints, named=named)

    target = _a_named_endpoint(endpoints, named)

    redundant = _baseline(
        collect_rule, endpoints=endpoints, named=named, planted={target: "r"}
    )
    added = sorted(set(redundant) - set(baseline))
    assert len(redundant) == len(baseline) + 1, redundant
    assert added[0].startswith("redundant exemption `%s`" % target), added

    without = {k: v for k, v in named.items() if k != target}
    base_without = _baseline(collect_rule, endpoints=endpoints, named=without)
    reasonless = _baseline(
        collect_rule, endpoints=endpoints, named=without, planted={target: " "}
    )
    added = sorted(set(reasonless) - set(base_without))
    assert len(reasonless) == len(base_without) + 1, reasonless
    assert added[0].startswith("reasonless exemption `%s`" % target), added


def _copy_scenarios(tmp_path):
    """A root with the real config and a copy of the scenario dir only."""
    e2e, _transports = load_config(_ROOT)
    root = _write_config(tmp_path / "root", lambda data: None)
    shutil.copytree(
        str(_ROOT / e2e["scenario_dir"]),
        str(root / e2e["scenario_dir"]),
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return root, root / e2e["scenario_dir"]


def test_a_marker_naming_no_endpoint_is_red(tmp_path, collect_rule):
    root, scenarios = _copy_scenarios(tmp_path)
    (scenarios / "test_gone.py").write_text(
        "import pytest\n\n\n@pytest.mark.endpoint('rest GET /gone')\n"
        "def test_gone():\n    pass\n",
        encoding="utf-8",
    )
    baseline = _baseline(collect_rule)
    after = _baseline(collect_rule, named=named_endpoints(root, collect_rule))
    added = sorted(set(after) - set(baseline))
    assert len(after) == len(baseline) + 1, after
    assert added[0].startswith(
        "stale marker `rest GET /gone` at tests/e2e/test_gone.py:4"
    )


@pytest.mark.parametrize(
    "where, source, expected",
    [
        (
            "tests/e2e/test_x.py",
            "ID = 'rest GET /health'\n@pytest.mark.endpoint(ID)\n",
            "one string literal",
        ),
        (
            "tests/e2e/test_x.py",
            "N = 'health'\n@pytest.mark.endpoint(f'rest GET /{N}')\n",
            "one string literal",
        ),
        (
            "tests/integration/test_x.py",
            "@pytest.mark.endpoint('rest GET /health')\n",
            "outside tests/e2e",
        ),
        (
            "tests/e2e/test_x.py",
            "@pytest.mark.endpoint('soap X')\n",
            "not in `transports.available`",
        ),
        (
            "tests/e2e/test_x.py",
            "@pytest.mark.endpoint('rest get /health')\n",
            "not an id",
        ),
        (
            "tests/e2e/test_x.py",
            "@pytest.mark.endpoint('rest GET /health ')\n",
            "is not `<transport> <endpoint>`",
        ),
        (
            "tests/e2e/test_x.py",
            "pytestmark = pytest.mark.endpoint\n",
            "bare `endpoint`",
        ),
    ],
    ids=[
        "name-arg",
        "f-string",
        "outside-scenario-dir",
        "unknown-transport",
        "lower-case-method",
        "trailing-space",
        "bare-marker",
    ],
)
def test_a_marker_the_gate_cannot_read_is_red(
    tmp_path, where, source, expected, collect_rule
):
    root, _scenarios = _copy_scenarios(tmp_path)
    target = root / where
    target.parent.mkdir(parents=True, exist_ok=True)
    body = "import pytest\n\n" + source + "def test_x():\n    pass\n"
    target.write_text(body, encoding="utf-8")
    line = source.count("\n")  # the marker sits on the source's last line
    _named, errors = scan_markers(root, collect_rule)
    assert len(errors) == 1, errors
    assert errors[0].startswith("%s:%d: " % (where, line + 2)), errors
    assert expected in errors[0], errors
    with pytest.raises(GateError) as caught:
        named_endpoints(root, collect_rule)
    assert where in str(caught.value), str(caught.value)


@pytest.mark.parametrize(
    "fault",
    [
        "\n@app.websocket('/ws')\nasync def ws(socket):\n    pass\n",
        "\napp.mount('/static', app)\n",
        "\n@app.get('/h', include_in_schema=False)\ndef hidden() -> dict:\n    return {}\n",
        "\nFLAG = True\n@app.get('/h', include_in_schema=FLAG)\ndef hidden() -> dict:\n    return {}\n",
    ],
    ids=["websocket", "mount", "hidden-literal", "hidden-name"],
)
def test_a_route_form_the_gate_cannot_derive_is_red(tmp_path, fault):
    rest = load_config(_ROOT)[1]["available"]["rest"]
    copy = tmp_path / "rest"
    shutil.copytree(
        str(_ROOT / rest), str(copy), ignore=shutil.ignore_patterns("__pycache__")
    )
    assert route_form_errors(tmp_path, copy) == []
    app = copy / "app.py"
    before = app.read_text(encoding="utf-8")
    app.write_text(before + fault, encoding="utf-8")
    errors = route_form_errors(tmp_path, copy)
    assert len(errors) == 1, errors
    assert "route form the gate cannot derive" in errors[0], errors
    path, line, _message = errors[0].split(":", 2)
    assert path == "rest/app.py", errors
    planted_line = (
        before.count("\n")
        + next(n for n, text in enumerate(fault.split("\n")) if "app." in text)
        + 1
    )
    assert int(line) == planted_line, (errors, planted_line)


@pytest.mark.parametrize(
    "source, line",
    [
        ("_UNUSED = pytest.mark.endpoint('rest GET /health')\n", 3),
        (
            "if False:\n    @pytest.mark.endpoint('rest GET /health')\n"
            "    def test_never():\n        pass\n",
            4,
        ),
        ("@pytest.mark.endpoint('rest GET /health')\ndef helper():\n    pass\n", 3),
        (
            "@pytest.mark.endpoint('rest GET /health')\nclass Helper:\n"
            "    def test_x(self):\n        pass\n",
            3,
        ),
        (
            "def test_outer():\n    @pytest.mark.endpoint('rest GET /health')\n"
            "    def test_inner():\n        pass\n",
            4,
        ),
        (
            "@pytest.mark.parametrize('x', [pytest.param(1, "
            "marks=pytest.mark.endpoint('rest GET /health'))])\n"
            "def test_x(x):\n    pass\n",
            3,
        ),
    ],
    ids=[
        "unused-variable",
        "if-false",
        "helper-function",
        "helper-class",
        "nested-function",
        "param-marks",
    ],
)
def test_a_marker_attached_to_no_collected_test_is_red(
    tmp_path, collect_rule, source, line
):
    root, scenarios = _copy_scenarios(tmp_path)
    (scenarios / "test_x.py").write_text("import pytest\n\n" + source, encoding="utf-8")
    named, errors = scan_markers(root, collect_rule)
    assert len(errors) == 1, errors
    assert errors[0].startswith("tests/e2e/test_x.py:%d: " % line), errors
    assert _UNATTACHED in errors[0], errors
    assert not [w for ws in named.values() for w in ws if "test_x.py" in w], named


def test_a_marker_on_a_collected_test_names_its_endpoint(tmp_path, collect_rule):
    root, scenarios = _copy_scenarios(tmp_path)
    (scenarios / "test_x.py").write_text(
        "import pytest\n\n"
        "pytestmark = [pytest.mark.e2e, pytest.mark.endpoint('rest GET /a')]\n\n\n"
        "@pytest.mark.endpoint('rest GET /b')\n"
        "class TestThings:\n"
        "    pytestmark = pytest.mark.endpoint('rest GET /c')\n\n"
        "    @pytest.mark.endpoint('rest GET /d')\n"
        "    def test_one(self):\n        pass\n\n\n"
        "@pytest.mark.endpoint('rest GET /e')\n"
        "async def test_two():\n    pass\n",
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    assert errors == [], errors
    mine = {
        e: ws for e, ws in named.items() if any("tests/e2e/test_x.py" in w for w in ws)
    }
    assert sorted(mine) == ["rest GET /%s" % c for c in "abcde"], named


@pytest.mark.parametrize(
    "source, credited",
    [
        ("pytestmark = pytest.mark.endpoint('rest GET /sample')\n", False),
        (
            "@pytest.mark.endpoint('rest GET /sample')\n"
            "class TestEmpty:\n    def helper(self): pass\n",
            False,
        ),
        (
            "class TestEmpty:\n"
            "    pytestmark = pytest.mark.endpoint('rest GET /sample')\n",
            False,
        ),
        (
            "pytestmark: object = pytest.mark.endpoint('rest GET /sample')\n"
            "def test_one(): pass\n",
            True,
        ),
        (
            "class TestBox:\n"
            "    pytestmark: object = pytest.mark.endpoint('rest GET /sample')\n"
            "    def test_one(self): pass\n",
            True,
        ),
    ],
    ids=[
        "empty-module",
        "empty-class",
        "empty-class-mark",
        "annotated-module",
        "annotated-class",
    ],
)
def test_endpoint_scope_requires_a_collected_test(
    tmp_path: Path, collect_rule: CollectionRule, source: str, *, credited: bool
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_scope.py"
    target.parent.mkdir(parents=True)
    target.write_text("import pytest\n" + source, encoding="utf-8")
    named, errors = scan_markers(root, collect_rule)
    if credited:
        assert named == {
            "rest GET /sample": [
                "tests/e2e/test_scope.py:2"
                if source.startswith("pytestmark")
                else "tests/e2e/test_scope.py:3"
            ]
        }
        assert errors == []
    else:
        assert named == {}
        assert len(errors) == 1 and _UNATTACHED in errors[0], errors


@pytest.mark.parametrize(
    "source",
    [
        "class Base:\n    def test_one(self): pass\n"
        "@pytest.mark.skip\nclass TestChild(Base): pass\n",
        "class Base:\n    @pytest.mark.skip\n    def test_one(self): pass\n"
        "class TestChild(Base): pass\n",
        "pytestmark = [pytest.mark.endpoint('rest GET /sample'), pytest.mark.skip]\n"
        "class Base:\n    def test_one(self): pass\nclass TestChild(Base): pass\n",
        "pytest.skip('off', allow_module_level=True)\n"
        "class Base:\n    def test_one(self): pass\nclass TestChild(Base): pass\n",
        "@unittest.skip('off')\nclass TestChild(unittest.TestCase):\n"
        "    def test_one(self): pass\n",
        "class TestChild(unittest.TestCase): pass\n",
        "from helper import TestClient\n",
        "from helper import make\ntest_client = make()\n",
        "from helper import Base\nclass TestChild(Base): pass\n",
        "class First:\n    test_one = None\n"
        "class Second:\n    def test_one(self): pass\n"
        "class TestChild(First, Second): pass\n",
        "class Base:\n    __test__ = False\n    def test_one(self): pass\n"
        "class TestChild(Base):\n    def test_two(self): pass\n",
    ],
    ids=[
        "class-skip",
        "method-skip",
        "module-mark",
        "module-skip",
        "skipped-testcase",
        "empty-testcase",
        "imported-nontest",
        "assigned-nontest",
        "imported-base",
        "mro-shadow",
        "inherited-test-false",
    ],
)
def test_endpoint_scope_requires_proven_running_tests(tmp_path, collect_rule, source):
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_scope.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import pytest\nimport unittest\n"
        "pytestmark = pytest.mark.endpoint('rest GET /sample')\n" + source,
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    assert named == {}
    assert errors


@pytest.mark.parametrize("placement", ["decorator", "class", "module"])
def test_endpoint_scope_includes_inherited_tests(
    tmp_path: Path, collect_rule: CollectionRule, placement: str
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_inherited.py"
    target.parent.mkdir(parents=True)
    source = "import pytest\nclass Base:\n    def test_one(self): pass\n"
    mark = "pytest.mark.endpoint('rest GET /sample')"
    if placement == "module":
        source += "pytestmark = %s\n" % mark
    if placement == "decorator":
        source += "@%s\n" % mark
    source += "class TestChild(Base):\n"
    source += "    pytestmark = %s\n" % mark if placement == "class" else "    pass\n"
    target.write_text(source, encoding="utf-8")
    named, errors = scan_markers(root, collect_rule)
    assert set(named) == {"rest GET /sample"}
    assert errors == []


@pytest.mark.parametrize(
    "location, files, norecurse, venv, credited, explanation",
    [
        ("helpers.py", ("test_*.py",), (), False, False, "python_files"),
        ("test_sample.py", ("case_*.py",), (), False, False, "python_files"),
        ("case_sample.py", ("case_*.py",), (), False, True, ""),
        ("test_sample.py", ("tests/e2e/*.py",), (), False, True, ""),
        ("scen.py", ("e2e/*.py",), (), False, True, ""),
        (
            "omitted/test_sample.py",
            ("*.py",),
            ("omitted",),
            False,
            False,
            "pytest skips",
        ),
        ("environment/test_sample.py", ("*.py",), (), True, False, "pytest skips"),
    ],
    ids=[
        "helper-file",
        "renamed-files-excluded",
        "renamed-files-collected",
        "path-pattern",
        "suffix-path-pattern",
        "norecursedirs",
        "virtualenv",
    ],
)
def test_endpoint_files_follow_pytest_collection(
    *,
    tmp_path: Path,
    collect_rule: CollectionRule,
    location: str,
    files: tuple[str, ...],
    norecurse: tuple[str, ...],
    venv: bool,
    credited: bool,
    explanation: str,
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e" / location
    target.parent.mkdir(parents=True)
    if venv:
        (target.parent / "pyvenv.cfg").write_text("", encoding="utf-8")
    target.write_text(
        "import pytest\n@pytest.mark.endpoint('rest GET /sample')\n"
        "def test_one(): pass\n",
        encoding="utf-8",
    )
    rule = collect_rule._replace(files=files, norecurse=norecurse)
    named, errors = scan_markers(root, rule)
    if credited:
        assert named == {"rest GET /sample": ["tests/e2e/%s:2" % location]}
        assert errors == []
    else:
        assert named == {}
        assert len(errors) == 1 and explanation in errors[0], errors


@pytest.mark.parametrize(
    "source, credited",
    [
        ("@pytest.mark.skip\ndef test_one(): pass\n", False),
        ("@pytest.mark.skip(reason='off')\ndef test_one(): pass\n", False),
        ("@pytest.mark.xfail(run=False)\ndef test_one(): pass\n", False),
        ("pytestmark = pytest.mark.skip\ndef test_one(): pass\n", False),
        ("@pytest.mark.skip\nclass TestBox:\n    def test_one(self): pass\n", False),
        (
            "@pytest.mark.skip\nclass Base: pass\nclass TestBox(Base):\n    def test_one(self): pass\n",
            False,
        ),
        ("pytest.skip('off', allow_module_level=True)\ndef test_one(): pass\n", False),
        ("@pytest.mark.parametrize('x', [])\ndef test_one(x): pass\n", False),
        (
            "@pytest.mark.parametrize('x', [pytest.param(1, marks=pytest.mark.skip)])\ndef test_one(x): pass\n",
            False,
        ),
        ("@pytest.mark.skip\ndef test_off(): pass\ndef test_live(): pass\n", True),
        ("@pytest.mark.xfail\ndef test_one(): pass\n", False),
        (
            "@pytest.mark.xfail(False, run=False, reason='live')\ndef test_one(): pass\n",
            True,
        ),
        (
            "pytestmark = pytest.mark.xfail(run=False)\n@pytest.mark.xfail\ndef test_one(): pass\n",
            False,
        ),
        (
            "@pytest.mark.parametrize('x', [pytest.param(1, marks=pytest.mark.skip), 2])\ndef test_one(x): pass\n",
            True,
        ),
        ("@pytest.mark.skipif(FAST)\ndef test_one(): pass\n", False),
        ("def test_one(self): pytest.importorskip('x')\n", False),
        ("def test_one(self): ready()\n", False),
        ("@pytest.mark.skipif(FAST)\ndef test_a(): pass\ndef test_b(): pass\n", True),
        (
            "def test_one(self): optional_deps.importorskip('f', extra='transport')\n",
            True,
        ),
    ],
    ids=[
        "bare-skip",
        "skip-call",
        "xfail-false-run",
        "module-skip",
        "class-skip",
        "base-skip",
        "module-level-skip",
        "empty-parameters",
        "skipped-parameters",
        "live-sibling",
        "running-xfail",
        "false-xfail",
        "closest-xfail",
        "live-parameter",
        "skipif",
        "skip-in-body",
        "skip-in-helper",
        "always-run-sibling",
        "extra-the-project-owes",
    ],
)
def test_endpoint_markers_require_a_source_visible_running_test(
    tmp_path: Path, collect_rule: CollectionRule, source: str, *, credited: bool
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_running.py"
    target.parent.mkdir(parents=True)
    module_skip = ""
    if source.startswith("pytest.skip("):
        module_skip, source = source.split("\n", 1)
        module_skip += "\n"
    target.write_text(
        "import pytest\n" + module_skip + "@pytest.mark.endpoint('rest GET /sample')\n"
        "class TestScenario:\n"
        + "".join("    " + line + "\n" for line in source.splitlines())
        + "import optional_deps\ndef ready(): pytest.skip('not here')\n",
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    if credited:
        assert named == {"rest GET /sample": ["tests/e2e/test_running.py:2"]}
        assert errors == []
    else:
        assert named == {}
        assert len(errors) == 1, errors
        assert "cannot run" in errors[0] or "may be skipped" in errors[0], errors


def test_an_exemption_may_excuse_an_endpoint_only_a_skippable_test_names(
    tmp_path: Path, collect_rule: CollectionRule
) -> None:
    root = _write_config(
        tmp_path, lambda data: data["e2e"].update(exempt={"rest GET /sample": "why"})
    )
    target = root / "tests/e2e/test_running.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import pytest\n@pytest.mark.endpoint('rest GET /sample')\n"
        "def test_one(): pytest.skip('off')\n",
        encoding="utf-8",
    )
    assert scan_markers(root, collect_rule) == ({}, [])


_ELSEWHERE = "elsewhere_routes"


@pytest.mark.parametrize(
    "fault, elsewhere, served",
    [
        (
            "\nfrom starlette.responses import PlainTextResponse\n"
            "from starlette.routing import Route\n"
            "app.router.routes.append(Route('/__raw__', lambda r: "
            "PlainTextResponse('x')))\n",
            None,
            "/__raw__",
        ),
        (
            "\n@app.get('/__hidden__', **{'include_in_schema': False})\n"
            "def hidden() -> dict:\n    return {}\n",
            None,
            "/__hidden__",
        ),
        (
            "\nfrom %s import router as _elsewhere\napp.include_router(_elsewhere)\n"
            % _ELSEWHERE,
            "from fastapi import APIRouter\nrouter = APIRouter()\n"
            "@router.get('/__elsewhere__', include_in_schema=False)\n"
            "def hidden() -> dict:\n    return {}\n",
            "/__elsewhere__",
        ),
        (
            "\nfrom %s import install\ninstall(app)\n" % _ELSEWHERE,
            "from fastapi import APIRouter\nrouter = APIRouter()\n"
            "@router.get('/__hidden_router__')\n"
            "def shown() -> dict:\n    return {}\n"
            "def install(app):\n"
            "    app.include_router(router, include_in_schema=False)\n",
            "/__hidden_router__",
        ),
    ],
    ids=["starlette-route", "kwargs-hidden", "imported-hidden", "router-hidden"],
)
def test_a_served_route_the_openapi_document_does_not_list_is_red(
    tmp_path, fault, elsewhere, served
):
    # Each fault is invisible to the syntax pass over the REST directory: the
    # route form is not a call it knows, or it lives in a module outside the
    # directory. The walk over the app the server loads still sees it.
    optional_deps.importorskip("fastapi", extra="transport")
    rest = load_config(_ROOT)[1]["available"]["rest"]
    shadow = _shadow_root(tmp_path, rest)
    if elsewhere is not None:
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / ("%s.py" % _ELSEWHERE)).write_text(elsewhere, encoding="utf-8")
        fault = "\nimport sys\nsys.path.insert(0, %r)\n%s" % (str(outside), fault)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(fault)
    assert route_form_errors(shadow, shadow / rest) == []
    with pytest.raises(GateError) as caught:
        derive_endpoints(shadow, "rest")
    message = str(caught.value)
    assert "`%s`" % served in message, message
    assert message.count("\n") == 0, message  # exactly one finding


def test_an_unknown_source_or_undeclared_transport_is_red(tmp_path):
    def sources(mutate):
        def apply(data):
            mutate(data["e2e"]["sources"])

        return apply

    root = _write_config(tmp_path / "a", sources(lambda s: s.update(rest="graphql")))
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "rest")
    assert "`e2e.sources.rest` is 'graphql'" in str(caught.value), str(caught.value)

    root = _write_config(tmp_path / "b", sources(lambda s: s.pop("mcp")))
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "rest")
    assert "`e2e.sources.mcp` is missing" in str(caught.value), str(caught.value)

    root = _write_config(tmp_path / "c", sources(lambda s: s.update(soap="none")))
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "mcp")
    assert "`e2e.sources.soap` names a transport" in str(caught.value), str(
        caught.value
    )

    def empty_grpc(data):
        # Declared here, so the twin holds in a project that did not choose grpc.
        data["transports"]["available"]["grpc"] = "empty_grpc"
        data["e2e"]["sources"]["grpc"] = "proto"

    root = _write_config(tmp_path / "d", empty_grpc)
    (root / "empty_grpc").mkdir()
    with pytest.raises(GateError, match="derived zero endpoints"):
        derive_endpoints(root, "grpc")

    def empty_mcp(data):
        data["transports"]["available"]["mcp"] = "empty_mcp"

    root = _write_config(tmp_path / "e", empty_mcp)
    (root / "empty_mcp").mkdir()
    (root / "empty_mcp" / "library.py").write_text("X = 1\n", encoding="utf-8")
    with pytest.raises(GateError, match="derived zero endpoints"):
        derive_endpoints(root, "mcp")


def _rpc_names(root, proto_dir):
    """Every name after the word `rpc` in the .proto files under *proto_dir*,
    read word by word and not by the parser (comments not stripped, so it may
    only over-count)."""
    names = set()
    for path in sorted(
        source_tree.outside_left_out(root, list(Path(proto_dir).rglob("*.proto")))
    ):
        words = path.read_text(encoding="utf-8").split()
        names.update(
            name.partition("(")[0]
            for word, name in zip(words, words[1:], strict=False)
            if word == "rpc"
        )
    return names


def test_proto_derivation_reads_the_shipped_service_and_rejects_unknown_statements(
    tmp_path,
):
    # Each shipped proto transport (none in a project that did not choose one):
    # every rpc it declares is derived, as a well-formed id. The synthetic
    # files below pin the parser itself.
    e2e, transports = load_config(_ROOT)
    for transport, kind in sorted(e2e["sources"].items()):
        if kind != "proto" or transport not in transports["available"]:
            continue
        proto_dir = _ROOT / transports["available"][transport]
        derived = derive_proto(_ROOT, proto_dir)
        assert derived, "%s derived no rpc" % transport
        assert not [e for d in derived for e in id_errors(d, e2e, transports)]
        assert {d.rsplit("/", 1)[1] for d in derived} <= _rpc_names(_ROOT, proto_dir)

    (tmp_path / "ok.proto").write_text(
        'syntax = "proto3";\n'
        "/* package not.this; */\n"
        "service A {\n"
        "  option deprecated = true;  // service B { rpc Ghost(X) returns (Y); }\n"
        "  rpc One(stream .x.Req) returns (stream Res) {\n"
        '    option (google.api.http) = { get: "/v1/{name}" };\n'
        "  }\n"
        "  ;\n"
        "  rpc Two(Req) returns (Res);\n"
        "}\n"
        "service B { rpc Three(Req) returns (Res); }\n",
        encoding="utf-8",
    )
    assert derive_proto(tmp_path, tmp_path) == {
        "grpc /A/One",
        "grpc /A/Two",
        "grpc /B/Three",
    }

    (tmp_path / "bad.proto").write_text(
        "package p;\nservice S {\n  rpc Ok(A) returns (B);\n  stream Foo;\n}\n",
        encoding="utf-8",
    )
    with pytest.raises(GateError) as caught:
        derive_proto(tmp_path, tmp_path)
    assert "bad.proto:4: service S" in str(caught.value), str(caught.value)


def test_mcp_derivation_asks_each_server_over_stdio_and_times_out_closed(tmp_path):
    e2e, transports = load_config(_ROOT)
    mcp_dir = _ROOT / transports["available"]["mcp"]
    derived = derive_mcp(_ROOT, mcp_dir, e2e)
    assert not [e for d in derived for e in id_errors(d, e2e, transports)]
    # Each server is asked: one serverInfo name per __main__-guarded script.
    servers = {d.split(" ", 1)[1].split("/", 1)[0] for d in derived}
    assert len(servers) == len(_mcp_servers(mcp_dir)) > 0, (servers, derived)

    root = _write_config(tmp_path / "root", lambda data: None)
    servers = tmp_path / "servers"
    servers.mkdir()
    (servers / "hang.py").write_text(
        "import os, sys, time\n"
        "if __name__ == '__main__':\n"
        "    open(sys.argv[0] + '.pid', 'w').write(str(os.getpid()))\n"
        "    time.sleep(120)\n",
        encoding="utf-8",
    )
    with pytest.raises(GateError) as caught:
        derive_mcp(root, servers, dict(e2e, list_timeout_s=1))
    assert "e2e.list_timeout_s" in str(caught.value), str(caught.value)
    with pytest.raises(GateError, match="e2e.list_timeout_s` must be"):
        # The first number of seconds a wait on a child's pipes overflows on.
        derive_mcp(root, servers, dict(e2e, list_timeout_s=2147484))
    pid = int((servers / "hang.py.pid").read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)  # killed with its group, and reaped

    (servers / "hang.py").unlink()
    (servers / "noisy.py").write_text(
        "if __name__ == '__main__':\n    print('starting up')\n", encoding="utf-8"
    )
    with pytest.raises(GateError, match="not JSON-RPC"):
        derive_mcp(root, servers, e2e)


@pytest.mark.parametrize(
    "content, reason",
    [(b"\xff\n", "UnicodeDecodeError"), (b"def broken(:\n", "SyntaxError")],
    ids=["non-utf8", "syntax-error"],
)
def test_an_unreadable_file_below_a_skipped_directory_is_explained(
    tmp_path, pytestconfig, content, reason
):
    root, scenarios = _copy_scenarios(tmp_path)
    rule = full_rule(pytestconfig)._replace(norecurse=("aaa_skipped",))
    skipped = scenarios / "aaa_skipped" / "nested"
    skipped.mkdir(parents=True)
    bad = skipped / "test_bad.py"
    bad.write_bytes(content)
    source = (
        "import pytest\n@pytest.mark.endpoint('rest GET /__skipped__')\n"
        "def test_one(): pass\n"
    )
    (skipped / "test_good.py").write_text(source, encoding="utf-8")
    (scenarios / "test_readable.py").write_text(
        source.replace("/__skipped__", "/__collected__"), encoding="utf-8"
    )
    assert len(list(skipped.glob("*.py"))) == 2
    with pytest.warns(UserWarning, match="unreadable") as explanation:
        named, errors = scan_markers(root, rule)
    assert len(explanation) == 1
    message = str(explanation[0].message)
    assert bad.relative_to(root).as_posix() in message, message
    assert reason in message, message
    assert "pytest skips" in message, message
    assert len(named["rest GET /__collected__"]) == 1, named
    assert "rest GET /__skipped__" not in named, named
    assert len(errors) == 1, errors
    assert "aaa_skipped/nested/test_good.py:2" in errors[0], errors
    assert "pytest skips" in errors[0], errors

    (skipped / "test_good.py").unlink()
    with pytest.warns(UserWarning, match="unreadable"):
        covered = named_endpoints(root, rule)
    assert len(covered["rest GET /__collected__"]) == 1, covered
    collected = scenarios / "test_readable.py"
    collected.write_bytes(content)
    with (
        pytest.warns(UserWarning, match="unreadable"),
        pytest.raises((UnicodeDecodeError, SyntaxError)) as caught,
    ):
        scan_markers(root, rule)
    assert type(caught.value).__name__ == reason


# ------------------------------------------------------------- declared apps

_APP_FASTAPI = (
    "from fastapi import FastAPI\n\n"
    "app = FastAPI()\n\n\n"
    "@app.get('/one')\ndef one() -> dict:\n    return {}\n\n\n"
    "@app.post('/two')\ndef two() -> dict:\n    return {}\n"
)
_APP_FACTORY = (
    "from fastapi import FastAPI\n\n\n"
    "def build():\n    made = FastAPI()\n\n"
    "    @made.get('/built')\n    def built() -> dict:\n        return {}\n\n"
    "    return made\n"
)
_ENTRY = {
    "dir": "second",
    "app": "app:app",
    "factory": False,
    "kind": "fastapi-openapi",
}


def _app_root(tmp_path, apps, files, enabled=()):
    """A scratch project root: the real manifest with `e2e.apps` set to *apps*
    and the transports narrowed to *enabled*, so only the declared apps derive,
    plus *files* (relative path: text)."""

    def mutate(data):
        data["e2e"]["apps"] = apps
        data["transports"]["enabled"] = list(enabled)

    root = _write_config(tmp_path / "root", mutate)
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize("startup", ["event", "lifespan"])
@pytest.mark.parametrize("registration", ["direct", "router"])
def test_a_route_registered_at_startup_without_a_scenario_is_reported(
    tmp_path, startup, registration
):
    optional_deps.importorskip("fastapi", extra="transport")
    source = (
        "from contextlib import asynccontextmanager\n"
        "from fastapi import FastAPI, APIRouter\n\n"
        "def late() -> dict:\n    return {}\n\n"
        "router = APIRouter()\nrouter.add_api_route('/late', late)\n\n"
    )
    register = (
        "app.add_api_route('/late', late)"
        if registration == "direct"
        else "app.include_router(router)"
    )
    if startup == "event":
        source += (
            "app = FastAPI()\n@app.on_event('startup')\n"
            "async def start():\n    %s\n" % register
        )
    else:
        source += (
            "@asynccontextmanager\nasync def lifespan(app):\n"
            "    %s\n    yield\n\napp = FastAPI(lifespan=lifespan)\n" % register
        )
    source += "\n@app.get('/early')\ndef early() -> dict:\n    return {}\n"
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    endpoints = derive_endpoints(root, "second")
    assert endpoints == {"second GET /early", "second GET /late"}
    got = findings(
        endpoints, {"second GET /early": ["test_early.py:1"]}, {}, {"second"}
    )
    assert len(got) == 1 and "`second GET /late`" in got[0], got


@pytest.mark.parametrize("startup", ["event", "lifespan"])
def test_a_declared_app_whose_lifespan_fails_is_red(tmp_path, startup):
    optional_deps.importorskip("fastapi", extra="transport")
    source = _APP_FASTAPI
    if startup == "event":
        source += (
            "\n@app.on_event('startup')\nasync def start():\n"
            "    raise RuntimeError('startup refused')\n"
        )
    else:
        source += (
            "\nfrom contextlib import asynccontextmanager\n"
            "@asynccontextmanager\nasync def lifespan(app):\n"
            "    raise RuntimeError('startup refused')\n    yield\n"
            "app.router.lifespan_context = lifespan\n"
        )
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    with pytest.raises(GateError, match="(?s)second.*startup refused"):
        derive_endpoints(root, "second")


@pytest.mark.parametrize("path", ["/files/{name:path}", "/items/{id:int}"])
@pytest.mark.parametrize("included", [False, True])
def test_converter_routes_match_their_openapi_paths(tmp_path, path, included):
    optional_deps.importorskip("fastapi", extra="transport")
    source = (
        "from fastapi import FastAPI, APIRouter\napp = FastAPI()\n"
        "router = APIRouter()\n"
        "@%s.get(%r)\ndef item() -> dict:\n    return {}\n"
        % ("router" if included else "app", path)
    )
    if included:
        source += "app.include_router(router, prefix='/v1')\n"
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    expected = "/files/{name}" if "name" in path else "/items/{id}"
    assert derive_endpoints(root, "second") == {
        "second GET " + ("/v1" if included else "") + expected
    }


def test_a_declared_apps_routes_are_derived_under_its_own_name(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path,
        {
            "second": _ENTRY,
            "third": dict(_ENTRY, dir="third", app="app:build", factory=True),
        },
        {"second/app.py": _APP_FASTAPI, "third/app.py": _APP_FACTORY},
    )
    endpoints, skipped, names = _all_derived(root)
    assert endpoints == {
        "second GET /one",
        "second POST /two",
        "third GET /built",
    }, endpoints
    assert not skipped and names == ["second", "third"], (skipped, names)


def test_a_declared_apps_route_with_no_scenario_is_exactly_one_finding(
    tmp_path, collect_rule
):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path,
        {"second": _ENTRY},
        {
            "second/app.py": _APP_FASTAPI,
            "tests/e2e/test_second.py": "import pytest\n\n\n"
            "@pytest.mark.endpoint('second GET /one')\n"
            "def test_one():\n    pass\n",
        },
    )
    endpoints, _skipped, names = _all_derived(root)
    named = named_endpoints(root, collect_rule)
    assert sorted(named) == ["second GET /one"], named
    got = findings(endpoints, named, {}, names)
    assert len(got) == 1 and "`second POST /two`" in got[0], got


@pytest.mark.parametrize(
    "apps, files, message",
    [
        ({"rest": _ENTRY}, {"second/app.py": _APP_FASTAPI}, "names a transport"),
        ({"two words": _ENTRY}, {"second/app.py": _APP_FASTAPI}, "no whitespace"),
        (
            {"second": dict(_ENTRY, extra=1)},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.extra`",
        ),
        (
            {"second": dict(_ENTRY, factory="no")},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.factory` must be a boolean",
        ),
        (
            {"second": dict(_ENTRY, app="app")},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.app` must be `module:attribute`",
        ),
        ({"second": dict(_ENTRY, dir="/abs")}, {}, "`e2e.apps.second.dir`"),
        (
            {"second": dict(_ENTRY, kind="flask")},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.kind` must be one of fastapi-openapi",
        ),
        (
            {"second": {k: v for k, v in _ENTRY.items() if k != "kind"}},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.kind` must be one of fastapi-openapi",
        ),
        ({"second": _ENTRY}, {}, "is not a directory"),
        (
            {"second": _ENTRY},
            {"second/app.py": "from fastapi import FastAPI\napp = FastAPI()\n"},
            "derived zero endpoints",
        ),
    ],
    ids=[
        "collides-with-a-transport",
        "name-with-a-space",
        "unknown-key",
        "factory-not-a-bool",
        "app-not-an-import-path",
        "kind-unknown",
        "kind-missing",
        "dir-not-relative",
        "dir-missing",
        "serves-nothing",
    ],
)
def test_a_declared_app_the_gate_cannot_judge_is_red(tmp_path, apps, files, message):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, apps, files)
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, next(iter(apps)))
    assert message in str(caught.value), str(caught.value)


@pytest.mark.parametrize(
    "fault, served",
    [
        (
            "\n\n@app.get('/h', include_in_schema=False)\ndef hidden() -> dict:\n"
            "    return {}\n",
            "second/app.py:",
        ),
        (
            "\nfrom starlette.responses import PlainTextResponse\n"
            "from starlette.routing import Route\n"
            "app.router.routes.append(Route('/__raw__', lambda r: "
            "PlainTextResponse('x')))\n",
            "`/__raw__`",
        ),
    ],
    ids=["hidden-by-keyword", "starlette-route"],
)
def test_a_route_a_declared_apps_document_cannot_list_is_red(tmp_path, fault, served):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path, {"second": _ENTRY}, {"second/app.py": _APP_FASTAPI + fault}
    )
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    assert served in str(caught.value), str(caught.value)


def test_every_app_kind_the_config_allows_has_one_deriver():
    # The vocabulary is closed in live_server; the gate's table of derivers is
    # keyed by the same words, so a kind cannot be allowed with no deriver.
    assert set(_APP_DERIVERS) == set(live_server.APP_KINDS), (
        sorted(_APP_DERIVERS),
        live_server.APP_KINDS,
    )


def test_a_dir_that_resolves_outside_the_project_is_red(tmp_path):
    # A relative spelling with no `..` can still lead out through a link: the
    # confinement is judged on the resolved path, not on how it is written.
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, {"second": _ENTRY}, {})
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "app.py").write_text(_APP_FASTAPI, encoding="utf-8")
    (root / "second").symlink_to(outside, target_is_directory=True)
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    message = str(caught.value)
    assert "`e2e.apps.second.dir`" in message, message
    assert "outside the project root" in message, message


def test_a_dir_that_is_a_link_inside_the_project_is_derived(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, {"second": _ENTRY}, {"real/app.py": _APP_FASTAPI})
    (root / "second").symlink_to(root / "real", target_is_directory=True)
    assert derive_endpoints(root, "second") == {"second GET /one", "second POST /two"}


def test_an_app_module_named_like_an_imported_module_is_refused(tmp_path):
    # `json` is imported before the app is, so `import json` would hand back the
    # standard library's module and the gate would judge the wrong thing.
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path,
        {"second": dict(_ENTRY, app="json:app")},
        {"second/json.py": _APP_FASTAPI},
    )
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    message = str(caught.value)
    assert "json" in message and "clashes" in message, message
    assert "second" in message, message


_APP_TRIMMED_DOCUMENT = (
    _APP_FASTAPI + "\n_made = app.openapi\n\n\ndef _trimmed() -> dict:\n"
    "    document = _made()\n    document['paths'].pop('/two')\n"
    "    return document\n\n\napp.openapi = _trimmed\n"
)
_APP_PADDED_DOCUMENT = (
    _APP_FASTAPI + "\n_made = app.openapi\n\n\ndef _padded() -> dict:\n"
    "    document = _made()\n    document['paths']['/ghost'] = {'get': {}}\n"
    "    return document\n\n\napp.openapi = _padded\n"
)


@pytest.mark.parametrize(
    "source, finding",
    [
        (_APP_TRIMMED_DOCUMENT, "route `POST /two` is served but the OpenAPI document"),
        (_APP_PADDED_DOCUMENT, "lists `GET /ghost` but the app serves no such route"),
    ],
    ids=["served-but-left-out-of-the-document", "listed-but-not-served"],
)
def test_a_served_route_and_its_document_that_disagree_are_red(
    tmp_path, source, finding
):
    # Derivation reads the app's own OpenAPI document, which an app may cache
    # or rewrite (the installed FastAPI drops its cache when a route is added,
    # so the plants rewrite the document), so what the walk saw served is
    # compared with what it lists.
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    message = str(caught.value)
    assert finding in message, message
    assert message.count("\n") == 0, message  # exactly one finding


def test_the_rest_apps_document_that_leaves_out_a_served_route_is_red(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    rest = load_config(_ROOT)[1]["available"]["rest"]
    shadow = _shadow_root(tmp_path, rest)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(
            "\n_made = app.openapi\n\n\ndef _trimmed() -> dict:\n"
            "    document = _made()\n    document['paths'].pop('/health')\n"
            "    return document\n\n\napp.openapi = _trimmed\n"
        )
    with pytest.raises(GateError) as caught:
        derive_endpoints(shadow, "rest")
    message = str(caught.value)
    assert "route `GET /health` is served but the OpenAPI document" in message, message


@pytest.fixture
def no_framework(monkeypatch):
    """A project that does not serve REST (so it owes no `transport` extra, and
    the dependency guard would skip) on a machine with no FastAPI."""
    monkeypatch.setitem(sys.modules, "fastapi", None)
    monkeypatch.setattr(optional_deps, "served_extras", lambda loaded=None: set())
    monkeypatch.delenv(optional_deps.ENV_VAR, raising=False)


def test_a_declared_app_whose_framework_is_missing_is_red_not_skipped(
    tmp_path, no_framework
):
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": _APP_FASTAPI})
    with pytest.raises(GateError) as caught:
        _all_derived(root)
    message = str(caught.value)
    assert "second" in message and "`fastapi` is not installed" in message, message
    assert "pip install" in message, message  # the fix


def test_a_declared_apps_missing_directory_is_red_when_the_framework_is_missing_too(
    tmp_path, no_framework
):
    root = _app_root(tmp_path, {"second": _ENTRY}, {})
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    assert "is not a directory" in str(caught.value), str(caught.value)


def test_a_declared_app_that_fails_to_import_is_red(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path, {"second": _ENTRY}, {"second/app.py": "raise RuntimeError('boom')\n"}
    )
    with pytest.raises(GateError) as caught:
        _all_derived(root)
    assert "boom" in str(caught.value), str(caught.value)


def test_a_marker_naming_an_undeclared_app_is_red(tmp_path, collect_rule):
    root = _app_root(
        tmp_path,
        {"second": _ENTRY},
        {
            "tests/e2e/test_x.py": "import pytest\n\n\n"
            "@pytest.mark.endpoint('other GET /one')\n"
            "def test_one():\n    pass\n",
        },
    )
    with pytest.raises(GateError) as caught:
        named_endpoints(root, collect_rule)
    assert "names transport 'other'" in str(caught.value), str(caught.value)


# --------------------------------------------- the framework's own docs routes

_OWN_DOCS_ROUTE = (
    "\nfrom starlette.responses import PlainTextResponse\n"
    "from starlette.routing import Route\n"
    "app.router.routes[:] = [\n"
    "    r for r in app.router.routes\n"
    "    if getattr(r, 'path', None) not in "
    "('/openapi.json', '/docs', '/docs/oauth2-redirect', '/redoc')\n"
    "]\n"
    "app.router.routes.append(Route('/docs', lambda r: PlainTextResponse('mine')))\n"
)


def test_a_project_route_at_a_docs_path_is_red_though_the_framework_serves_none(
    tmp_path,
):
    # `FastAPI(openapi_url=None)` serves no docs route yet keeps a default
    # `docs_url`, so the app's settings are not evidence a route at that path is
    # the framework's: the route's own endpoint is.
    optional_deps.importorskip("fastapi", extra="transport")
    rest = load_config(_ROOT)[1]["available"]["rest"]
    shadow = _shadow_root(tmp_path, rest)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(_OWN_DOCS_ROUTE)
    assert route_form_errors(shadow, shadow / rest) == []
    with pytest.raises(GateError) as caught:
        derive_endpoints(shadow, "rest")
    message = str(caught.value)
    assert "route `/docs`" in message, message
    assert message.count("\n") == 0, message  # exactly one finding


@pytest.mark.parametrize(
    "source, credited",
    [
        ("@pytest.fixture\ndef test_client(): pass\n", False),
        ("@pytest.fixture()\ndef test_client(): pass\n", False),
        ("from pytest import fixture as f\n@f\ndef test_client(): pass\n", False),
        ("class TestC:\n    @property\n    def test_a(self): pass\n", False),
        (
            "class B:\n    def test_a(self): pass\nclass TestC(B): pass\nB.__test__ = False\n",
            False,
        ),
        ("class TestC:\n    def test_a(self): pass\nTestC.__test__ = False\n", False),
        ("@pytest.mark.skipif(True, reason='off')\ndef test_a(): pass\n", False),
        ("@unittest.skipIf(True, 'off')\ndef test_a(): pass\n", False),
        ("@unittest.skipUnless(False, 'off')\ndef test_a(): pass\n", False),
        (
            "from helper import Base\nclass TestC(Base):\n    def test_a(self): pass\n",
            True,
        ),
        (
            "from typing import Generic, TypeVar\nT = TypeVar('T')\nclass TestC(Generic[T]):\n    def test_a(self): pass\n",
            True,
        ),
    ],
)
def test_endpoint_review_collection_and_skip_forms(
    tmp_path, collect_rule, source, credited
):
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_review.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import pytest\nimport unittest\n"
        "pytestmark = pytest.mark.endpoint('rest GET /sample')\n"
        + source
        + "\n@pytest.mark.skip\ndef test_off(): pass\n",
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    assert bool(named) is credited
    assert bool(errors) is not credited
