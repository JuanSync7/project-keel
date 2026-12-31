"""
title: Integration — a configured-value read outside the loader is caught
kind: tests
layer: n/a
summary: Proves that the gate test_config_reads_gate.py can fail: a direct read planted on a literal or in a scratch project, in Python or a shell script, is reported. The gate itself, test_config_reads_gate.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import child_env_copy  # noqa: E402
import config_loader  # noqa: E402
import test_config_reads_gate as gate  # noqa: E402
from exit_codes import ExitCode  # noqa: E402
from test_config_reads_gate import (  # noqa: E402
    _BLOCK,
    _ENV_CHECK,
    _PATHS,
    _UNJUDGED_RULE,
    _excused,
    _run_date_variable,
    _tree,
    _unexcused,
    allowlist_findings,
    declared_variables,
    direct_reads,
    reads_policy,
    shell_reads,
)

import script_copy  # noqa: E402
import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


# --- fixtures: each rule can fail ---------------------------------------------------

_MCP_MODEL = "KEEL_MCP_MODEL"


# A fixture project resolves `from src import x` from its root, as keel's own
# import_layers.search_roots does with its '' entry.
_SEARCH = [""]


# A sibling module a planted read may import a path constant from; it holds
# the constants and reads nothing, so it is never a finding itself.
_NAMES = (
    "import os\n"
    "MANIFEST = 'config/project.json'\n"
    "README = 'README.md'\n"
    "PRACTICES = os.path.join('config', 'practices.json')\n"
    "NOTES = os.path.join('docs', 'notes.md')\n"
)


def _project(tmp_path, text):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "mod.py").write_text(text, encoding="utf-8")
    (root / "src" / "names.py").write_text(_NAMES, encoding="utf-8")
    return root


def _findings(tmp_path, text):
    variables = [_MCP_MODEL, _run_date_variable()]
    result = direct_reads(_project(tmp_path, text), ["src"], _PATHS, variables, _SEARCH)
    return [line for lines in result["findings"].values() for line in lines]


@pytest.mark.parametrize(
    "name, red",
    [
        ("policy_helper.py", True),
        ("test_policy.py", False),
        ("conftest.py", False),
        ("nested/policy_helper.py", False),
    ],
)
def test_only_direct_test_helpers_are_walked(tmp_path, monkeypatch, name, red):
    root = _project(tmp_path, "x = 1\n")
    (root / "config").mkdir()
    shutil.copyfile(_ROOT / "config" / "project.json", root / "config" / "project.json")
    relpath = "tests/" + name
    helper = root / relpath
    helper.parent.mkdir(parents=True, exist_ok=True)
    helper.write_text("open('config/project.json')\n", encoding="utf-8")
    monkeypatch.setattr(gate, "_ROOT", root)
    monkeypatch.setattr(gate, "_RESULT", {})
    tree = _tree()
    assert (relpath in tree["findings"]) is red, tree["findings"]
    if red:
        assert "opens config/project.json directly" in tree["findings"][relpath][0]


def test_the_helper_directory_comes_from_policy(tmp_path, monkeypatch):
    root = _project(tmp_path, "x = 1\n")
    manifest = config_loader.read(str(_ROOT))
    manifest[_BLOCK]["test_helpers_root"] = "test_support"
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    for directory in ("tests", "test_support"):
        helper = root / directory / "helper.py"
        helper.parent.mkdir()
        helper.write_text("open('config/project.json')\n", encoding="utf-8")
    monkeypatch.setattr(gate, "_ROOT", root)
    monkeypatch.setattr(gate, "_RESULT", {})
    tree = _tree()
    assert set(tree["findings"]) == {"test_support/helper.py"}, tree["findings"]


@pytest.mark.parametrize("value", [None, [], "", "/tests", "../tests", "tests/"])
def test_an_absent_or_malformed_helper_root_is_refused_by_name(value):
    block = {"roots": ["src"], "allowed": {}}
    if value is not None:
        block["test_helpers_root"] = value
    with pytest.raises(st.SourceTreeError, match=r"config_reads\.test_helpers_root"):
        reads_policy({_BLOCK: block})


_PLANTED = [
    ("open('config/project.json')\n", 1, "opens config/project.json"),
    (
        "import json, os\n"
        "def f(root):\n"
        "    return json.load(open(os.path.join(root, 'config', 'project.json')))\n",
        3,
        "opens config/project.json",
    ),
    (
        "import os\nP = os.path.join('config', 'project.json')\nopen(P)\n",
        3,
        "opens config/project.json",
    ),
    (
        "from pathlib import Path\n"
        "def f(root):\n"
        "    return Path(root, 'config', 'practices.json').read_text()\n",
        3,
        "opens config/practices.json",
    ),
    (
        "from pathlib import Path\n"
        "def f(root):\n"
        "    with (Path(root) / 'config' / 'project.json').open() as fh:\n"
        "        return fh.read()\n",
        3,
        "opens config/project.json",
    ),
    (
        "import io, os\n"
        "_MANIFEST = ('config', 'project.json')\n"
        "def f(root):\n"
        "    return io.open(os.path.join(root, *_MANIFEST)).read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "_MANIFEST = os.path.join('config', 'project.json')\n"
        "def f(root):\n"
        "    path = os.path.join(root, _MANIFEST)\n"
        "    with open(path, 'rb') as fh:\n"
        "        return fh.read()\n",
        5,
        "opens config/project.json",
    ),
    (
        "import json, os\n"
        "ROOT = '.'\n"
        "def _read_json(path):\n"
        "    with open(path, encoding='utf-8') as fh:\n"
        "        return json.load(fh)\n"
        "def f():\n"
        "    return _read_json(os.path.join(ROOT, 'config', 'practices.json'))\n",
        7,
        "opens config/practices.json",
    ),
    (
        "from pathlib import Path\n"
        "def f(root):\n"
        "    return Path(root).joinpath('config', 'project.json').read_bytes()\n",
        3,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "_MANIFEST = 'config/project.json'\n"
        "def f(root):\n"
        "    with open(os.path.join(root, *_MANIFEST.split('/'))) as fh:\n"
        "        return fh.read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, *names.MANIFEST.split('/'))).read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, names.PRACTICES)).read()\n",
        4,
        "opens config/practices.json",
    ),
    (
        "import os\n"
        "from src.names import MANIFEST\n"
        "def f(root):\n"
        "    return open(os.path.join(root, MANIFEST)).read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "from src.names import PRACTICES as P\n"
        "def f(root):\n"
        "    return open(os.path.join(root, P)).read()\n",
        4,
        "opens config/practices.json",
    ),
    ("import os\nm = os.environ['KEEL_MCP_MODEL']\n", 2, "variable KEEL_MCP_MODEL"),
    (
        "import os\nm = os.environ.get('KEEL_MCP_MODEL', '')\n",
        2,
        "variable KEEL_MCP_MODEL",
    ),
    (
        "import os\n_NAME = 'KEEL_MCP_MODEL'\nset_ = _NAME in os.environ\n",
        3,
        "reads the environment unjudged",
    ),
    ("import os\nd = os.getenv(%r)\n", 2, "variable %s"),
    ("from os import getenv\nd = getenv(%r)\n", 2, "variable %s"),
    (
        "import os\nd = 'KEEL_MCP_MODEL' not in os.environ\n",
        2,
        "reads the environment unjudged",
    ),
    (
        "from os import environ as env\nd = env['KEEL_MCP_MODEL']\n",
        2,
        "variable KEEL_MCP_MODEL",
    ),
    (
        "import os\ne = os.environ\nd = e.get('KEEL_MCP_MODEL')\n",
        2,
        "reads the environment unjudged",
    ),
]


@pytest.mark.parametrize(
    "text, line, rule",
    _PLANTED,
    ids=[
        "open of the literal path",
        "json.load of an open of a join",
        "open of a module-level bound join",
        "Path read_text of the practices file",
        "Path division then .open",
        "io.open of a starred parts tuple",
        "open of a name bound in the function",
        "a same-module helper that opens its parameter",
        "Path.joinpath then read_bytes",
        "a starred split of a module constant",
        "a starred split of another module's constant",
        "another module's constant built by a join",
        "a constant imported by name from another module",
        "a joined constant imported under another name",
        "environ subscript",
        "environ.get",
        "membership through a module constant",
        "getenv of the run-date variable",
        "a bare getenv imported from os",
        "not in environ",
        "environ imported under another name",
        "a name assigned from os.environ",
    ],
)
def test_a_planted_direct_read_is_red(tmp_path, text, line, rule):
    if "%r" in text:
        variable = _run_date_variable()
        text, rule = text % variable, rule % variable
    found = _findings(tmp_path, text)
    assert len(found) == 1, found
    assert found[0].startswith("src/mod.py:%d: " % line), found
    assert rule in found[0], found
    assert "scripts/config_loader.py" in found[0], found
    excuse = "generic" if "reads the environment unjudged" in rule else "allowed"
    assert "config_reads." + excuse in found[0], found


@pytest.mark.parametrize(
    "text",
    [
        "import os\nP = os.path.join('config', 'project.json')\n"
        "t = os.path.getmtime(P)\nok = os.path.isfile(P)\n",
        "PROJECT_READS = ('config/project.json', 'config/practices.json')\n",
        '"""Reads config/project.json `evidence`, never opening it here."""\n',
        "import os\n"
        "def f(root):\n"
        "    return open(os.path.join(root, 'config', 'evidence', "
        "'gate-evidence.schema.json')).read()\n",
        "import os\n"
        "def f(root):\n"
        "    return open(os.path.join(root, 'tests', 'fixtures', 'project.json'))\n",
        "import subprocess\n"
        "subprocess.run(['git', 'cat-file', 'blob', 'HEAD:config/project.json'])\n",
        "print('config/project.json is the manifest')\n",
        "import os\nh = os.environ.get('HOME')\n",
        "import os\n"
        "def f(root):\n"
        "    path = os.path.join(root, 'config', 'project.json')\n"
        "    path = os.path.join(root, 'README.md')\n"
        "    return open(path).read()\n",
        "def f(path):\n    return open(path).read()\n",
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, *names.README.split('/'))).read()\n",
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, names.NOTES)).read()\n",
        "import os\n"
        "from src.names import README\n"
        "def f(root):\n"
        "    return open(os.path.join(root, README)).read()\n",
    ],
    ids=[
        "getmtime and isfile of a bound path",
        "a tuple of declared paths",
        "a docstring naming the path",
        "an open of a schema file",
        "a file of the same name elsewhere",
        "a git cat-file blob",
        "a message naming the path",
        "an undeclared variable",
        "a name rebound to another path",
        "a helper never handed a config path",
        "another module's constant naming another file",
        "another module's joined constant naming another file",
        "a constant imported by name naming another file",
    ],
)
def test_a_read_that_is_no_direct_config_read_is_not_a_finding(tmp_path, text):
    assert _findings(tmp_path, text) == []


@pytest.mark.parametrize(
    "text, line, kind",
    [
        (
            "import os\ndef f(name):\n    return os.environ.get(name)\n",
            3,
            "dynamic-key",
        ),
        ("import os\nenv = dict(os.environ)\n", 2, "whole-environment"),
        (
            "import os\nimport subprocess\nsubprocess.run('x', env=os.environ)\n",
            3,
            "handoff",
        ),
    ],
    ids=["a name held in a parameter", "a copy of the environment", "a handoff"],
)
def test_an_environment_read_no_name_can_be_read_from_is_a_finding(
    tmp_path, text, line, kind
):
    found = _findings(tmp_path, text)
    assert len(found) == 1, found
    assert found[0].startswith("src/mod.py:%d: " % line), found
    assert "reads the environment unjudged (%s)" % kind in found[0], found
    assert "config_reads.generic" in found[0], found


def _gate_root(tmp_path, monkeypatch, text, allowed=None, generic=None):
    """A copy of keel's manifest, with *allowed* and *generic* as its excuses,
    holding one source file *text*, set as the tree the gate judges."""
    root = _project(tmp_path, text)
    manifest = config_loader.read(str(_ROOT))
    manifest[_BLOCK]["allowed"] = allowed or {}
    manifest[_BLOCK]["generic"] = generic or {}
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    # copier.yml marks the template, where every finding is red.
    (root / "copier.yml").write_text("", encoding="utf-8")
    monkeypatch.setattr(gate, "_ROOT", root)
    monkeypatch.setattr(gate, "_RESULT", {})
    return root


_UNJUDGED_SOURCE = "import os\ndef f(name):\n    return os.environ.get(name)\n"


_REASON = "builds a child's environment from names it is handed"


def test_an_unjudged_site_is_red_unless_its_file_is_in_generic(tmp_path, monkeypatch):
    _gate_root(tmp_path, monkeypatch, _UNJUDGED_SOURCE)
    red = _unexcused(_UNJUDGED_RULE, _ENV_CHECK)
    assert len(red) == 1 and red[0].startswith("src/mod.py:3: "), red
    # The allowed map excuses a direct read, never a use no name can be read from.
    _gate_root(
        tmp_path / "allowed",
        monkeypatch,
        _UNJUDGED_SOURCE,
        allowed={"src/mod.py": _REASON},
    )
    assert len(_unexcused(_UNJUDGED_RULE, _ENV_CHECK)) == 1
    _gate_root(
        tmp_path / "generic",
        monkeypatch,
        _UNJUDGED_SOURCE,
        generic={"src/mod.py": {"reason": _REASON, "sites": 1}},
    )
    assert _unexcused(_UNJUDGED_RULE, _ENV_CHECK) == []


def test_a_generic_entry_does_not_excuse_a_named_declared_read(tmp_path, monkeypatch):
    text = "import os\nm = os.environ.get(%r)\n" % _run_date_variable()
    _gate_root(
        tmp_path,
        monkeypatch,
        text,
        generic={"src/mod.py": {"reason": _REASON, "sites": 1}},
    )
    red = _unexcused(": reads the declared variable ", _ENV_CHECK)
    assert len(red) == 1 and "src/mod.py:2: " in red[0], red


def test_the_variable_test_judges_an_unjudged_site_too(tmp_path, monkeypatch):
    _gate_root(tmp_path, monkeypatch, _UNJUDGED_SOURCE)
    with pytest.raises(AssertionError, match="reads the environment unjudged"):
        gate.test_no_code_root_reads_a_declared_variable_outside_the_loader()


def test_a_stale_or_unreasoned_generic_entry_is_red(tmp_path):
    root = _project(tmp_path, _UNJUDGED_SOURCE)
    (root / "src" / "clean.py").write_text("x = 1\n", encoding="utf-8")
    (root / "src" / "named.py").write_text(
        "import os\nm = os.environ['A']\n", encoding="utf-8"
    )
    (root / "other").mkdir()
    (root / "other" / "out.py").write_text("x = 1\n", encoding="utf-8")
    result = direct_reads(root, ["src"], _PATHS, [_MCP_MODEL], _SEARCH)
    ok = allowlist_findings(
        root,
        ["src"],
        {"src/mod.py": {"reason": _REASON, "sites": 1}},
        result["findings"],
        key="generic",
    )
    assert ok == []
    for generic, expected in (
        ({"src/mod.py": " -- "}, "src/mod.py: gives no reason"),
        ({"src/gone.py": _REASON}, "src/gone.py: no such file"),
        ({"other/out.py": _REASON}, "other/out.py: is outside config_reads.roots"),
        ({"src/clean.py": _REASON}, "src/clean.py: makes no unjudged use"),
        # a file whose only finding is a named read is no generic reader
        ({"src/named.py": _REASON}, "src/named.py: makes no unjudged use"),
    ):
        found = allowlist_findings(
            root,
            ["src"],
            {path: {"reason": reason, "sites": 1} for path, reason in generic.items()},
            result["findings"],
            key="generic",
        )
        assert len(found) == 1 and expected in found[0], (generic, found)
        assert "config_reads.generic" in found[0], found


def test_a_stale_or_unreasoned_allowlist_entry_is_red(tmp_path):
    root = _project(tmp_path, "open('config/project.json')\n")
    (root / "src" / "clean.py").write_text("x = 1\n", encoding="utf-8")
    (root / "other").mkdir()
    (root / "other" / "out.py").write_text("x = 1\n", encoding="utf-8")
    result = direct_reads(root, ["src"], _PATHS, [_MCP_MODEL], _SEARCH)
    reason = "the reader is migrated in a later slice"
    assert (
        allowlist_findings(root, ["src"], {"src/mod.py": reason}, result["findings"])
        == []
    )
    for allowed, expected in (
        ({"src/mod.py": " -- "}, "src/mod.py: gives no reason"),
        ({"src/gone.py": reason}, "src/gone.py: no such file"),
        ({"other/out.py": reason}, "other/out.py: is outside config_reads.roots"),
        ({"src/clean.py": reason}, "src/clean.py: makes no direct read any more"),
    ):
        found = allowlist_findings(root, ["src"], allowed, result["findings"])
        assert len(found) == 1 and expected in found[0], (allowed, found)


def test_a_policy_with_a_missing_or_wrong_key_is_refused_by_name():
    with pytest.raises(st.SourceTreeError, match=r"\[not set\] config_reads\.allowed"):
        reads_policy({_BLOCK: {"roots": ["src"]}})
    with pytest.raises(st.SourceTreeError, match=r"config_reads\.roots is string"):
        reads_policy(
            {_BLOCK: {"roots": "src", "allowed": {}, "test_helpers_root": "tests"}}
        )
    with pytest.raises(st.SourceTreeError, match="reason string"):
        reads_policy(
            {
                _BLOCK: {
                    "roots": ["src"],
                    "allowed": {"src/a.py": 1},
                    "test_helpers_root": "tests",
                }
            }
        )
    assert reads_policy(
        {_BLOCK: {"roots": ["src"], "allowed": {}, "test_helpers_root": "tests"}}
    ) == {
        "roots": ["src"],
        "test_helpers_root": "tests",
        "allowed": {},
        "generic": {},
    }
    assert reads_policy(
        {
            _BLOCK: {
                "roots": ["src"],
                "allowed": {},
                "generic": {
                    "src/a.py": {"reason": "builds an environment", "sites": 1}
                },
                "test_helpers_root": "tests",
            }
        }
    )["generic"] == {"src/a.py": {"reason": "builds an environment", "sites": 1}}
    with pytest.raises(st.SourceTreeError, match=r"config_reads\.generic"):
        reads_policy(
            {
                _BLOCK: {
                    "roots": ["src"],
                    "allowed": {},
                    "generic": {"src/a.py": 1},
                    "test_helpers_root": "tests",
                }
            }
        )


def test_a_walk_over_zero_files_or_zero_declared_names_fails(tmp_path):
    root = _project(tmp_path, "x = 1\n")
    with pytest.raises(st.SourceTreeError, match="zero items"):
        reads_policy(
            {_BLOCK: {"roots": [], "allowed": {}, "test_helpers_root": "tests"}}
        )
    with pytest.raises(st.SourceTreeError, match="no code root"):
        direct_reads(root, [], _PATHS, [_MCP_MODEL], _SEARCH)
    with pytest.raises(st.SourceTreeError, match="no Python file under absent"):
        direct_reads(root, ["absent"], _PATHS, [_MCP_MODEL], _SEARCH)
    with pytest.raises(st.SourceTreeError, match="no declared variable"):
        direct_reads(root, ["src"], _PATHS, [], _SEARCH)
    with pytest.raises(st.SourceTreeError, match="no declared config file"):
        direct_reads(root, ["src"], (), [_MCP_MODEL], _SEARCH)
    assert direct_reads(root, ["src"], _PATHS, [_MCP_MODEL], _SEARCH)["files"] == [
        "src/mod.py",
        "src/names.py",
    ]


# --- shell scripts ---------------------------------------------------------------


def _shell_findings(tmp_path, name, body):
    root = _project(tmp_path, "x = 1\n")
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    result = direct_reads(root, ["src", "scripts"], _PATHS, [_MCP_MODEL], _SEARCH)
    return result, [line for lines in result["findings"].values() for line in lines]


@pytest.mark.parametrize(
    "name, body, line, path",
    [
        (
            "src/run.sh",
            '#!/bin/sh\ncfg="$root/config/project.json"\n',
            2,
            "config/project.json",
        ),
        (
            "src/run.sh",
            "#!/bin/sh\n# formatter\njq -r .shell.formatter config/practices.json\n",
            3,
            "config/practices.json",
        ),
        (
            "src/run.bash",
            "python3 -c 'import json; json.load(open(\"config/project.json\"))'\n",
            1,
            "config/project.json",
        ),
        (
            "src/tool",
            "#!/bin/bash\ntag=v1#rc; cat config/project.json\n",
            2,
            "config/project.json",
        ),
    ],
    ids=[
        "a path in a variable",
        "jq on the practices file",
        "a python one-liner",
        "a shebang script with no suffix",
    ],
)
def test_a_planted_shell_read_is_red(tmp_path, name, body, line, path):
    result, found = _shell_findings(tmp_path, name, body)
    assert result["shell"] == [name], result["shell"]
    assert len(found) == 1, found
    assert found[0].startswith("%s:%d: names %s in shell code" % (name, line, path))
    assert "scripts/config_get.py" in found[0], found
    assert "config_reads.allowed" in found[0], found


@pytest.mark.parametrize(
    "name, body, walked",
    [
        (
            "src/run.sh",
            "#!/bin/sh\n# reads config/project.json through config_get\n",
            ["src/run.sh"],
        ),
        (
            "src/run.sh",
            "v=$(python3 scripts/config_get.py shell.formatter)  # not config/project.json\n",
            ["src/run.sh"],
        ),
        ("scripts/exit_codes.sh", "# config/project.json\nx=config/project.json\n", []),
        ("src/run.bats", "x=config/project.json\n", []),
        ("src/run.sh.jinja", "x=config/project.json\n", []),
        ("docs/run.sh", "x=config/project.json\n", []),
    ],
    ids=[
        "a comment line",
        "a trailing comment",
        "the exit-code helper",
        "a shell test",
        "a template source",
        "outside the roots",
    ],
)
def test_a_shell_line_that_reads_no_config_file_is_not_a_finding(
    tmp_path, name, body, walked
):
    result, found = _shell_findings(tmp_path, name, body)
    assert result["shell"] == walked, result["shell"]
    assert found == [], found


@pytest.mark.parametrize("operator", list(";&|()<>`"))
def test_a_comment_after_an_operator_is_cut_as_the_shell_cuts_it(tmp_path, operator):
    body = "true %s# config/project.json\n" % operator
    assert (
        shell_reads(_planted(tmp_path, body), "src/run.sh", ["config/project.json"])
        == []
    )


@pytest.mark.parametrize(
    "body",
    ["n=$#; cat config/project.json\n", "n=${#x} config/project.json\n"],
    ids=["$#", "${#x}"],
)
def test_a_hash_inside_a_word_opens_no_comment(tmp_path, body):
    assert shell_reads(
        _planted(tmp_path, body), "src/run.sh", ["config/project.json"]
    ) == [(1, "config/project.json")]


def _planted(tmp_path, body):
    script = tmp_path / "src" / "run.sh"
    script.parent.mkdir(parents=True)
    script.write_text(body, encoding="utf-8")
    return tmp_path


def test_an_allowlisted_shell_script_is_a_live_exception(tmp_path):
    result, _found = _shell_findings(tmp_path, "src/run.sh", "x=config/project.json\n")
    reason = "it predates config_get"
    root = tmp_path / "proj"
    assert (
        allowlist_findings(root, ["src"], {"src/run.sh": reason}, result["findings"])
        == []
    )


@pytest.mark.parametrize("sites", [1, 3])
def test_generic_site_count_drift_is_red(tmp_path, monkeypatch, sites):
    text = "import os\nos.environ[first]\nos.environ[second]\n"
    root = _gate_root(
        tmp_path,
        monkeypatch,
        text,
        generic={"src/mod.py": {"reason": _REASON, "sites": sites}},
    )
    red = _unexcused(_UNJUDGED_RULE, _ENV_CHECK)
    assert len(red) == 2, red
    found = allowlist_findings(
        root,
        ["src"],
        {"src/mod.py": {"reason": _REASON, "sites": sites}},
        _tree()["findings"],
        key="generic",
    )
    assert any("2 unjudged sites" in line for line in found), found


def _copied_project(tmp_path):
    """The three helpers, the live manifest declaring a packaged copy, and the
    copy the writer made of them."""
    root = tmp_path / "copied"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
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


_PLACED = "import os\nos.environ[first]\n"


@pytest.mark.parametrize("how", [None, "edited", "stale", "extra"])
def test_a_packaged_copy_takes_its_sources_allowance_only_while_current(tmp_path, how):
    root, manifest = _copied_project(tmp_path)
    if how:
        _spoil(root, how)
    policy = reads_policy(manifest)
    copies = child_env_copy.current_sources(str(root), manifest)
    result = direct_reads(
        root,
        ["src"],
        config_loader.PROJECT_READS,
        declared_variables(manifest),
        manifest["import_layers"]["search_roots"],
        copies=copies,
    )
    red = {
        relpath
        for relpath, lines in result["findings"].items()
        for line in lines
        if not _excused(policy, copies, relpath, line, lines)
    }
    want = set()
    if how:
        want = {
            "src/prod/kce/scripts/child_env.py",
            "src/prod/kce/scripts/config_loader.py",
        }
    if how == "extra":
        want.add("src/prod/kce/scripts/placed.py")
    assert red == want, result["findings"]
    assert "src/prod/kce/scripts/child_env.py" in result["findings"]
