"""
title: Integration — the replayed eval gate, run as a real CLI over a scratch repository
kind: tests
layer: n/a
summary: Runs the eval gate (scripts/run_evals.py --mode replay) as a command in a scratch repository. It proves that the shipped evals pass, that running them twice gives identical reports, and that every agent has an eval that can fail.
@covers scripts/run_evals.py

Every agent package needs a doer of its own name that a shipped case drives. Every
shipped case must reject a set of generic wrong replies, so none passes whatever the
model says.

This file is the rerun proof of the report writer. The cases that plant each fault are
in test_evals_gate_proof.py, which stays in the template.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import git_tree  # noqa: E402
from evals import DOERS, SCORERS, load_config, load_suites  # noqa: E402

import hermetic_git  # noqa: E402
import script_copy  # noqa: E402
import source_tree  # noqa: E402

pytestmark = pytest.mark.integration

_CONFIG = load_config(_ROOT)
# Runtime datasets and configuration need whole trees; script_copy derives
# the Python modules imported by the CLI.
_TREES = ("evals", "models", "agents", "runtimes", "config")
_SCRIPTS = ("run_evals.py",)
_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")


def _git(repo, env, *argv):
    out = subprocess.run(
        ("git",) + argv,
        cwd=str(repo),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )
    assert out.returncode == 0, out.stdout
    return out.stdout


def build_scratch(base):
    """A committed scratch repository holding the eval gate; (repo, env)."""
    work = base / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    repo = base / "repo"
    repo.mkdir()
    for tree in _TREES:
        shutil.copytree(str(_ROOT / tree), str(repo / tree), ignore=_IGNORE)
    (repo / "scripts").mkdir()
    script_copy.copy_with_imports(repo, _ROOT, ["scripts/" + n for n in _SCRIPTS])
    shutil.copy(str(_ROOT / ".gitignore"), str(repo / ".gitignore"))
    _git(repo, env, "init", "-q")
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "init")
    return repo, env


def run_cli(repo, env, mode="replay"):
    return subprocess.run(
        [
            sys.executable,
            str(repo / "scripts" / "run_evals.py"),
            "--mode",
            mode,
            "--root",
            str(repo),
        ],
        cwd=str(repo),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )


def report_path(repo, mode="replay"):
    return repo / _CONFIG.report_dir / ("%s.json" % mode)


def read_report(repo, mode="replay"):
    return json.loads(report_path(repo, mode).read_text("utf-8"))


def test_replay_over_the_tree_is_green_and_a_fixed_point(tmp_path):
    repo, env = build_scratch(tmp_path)
    before = git_tree.tree_snapshot(str(repo))
    first = run_cli(repo, env)
    assert first.returncode == 0, first.stdout
    text = report_path(repo).read_bytes()
    second = run_cli(repo, env)
    assert second.returncode == 0, second.stdout
    assert report_path(repo).read_bytes() == text
    assert git_tree.tree_snapshot(str(repo)) == before
    report = json.loads(text.decode("utf-8"))
    assert (report["result"], report["reasons"], report["mode"]) == (
        "pass",
        [],
        "replay",
    )
    assert (report["calls"], report["model"]) == (0, None)
    assert report["suites"] and all(s["passed"] == s["total"] for s in report["suites"])
    assert str(tmp_path) not in text.decode("utf-8")


def test_the_shipped_dataset_uses_every_scorer_and_doer():
    suites = load_suites(_CONFIG, _ROOT)
    cases = [c for s in suites for c in s.cases]
    assert cases
    assert {c.scorer_name for c in cases} == set(SCORERS)
    assert {c.doer for c in cases} == set(DOERS)


def _agents(root=_ROOT):
    """Every agent package under agents/ of the checkout *root*: a directory
    holding an __init__.py, less the trees its config/project.json declares
    left out."""
    return sorted(
        d.name
        for d in source_tree.outside_left_out(root, list((root / "agents").iterdir()))
        if (d / "__init__.py").is_file()
    )


def test_every_agent_has_a_doer_and_a_shipped_case():
    """An agent with no doer has no eval, and a doer with no case judges
    nothing; the doer takes the agent's package name."""
    agents = _agents()
    assert agents, "no agent package found under agents/"
    named = {c.doer for s in load_suites(_CONFIG, _ROOT) for c in s.cases}
    assert [a for a in agents if a not in DOERS] == []
    assert [a for a in agents if a not in named] == []


# Replies that answer no case: empty, a shrug in one sentence, a bare
# yes/no, an empty JSON object, and the same shrugs as three lines, the
# shape the triage prompt asks for.
_GENERIC_WRONG = (
    "",
    "I don't know.",
    "Nothing to add.",
    "N/A.",
    "Yes.",
    "No.",
    "OK",
    "{}",
    "I don't know.\nNothing to add.\nN/A.",
)


def test_every_shipped_case_can_fail():
    """A case its scorer passes whatever the model says proves nothing: each
    shipped case's scorer must reject every generic wrong reply."""
    cases = [c for s in load_suites(_CONFIG, _ROOT) for c in s.cases]
    assert cases
    vacuous = [
        (c.id, reply)
        for c in cases
        for reply in _GENERIC_WRONG
        if SCORERS[c.scorer_name].score(reply, c.params)[0]
    ]
    assert vacuous == []


# --- three answers from git: not installed, no repository, ran and failed ------
