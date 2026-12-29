"""
title: Unit — pytest_markers against pytest itself (a seeded sample of skip forms)
summary: Builds small test files from a grammar of the ways a test comes to skip, runs them all in one real pytest process, and holds `skippable_tests` to the result in both directions — a test it accepts must pass, and one it refuses must not.

Every generated condition holds, so a test that may stop does stop. The sample is
seeded, so a failure names files that come back on the next run; change SEED or FILES
in a scratch copy to search further. The grammar leaves out what
docs/guides/limits-and-troubleshooting.md says the reader does not see.
Covers: scripts/pytest_markers.py.
"""

import os
import random
import subprocess
import sys
import textwrap
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import child_env  # noqa: E402
import config_loader  # noqa: E402
import pytest_markers as pm  # noqa: E402
import traceability as tr  # noqa: E402

SEED = 20261228
FILES = 240

_RULE = pm.CollectionRule(("test",), ("Test",), ("test_*.py",), ())
_HEADER = (
    "import functools, unittest\nfrom typing import Any\nimport pytest\n"
    "import pytest as pt\nfrom pytest import fixture, mark, skip as off\nOFF = True\n"
)
# The names every scope draws from, so that two scopes often share one.
_NAMES = ("db", "client")
_STOPS = (
    "pytest.skip('off')",
    "s = pytest.skip; s('off')",
    "if off := pytest.skip: off('off')",
    "if OFF: pytest.skip('off')",
    "off('off')",
    "pt.importorskip('nope_nope')",
    "pytest.xfail('known')",
    "raise pytest.skip.Exception('off')",
    "raise unittest.SkipTest('off')",
    "raise unittest.SkipTest",
    "with open(__file__): pytest.skip('off')",
)
_PASSES = ("pass", "assert OFF", "x = [i for i in 'ab']")


def _indent(text):
    return textwrap.indent(text, "    ")


class _Writer:
    """Draws one file's source. *stop* says how often a body stops."""

    def __init__(self, rng):
        self.rng = rng
        self.hooks = {"unittest.TestCase": ("setUp", "setUpClass")}

    def maybe(self, share):
        return self.rng.random() < share

    def body(self, calls=(), stop=0.25):
        """A function body: a stop, a call of something in reach, or neither."""
        if self.maybe(stop):
            return self.rng.choice(_STOPS)
        if calls and self.maybe(0.4):
            return self.rng.choice(calls)
        return self.rng.choice(_PASSES)

    def fixture(self, name, *, method, calls=(), asks=("db",)):
        """A fixture under its own name or `name=`, that may use one it overrides."""
        function, given = name, []
        if self.maybe(0.4):
            function = self.rng.choice(("_make_" + name, name))
            given.append("name=%r" % name)
        if self.maybe(0.2):
            given.append("autouse=True")
        params = ["self"] if method else []
        if asks and self.maybe(0.3):
            params.append(self.rng.choice(asks))
        mark = self.rng.choice(("pytest.fixture", "fixture"))
        return "@%s%s\ndef %s(%s):\n%s\n" % (
            mark,
            "(%s)" % ", ".join(given) if given else "",
            function,
            ", ".join(params),
            _indent(self.body(calls)),
        )

    def decorator(self):
        """A test decorator: a mark, a named one, a wrapper, or a mark maker."""
        return self.rng.choice(
            (
                "@needs",
                "@needs",
                "@wants('x')",
                "@named",
                "@made",
                "@pytest.mark.skipif(OFF, reason='off')",
                "@mark.skipif(False, reason='on')",
                "@pytest.mark.usefixtures('db')",
                "@unittest.skipUnless(False, 'off')",
                "@pytest.mark.parametrize('n', [1, pytest.param(2, marks=mark.skip)])",
                "@pytest.mark.parametrize('n', [pytest.param(2, marks=mark.skip)])",
            )
        )

    def test(self, name, *, method, case=False):
        lines, params = "@mark.req('REQ-0001')\n", ["self"] if method else []
        if self.maybe(0.3):
            mark = self.decorator()
            if not (case and "parametrize" in mark):
                lines += mark + "\n"
                params += ["n"] if "parametrize" in mark else []
        if not case and self.maybe(0.4):
            params.append(self.rng.choice(_NAMES))
        calls = ["helper()", "client_helper()"]
        if method:
            calls += ["self.client()", "self.helper()"]
        elif not case:
            params.append("request")
            calls.append("request.getfixturevalue('db')")
        body = self.body(calls, 0.12)
        return lines + "def %s(%s):\n%s\n" % (name, ", ".join(params), _indent(body))

    def class_(self, name, base, *, case=False):
        """A class with helpers, fixtures and hooks, over an earlier one or none."""
        parts = [
            "def client(self):\n%s\n" % _indent(self.body((), 0.3)),
            "def helper(self):\n%s\n" % _indent(self.body(["self.client()"], 0.1)),
        ]
        if self.maybe(0.3):
            # pytest calls unittest's hooks on a TestCase only.
            hooks = ("setUp", "setUpClass") if case else ("setup_method", "setup_class")
            hook = self.rng.choice(hooks)
            bind = "@classmethod\n" if "lass" in hook else ""
            above = ["super().%s()" % hook] if hook in self.hooks.get(base, ()) else ()
            text = self.body(above, 0.3)
            self.hooks[name] = {hook, *self.hooks.get(base, ())}
            parts.append(bind + "def %s(self, *_):\n%s\n" % (hook, _indent(text)))
        if self.maybe(0.5):
            one = self.rng.choice(_NAMES)
            made = self.fixture(one, method=True, calls=["self.helper()"])
            if "def client" not in made or "_make" in made:
                parts.append(made)
        parts.append(self.test("test_%s" % name[-1].lower(), method=True, case=case))
        if self.maybe(0.1):
            parts.append("pytestmark = " + self.rng.choice(("named", "[named]")) + "\n")
        self.rng.shuffle(parts)
        return "class %s%s:\n%s\n" % (
            name,
            "(%s)" % base if base else "",
            _indent("".join(parts)),
        )

    def helpers(self):
        """The module's functions, then the decorators the tests may carry."""
        wrapped = self.body((), 0.5)
        made = self.rng.choice(("mark.skipif(OFF, reason='off')", "mark.usefixtures()"))
        named = self.rng.choice(
            ("skipif(OFF, reason='off')", "skipif(False, reason='on')")
        )
        return (
            "def helper():\n%s\n" % _indent(self.body((), 0.2))
            + "def client_helper():\n%s\n" % _indent(self.body(["helper()"], 0.1))
            + "def needs(f):\n    @functools.wraps(f)\n    def w(*a, **k):\n"
            + _indent(_indent(wrapped + "\nreturn f(*a, **k)\n"))
            + "    return w\n"
            + "def wants(what):\n    return %s\n" % made
            + "named = pytest.mark.%s\nmade = wants('y')\n" % named
        )

    def at_import(self):
        """A statement that runs while the file is read, one in eight a stop."""
        form = self.rng.choice(
            (
                "np: Any = %s",
                "np = %s",
                "%s",
                "try:\n    %s\nfinally:\n    pass",
                "for _ in 'a':\n    %s",
                "class Holder:\n    np = %s",
                "def later(x=%s): pass",
                "with open(__file__):\n    %s",
                "np += %s",
                "assert %s",
                "if %s: pass",
            )
        )
        stop = self.maybe(0.12)
        value = "pytest.importorskip('nope_nope')" if stop else "len('ab')"
        return ("np = 0\n" if "+=" in form else "") + form % value + "\n"

    def module(self):
        names = self.rng.sample(_NAMES, self.rng.randrange(3))
        parts = [self.fixture(n, method=False, calls=["helper()"]) for n in names]
        if self.maybe(0.15):
            hook = self.rng.choice(("setup_module", "setUpModule", "setup_function"))
            parts.append("def %s():\n%s\n" % (hook, _indent(self.body((), 0.4))))
        parts += [self.at_import()] if self.maybe(0.4) else []
        parts.append(self.test("test_one", method=False))
        parts.append(self.test("test_two", method=False))
        parts.append(self.class_(self.rng.choice(("_Base", "TestBase")), ""))
        over = "_Base" if "class _Base" in parts[-1] else "TestBase"
        parts.append(self.class_("TestOver", over))
        if self.maybe(0.5):
            inner = self.class_("TestInner", "")
            outer = self.class_("TestOuter", self.rng.choice(("", over)))
            parts.append(outer + _indent(inner))
        if self.maybe(0.4):
            parts.append(self.class_("CaseUnit", "unittest.TestCase", case=True))
        return _HEADER + self.helpers() + "".join(parts)

    def conftest(self):
        made = [self.fixture(name, method=False, asks=()) for name in _NAMES]
        return _HEADER + "".join(made)


def _write_sample(root, seed, files):
    """Write *files* test files below *root*, each beside its own conftest."""
    rng = random.Random(seed)
    sample = {}
    for number in range(files):
        writer = _Writer(rng)
        sample["tests/f%03d/conftest.py" % number] = writer.conftest()
        sample["tests/f%03d/test_it.py" % number] = writer.module()
    for rel, source in sample.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")


def _passed(root):
    """({verdict: test node ids}, output) of one pytest run over *root*. A
    parametrized test has the verdict of each of its cases."""
    ran = subprocess.run(
        [sys.executable, "-m", "pytest", "-rA", "--tb=no", "--import-mode=importlib"]
        + ["-p", "no:cacheprovider", "-c", os.devnull, "--rootdir", ".", "."]
        + ["-W", "ignore", "--continue-on-collection-errors"],
        cwd=str(root),
        env=child_env.build_child_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )
    lines = [line.split(" ") for line in ran.stdout.splitlines()]
    named = {
        verdict: {w[1].split("[")[0] for w in lines if w[0] == verdict and len(w) > 1}
        for verdict in ("PASSED", "FAILED", "ERROR")
    }
    return named, ran.stdout


def _accepted(root):
    """({tests the reader takes as proof}, {test: where} of those it refuses)."""
    manifest = {"traceability": config_loader.read(str(_ROOT))["traceability"]}
    citations, _ = tr.scan_tests(str(root), tr.load_policy(manifest), _RULE)
    taken = {test for one in citations for test in one.tests}
    return taken, {test: why for one in citations for test, *why in one.skippable}


def test_the_reader_and_pytest_agree_on_a_sample_of_skip_forms(tmp_path):
    _write_sample(tmp_path, SEED, FILES)
    named, said = _passed(tmp_path)
    taken, refused = _accepted(tmp_path)
    passed = named["PASSED"]
    # A drawn file may ask for a fixture nobody defines: red, never a false proof.
    red = named["FAILED"] | named["ERROR"]
    assert len(red) < FILES // 10 and len(passed) > FILES, said[-2000:]
    assert len(refused) > FILES, said[-2000:]
    unproven = [t for t in sorted(taken - passed - red) if t.split("::")[0] not in red]
    blamed = sorted((test, refused[test]) for test in passed & set(refused))
    assert not unproven, "accepted, but pytest does not pass them: %s" % unproven[:5]
    assert not blamed, "refused, but pytest passes them: %s" % blamed[:5]
