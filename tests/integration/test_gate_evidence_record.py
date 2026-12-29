"""
title: Integration — the gate's evidence record, written by a real gate run
kind: tests
layer: n/a
summary: Runs a small real gate and checks the record it leaves: the commit, the test counts and whether it passed. A failing test must always give a red record, even under `make -i`, and two runs on the same tree must write the same bytes.
@covers scripts/gate_evidence.py

The record holds no absolute path, host or user, and must match its schema. `make -n`
writes nothing. docs/guides/deterministic-checks.md is held to the schema's fields and
to the goals `make verify` runs. This file is the writer's rerun proof.
"""

import datetime
import getpass
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402
import gate_evidence  # noqa: E402
import git_tree  # noqa: E402

import hermetic_git  # noqa: E402
import optional_deps  # noqa: E402
import process_state  # noqa: E402
import script_copy  # noqa: E402

pytestmark = pytest.mark.integration

_MANIFEST = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
_EVIDENCE = _MANIFEST["evidence"]
# The writer is an entry file; script_copy derives every imported module, but for
# the supervisor, which the writer loads by name and script_copy cannot see.
_SCRIPTS = ("gate_evidence.py", "resource_limits.py")
# What _start_gate copies: a name, since the copy gate evaluates no subscript.
_GATE_DATA = ["config/project.json", _EVIDENCE["schema"]]
# A test run under the gate runner carries the outer make's state; a scratch make
# must start from none of it.
_MAKE_INHERITANCE = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "RALPH")

_TEST_OK = """def test_one():
    assert 1 + 1 == 2


def test_two():
    assert "a".upper() == "A"
"""


# keel's `test` recipe runs the selection guard and passes --keel-full-gate, so
# the scratch gate ships the guard and a conftest that declares the option and
# hands it to the guard as tests/conftest.py does; the rest of keel's conftest
# (scratch root, isolation) has no part in a two-test gate.
_CONFTEST = """import os

import pytest

import selection_guard


def pytest_addoption(parser):
    parser.addoption("--keel-full-gate", action="store_true")


def pytest_configure(config):
    if config.getoption("--keel-full-gate") and selection_guard.check_full_gate(
        config.invocation_params.args, os.environ.get("PYTEST_ADDOPTS", "")
    ):
        raise pytest.UsageError("full gate refused a narrowed run")
"""


def _keel_rule(name):
    """keel's own rule for *name*, as makefile text: the line make reads, so the
    scratch gate runs the recipe keel ships, not a retyped copy."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    (rule,) = [r for r in cs.make_target_rules(text) if r.target == name]
    return "%s: %s\n%s\n" % (
        name,
        " ".join(rule.prereqs),
        "".join("\t%s\n" % line for line in rule.recipe),
    )


# The goals the scratch gate runs in place of keel's: one that passes without a
# test report, and keel's real `test` recipe.
_SCRATCH_GOALS = ("ok", "test")


def _keel_verify():
    """keel's `verify` rule and the goals its one `$(MAKE)` line names."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    (rule,) = [r for r in cs.make_target_rules(text) if r.target == "verify"]
    return rule


def _keel_alongside():
    """keel's own default for the goals verify runs beside the others."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    (line,) = [n for n in text.splitlines() if n.startswith("GATE_ALONGSIDE ?=")]
    return line + "\n"


def _scratch_verify():
    """keel's own verify recipe with its `$(MAKE)` goals swapped for the scratch
    goals, so the scratch gate runs the driver line keel ships."""
    rule = _keel_verify()
    (cmd,) = rule.recipe
    goals, unresolved = cs._recursions(cmd)
    assert goals and not unresolved, (cmd, unresolved)
    tail = " ".join(goals)
    assert cmd.endswith(tail), cmd
    return "verify:\n\t%s%s\n" % (cmd[: -len(tail)], " ".join(_SCRATCH_GOALS))


def _makefile():
    return (
        "PY ?= python3\n"
        "PYTHONPATH ?= src:.\n"
        + _keel_alongside()
        + ".PHONY: verify test check-python before-gate ok\n"
        + _scratch_verify()
        + "check-python before-gate: ; @true\n"
        "ok: ; @true\n" + _keel_rule("test")
    )


def _env(work):
    env = {k: v for k, v in os.environ.items() if k not in _MAKE_INHERITANCE}
    env.update(hermetic_git.git_env_vars(work))
    return env


def _run(cwd, env, *argv):
    return subprocess.run(
        list(argv),
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )


# This partial copy of the template fails many structure checks, and an error
# turns the record red (tests/unit/scripts/test_gate_evidence.py judges that), so
# the scratch checker keeps only its warnings.
_NO_CHECK_ERRORS = """
_every_finding = run_checks


def run_checks(root):
    return [f for f in _every_finding(root) if f[1] != "error"]
"""


def _plant(path, plant):
    """*plant* added to the module at *path*, ahead of its entry block."""
    text = path.read_text("utf-8")
    main_guard = 'if __name__ == "__main__":'
    if main_guard in text:
        head, tail = text.rsplit(main_guard, 1)
        text = head + plant.lstrip("\n") + "\n\n" + main_guard + tail
    else:
        text += plant
    path.write_text(text, encoding="utf-8")


def _build(base):
    """A committed scratch repository holding a reduced gate; (repo, env)."""
    work = base / "work"
    work.mkdir()
    env = _env(work)
    repo = base / "repo"
    (repo / "scripts").mkdir(parents=True)
    makefile = _makefile()
    script_copy.copy_with_imports(
        repo, _ROOT, ["scripts/" + n for n in _SCRIPTS], recipes=[makefile]
    )
    (repo / "config").mkdir()
    shutil.copy(
        str(_ROOT / "config" / "project.json"), str(repo / "config" / "project.json")
    )
    schema = repo / _EVIDENCE["schema"]
    schema.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(str(_ROOT / _EVIDENCE["schema"]), str(schema))
    (repo / ".gitignore").write_text(
        "%s/\n.pytest_cache/\n__pycache__/\n" % _EVIDENCE["dir"], encoding="utf-8"
    )
    (repo / "Makefile").write_text(makefile, encoding="utf-8")
    (repo / "tests" / "conftest.py").write_text(_CONFTEST, encoding="utf-8")
    (repo / "tests" / "test_ok.py").write_text(_TEST_OK, encoding="utf-8")
    _plant(repo / "scripts" / "check_structure.py", _NO_CHECK_ERRORS)
    for argv in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "init")):
        out = _run(repo, env, "git", *argv)
        assert out.returncode == 0, out.stdout
    return repo, env


def _verify(repo, env, *flags):
    return _run(repo, env, "make", *flags, "PY=" + sys.executable, "verify")


def _record_path(repo):
    return repo / _EVIDENCE["dir"] / "verify.json"


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    """The scratch gate run twice on one committed tree."""
    repo, env = _build(tmp_path_factory.mktemp("gate"))
    runs = []
    for _ in range(2):
        out = _verify(repo, env)
        status = _run(repo, env, "git", "status", "--porcelain").stdout
        runs.append((out, _record_path(repo).read_bytes(), status))
    return repo, env, runs


def test_a_real_gate_writes_byte_identical_records_on_a_rerun(gate):
    repo, env, runs = gate
    for out, _data, status in runs:
        assert out.returncode == 0, out.stdout
        assert status == "", status
    (_o1, first, _s1), (_o2, second, _s2) = runs
    assert first and first == second
    text = first.decode("utf-8")
    rec = json.loads(text)
    head = _run(repo, env, "git", "rev-parse", "HEAD").stdout.strip()
    assert rec["result"] == "pass" and rec["reasons"] == [], rec
    assert rec["tests"] == {"passed": 2, "failed": 0, "skipped": 0, "errors": 0}
    assert rec["source"]["commit"] == head
    assert rec["source"]["dirty"] is False
    assert rec["source"]["tree_changed"] is False
    assert [t["name"] for t in rec["targets"]] == ["before-gate", *_SCRATCH_GOALS]
    assert sorted(c[0] for c in cs.CHECKS) == sorted(
        k for k in rec["checks"] if not k.startswith("project:")
    )
    for leak in (str(repo), os.path.realpath(str(repo)), socket.gethostname()):
        assert leak not in text, leak
    assert '"%s"' % getpass.getuser() not in text
    assert text == json.dumps(rec, indent=2, sort_keys=True) + "\n"


def test_evidence_comparison_detects_a_clean_head_move(tmp_path, monkeypatch):
    repo, env = _build(tmp_path)
    for key, value in hermetic_git.git_env_vars(tmp_path / "work").items():
        monkeypatch.setenv(key, value)
    before, source = gate_evidence._source(str(repo))
    assert source["dirty"] is False
    assert gate_evidence._changed(str(repo), before) is False
    out = _run(repo, env, "git", "commit", "--allow-empty", "-qm", "move HEAD")
    assert out.returncode == 0, out.stdout
    after, moved = gate_evidence._source(str(repo))
    assert moved["dirty"] is False
    assert moved["commit"] != source["commit"]
    assert after != before
    assert gate_evidence._changed(str(repo), before) is True


def test_a_planted_failing_test_keeps_the_real_exit_and_writes_a_red_record(
    tmp_path,
):
    repo, env = _build(tmp_path)
    assert _verify(repo, env).returncode == 0
    clean = json.loads(_record_path(repo).read_text("utf-8"))
    (repo / "tests" / "test_bad.py").write_text(
        "def test_bad():\n    assert False\n", encoding="utf-8"
    )
    out = _verify(repo, env)
    # make's own code for a failed recipe, passed through the driver and the
    # outer make unchanged.
    assert out.returncode == 2, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["result"] == "fail" and "target-failed" in rec["reasons"], rec
    test = [t for t in rec["targets"] if t["name"] == "test"][0]
    assert test["result"] == "fail" and test["returncode"] == 2
    assert rec["tests"]["failed"] == 1 and rec["tests"]["passed"] == 2
    assert rec["source"]["dirty"] is True
    assert rec["source"]["tree_digest"] != clean["source"]["tree_digest"]


def test_make_i_verify_over_a_failing_test_still_writes_a_red_record(tmp_path):
    """`make -i` ignores every recipe's exit, so the `test` goal exits 0 over a
    failing test and the outer make exits 0 too: make's own semantics, no greener
    than before the record. The record judges pytest's counts, not only the goal's
    exit, so it is red and names the failure."""
    repo, env = _build(tmp_path)
    (repo / "tests" / "test_bad.py").write_text(
        "def test_bad():\n    assert False\n", encoding="utf-8"
    )
    out = _verify(repo, env, "-i")
    assert "(ignored)" in out.stdout, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["result"] == "fail", rec
    assert rec["reasons"] == ["tests-failed"], rec
    test = [t for t in rec["targets"] if t["name"] == "test"][0]
    assert test["result"] == "pass" and test["returncode"] == 0, test
    assert rec["tests"]["failed"] == 1, rec


def test_make_n_verify_runs_nothing_and_writes_nothing(tmp_path):
    repo, env = _build(tmp_path)
    out = _verify(repo, env, "-n")
    assert out.returncode == 0, out.stdout
    assert "--junitxml=" in out.stdout, out.stdout
    assert not (repo / _EVIDENCE["dir"]).exists()
    assert not (repo / ".pytest_cache").exists()


def test_the_record_validates_and_each_fault_twin_is_rejected(gate):
    jsonschema = optional_deps.importorskip("jsonschema", extra="dev")
    schema = json.loads((_ROOT / _EVIDENCE["schema"]).read_text("utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    _repo, _env, runs = gate
    rec = json.loads(runs[0][1].decode("utf-8"))
    validator.validate(rec)

    def twin(edit):
        bad = json.loads(json.dumps(rec))
        edit(bad)
        return bad

    twins = {
        "missing field": twin(lambda r: r.pop("gate")),
        "wrong type": twin(lambda r: r["tests"].__setitem__("passed", "2")),
        "extra field": twin(lambda r: r.__setitem__("host", "box")),
        "unknown version": twin(lambda r: r.__setitem__("schema_version", 2)),
    }
    for name, bad in twins.items():
        with pytest.raises(jsonschema.ValidationError):
            validator.validate(bad)
        assert name


def test_evidence_dir_is_ignored_in_keel_and_its_template(tmp_path):
    """Real git judges each ignore file this checkout ships: its own
    `.gitignore` and, in keel, the template's `.gitignore.jinja` twin. Each is
    judged alone in a fresh scratch repository, because the copier suite runs a
    generated project's tests before that project is a git work tree, and
    because a checkout's own `.git/info/exclude` must not be able to pass it."""
    rel = _EVIDENCE["dir"] + "/verify.json"
    files = [f for f in (".gitignore", ".gitignore.jinja") if (_ROOT / f).exists()]
    assert ".gitignore" in files, "no .gitignore to judge"
    work = tmp_path / "work"
    work.mkdir()
    env = _env(work)
    for name in files:
        proj = tmp_path / name.lstrip(".")
        proj.mkdir()
        shutil.copy(str(_ROOT / name), str(proj / ".gitignore"))
        assert _run(proj, env, "git", "init", "-q").returncode == 0
        assert git_tree.is_ignored(str(proj), rel), (name, rel)


def test_keels_verify_recipe_runs_the_driver_over_the_goals_check_w_reads():
    """The goals moved from prerequisites into the driver's `$(MAKE)` line, so a
    failing goal still lets the driver write a red record; check_W reads that
    line, so the label closure is the same as before."""
    rule = _keel_verify()
    assert rule.prereqs == [], rule.prereqs
    (cmd,) = rule.recipe
    assert cmd.startswith(
        "$(PY) scripts/gate_evidence.py --gate $@ --rebuild before-gate "
        '--alongside "$(GATE_ALONGSIDE)" -- $(MAKE) '
    ), cmd
    goals, unresolved = cs._recursions(cmd)
    assert goals == [
        "preflight",
        "check-all",
        "secret-scan",
        "lint",
        "typecheck",
        "trace",
        "eval",
        "test-fe",
        "test-sh",
        "test",
    ], goals
    assert unresolved == [], unresolved
    assert rule.recursions == goals, rule.recursions
    assert cs.target_effects(str(_ROOT))[0]["verify"] == (("local",), None)
    (test_rule,) = [
        r
        for r in cs.make_target_rules((_ROOT / "Makefile").read_text("utf-8"))
        if r.target == "test"
    ]
    assert any("$(JUNIT_XML)" in line for line in test_rule.recipe), test_rule.recipe


def _goal(name, counts):
    return {"name": name, "result": "pass", "returncode": 0, "tests": counts}


def test_a_goal_without_a_report_adds_no_counts_and_no_red():
    """`make verify` runs the frontend suites as their own goal, which writes no
    junit report, so its `tests` is null. That null adds nothing to the counts
    and is not by itself `no-test-report` while pytest's goal reported; with
    pytest's report missing the record is still red. A change that read a null
    as zeros would turn that red reason into `zero-tests` and fail here."""
    counts = {"passed": 5, "failed": 0, "skipped": 1, "errors": 0}
    targets = [_goal("test", counts), _goal("test-fe", None)]
    tests = gate_evidence._sum_counts(targets)
    assert tests == counts, tests
    assert gate_evidence.overall(
        targets, tests, tree_changed=False, checks_ok=True, check_errors=0
    ) == ("pass", [])

    targets = [_goal("test", None), _goal("test-fe", None)]
    tests = gate_evidence._sum_counts(targets)
    assert tests is None, tests
    assert gate_evidence.overall(
        targets, tests, tree_changed=False, checks_ok=True, check_errors=0
    ) == (
        "fail",
        ["no-test-report"],
    )


# A writer that crashes, planted into the scratch copy: the check pass inside the
# driver raising, and the renderer itself raising. Each must leave the gate red and
# replace the green record a clean run left.
_CRASHES = {
    "checks": (
        "check_structure.py",
        "\n\ndef run_checks(root):\n    raise RuntimeError('planted')\n",
        "checks-unavailable",
    ),
    "writer": (
        "gate_evidence.py",
        "\n\ndef render(record):\n    raise RuntimeError('planted')\n",
        "writer-error",
    ),
}


@pytest.mark.parametrize("where", sorted(_CRASHES))
def test_a_crashing_writer_keeps_the_gate_red_and_replaces_the_green_record(
    tmp_path, where
):
    repo, env = _build(tmp_path)
    assert _verify(repo, env).returncode == 0
    green = json.loads(_record_path(repo).read_text("utf-8"))
    assert green["result"] == "pass", green
    script, plant, reason = _CRASHES[where]
    _plant(repo / "scripts" / script, plant)
    out = _verify(repo, env)
    # The driver exits RED_RECORD (every goal passed, the evidence is red); make reports
    # its failed recipe as 2. Never 0.
    assert out.returncode == 2, out.stdout
    assert "planted" in out.stdout, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["result"] == "fail" and reason in rec["reasons"], rec


def test_a_check_error_through_the_real_driver_is_a_red_record(tmp_path):
    repo, env = _build(tmp_path)
    _plant(
        repo / "scripts" / "check_structure.py",
        '\n\ndef run_checks(root):\n    return [("A", "error", "planted")]\n',
    )
    out = _verify(repo, env)
    assert out.returncode == 2, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert (rec["result"], rec["reasons"]) == ("fail", ["checks-failed"]), rec


def test_the_test_policy_variable_reaches_the_goal_through_the_driver(tmp_path):
    """tests/optional_deps.py turns a skip into a failure when its variable names
    the surface. The driver hands each goal the allowlisted environment, so the
    variable must be on the allowlist, or `make verify` would quietly skip what
    the caller declared required: a gate greener than the caller asked for."""
    repo, env = _build(tmp_path)
    name = optional_deps.ENV_VAR
    (repo / "tests" / "test_policy.py").write_text(
        "import os\n\n\ndef test_policy():\n"
        "    assert os.environ.get(%r) == 'dev'\n" % name,
        encoding="utf-8",
    )
    env = dict(env)
    env[name] = "dev"
    out = _verify(repo, env)
    assert out.returncode == 0, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["tests"]["passed"] == 3, rec


# --- a record path through a symlink ------------------------------------------


def _listing(path):
    return sorted(
        (str(p.relative_to(path)), p.read_bytes() if p.is_file() else None)
        for p in path.rglob("*")
    )


@pytest.mark.parametrize("where", ["outside-the-tree", "inside-the-tree"])
def test_a_real_gate_refuses_an_evidence_dir_that_is_a_symlink(tmp_path, where):
    """`evidence.dir` is checked as text and against git's ignore rule, and a
    symlink there points the record and the report a goal's stale copy is
    deleted from at a directory neither looked at. The real driver, started by
    the real recipe, writes and removes nothing and no goal runs."""
    repo, env = _build(tmp_path)
    target = tmp_path / "elsewhere" if where == "outside-the-tree" else repo / "kept"
    (target / "junit").mkdir(parents=True)
    (target / "verify.json").write_text('{"result": "pass"}\n', encoding="utf-8")
    (target / "junit" / "test.xml").write_text("<stale/>\n", encoding="utf-8")
    before = _listing(target)
    (repo / _EVIDENCE["dir"]).symlink_to(target, target_is_directory=True)
    out = _verify(repo, env)
    assert out.returncode != 0, out.stdout
    assert "evidence.dir" in out.stdout and "symlink" in out.stdout, out.stdout
    assert "refused before any goal ran" in out.stdout, out.stdout
    assert "passed" not in out.stdout, out.stdout
    assert _listing(target) == before
    assert (repo / _EVIDENCE["dir"]).is_symlink()
    assert not (repo / ".pytest_cache").exists()


# --- one date for every goal of a run -----------------------------------------

_RUN_DATE = _EVIDENCE.get("run_date", {})
_DAY = datetime.timedelta(days=1)

# A goal's test writes the date it was handed where the run leaves it: pytest's
# own environment is the last link of driver -> make -> recipe -> pytest.
_TEST_SEES_THE_DATE = """import os


def test_the_run_date_reached_this_goal():
    with open("seen-run-date.txt", "w") as fh:
        fh.write(os.environ.get(%r, "<unset>"))
"""


def _date_gate(base):
    assert _RUN_DATE, "config/project.json has no evidence.run_date"
    repo, env = _build(base)
    (repo / "tests" / "test_date.py").write_text(
        _TEST_SEES_THE_DATE % _RUN_DATE["env"], encoding="utf-8"
    )
    with (repo / ".gitignore").open("a", encoding="utf-8") as fh:
        fh.write("seen-run-date.txt\n")
    for argv in (("add", "-A"), ("commit", "-q", "-m", "date")):
        assert _run(repo, env, "git", *argv).returncode == 0
    env = dict(env)
    env.pop(_RUN_DATE["env"], None)
    return repo, env


def test_every_goal_of_a_run_is_handed_the_date_the_driver_read(tmp_path):
    repo, env = _date_gate(tmp_path)
    seen = repo / "seen-run-date.txt"
    for _attempt in range(2):
        before = datetime.date.today()
        out = _verify(repo, env)
        if datetime.date.today() == before:
            break
    assert out.returncode == 0, out.stdout
    assert seen.read_text("utf-8") == before.isoformat()
    # A run started inside an outer run keeps the outer run's date: it began
    # yesterday and is still going.
    outer = (datetime.date.today() - _DAY * (_RUN_DATE["max_age_days"] - 1)).isoformat()
    out = _verify(repo, dict(env, **{_RUN_DATE["env"]: outer}))
    assert out.returncode == 0, out.stdout
    assert seen.read_text("utf-8") == outer


@pytest.mark.parametrize(
    "supplied",
    ["too-old", "tomorrow", "not-a-date", ""],
)
def test_a_real_gate_refuses_a_supplied_date_before_any_goal(tmp_path, supplied):
    """The bound is config's, so the oldest refused date is computed from it; a
    day of slack either side keeps the case true if the clock passes midnight
    between this line and the driver's read."""
    repo, env = _date_gate(tmp_path)
    today = datetime.date.today()
    value = {
        "too-old": (today - _DAY * (_RUN_DATE["max_age_days"] + 2)).isoformat(),
        "tomorrow": (today + _DAY * 2).isoformat(),
    }.get(supplied, supplied)
    out = _verify(repo, dict(env, **{_RUN_DATE["env"]: value}))
    assert out.returncode != 0, out.stdout
    assert "refused before any goal ran" in out.stdout, out.stdout
    assert _RUN_DATE["env"] in out.stdout, out.stdout
    assert not (repo / "seen-run-date.txt").exists()
    assert not (repo / _EVIDENCE["dir"]).exists()


# --- the guide's section on the record, held equal to the files that own it ----

_GUIDE = _ROOT / "docs" / "guides" / "deterministic-checks.md"
_SECTION = "## The gate's evidence record"


def _with_before_gate(base, recipe):
    """A scratch gate with an earlier green record, whose before-gate is *recipe*."""
    repo, env = _build(base)
    makefile = repo / "Makefile"
    text = makefile.read_text(encoding="utf-8")
    old = "check-python before-gate: ; @true\n"
    assert old in text
    new = "check-python: ; @true\nbefore-gate: ; %s\n" % recipe
    makefile.write_text(text.replace(old, new), encoding="utf-8")
    for argv in (("add", "-A"), ("commit", "-qm", "chore: before-gate")):
        assert _run(repo, env, "git", *argv).returncode == 0
    record = _record_path(repo)
    record.parent.mkdir(exist_ok=True)
    record.write_text('{"result": "pass"}', encoding="utf-8")
    return repo, env, record


def test_no_earlier_green_stands_while_git_reads_the_tree(tmp_path, monkeypatch):
    """A run stopped in its first 0.3 s once left the record of the run before it."""
    repo, _env_names, record = _with_before_gate(tmp_path, "@true")
    monkeypatch.chdir(repo)
    stood = []

    def fails(_root):
        stood.append(json.loads(record.read_text("utf-8"))["result"])
        raise gate_evidence.git_tree.GitFailedError(128, "broken")

    monkeypatch.setattr(gate_evidence, "_source", fails)
    status = gate_evidence.main(["--gate", "verify", "--", "make", "test"])
    assert status is gate_evidence.ExitCode.USAGE
    assert stood == ["fail"]
    assert json.loads(record.read_text("utf-8"))["result"] == "fail"


def test_a_failed_rebuild_leaves_no_earlier_green_record(tmp_path):
    repo, env, record = _with_before_gate(tmp_path, "@exit 1")
    out = _verify(repo, env)
    assert out.returncode != 0, out.stdout
    rec = json.loads(record.read_text("utf-8"))
    assert rec["result"] == "fail" and "target-failed" in rec["reasons"]
    results = {t["name"]: t["result"] for t in rec["targets"]}
    assert results == {"before-gate": "fail", "ok": "not-run", "test": "not-run"}


def test_the_record_is_red_while_the_rebuild_runs(tmp_path):
    """So a run that is killed there leaves no earlier green record either."""
    during = _EVIDENCE["dir"] + "/during.json"
    recipe = "@cp %s/verify.json %s" % (_EVIDENCE["dir"], during)
    repo, env, _record = _with_before_gate(tmp_path, recipe)
    out = _verify(repo, env)
    assert out.returncode == 0, out.stdout
    rec = json.loads((repo / during).read_text("utf-8"))
    assert (rec["result"], rec["reasons"]) == ("fail", ["incomplete"])


def test_a_rebuild_is_no_change_of_the_tree_during_the_run(tmp_path):
    repo, env, record = _with_before_gate(tmp_path, "@echo built > built.txt")
    out = _verify(repo, env)
    assert out.returncode == 0, out.stdout
    source = json.loads(record.read_text("utf-8"))["source"]
    assert (source["dirty"], source["tree_changed"]) == (True, False)
    snap = gate_evidence.git_tree.tree_snapshot(str(repo))
    assert source["tree_digest"] == gate_evidence.git_tree.snapshot_digest(snap)


def _guide_section():
    text = _GUIDE.read_text("utf-8")
    assert _SECTION in text, "%s lost its section %r" % (_GUIDE.name, _SECTION)
    body = text.split(_SECTION, 1)[1]
    return body.partition("\n## ")[0]


def _table_rows(section):
    """{first-cell text: second-cell text} for each body row of the field table."""
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 2 and "`" in cells[0]:
            rows[cells[0]] = cells[1]
    return rows


def _ticked(text):
    return text.split("`")[1::2]


def test_the_guide_names_the_record_as_the_schema_and_the_makefile_define_it():
    """docs/guides/deterministic-checks.md describes the record's fields, its
    closed reasons vocabulary and the goals `make verify` runs. The schema owns
    the first two and keel's verify recipe the third, so each copy in the guide
    is read back and held equal to its owner: a rename in either one fails here
    until the guide follows."""
    schema = json.loads((_ROOT / _EVIDENCE["schema"]).read_text("utf-8"))
    section = _guide_section()
    rows = _table_rows(section)
    fields = sorted(f for cell in rows for f in _ticked(cell))
    assert fields == sorted(schema["properties"]), fields
    (reasons_row,) = [v for k, v in rows.items() if "`reasons`" in k]
    assert "closed vocabulary:" in reasons_row, reasons_row
    named = _ticked(reasons_row.split("closed vocabulary:", 1)[1])
    assert sorted(named) == sorted(schema["$defs"]["reason"]["enum"]), named
    for key, owner in (
        ("`source`", schema["properties"]["source"]["properties"]),
        ("`tests`", schema["$defs"]["counts"]["properties"]),
    ):
        text = rows[key] if key == "`source`" else rows[key].split(". ", 1)[0]
        named = {name for name in _ticked(text) if name.isidentifier()}
        assert set(owner) == named, (
            key,
            sorted(set(owner) - named),
            sorted(named - set(owner)),
        )
    target_results = schema["$defs"]["target"]["properties"]["result"]["enum"]
    statuses = rows["`targets`"].split("`result` (", 1)[1].split(")", 1)[0]
    named = set(_ticked(statuses))
    assert set(target_results) == named, (
        sorted(set(target_results) - named),
        sorted(named - set(target_results)),
    )
    _before, opener, after = section.partition("runs each goal (")
    assert opener, "the guide no longer lists the goals verify runs"
    goals = after.partition(")")[0]
    (cmd,) = _keel_verify().recipe
    assert _ticked(goals) == cs._recursions(cmd)[0], goals


@pytest.mark.parametrize("field", ["source", "tests", "targets"])
def test_guide_rejects_vocabulary_its_owner_no_longer_names(
    tmp_path, monkeypatch, field
):
    schema = json.loads((_ROOT / _EVIDENCE["schema"]).read_text("utf-8"))
    if field == "source":
        schema["properties"]["source"]["properties"].pop("commit")
    elif field == "tests":
        schema["$defs"]["counts"]["properties"].pop("passed")
    else:
        schema["$defs"]["target"]["properties"]["result"]["enum"].remove("pass")
    path = tmp_path / "schema.json"
    path.write_text(json.dumps(schema), encoding="utf-8")
    monkeypatch.setitem(_EVIDENCE, "schema", str(path))
    with pytest.raises(AssertionError):
        test_the_guide_names_the_record_as_the_schema_and_the_makefile_define_it()


def test_outer_run_date_survives_midnight(tmp_path, monkeypatch):
    from types import SimpleNamespace

    today = datetime.date(2026, 1, 1)
    date_reader = SimpleNamespace(
        today=lambda: today, fromisoformat=datetime.date.fromisoformat
    )
    monkeypatch.setattr(
        sys.modules[__name__], "datetime", SimpleNamespace(date=date_reader)
    )
    seen = tmp_path / "seen-run-date.txt"
    attempts = []

    def verify(repo, env):
        supplied = env.get(_RUN_DATE["env"])
        attempts.append(supplied)
        if supplied is None:
            seen.write_text(today.isoformat(), encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="")
        age = (today + _DAY - datetime.date.fromisoformat(supplied)).days
        seen.write_text(supplied, encoding="utf-8")
        return SimpleNamespace(
            returncode=int(age > _RUN_DATE["max_age_days"]),
            stdout="date expired at midnight",
        )

    monkeypatch.setattr(
        sys.modules[__name__], "_date_gate", lambda base: (tmp_path, {})
    )
    monkeypatch.setattr(sys.modules[__name__], "_verify", verify)
    test_every_goal_of_a_run_is_handed_the_date_the_driver_read(tmp_path)
    assert len(attempts) == 2


# --- goals run under the shared supervisor ------------------------------------

_SLEEPER = ".evidence/sleeper"
_LIMIT_S = 60
_NEEDS_PROC = pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="reads /proc")


def _start_gate(base, recipe, grace=None):
    """The real driver over one goal `g` running *recipe*, in a scratch
    repository holding keel's manifest and schema, the manifest's stop grace
    set to *grace* when one is given. -> (repository, process)."""
    repo = base / "repo"
    repo.mkdir()
    script_copy.copy_with_imports(repo, _ROOT, _GATE_DATA)
    if grace is not None:
        manifest = json.loads((repo / "config" / "project.json").read_text("utf-8"))
        manifest["make_targets"]["gate_stop_grace_seconds"] = grace
        (repo / "config" / "project.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
    (repo / ".gitignore").write_text(_EVIDENCE["dir"] + "/\n", encoding="utf-8")
    (repo / "Makefile").write_text("g:\n\t@%s\n" % recipe, encoding="utf-8")
    env = _env(base)
    for argv in (["git", "init", "-q"], ["git", "add", "-A"]):
        assert _run(repo, env, *argv).returncode == 0
    script = str(_ROOT / "scripts" / "gate_evidence.py")
    return repo, subprocess.Popen(
        [sys.executable, "-B", script, "--gate", "verify", "--", "make", "g"],
        cwd=str(repo),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _gone(pid):
    deadline = time.monotonic() + _LIMIT_S
    while process_state.alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    return not process_state.alive(pid)


def _end(gate, repo):
    """Whatever a failed assertion left of this test's own processes."""
    if gate.poll() is None:
        gate.kill()
        gate.wait()
    path = repo / _SLEEPER
    if path.exists() and process_state.alive(int(path.read_text())):
        os.kill(int(path.read_text()), signal.SIGKILL)


@_NEEDS_PROC
@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
def test_a_stop_signal_is_the_interrupted_result_and_leaves_no_orphan(tmp_path, signum):
    repo, gate = _start_gate(
        tmp_path,
        "mkdir -p .evidence; sleep 120 & echo $$! > %s; echo started; wait" % _SLEEPER,
    )
    try:
        # Read while the goal still runs: its output streams through.
        assert b"started\n" in iter(gate.stdout.readline, b"")
        sleeper = int((repo / _SLEEPER).read_text())
        gate.send_signal(signum)
        _out, err = gate.communicate(timeout=_LIMIT_S)
        assert gate.returncode == gate_evidence.ExitCode.INTERRUPTED, err.decode()
        assert _gone(sleeper)
        record = json.loads(_record_path(repo).read_text("utf-8"))
        assert (record["result"], record["reasons"]) == ("fail", ["incomplete"])
    finally:
        _end(gate, repo)


@_NEEDS_PROC
def test_what_a_goal_leaves_running_is_ended_and_fails_the_goal(tmp_path):
    repo, gate = _start_gate(
        tmp_path,
        "mkdir -p .evidence; sleep 120 > /dev/null 2>&1 & echo $$! > %s; "
        "echo done; echo aside >&2" % _SLEEPER,
    )
    try:
        out, err = gate.communicate(timeout=_LIMIT_S * 2)
        assert b"done\n" in out and b"aside\n" in err
        sleeper = int((repo / _SLEEPER).read_text())
        assert _gone(sleeper)
        assert str(sleeper) in err.decode(), err.decode()
        record = json.loads(_record_path(repo).read_text("utf-8"))
        assert record["targets"][0]["result"] == "fail"
        assert gate.returncode == gate_evidence.ExitCode.FAILED, err.decode()
    finally:
        _end(gate, repo)


_BYTES = 100000
# Longer than the gate's start, the scratch grace of 1 s and the settle together,
# so a wait that counted this reader's pause would have run out.
_PAUSE_S = 5


def test_a_slow_reader_of_the_gate_costs_a_goal_nothing(tmp_path):
    """More output than a pipe holds, read only after the stop grace has passed."""
    repo, gate = _start_gate(
        tmp_path, "head -c %d /dev/zero | tr '\\0' x" % _BYTES, grace=1
    )
    try:
        time.sleep(_PAUSE_S)
        out, err = gate.communicate(timeout=_LIMIT_S)
        assert out.count(b"x") >= _BYTES, (len(out), err.decode())
        record = json.loads(_record_path(repo).read_text("utf-8"))
        assert record["targets"][0]["result"] == "pass", err.decode()
    finally:
        _end(gate, repo)


@_NEEDS_PROC
def test_a_goal_writes_to_the_gate_s_own_stdout(tmp_path):
    """So a goal at a terminal sees one, and no copy of its output can be lost."""
    repo, gate = _start_gate(
        tmp_path,
        "mkdir -p .evidence; exec 3>&1; readlink /proc/self/fd/3 > .evidence/fd1",
    )
    try:
        own = "pipe:[%d]" % os.fstat(gate.stdout.fileno()).st_ino
        _out, err = gate.communicate(timeout=_LIMIT_S)
        seen = (repo / ".evidence" / "fd1").read_text("utf-8").strip()
        assert seen == own, err.decode()
    finally:
        _end(gate, repo)
