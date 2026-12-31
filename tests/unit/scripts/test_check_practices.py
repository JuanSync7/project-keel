"""
title: Unit — scripts.check_practices detectors
kind: tests
layer: n/a
summary: The coding-practices advisor detects DI-inline / isinstance-chain / hot-path / acquire smells generally (over the input class, not one example), and its detectors are pure over an AST.
"""

import ast
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_practices as cp  # noqa: E402
import config_loader  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("ending", ["", "\n"])
def test_a_pragma_is_read_as_a_comment_line(ending):
    assert cp.pragma_lines(
        "# practice-ok: injected dependency" + ending, cp._PRAGMA_RE
    ) == {1: "injected dependency"}


# --- dependency-injection smell ------------------------------------------------


def test_flags_provider_constructed_inline():
    tree = ast.parse("def build():\n    return ChatOpenAI(model='x')\n")
    found = cp.find_di_inline(tree, ["ChatOpenAI", "OpenAI"])
    assert [f["kind"] for f in found] == ["dependency-injection"]


def test_di_solves_the_class_not_one_token():
    """Any REGISTERED provider is caught; an unregistered call is not — the rule
    is 'a token from the registry', not a hardcoded vendor name (CONVENTIONS §18)."""
    tree = ast.parse("x = Anthropic()\n")
    assert cp.find_di_inline(tree, ["Anthropic"])
    assert cp.find_di_inline(tree, ["SomethingElse"]) == []


# --- singledispatch-candidate smell -------------------------------------------


def _chain(n):
    branches = "".join(
        "    %sif isinstance(x, T%d):\n        return %d\n"
        % ("" if i == 0 else "el", i, i)
        for i in range(n)
    )
    return ast.parse("def f(x):\n%s    return None\n" % branches)


def test_flags_three_isinstance_branches_on_one_subject():
    found = cp.find_isinstance_chains(_chain(3))
    assert len(found) == 1 and found[0]["kind"] == "singledispatch-over-isinstance"


def test_two_isinstance_branches_is_fine():
    assert cp.find_isinstance_chains(_chain(2)) == []


def test_different_subjects_are_not_a_chain():
    src = (
        "def f(x, y):\n"
        "    if isinstance(x, int):\n        return 1\n"
        "    elif isinstance(y, str):\n        return 2\n"
        "    elif isinstance(x, float):\n        return 3\n"
        "    return 0\n"
    )
    assert cp.find_isinstance_chains(ast.parse(src)) == []


# --- hot-path / __slots__ smell -----------------------------------------------


def _hotpath(body):
    src = "# hot-path\n" + body
    return ast.parse(src), cp._comment_lines(src, "hot-path")


def test_flags_hot_path_class_without_slots():
    tree, markers = _hotpath(
        "class Chunk:\n    def __init__(self):\n        self.x = 1\n"
    )
    found = cp.find_hotpath_no_slots(tree, markers)
    assert len(found) == 1 and found[0]["kind"] == "slots-hot-path"


def test_hot_path_with_slots_is_clean():
    tree, markers = _hotpath(
        "class Chunk:\n    __slots__ = ('x',)\n    def m(self):\n        return 1\n"
    )
    assert cp.find_hotpath_no_slots(tree, markers) == []


@pytest.mark.parametrize("decorator", ["dataclass", "dataclasses.dataclass"])
def test_hot_path_dataclass_slots_true_is_clean(decorator):
    tree, markers = _hotpath(
        "@%s(slots=True)\nclass Chunk:\n    x: int = 0\n" % decorator
    )
    assert cp.find_hotpath_no_slots(tree, markers) == []


def test_unmarked_class_is_never_flagged():
    tree = ast.parse("class Plain:\n    def __init__(self):\n        self.x = 1\n")
    assert cp.find_hotpath_no_slots(tree, set()) == []


# --- resource / context-manager smell (domain) --------------------------------


def test_acquire_outside_with_is_flagged():
    """A dotted registry token matches its full call path."""
    tree = ast.parse("def f():\n    s = torch.cuda.stream()\n    return s\n")
    found = cp.find_acquire_no_cm(tree, ["torch.cuda.stream"])
    assert found and found[0]["kind"] == "resource-context-manager"


def test_acquire_inside_with_is_clean():
    tree = ast.parse("def f():\n    with stream() as s:\n        return s\n")
    assert cp.find_acquire_no_cm(tree, ["torch.cuda.stream"]) == []


# --- subject: a docs-subject practice is prose, not an AST smell ----------------


def test_docs_subject_practices_are_not_read_as_code_smells():
    """`doc-unresolved-mentions` is advisory and lives in review_docs; the AST
    scanner must not treat it as a smell it has no detector for."""
    registry = {
        "practices": [
            {
                "id": "dependency-injection",
                "tier": "advisory",
                "status": "on",
                "subject": "code",
            },
            {
                "id": "doc-unresolved-mentions",
                "tier": "advisory",
                "status": "on",
                "subject": "docs",
            },
        ],
        "tokens": {"provider_constructors": []},
    }
    status = cp._enabled(registry)
    assert "dependency-injection" in status and "doc-unresolved-mentions" not in status


def test_an_entry_without_subject_is_code():
    registry = {
        "practices": [{"id": "x", "tier": "advisory", "status": "on"}],
        "tokens": {},
    }
    assert "x" in cp._enabled(registry)


# --- the config it reads, through scripts/config_loader.py ----------------------


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A root holding the two config files the advisor reads, as its ROOT, and a
    fresh process's announced set."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "practices.json").write_text(
        json.dumps({"practices": [], "tokens": {}}), encoding="utf-8"
    )
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"practices": {"profiles": {"web": True}}}), encoding="utf-8"
    )
    monkeypatch.setattr(cp, "ROOT", str(tmp_path))
    config_loader._ANNOUNCED.clear()
    yield tmp_path
    config_loader._ANNOUNCED.clear()


def test_the_profiles_are_read_and_an_absent_key_takes_its_declared_default(
    project, capsys
):
    assert cp.profiles_on() == {"web"}
    assert capsys.readouterr().err == ""
    (project / "config" / "project.json").write_text("{}", encoding="utf-8")
    assert cp.profiles_on() == set()
    err = capsys.readouterr().err
    assert "[using default] practices.profiles = {}" in err, err


@pytest.mark.parametrize(
    ("relpath", "text", "said"),
    [
        ("config/practices.json", "{not json", "config/practices.json cannot be read"),
        ("config/practices.json", None, "config/practices.json does not exist"),
        (
            "config/project.json",
            '{"practices": {"profiles": []}}',
            "practices.profiles",
        ),
        ("config/project.json", '{"a": 1, "a": 2}', '"a" appears twice'),
    ],
    ids=["registry-not-json", "registry-absent", "profiles-not-object", "key-twice"],
)
def test_a_config_it_cannot_use_is_refused_with_the_config_exit(
    project, capsys, relpath, text, said
):
    """A registry or manifest it cannot read was once an empty registry, so the
    advisor said "no smells" over nothing; now it refuses, naming the file."""
    path = project / relpath
    if text is None:
        path.unlink()
    else:
        path.write_text(text, encoding="utf-8")
    assert cp.main([]) == ExitCode.CONFIG
    captured = capsys.readouterr()
    assert said in captured.err, captured.err
    assert "no smells" not in captured.out, captured.out


@pytest.mark.parametrize("flag", ["true", 1, "on", None])
def test_wrong_profile_values_are_already_refused(project, flag):
    (project / "config" / "project.json").write_text(
        json.dumps({"practices": {"profiles": {"cuda": flag}}}), encoding="utf-8"
    )
    assert cp.main([]) == ExitCode.CONFIG


@pytest.mark.parametrize("status", ["only-docs", "one-day", "On", True, None])
def test_unknown_status_is_refused(project, capsys, status):
    (project / "config" / "practices.json").write_text(
        json.dumps(
            {
                "practices": [
                    {"id": "dependency-injection", "tier": "advisory", "status": status}
                ]
            }
        ),
        encoding="utf-8",
    )
    assert cp.main([]) == ExitCode.CONFIG
    assert "status" in capsys.readouterr().err


@pytest.mark.parametrize("contents", [None, "def broken(", b"\xff"])
@pytest.mark.parametrize("args", [[], ["--json"]])
def test_zero_parsed_files_are_refused(project, capsys, contents, args):
    registry = {
        "practices": [
            {"id": "dependency-injection", "tier": "advisory", "status": "on"}
        ]
    }
    (project / "config" / "practices.json").write_text(
        json.dumps(registry), encoding="utf-8"
    )
    if contents is not None:
        (project / "src").mkdir()
        (project / "src" / "example.py").write_bytes(
            contents if isinstance(contents, bytes) else contents.encode()
        )
    assert cp.main(args) == ExitCode.NOTHING_JUDGED
    assert "no smells" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "practices",
    [
        [],
        [{"id": "dependency-injection", "tier": "advisory", "status": "deferred"}],
        [
            {
                "id": "resource-context-manager",
                "tier": "advisory",
                "status": "on",
                "profile": "cuda",
            }
        ],
        [{"id": "unknown", "tier": "advisory", "status": "on"}],
    ],
)
@pytest.mark.parametrize("args", [[], ["--json"]])
def test_no_active_detector_is_the_project_choice(project, capsys, practices, args):
    (project / "config" / "practices.json").write_text(
        json.dumps({"practices": practices}), encoding="utf-8"
    )
    (project / "src").mkdir()
    (project / "src" / "example.py").write_text("pass\n", encoding="utf-8")
    assert cp.main(args) == ExitCode.OK
    output = capsys.readouterr()
    said = output.err if args else output.out
    assert said.splitlines() == [
        "coding-practices: no advisory detector is active, so nothing was judged"
    ]
    if args:
        assert json.loads(output.out) == []
    else:
        assert output.err == ""


@pytest.mark.parametrize("args", [[], ["--json"]])
def test_clean_scan_reports_coverage(project, capsys, args):
    (project / "config" / "practices.json").write_text(
        json.dumps(
            {
                "practices": [
                    {"id": "dependency-injection", "tier": "advisory", "status": "on"}
                ]
            }
        ),
        encoding="utf-8",
    )
    (project / "src").mkdir()
    (project / "src" / "example.py").write_text("pass\n", encoding="utf-8")
    (project / "src" / "bad.py").write_text("def broken(", encoding="utf-8")
    assert cp.main(args) == ExitCode.OK
    output = capsys.readouterr()
    assert "1 parsed, 1 skipped; 1 practices" in (output.err if args else output.out)
    if args:
        assert json.loads(output.out) == []


@pytest.mark.parametrize(
    "statement",
    [
        "f: IO[str] = open(p)",
        "self.f = open(p)",
        "a = b = open(p)",
        "open(p).read()",
        "return open(p)",
        "if (f := open(p)): pass",
    ],
)
def test_acquisition_is_independent_of_binding_shape(statement):
    found = cp.find_acquire_no_cm(
        ast.parse("def f():\n    " + statement + "\n"), ["open"]
    )
    assert len(found) == 1


@pytest.mark.parametrize("call", ["other.stream()", "stream()", "a().cuda.stream()"])
def test_a_dotted_token_needs_the_full_dotted_name(call):
    assert cp.find_acquire_no_cm(ast.parse("x = " + call), ["torch.cuda.stream"]) == []


@pytest.mark.parametrize(
    "call",
    [
        "sqlite3.connect(p)",
        "requests.Session()",
        "aiohttp.ClientSession()",
        "io.open(p)",
        "Path(p).open()",
        "self.lock.acquire()",
    ],
)
def test_a_bare_token_matches_the_last_segment(call):
    tokens = ["connect", "Session", "ClientSession", "open", "acquire"]
    assert len(cp.find_acquire_no_cm(ast.parse("x = " + call), tokens)) == 1


@pytest.mark.parametrize("call", ["openai.OpenAI()", "anthropic.Anthropic()"])
def test_a_provider_is_found_through_its_module(call):
    tree = ast.parse("x = " + call)
    assert len(cp.find_di_inline(tree, ["OpenAI", "Anthropic"])) == 1


@pytest.mark.parametrize(
    "source",
    [
        "with closing(connect(p)) as c: pass",
        "with contextlib.closing(sqlite3.connect(p)) as c: pass",
        "async def f():\n    async with aclosing(connect(p)) as c: pass",
    ],
)
def test_a_call_handed_to_a_closing_adapter_is_managed(source):
    assert cp.find_acquire_no_cm(ast.parse(source), ["connect"]) == []


def test_another_wrapper_does_not_manage_its_argument():
    tree = ast.parse("with redirect_stdout(open(p, 'w')): pass")
    assert len(cp.find_acquire_no_cm(tree, ["open"])) == 1


def test_with_exempts_only_its_managed_call():
    source = "with open(p) as f:\n    other = open(q)\n"
    assert [f["line"] for f in cp.find_acquire_no_cm(ast.parse(source), ["open"])] == [
        2
    ]


def test_a_provider_token_is_compared_with_the_last_segment_only():
    tree = ast.parse("a = service.Provider()\n")
    assert cp.find_di_inline(tree, ["service.Provider"]) == []
    assert len(cp.find_di_inline(tree, ["Provider"])) == 1


_DEFERRED = {"id": "dependency-injection", "tier": "advisory", "status": "deferred"}


@pytest.mark.parametrize(
    "registry, named",
    [
        ({}, "must be a list"),
        ({"practices": "x"}, "must be a list"),
        ({"practices": [_DEFERRED, "x"]}, "practices[1]"),
        ({"practices": [{"tier": "advisory", "status": "on"}]}, "string id"),
        ({"practices": [dict(_DEFERRED, tier="advisry")]}, "tier must be one of"),
        ({"practices": [dict(_DEFERRED, enforced_by=1)]}, "enforced_by must be a list"),
        (
            {
                "practices": [
                    dict(_DEFERRED, id="slots-hotpath", enforced_by=[cp._THIS_SCRIPT])
                ]
            },
            "slots-hotpath",
        ),
    ],
)
def test_an_unusable_practice_list_is_no_deferral(project, capsys, registry, named):
    (project / "config" / "practices.json").write_text(
        json.dumps(registry), encoding="utf-8"
    )
    assert cp.main([]) == ExitCode.CONFIG
    assert named in capsys.readouterr().err


def test_the_shipped_registry_names_only_real_detectors():
    practices = config_loader.read(str(_ROOT), config_loader.PRACTICES_FILE)
    named = {
        p["id"]
        for p in practices["practices"]
        if cp._THIS_SCRIPT in p.get("enforced_by", [])
    }
    assert named == set(cp._DETECTORS)


@pytest.mark.parametrize(
    "source",
    [
        "from tempfile import NamedTemporaryFile\nNamedTemporaryFile()\n",
        "from tempfile import NamedTemporaryFile as N\nN()\n",
        "import tempfile as tf\ntf.NamedTemporaryFile()\n",
        "from torch import cuda\ncuda.stream(x)\n",
        "import torch.cuda as tc\ntc.stream(x)\n",
        "import tempfile as t\ndef f():\n import os as t\nt.NamedTemporaryFile()\n",
    ],
)
def test_a_dotted_token_is_found_through_an_import_alias(source):
    tokens = ["tempfile.NamedTemporaryFile", "torch.cuda.stream"]
    assert len(cp.find_acquire_no_cm(ast.parse(source), tokens)) == 1


@pytest.mark.parametrize(
    "source",
    [
        "from av import stream\nstream(x)\n",
        "from .tempfile import NamedTemporaryFile\nNamedTemporaryFile()\n",
        "NamedTemporaryFile()\n",
    ],
)
def test_the_same_last_segment_from_elsewhere_is_not_a_dotted_token(source):
    tokens = ["tempfile.NamedTemporaryFile", "torch.cuda.stream"]
    assert cp.find_acquire_no_cm(ast.parse(source), tokens) == []


@pytest.mark.parametrize(
    ("tokens", "named"),
    [
        ({"provider_constructors": "OpenAI"}, "tokens.provider_constructors"),
        ({"provider_constructors": ["OpenAI", 1]}, "tokens.provider_constructors"),
        ({"provider_constructors": {}}, "tokens.provider_constructors"),
        ({"acquire_apis": "open"}, "tokens.acquire_apis"),
        ({"acquire_apis": 0}, "tokens.acquire_apis"),
        ({"acquire_apis": None}, "tokens.acquire_apis"),
        ([], "tokens"),
        (None, "tokens"),
    ],
)
def test_a_token_list_of_the_wrong_shape_is_refused(project, capsys, tokens, named):
    (project / "config" / "practices.json").write_text(
        json.dumps({"practices": [], "tokens": tokens}), encoding="utf-8"
    )
    assert cp.main([]) == ExitCode.CONFIG
    captured = capsys.readouterr()
    assert "config/practices.json: %s is " % named in captured.err, captured.err
    assert "no smells" not in captured.out, captured.out


@pytest.mark.parametrize(
    "source",
    [
        "from contextlib import closing as managed\nwith managed(connect(p)): pass",
        "from contextlib import aclosing as a\nasync def f():\n"
        "    async with a(connect(p)): pass",
    ],
)
def test_a_closing_adapter_imported_under_another_name_is_managed(source):
    assert cp.find_acquire_no_cm(ast.parse(source), ["connect"]) == []


@pytest.mark.parametrize(
    "source",
    [
        "from contextlib import closing as m, nullcontext\nm = nullcontext\n"
        "with m(connect(p)): pass",
        "def f():\n    from contextlib import closing as m\nwith m(connect(p)): pass",
        "from contextlib import closing as m\ndef f(m):\n    with m(connect(p)): pass",
        "from contextlib import closing as m\nfrom x import *\n"
        "with m(connect(p)): pass",
    ],
)
def test_an_alias_bound_elsewhere_too_is_not_a_closing_adapter(source):
    assert len(cp.find_acquire_no_cm(ast.parse(source), ["connect"])) == 1


def test_a_rebound_alias_is_not_dataclass():
    source = (
        "from dataclasses import dataclass as dc\ndc = other\n"
        "# hot-path\n@dc(slots=True)\nclass A:\n    x: int\n"
    )
    assert len(cp.find_hotpath_no_slots(ast.parse(source), [3])) == 1


def test_a_dataclass_imported_under_another_name_declares_slots():
    source = (
        "from dataclasses import dataclass as dc\n"
        "# hot-path\n@dc(slots=True)\nclass A:\n    x: int\n"
    )
    assert cp.find_hotpath_no_slots(ast.parse(source), [2]) == []


def test_the_advisors_walk_what_the_gate_walks(tmp_path):
    """One list of skipped folders: a virtual environment or a coverage report
    inside a scanned root is neither advisor's code to judge."""
    skipped = sorted(cp.check_structure.IGNORE_DIRS)
    assert {"venv", "htmlcov"} <= set(skipped)
    for folder in skipped + ["kept"]:
        (tmp_path / "src" / folder).mkdir(parents=True)
        (tmp_path / "src" / folder / "mod.py").write_text("x = 1\n")
    found = cp.py_files(str(tmp_path / "src"), str(tmp_path))
    assert [cp.rel_path(path, str(tmp_path)) for path in found] == ["src/kept/mod.py"]
