"""
title: Integration — the smallest project keel generates stays small, and re-proves only the make targets it changed
kind: tests
layer: n/a
summary: Keeps the smallest project keel generates small: its file and line counts stay under a limit recorded here that only falls. It also proves that such a project re-proves only the make targets it has changed.

The faults: a new target with a wrong label, a shipped target whose recipe changed, and
one whose program changed. The sweep of test_make_target_effects.py runs each and fails
it. With the record removed the same sweep runs every target, which is where keel proves
its targets in a project's own shape; there, each target may load only programs the
record's reader found, and only a target it always runs may write a git-ignored file. A
project from a template with no record gets one by `copier update`, with no conflict.
Excluded from generated projects with the other `test_copier_*.py` meta-tests.
"""

import json
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Sequence
from pathlib import Path

import pytest

import hermetic_git
import optional_deps

optional_deps.importorskip("copier", extra="template")

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs
import record_shipped_targets as shipped
import test_make_target_effects as effects
from child_env import build_child_env

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not ((_ROOT / ".git").exists() and (_ROOT / "copier.yml").is_file()),
        reason="needs a git checkout of the template",
    ),
]

# What a minimal project holds, rounded up. Lower a number when a change takes
# files away; never raise one to make room.
_MAX_FILES = 500
_MAX_LINES = 141000
# Words of the rules files an agent loads to add a module and its test there.
_MAX_RULE_WORDS = 1700
_ANSWERS = ("frontend_stack=none", "showcase=false", "shell=false")
_FLAGS = ("--trust", "--defaults", "--vcs-ref", "HEAD", "--quiet")
_TASK = "scripts/jobs/record_shipped_targets.py"


def _run(argv, cwd, env):
    r = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True)
    assert r.returncode == 0, "%s: %s%s" % (argv, r.stdout, r.stderr)
    return r.stdout


def _commit(root, env, message):
    _run(["git", "add", "-A"], root, env)
    _run(["git", "commit", "-qm", message], root, env)


def _generate(template, project, env):
    data = [word for answer in _ANSWERS for word in ("--data", answer)]
    argv = [sys.executable, "-m", "copier", "copy", *_FLAGS, *data]
    _run([*argv, str(template), str(project)], template, env)
    _run(["git", "init", "-q"], project, env)
    _commit(project, env, "generated")


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """(template clone, its minimal project, the git environment of both)."""
    work = tmp_path_factory.mktemp("minimal")
    env = hermetic_git.git_env(work)
    env["COPIER_CACHE_DIR"] = str(work / "cache")
    template, project = work / "template", work / "project"
    hermetic_git.clone_including_worktree(str(_ROOT), str(template), str(work))
    _generate(template, project, env)
    return template, project, env


@pytest.fixture
def project(made, tmp_path):
    """This test's own copy of the minimal project."""
    return Path(shutil.copytree(made[1], tmp_path / "project", symlinks=True))


def _replace(root, rel, old, new):
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def _why(root):
    """{target: reason} for each target the record does not settle."""
    return {name: why for name, why in effects._as_shipped(root)[1].items() if why}


def test_a_minimal_project_stays_under_its_recorded_size(made):
    _template, project, env = made
    listed = _run(["git", "ls-files", "-z"], project, env).split("\0")[:-1]
    files = [project / rel for rel in listed]
    lines = sum(path.read_bytes().count(b"\n") for path in files)
    remedy = (
        "a minimal project now holds %d files and %d lines, over the ceiling of %d and "
        "%d: keep the new files in the template (an `_exclude` row in copier.yml, "
        "docs/adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md says "
        "which tests may stay), or take as much away elsewhere; do not raise the ceiling"
        % (len(files), lines, _MAX_FILES, _MAX_LINES)
    )
    assert len(files) <= _MAX_FILES and lines <= _MAX_LINES, remedy


def test_the_rules_loaded_for_a_first_change_stay_short(
    made: tuple[Path, Path, dict[str, str]],
) -> None:
    """An agent loads the AGENTS.md of each directory it writes in and of every
    directory above it. What a document orders read beyond those is review's: only
    its wording says so."""
    project = made[1]
    above = {
        folder
        for place in ("src/backend/new.py", "tests/unit/backend/test_new.py")
        for folder in Path(place).parents
    }
    words = {
        (folder / "AGENTS.md").as_posix(): len(
            (project / folder / "AGENTS.md").read_text(encoding="utf-8").split()
        )
        for folder in above
        if (project / folder / "AGENTS.md").is_file()
    }
    assert {"AGENTS.md", "src/AGENTS.md", "tests/AGENTS.md"} <= set(words)
    assert sum(words.values()) <= _MAX_RULE_WORDS, (
        "a first change now loads %d words of rules, over %d: move what a gate's "
        "message already says, or what few changes need, to the page that owns it; do "
        "not raise the ceiling: %s" % (sum(words.values()), _MAX_RULE_WORDS, words)
    )


def test_an_untouched_project_runs_only_what_a_config_file_decides(made):
    template, project, env = made
    settled, reasons = effects._as_shipped(project)
    assert set(reasons.values()) == {None}, _why(project)
    local = set(effects._local_targets(project))
    skipped = set(effects._policy(project)["effect_proof_skip"])
    assert local - skipped - settled == shipped.ALWAYS
    assert len(settled & local) > 30
    written = (project / shipped.RECORD).read_bytes()
    assert json.loads(written) == shipped.shipped(str(template))
    argv = [sys.executable, "-B", _TASK, "--template", str(template)]
    _run(argv, project, env)
    assert (project / shipped.RECORD).read_bytes() == written, "a second run differs"
    assert not (_ROOT / shipped.RECORD).exists(), "keel runs every target of its own"


def _add_target(root):
    with open(root / "Makefile", "a", encoding="utf-8") as fh:
        fh.write("\n.PHONY: stats\nstats: ## [local] Count\n\t@echo 1 > stats.txt\n")


def _change_recipe(root):
    _replace(
        root,
        "Makefile",
        "\t$(PY) scripts/cdmon_sync.py --check\n",
        "\t$(PY) scripts/cdmon_sync.py --check\n\t@echo 1 > stats.txt\n",
    )


def _change_program(root):
    _replace(
        root,
        "scripts/cdmon_sync.py",
        '\nif __name__ == "__main__":\n',
        '\nif __name__ == "__main__":\n    open("stats.txt", "w").close()\n',
    )


@pytest.mark.parametrize(
    "change, target, why, also",
    [
        (_add_target, "stats", "the project added it", set()),
        (_change_recipe, "check-cdmon", "its rule changed", {"check-all", "verify"}),
        (
            _change_program,
            "check-cdmon",
            "it reaches scripts/cdmon_sync.py, which is not as keel shipped it",
            {"check-all", "verify"},
        ),
    ],
)
def test_a_changed_target_runs_and_its_wrong_label_fails(
    made, project, tmp_path, change, target, why, also
):
    change(project)
    _commit(project, made[2], "the project's change")
    settled, _ = effects._as_shipped(project)
    found = _why(project)
    assert found[target] == why
    assert set(found) == {target} | also, found
    # The targets a config file decides, and the composite, add only time here.
    settled = set(settled) | shipped.ALWAYS | also
    ran, failures, _ = effects._sweep(
        project, sys.executable, tmp_path / "homes", settled
    )
    assert ran == [target]
    assert [(f["target"], f["changed"]) for f in failures] == [(target, ["stats.txt"])]


@pytest.mark.parametrize(
    "line",
    [
        "PY = python3",
        "export STATS = 1",
        "DEST = here",
        "PATH = /opt/bin",
        "MAKEFLAGS = -i",
        "SHELL = /bin/zsh",
        "STATS := $(shell date)",
        ".ONESHELL:",
        "%.txt: ; @echo",
        "define STATS\nx\nendef",
        "ifdef CI\nendif",
    ],
)
def test_a_line_outside_a_rule_that_can_reach_a_recipe_runs_every_target(project, line):
    with open(project / "Makefile", "a", encoding="utf-8") as fh:
        fh.write("\n%s\n" % line)
    makefile = (project / "Makefile").read_text(encoding="utf-8")
    reasons = shipped.changed_targets(str(project), [makefile])
    assert set(reasons.values()) == {
        "the project added `%s` outside a rule" % line.split("\n")[0]
    }


def test_a_line_no_shipped_recipe_reads_runs_nothing_more(project):
    with open(project / "Makefile", "a", encoding="utf-8") as fh:
        fh.write("\n# ours\nSTATS_OUT = $(shell date)\ninclude ops/stats.mk\n")
    (project / "ops/stats.mk").write_text(
        "OURS := 1\nstats: ## [local] Count\n\t@echo $(OURS)\n", encoding="utf-8"
    )
    assert _why(project) == {"stats": "the project added it"}


def test_a_makefile_make_reads_first_runs_every_target(project):
    (project / "GNUmakefile").write_text("include Makefile\n", encoding="utf-8")
    assert set(_why(project).values()) == {
        "make reads GNUmakefile in place of Makefile"
    }


@pytest.mark.parametrize("record", [None, "", "[]", '{"schema": "other/1"}'])
def test_a_record_it_cannot_use_runs_every_target(project, record):
    path = project / shipped.RECORD
    path.unlink()
    if record is not None:
        path.write_text(record, encoding="utf-8")
    settled, reasons = effects._as_shipped(project)
    assert settled == set()
    assert set(reasons.values()) == {
        "config/shipped-targets.json is absent or cannot be used"
    }


def test_the_projects_own_structure_checks_run_every_target_that_reaches_them(project):
    path = project / "config/project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["structure"]["project_checks"] = "ours"
    path.write_text(json.dumps(data), encoding="utf-8")
    found = _why(project)
    assert found["check"] == "it runs the project's own checks in ours"
    assert "check-docs" in found and "check-python" not in found


def _passes_the_gates(project: Path, names: Sequence[str], tests: list[str]) -> None:
    """Structure, lint and format on *names*, and the *tests*, in the project."""
    env = build_child_env(root=str(project), extra={"PYTHONPATH": "src:."})
    for argv in (
        ["scripts/check_structure.py"],
        ["-m", "ruff", "check", *names],
        ["-m", "ruff", "format", "--check", *names],
        ["-m", "pytest", "-q", "-p", "no:cacheprovider", *tests],
    ):
        _run([sys.executable, *argv], project, env)


def test_the_readmes_own_route_passes_the_gates_as_pasted(project):
    """The reader's steps under "Your own routes and startup": each python block
    into the file its text names, and what the test server needs into the config."""
    text = (project / "api/rest_fastapi/README.md").read_text(encoding="utf-8")
    section = text.split("## Your own routes and startup\n", 1)[1].split("\n## ")[0]
    names = ("api/rest_fastapi/project_api.py", "tests/e2e/test_greeting.py")
    blocks = [part.split("```")[0] for part in section.split("```python\n")[1:]]
    assert len(blocks) == len(names)
    for name, block in zip(names, blocks, strict=True):
        assert "`%s`" % name in section or "`%s`" % Path(name).name in section, name
        (project / name).write_text(block, encoding="utf-8")
    setting = section.split("`e2e.server.env`, here `", 1)[1].split("`")[0]
    _replace(project, "config/project.json", '"env": {},', '"env": %s,' % setting)
    secret = section.split("`e2e.server.secret_env` for a secret, here `", 1)[1]
    empty, listed = ('"secret_env": %s' % each for each in ("[]", secret.split("`")[0]))
    _replace(project, "config/project.json", empty, listed)

    gates = ("test_e2e_coverage", "test_reference_drift")
    tests = [names[1]] + ["tests/integration/%s.py" % name for name in gates]
    _passes_the_gates(project, names, tests)


def test_the_first_change_passes_the_gates_as_pasted(project: Path) -> None:
    """CONTRIBUTING.md says its first section is all a first commit needs, so the
    files and the subject it shows must be enough."""
    text = (project / "CONTRIBUTING.md").read_text(encoding="utf-8")
    section = text.split("## Your first change\n", 1)[1].split("\n## ")[0]
    names = ("tests/unit/backend/test_tally.py", "src/backend/tally.py")
    blocks = [part.split("```")[0] for part in section.split("```python\n")[1:]]
    for name, block in zip(names, blocks, strict=True):
        assert "`%s`" % name in section, name
        (project / name).write_text(textwrap.dedent(block), encoding="utf-8")
    message = project / ".git" / "COMMIT_EDITMSG"
    message.write_text(section.split("such as `", 1)[1].split("`")[0], encoding="utf-8")
    _passes_the_gates(project, names, [names[0]])
    argv = [sys.executable, "scripts/commit_subject.py", "--message-file", str(message)]
    _run(argv, project, build_child_env(root=str(project)))


def _ignored(root):
    """{git-ignored file: its mtime}, bytecode aside."""
    out = subprocess.run(
        ["git", "ls-files", "-oi", "--exclude-standard", "-z"],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    listed = [rel for rel in out.split("\0") if rel and "__pycache__" not in rel]
    return {rel: (root / rel).stat().st_mtime_ns for rel in listed}


def test_every_target_holds_in_a_project_and_loads_only_what_the_record_covers(
    project, tmp_path, monkeypatch
):
    """The one place keel runs every target in a project's own shape, so a
    project may leave them out. The bytecode a target leaves names each module it
    imported: one the reader did not reach would be a change nobody sees."""
    (project / shipped.RECORD).unlink()
    settled, _ = effects._as_shipped(project)
    assert settled == set()
    text = (project / "Makefile").read_text(encoding="utf-8")
    rules, _shared = shipped._split(shipped.statements(text))
    programs = shipped._Programs(str(project))
    index = {rule.target: rule for rule in cs.make_target_rules(text)}
    tiers = cs.pytest_selections([("Makefile", text)])
    faults, run_target = [], effects.rmt.run_target

    def closed(target, seen):
        if target in index and target not in seen:
            seen.add(target)
            for child in index[target].prereqs:
                closed(child, seen)
        return seen

    def watched(target, **kwargs):
        for cache in list(project.rglob("__pycache__")):
            shutil.rmtree(cache)
        before = _ignored(project)
        result = run_target(target, **kwargs)
        after = _ignored(project)
        runs = closed(target, set())
        # A test tier runs the project's own code; tests/isolation_guard.py
        # holds that to its scratch directory in every run of the suite.
        if target in tiers or runs & shipped.ALWAYS:
            return result
        wrote = sorted(rel for rel in after if after[rel] != before.get(rel))
        if wrote:
            faults.append("%s writes %s, so it belongs in ALWAYS" % (target, wrote))
        reached = set().union(*(programs.reached(rules[name]) for name in runs))
        loaded = {
            (path.parent.parent / (path.name.split(".")[0] + ".py"))
            .relative_to(project)
            .as_posix()
            for path in project.rglob("__pycache__/*.pyc")
        }
        if loaded - reached:
            faults.append("%s loads unseen %s" % (target, sorted(loaded - reached)))
        return result

    monkeypatch.setattr(effects.rmt, "run_target", watched)
    ran, failures, _ = effects._sweep(project, sys.executable, tmp_path / "homes")
    assert len(ran) > 30
    assert failures == [], json.dumps(failures, indent=2)
    assert faults == [], "\n".join(faults)


def test_an_update_brings_the_record_and_keeps_the_projects_change(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    env["COPIER_CACHE_DIR"] = str(work / "cache")
    template, project = tmp_path / "template", tmp_path / "project"
    hermetic_git.clone_including_worktree(str(_ROOT), str(template), str(work))
    config = template / "copier.yml"
    current = config.read_text(encoding="utf-8")
    kept = [ln for ln in current.split("\n") if _TASK not in ln]
    config.write_text("\n".join(kept), encoding="utf-8")
    _commit(template, env, "the older template")
    _generate(template, project, env)
    assert not (project / shipped.RECORD).exists()
    _change_program(project)
    _commit(project, env, "the project's change")
    # Twice: a project with no record, then one whose record must be replaced.
    config.write_text(current, encoding="utf-8")
    for number in range(2):
        with open(template / "scripts/shell_gate.py", "a", encoding="utf-8") as fh:
            fh.write("# version %d\n" % number)
        _commit(template, env, "newer template %d" % number)
        _run([sys.executable, "-m", "copier", "update", *_FLAGS], project, env)
        assert _run(["git", "ls-files", "-u"], project, env) == ""
        record = json.loads((project / shipped.RECORD).read_text(encoding="utf-8"))
        assert record == shipped.shipped(str(template))
        assert set(_why(project)) == {"check-cdmon", "check-all", "verify"}
        _commit(project, env, "updated")
