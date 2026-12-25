"""
title: Unit — tests/realness.py tiers what a test replaces of its dependency
kind: tests
layer: n/a
summary: tests/realness.py over test files written to a temporary tree, one table row per planted signal: a `mocker` fixture, a `@patch` decorator, a `mock.patch` call through `from unittest import mock`, an autouse `monkeypatch` fixture in a `conftest.py` two directories above the test, a fixture that requests `mocker` through another fixture, and a `usefixtures` mark, each `mock` and named; `tmp_path`, `caplog` and `freezer`, `unittest.TestCase`, a local fixture that hides the plugin's `mocker` and a fixture cycle, each `unknown`; moto, `TestClient` and testcontainers each their own tier, and a test with a fake and a mock `mock`. `verdict` fails a run over zero tests, an unexcused `mock` test and a stale excuse; `policy` reads both keys, takes their defaults and refuses a value the loader refuses, naming the key.
"""

import json
import textwrap

import config_loader
import pytest

import realness
import source_tree

pytestmark = pytest.mark.unit

_TEST = "tests/e2e/flow/test_case.py"
_ROOTS = ("tests/e2e",)
_SEARCH = ["tests/", ""]


def _scan(tmp_path, files):
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    root = str(tmp_path)
    return realness.scan(root, realness.test_files(root, _ROOTS), _SEARCH)


# (row id, files, the one test's tier, the signals at that tier)
_ROWS = [
    (
        "import-inside-test",
        {
            _TEST: "def test_a():\n    from unittest import mock\n    mock.patch('os.getcwd')\n"
        },
        "mock",
        ("use:mock",),
    ),
    (
        "import-inside-fixture",
        {
            _TEST: "import pytest\n@pytest.fixture\ndef client():\n    from unittest import mock\n    return mock.Mock()\ndef test_a(client):\n    assert client\n"
        },
        "mock",
        ("fixture:client->use:mock",),
    ),
    (
        "import-under-try",
        {
            _TEST: "try:\n    from unittest import mock\nexcept ImportError:\n    mock = None\ndef test_a():\n    mock.patch('os.getcwd')\n"
        },
        "mock",
        ("use:mock",),
    ),
    (
        "patch-on-class",
        {
            _TEST: "from unittest import mock\n@mock.patch('os.getcwd')\nclass TestFlow:\n    def test_a(self, getcwd):\n        assert getcwd\n"
        },
        "mock",
        ("use:mock",),
    ),
    (
        "local-import-does-not-leak",
        {
            _TEST: "def helper():\n    from unittest import mock\ndef test_a(mock):\n    mock.patch()\n"
        },
        "unknown",
        (),
    ),
    (
        "mocker-fixture",
        {_TEST: "def test_a(mocker):\n    mocker.patch('os.getcwd')\n"},
        "mock",
        ("fixture:mocker",),
    ),
    (
        "patch-decorator",
        {
            _TEST: """
            from unittest.mock import patch

            @patch("os.getcwd")
            def test_a(getcwd):
                assert getcwd
            """
        },
        "mock",
        ("use:patch",),
    ),
    (
        "mock-module-call",
        {
            _TEST: """
            from unittest import mock

            def test_a():
                with mock.patch("os.getcwd"):
                    pass
            """
        },
        "mock",
        ("use:mock",),
    ),
    (
        "autouse-monkeypatch-in-a-conftest-above",
        {
            "tests/conftest.py": """
            import pytest

            @pytest.fixture(autouse=True)
            def stub(monkeypatch):
                monkeypatch.setenv("X", "1")
            """,
            _TEST: "def test_a():\n    assert 1\n",
        },
        "mock",
        ("autouse:fixture:stub->fixture:monkeypatch",),
    ),
    (
        "mocker-through-another-fixture",
        {
            "tests/e2e/conftest.py": """
            import pytest

            @pytest.fixture
            def client(mocker):
                return mocker.Mock()
            """,
            _TEST: "def test_a(client):\n    assert client\n",
        },
        "mock",
        ("fixture:client->fixture:mocker",),
    ),
    (
        "usefixtures-mark",
        {
            _TEST: """
            import pytest

            @pytest.mark.usefixtures("monkeypatch")
            def test_a():
                assert 1
            """
        },
        "mock",
        ("fixture:monkeypatch",),
    ),
    (
        "control-signals",
        {_TEST: "def test_a(tmp_path, caplog, freezer):\n    assert tmp_path\n"},
        "unknown",
        (),
    ),
    (
        "unittest-without-mock",
        {
            _TEST: """
            import unittest.mock

            def test_a():
                assert unittest.TestCase
            """
        },
        "unknown",
        (),
    ),
    (
        "a-local-fixture-hides-the-plugin",
        {
            _TEST: """
            import pytest

            @pytest.fixture
            def mocker(tmp_path):
                return tmp_path

            def test_a(mocker):
                assert mocker
            """
        },
        "unknown",
        (),
    ),
    (
        "fixture-cycle",
        {
            _TEST: """
            import pytest

            @pytest.fixture(name="a")
            def make_a(b):
                return b

            @pytest.fixture(name="b")
            def make_b(a):
                return a

            def test_a(a):
                assert a
            """
        },
        "unknown",
        (),
    ),
    (
        "fake",
        {
            _TEST: """
            import moto

            def test_a():
                with moto.mock_aws():
                    pass
            """
        },
        "fake",
        ("use:moto",),
    ),
    (
        "in-process",
        {
            _TEST: """
            from fastapi.testclient import TestClient

            def test_a(app):
                assert TestClient(app).get("/").status_code == 200
            """
        },
        "in_process",
        ("use:TestClient",),
    ),
    (
        "real",
        {
            _TEST: """
            from testcontainers.postgres import PostgresContainer

            def test_a():
                with PostgresContainer() as db:
                    assert db
            """
        },
        "real",
        ("use:PostgresContainer",),
    ),
    (
        "the-lowest-tier-wins",
        {
            _TEST: """
            import moto

            def test_a(mocker):
                with moto.mock_aws():
                    mocker.patch("os.getcwd")
            """
        },
        "mock",
        ("fixture:mocker",),
    ),
]


@pytest.mark.parametrize(
    "files, tier, signals", [r[1:] for r in _ROWS], ids=[r[0] for r in _ROWS]
)
def test_each_planted_signal_puts_the_test_in_its_tier(tmp_path, files, tier, signals):
    (tiered,) = _scan(tmp_path, files)
    assert (tiered.tier, tiered.signals) == (tier, signals)


@pytest.mark.parametrize("autouse", [False, True])
@pytest.mark.parametrize("plugin", [False, True])
def test_fixture_override_requests_the_next_outer_definition(tmp_path, autouse, plugin):
    name = "mocker" if plugin else "client"
    files = {
        _TEST: (
            "import pytest\n@pytest.fixture(autouse=%r)\ndef %s(%s):\n    return %s\n"
            "def test_a(%s):\n    pass\n"
        )
        % (autouse, name, name, name, "" if autouse else name)
    }
    if not plugin:
        files["tests/conftest.py"] = (
            "import pytest\n@pytest.fixture\ndef client(mocker):\n    return mocker\n"
        )
    (tiered,) = _scan(tmp_path, files)
    assert tiered.tier == "mock"
    assert any("fixture:mocker" in signal for signal in tiered.signals)


def test_a_diamond_fixture_graph_is_walked_once_per_definition(tmp_path, monkeypatch):
    body = "import pytest\n@pytest.fixture\ndef leaf(mocker):\n    return mocker\n"
    previous = "leaf"
    for level in range(30):
        for side in ("a", "b"):
            body += "@pytest.fixture\ndef %s%d(%s):\n    pass\n" % (
                side,
                level,
                previous,
            )
        body += "@pytest.fixture\ndef join%d(a%d, b%d):\n    pass\n" % (
            level,
            level,
            level,
        )
        previous = "join%d" % level
    body += "def test_a(%s):\n    pass\n" % previous
    original = realness._Module.uses
    calls = []

    def bounded_uses(module, func):
        calls.append(func.name)
        assert len(calls) <= 100, "shared fixture bodies were walked repeatedly"
        return original(module, func)

    monkeypatch.setattr(realness._Module, "uses", bounded_uses)
    (tiered,) = _scan(tmp_path, {_TEST: body})
    assert tiered.tier == "mock"
    assert calls.count("leaf") == 1


def test_an_outer_autouse_name_still_requests_its_nearer_override(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {
            "tests/conftest.py": "import pytest\n@pytest.fixture(autouse=True)\ndef client(mocker):\n    return mocker\n",
            _TEST: "import pytest\n@pytest.fixture\ndef client(client):\n    return client\ndef test_a():\n    pass\n",
        },
    )
    assert tiered.tier == "mock"


def test_cycle_results_do_not_hide_a_signal_from_another_root(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {
            _TEST: "import pytest\n@pytest.fixture\ndef a(b, mocker):\n    return b\n@pytest.fixture\ndef b(a):\n    return a\ndef test_a(a, b):\n    pass\n"
        },
    )
    assert tiered.tier == "mock"
    assert any(label.startswith("fixture:b->") for label in tiered.signals)


def test_a_mock_test_is_named_with_file_line_function_and_signal(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {_TEST: "\n\nclass TestA:\n    def test_b(self, mocker):\n        pass\n"},
    )
    assert tiered.node_id == _TEST + "::TestA::test_b"
    assert str(tiered) == _TEST + ":4: TestA::test_b: mock: fixture:mocker"


@pytest.mark.parametrize(
    "source",
    [
        "from unittest import mock\n@mock.patch('pkg.value')\nclass Base:\n    def test_a(self):\n        pass\nclass TestChild(Base):\n    pass\n",
        "from unittest import mock\n@mock.patch('pkg.value')\nclass Base:\n    pass\nclass TestChild(Base):\n    def test_a(self):\n        pass\n",
        "from unittest import mock\nclass TestOuter:\n    @mock.patch('pkg.value')\n    class Base:\n        def test_a(self):\n            pass\n    class TestChild(Base):\n        pass\n",
        "def test_a():\n    def helper():\n        from unittest.mock import patch\n        with patch('pkg.value'):\n            pass\n    helper()\n",
        "import pytest\n@pytest.fixture\ndef client():\n    def helper():\n        from unittest import mock\n        return mock.Mock()\n    return helper()\ndef test_a(client):\n    pass\n",
    ],
)
def test_base_class_decorators_and_nested_helper_imports_demote_tests(tmp_path, source):
    (tiered,) = _scan(tmp_path, {_TEST: source})
    assert tiered.tier == "mock"


@pytest.mark.parametrize(
    "source",
    [
        "from unittest import mock\ndef helper():\n    return mock.patch('pkg.value')\ndef test_a():\n    helper()\n",
        "def helper():\n    from unittest import mock\n    return mock.patch('pkg.value')\ndef test_a():\n    helper()\n",
        "from unittest import mock\ndef first():\n    second()\ndef second():\n    first()\n    mock.patch('pkg.value')\ndef test_a():\n    first()\n",
        "import pytest\npytestmark = pytest.mark.usefixtures('mocker')\ndef test_a():\n    pass\n",
        "from pytest import mark\npytestmark = [mark.unit, mark.usefixtures('mocker')]\ndef test_a():\n    pass\n",
        "def test_a(request):\n    request.getfixturevalue('mocker')\n",
        "def test_a(request):\n    request.getfixturevalue(argname='mocker')\n",
        "import pytest\n@pytest.fixture\ndef client(request):\n    return request.getfixturevalue('mocker')\ndef test_a(client):\n    pass\n",
        "import pytest\ndef test_a():\n    pytest.MonkeyPatch()\n",
        "from pytest import MonkeyPatch as MP\ndef test_a():\n    MP()\n",
        "import pytest\nON = True\n@pytest.fixture(autouse=ON)\ndef stub(mocker):\n    pass\ndef test_a():\n    pass\n",
        "import pytest\n@pytest.fixture(autouse=not False)\ndef stub(mocker):\n    pass\ndef test_a():\n    pass\n",
        "import pytest\nOPTIONS = {'autouse': True}\n@pytest.fixture(**OPTIONS)\ndef stub(mocker):\n    pass\ndef test_a():\n    pass\n",
    ],
    ids=[
        "helper",
        "helper-local-import",
        "recursive-helpers",
        "pytestmark",
        "pytestmark-list",
        "getfixturevalue",
        "getfixturevalue-keyword",
        "fixture-getfixturevalue",
        "MonkeyPatch",
        "MonkeyPatch-alias",
        "computed-autouse-name",
        "computed-autouse-expression",
        "unpacked-fixture-options",
    ],
)
def test_additional_mock_forms_demote_the_test(tmp_path, source):
    (tiered,) = _scan(tmp_path, {_TEST: source})
    assert tiered.tier == "mock"
    assert tiered.signals


@pytest.mark.parametrize("autouse", [False, True])
@pytest.mark.parametrize(
    "import_line, extras",
    [
        ("from support import client", {}),
        ("from support import client as renamed", {}),
        (
            "from bridge import client",
            {"tests/bridge.py": "from support import client\n"},
        ),
        ("from .support import client", {}),
    ],
    ids=["imported", "aliased", "reexported", "relative"],
)
def test_imported_fixtures_keep_the_test_scope(tmp_path, autouse, import_line, extras):
    requested = "renamed" if " as renamed" in import_line else "client"
    support = (
        "import pytest\n@pytest.fixture(autouse=%r)\ndef client(dependency):\n"
        "    return dependency\n"
    ) % autouse
    files = {
        "tests/support.py": support,
        "tests/e2e/flow/support.py": support,
        _TEST: (
            "%s\nimport pytest\n@pytest.fixture\ndef dependency(mocker):\n"
            "    return mocker\ndef test_a(%s):\n    pass\n"
        )
        % (import_line, "" if autouse else requested),
        **extras,
    }
    (tiered,) = _scan(tmp_path, files)
    assert tiered.tier == "mock"
    assert any("fixture:mocker" in signal for signal in tiered.signals)


def test_a_stack_hit_continues_to_an_outer_fixture(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {
            "tests/conftest.py": "import pytest\n@pytest.fixture\ndef client(mocker):\n    return mocker\n",
            _TEST: "import pytest\n@pytest.fixture\ndef client(adapter):\n    return adapter\n@pytest.fixture\ndef adapter(client):\n    return client\ndef test_a(client):\n    pass\n",
        },
    )
    assert tiered.tier == "mock"


@pytest.mark.parametrize(
    "source",
    [
        "from unittest import mock\ndef helper():\n    mock.patch('pkg.value')\ndef test_a():\n    pass\n",
        "from unittest import mock\ndef helper():\n    mock.patch('pkg.value')\ndef test_a(helper):\n    helper()\n",
        "from unittest import mock\ndef helper():\n    mock.patch('pkg.value')\ndef test_a():\n    def helper():\n        pass\n    helper()\n",
        "from unittest import mock\ndef helper():\n    mock.patch('pkg.value')\ndef test_a(*helper):\n    helper()\n",
        "def test_a(request, name):\n    request.getfixturevalue(name)\n",
        "import pytest\n@pytest.fixture(autouse=False)\ndef stub(mocker):\n    pass\ndef test_a():\n    pass\n",
        "import pytest\nOPTIONS = {}\n@pytest.fixture(**OPTIONS, autouse=False)\ndef stub(mocker):\n    pass\ndef test_a():\n    pass\n",
    ],
)
def test_unrequested_helpers_and_dynamic_fixture_names_stay_unknown(tmp_path, source):
    (tiered,) = _scan(tmp_path, {_TEST: source})
    assert tiered.tier == "unknown"


def test_an_imported_fixture_uses_its_defining_modules_imports(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {
            "tests/support.py": "import pytest\nfrom unittest import mock\n@pytest.fixture\ndef client():\n    return mock.Mock()\n",
            _TEST: "from support import client\ndef test_a(client):\n    pass\n",
        },
    )
    assert tiered.tier == "mock"
    assert tiered.signals == ("fixture:client->use:mock",)


def test_import_cycles_do_not_turn_control_fixtures_into_mocks(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {
            "tests/first.py": "from second import client\n",
            "tests/second.py": "from first import client\n",
            _TEST: "from first import client\ndef test_a(client):\n    pass\n",
        },
    )
    assert tiered.tier == "unknown"


_SUPPORT = "tests/support.py"
_CONFTEST = "tests/e2e/flow/conftest.py"
_MOCKED = (
    "import pytest\nfrom unittest import mock\n@pytest.fixture\ndef client():\n"
    "    return mock.Mock()\n"
)
_HIDDEN = _MOCKED.replace("def client", "def _client")
_ASKS = "def test_a(client):\n    pass\n"
_STAR = "from support import *\n"


@pytest.mark.parametrize(
    "files, tier",
    [
        ({_SUPPORT: _MOCKED, _TEST: _STAR + _ASKS}, "mock"),
        ({_SUPPORT: _MOCKED, _CONFTEST: _STAR, _TEST: _ASKS}, "mock"),
        (
            {
                _SUPPORT: _MOCKED,
                "tests/bridge.py": _STAR,
                _TEST: "from bridge import *\n" + _ASKS,
            },
            "mock",
        ),
        (
            {
                _SUPPORT: _MOCKED,
                "tests/bridge.py": _STAR,
                _TEST: "from bridge import client\n" + _ASKS,
            },
            "mock",
        ),
        (
            {
                _SUPPORT: _MOCKED,
                _TEST: "from .support import *\n" + _ASKS,
                "tests/e2e/flow/support.py": _MOCKED,
            },
            "mock",
        ),
        ({_SUPPORT: _MOCKED + "__all__ = ['client']\n", _TEST: _STAR + _ASKS}, "mock"),
        ({_SUPPORT: _MOCKED + "__all__ = []\n", _TEST: _STAR + _ASKS}, "unknown"),
        (
            {
                _SUPPORT: _MOCKED + "__all__ = ()\n__all__ += ['client']\n",
                _TEST: _STAR + _ASKS,
            },
            "mock",
        ),
        (
            {_SUPPORT: _HIDDEN, _TEST: _STAR + "def test_a(_client):\n    pass\n"},
            "unknown",
        ),
        (
            {
                _SUPPORT: _HIDDEN + "__all__ = ['_client']\n",
                _TEST: _STAR + "def test_a(_client):\n    pass\n",
            },
            "mock",
        ),
        (
            {
                _SUPPORT: "from other import *\n",
                "tests/other.py": "from support import *\n" + _MOCKED,
                _TEST: _STAR + _ASKS,
            },
            "mock",
        ),
        (
            {
                _SUPPORT: _MOCKED.replace("fixture\n", "fixture(autouse=True)\n"),
                _TEST: _STAR + "def test_a():\n    pass\n",
            },
            "mock",
        ),
        (
            {
                _TEST: "from os.path import *\nfrom elsewhere import *\ndef test_a():\n    pass\n"
            },
            "unknown",
        ),
    ],
    ids=[
        "module",
        "conftest",
        "chain",
        "named-through-star",
        "relative",
        "all-lists",
        "all-omits",
        "all-extended",
        "underscore",
        "underscore-in-all",
        "cycle",
        "autouse",
        "external",
    ],
)
def test_a_star_import_brings_the_fixtures_it_would_bind(tmp_path, files, tier):
    (tiered,) = _scan(tmp_path, files)
    assert tiered.tier == tier


@pytest.mark.parametrize(
    "files",
    [
        {_TEST: "from .missing import *\n" + _ASKS},
        {_TEST: "from . import *\n" + _ASKS},
        {"tests/e2e/flow/beside.py": _MOCKED, _TEST: "from beside import *\n" + _ASKS},
        {_SUPPORT: _MOCKED + "__all__ = ['a'] + []\n", _TEST: _STAR + _ASKS},
        {
            _SUPPORT: _MOCKED + "__all__ = []\n__all__.append('client')\n",
            _TEST: _STAR + _ASKS,
        },
        {
            _SUPPORT: _MOCKED
            + "if FLAG:\n    __all__ = ['client']\nelse:\n    __all__ = []\n",
            _TEST: _STAR + _ASKS,
        },
        {
            _SUPPORT: _MOCKED + "__all__ = []\ndel __all__\n",
            _TEST: _STAR + _ASKS,
        },
        {
            _SUPPORT: _MOCKED + "__all__ = []\n__all__[:] = ['client']\n",
            _TEST: _STAR + _ASKS,
        },
        {
            _SUPPORT: _MOCKED + "__all__ = []\n__all__, B = ['client'], 1\n",
            _TEST: _STAR + _ASKS,
        },
    ],
    ids=[
        "relative",
        "no-package",
        "beside",
        "computed-all",
        "appended-all",
        "branched-all",
        "deleted-all",
        "sliced-all",
        "unpacked-all",
    ],
)
def test_a_star_import_that_cannot_be_read_is_refused(tmp_path, files):
    with pytest.raises(source_tree.SourceTreeError, match="import \\*|__all__"):
        _scan(tmp_path, files)


_COMPUTED = _MOCKED + "__all__ = ['client'] + []\n"
_SPEEDUPS = "tests/e2e/flow/_speed.cpython-399-x86_64-linux-gnu.so"


@pytest.mark.parametrize(
    "files, tier",
    [
        (
            {_SUPPORT: "A = 1\n__all__ = sorted(['A'])\n", _TEST: _STAR + _ASKS},
            "unknown",
        ),
        ({_SUPPORT: _COMPUTED, _TEST: _STAR + "def test_a():\n    pass\n"}, "unknown"),
        ({_SUPPORT: _COMPUTED, _TEST: _STAR + _MOCKED + _ASKS}, "mock"),
        (
            {
                _SUPPORT: _COMPUTED,
                _TEST: "from support import client\n" + _STAR + _ASKS,
            },
            "mock",
        ),
        (
            {
                _SUPPORT: "A = 1\n__all__ = []\n__all__.append('A')\n",
                _TEST: _STAR + _ASKS,
            },
            "unknown",
        ),
        (
            {
                _SPEEDUPS: "",
                _TEST: "from ._speed import *\ndef test_a():\n    pass\n",
            },
            "unknown",
        ),
        ({_SPEEDUPS: "", _TEST: "from ._speed import *\n" + _ASKS}, "unknown"),
        (
            {
                "tests/pkg/__init__.py": "",
                "tests/pkg/_speed.pyd": "",
                _TEST: "from pkg._speed import *\n" + _ASKS,
            },
            "unknown",
        ),
    ],
    ids=[
        "no-fixture",
        "none-requested",
        "redefined-after",
        "already-bound",
        "mutated",
        "extension-unasked",
        "extension",
        "packaged",
    ],
)
def test_an_unread_star_import_no_fixture_depends_on_is_passed(tmp_path, files, tier):
    (tiered,) = _scan(tmp_path, files)
    assert tiered.tier == tier


@pytest.mark.parametrize(
    "files",
    [
        {_SUPPORT: _COMPUTED, "tests/bridge.py": _STAR}
        | {_TEST: "from bridge import client\n" + _ASKS},
        {
            _SUPPORT: _COMPUTED.replace("fixture\n", "fixture(autouse=True)\n"),
            _TEST: _STAR + "def test_a():\n    pass\n",
        },
        {_SUPPORT: _COMPUTED, _TEST: _MOCKED + _STAR + _ASKS},
    ],
    ids=["re-exported", "autouse", "may-replace"],
)
def test_a_fixture_an_unread_all_may_bind_is_refused(tmp_path, files):
    with pytest.raises(source_tree.SourceTreeError, match="__all__ is not a literal"):
        _scan(tmp_path, files)


_NAMED = _MOCKED.replace(
    "fixture\ndef client", "fixture(name='client')\ndef client_fixture"
)


@pytest.mark.parametrize("autouse", [False, True])
@pytest.mark.parametrize(
    "import_line",
    [
        "from support import client_fixture",
        "from support import client_fixture as other",
        "from support import *",
        "from bridge import client_fixture",
    ],
    ids=["imported", "aliased", "star", "reexported"],
)
def test_an_imported_fixture_keeps_its_pytest_name(tmp_path, import_line, autouse):
    support = _NAMED.replace("name='client'", "name='client', autouse=%r" % autouse)
    test = "def test_a(%s):\n    pass\n" % ("" if autouse else "client")
    (tiered,) = _scan(
        tmp_path,
        {
            _SUPPORT: support,
            "tests/bridge.py": "from support import client_fixture\n",
            _TEST: import_line + "\n" + test,
        },
    )
    assert tiered.tier == "mock"


def test_a_named_fixture_is_not_requested_by_its_function_name(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {
            _SUPPORT: _NAMED,
            _TEST: "from support import client_fixture\ndef test_a(client_fixture):\n    pass\n",
        },
    )
    assert tiered.tier == "unknown"


def test_mutually_dependent_fixtures_are_traversed_once_each(tmp_path, monkeypatch):
    names = ["f%d" % i for i in range(5)]
    body = "import pytest\n" + "".join(
        "@pytest.fixture\ndef %s(%s):\n    pass\n"
        % (name, ", ".join(n for n in names if n != name))
        for name in names
    )
    calls = []
    real = realness._Module.uses

    def counted(module, func):
        calls.append(func)
        assert len(calls) < 200, "the traversal is exponential"
        return real(module, func)

    monkeypatch.setattr(realness._Module, "uses", counted)
    (tiered,) = _scan(
        tmp_path,
        {
            "tests/conftest.py": body
            + "@pytest.fixture\ndef leaf(mocker):\n    pass\n",
            "tests/e2e/conftest.py": body,
            _TEST: body.replace("def f4(", "def f4(leaf, ")
            + "def test_a(f0):\n    pass\n",
        },
    )
    assert tiered.tier == "mock"


@pytest.mark.parametrize(
    "source, tier",
    [
        (
            "from unittest import mock as m\ndef helper():\n    import fakeredis as m\n"
            "    m.FakeRedis()\ndef test_a():\n    m.patch('x')\n    helper()\n",
            "mock",
        ),
        (
            "from unittest import mock as m\ndef helper():\n    import fakeredis as m\n"
            "    use(m)\ndef test_a():\n    m.patch('x')\n    helper()\n",
            "mock",
        ),
        (
            "from unittest import mock\ndef helper(a: mock.Mock = 1) -> mock.Mock:\n"
            "    b: mock.Mock = a\n    return b\ndef test_a():\n    helper()\n",
            "unknown",
        ),
        (
            "def helper(request):\n    request.getfixturevalue('monkeypatch')\n"
            "def test_a(request):\n    helper(request)\n",
            "mock",
        ),
        (
            "def test_a(request):\n    def inner():\n"
            "        request.getfixturevalue('monkeypatch')\n    inner()\n",
            "mock",
        ),
    ],
    ids=[
        "alias-chain",
        "alias-prefix",
        "helper-annotations",
        "helper-fixture",
        "nested-fixture",
    ],
)
def test_called_code_counts_what_it_runs(tmp_path, source, tier):
    (tiered,) = _scan(tmp_path, {_TEST: source})
    assert tiered.tier == tier


def _tiered(tier="mock", test="test_a"):
    return realness.Tiered(_TEST, 1, test, tier, ("fixture:mocker",))


def test_verdict_fails_a_run_over_zero_tests():
    (line,) = realness.verdict([], {}, _ROOTS)
    assert "no test function was read under tests/e2e" in line


def test_verdict_fails_only_an_unexcused_mock_test():
    passing = [
        _tiered(t, "test_" + t) for t in ("fake", "in_process", "real", "unknown")
    ]
    assert realness.verdict(passing, {}, _ROOTS) == []
    assert realness.verdict([_tiered()], {}, _ROOTS) == [str(_tiered())]
    assert realness.verdict([_tiered()], {_tiered().node_id: "r"}, _ROOTS) == []


def test_verdict_fails_a_stale_excuse():
    (line,) = realness.verdict([_tiered("unknown")], {_tiered().node_id: "r"}, _ROOTS)
    assert line.startswith(_TEST + "::test_a: stale: ")


def _config(tmp_path, block):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"test_quality": {"realness": block}}), encoding="utf-8"
    )
    return str(tmp_path)


def test_policy_reads_both_keys(tmp_path):
    block = {"roots": ["tests/flows"], "exempt": {"tests/flows/test_a.py::test_b": "r"}}
    assert realness.policy(_config(tmp_path, block)) == realness.Policy(
        ("tests/flows",), {"tests/flows/test_a.py::test_b": "r"}
    )


def test_policy_takes_the_defaults_and_says_so(tmp_path, capsys):
    assert realness.policy(_config(tmp_path, {})) == realness.Policy(("tests/e2e",), {})
    assert "[using default] test_quality.realness.roots" in capsys.readouterr().err


@pytest.mark.parametrize(
    "key, value",
    [
        ("roots", []),
        ("roots", ["/tests"]),
        ("exempt", {"tests/e2e/test_a.py::test_b": ""}),
        ("exempt", {"tests/e2e/test_a.py": "r"}),
    ],
)
def test_policy_refuses_a_bad_value_naming_the_key(tmp_path, key, value):
    with pytest.raises(config_loader.ConfigError, match="test_quality.realness." + key):
        realness.policy(_config(tmp_path, {key: value}))


@pytest.mark.parametrize("importer", ["conftest.py", "test_a.py"])
def test_a_fixture_imported_from_a_sibling_file_is_followed(tmp_path, importer):
    folder = _TEST.rpartition("/")[0]
    files = {
        folder + "/fx.py": "import pytest\nfrom unittest import mock\n"
        "@pytest.fixture\ndef client():\n    return mock.Mock()\n",
        _TEST: "def test_a(client):\n    client()\n",
    }
    target = _TEST if importer == "test_a.py" else folder + "/conftest.py"
    files[target] = "from fx import client\n" + files.get(target, "")
    assert [item.tier for item in _scan(tmp_path, files)] == ["mock"]


def test_a_mock_fixture_from_the_packages_init_is_followed(tmp_path):
    (tiered,) = _scan(
        tmp_path,
        {
            "tests/e2e/flow/__init__.py": _MOCKED,
            _TEST: "from . import client\n" + _ASKS,
        },
    )
    assert tiered.tier == "mock"


@pytest.mark.parametrize("listed", ["['client', 1]", "('client', None)"])
def test_an_all_holding_a_non_string_is_refused(tmp_path, listed):
    files = {_SUPPORT: _MOCKED + "__all__ = %s\n" % listed, _TEST: _STAR + _ASKS}
    with pytest.raises(source_tree.SourceTreeError, match="__all__"):
        _scan(tmp_path, files)
