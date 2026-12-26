"""
title: Integration — the document freshness rule goes red on each planted fault
kind: tests
layer: n/a
summary: Proves that the gate test_doc_freshness.py can fail: a restored hand register fails, and a stale stamp is judged over scratch repositories. The gate itself, test_doc_freshness.py, ships to projects; its proof stays in the template (ADR K-0033).
"""

import datetime
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "tests"))

import child_env  # noqa: E402
import exit_codes  # noqa: E402
import expiring_tier  # noqa: E402
import expiring_tier_data  # noqa: E402
import review_docs  # noqa: E402
import test_doc_freshness as gate  # noqa: E402
from test_doc_freshness import (  # noqa: E402
    _DAY,
    _DOC,
    _RUN_DATE,
    _git,
    _judge,
    _touched_yesterday,
)

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.integration


def test_a_restored_hand_register_fails_the_gate(tmp_path, monkeypatch):
    register = tmp_path / "test-docs" / "coverage" / "register.md"
    register.parent.mkdir(parents=True)
    register.write_text("Hand coverage\n", encoding="utf-8")
    matrix = tmp_path / ".evidence" / "traceability" / "matrix.json"
    matrix.parent.mkdir(parents=True)
    matrix.write_text("{}\n", encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(
            {
                "expiring_tier": {
                    "expires": "2027-01-31",
                    "baseline": "config/baseline.json",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    with pytest.raises(AssertionError, match="make trace"):
        gate.test_requirement_coverage_has_no_hand_register()


def test_a_recorded_hand_register_warns_until_expiry(tmp_path, monkeypatch):
    register = tmp_path / "test-docs" / "coverage" / "register.md"
    register.parent.mkdir(parents=True)
    register.write_text("Project edits\n", encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(
            {
                "expiring_tier": {
                    "expires": "2027-01-31",
                    "baseline": "config/baseline.json",
                }
            }
        ),
        encoding="utf-8",
    )
    check = "hand-coverage-register"
    identity = (
        "test-docs/coverage/register.md: hand coverage register duplicates generated coverage"
        " — remove it; make trace derives .evidence/traceability/matrix.json"
    )
    checks = {name: [] for name in expiring_tier_data.CHECKS}
    checks[check] = [identity]
    (tmp_path / "config" / "baseline.json").write_text(
        json.dumps({"checks": checks, "commit": "v0.1.0"}), encoding="utf-8"
    )
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    monkeypatch.setattr(
        expiring_tier, "run_today", lambda root: datetime.date(2027, 1, 30)
    )
    with pytest.warns(expiring_tier.ExpiringTierWarning, match="make trace"):
        gate.test_requirement_coverage_has_no_hand_register()
    monkeypatch.setattr(
        expiring_tier, "run_today", lambda root: datetime.date(2027, 1, 31)
    )
    with pytest.raises(AssertionError, match="ended on 2027-01-31"):
        gate.test_requirement_coverage_has_no_hand_register()


def test_freshness_gate_skips_a_directory_with_no_repository(tmp_path, monkeypatch):
    for key, value in hermetic_git.git_env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.setattr(gate, "_ROOT", tmp_path)
    with pytest.raises(pytest.skip.Exception, match="no git repository"):
        gate.test_every_governed_document_is_fresh()


def test_strict_freshness_quotes_a_corrupt_heads_git_status(tmp_path):
    repo, env = _touched_yesterday(tmp_path, datetime.date.today())
    (repo / ".git" / "HEAD").write_bytes(b"not a git head\n")
    env["GIT_CEILING_DIRECTORIES"] = str(repo.parent)
    judged = _judge(repo, env)
    assert judged.returncode == exit_codes.ExitCode.USAGE, judged.stderr
    assert "git exited 128" in judged.stderr
    assert "freshness unverified" not in judged.stdout


def test_freshness_disables_filter_drivers_and_keeps_the_index(tmp_path, monkeypatch):
    repo, env = _touched_yesterday(tmp_path, datetime.date.today())
    doc = repo / "docs" / "note.md"
    # A size change lets status skip hashing; an old, same-size edit must hash.
    doc.write_text((_DOC % "2020-01-01").replace("# t", "# x"), encoding="utf-8")
    os.utime(doc, (1_600_000_000, 1_600_000_000))
    baseline_marker = tmp_path / "unprotected-filter-ran"
    marker = tmp_path / "filter-ran"
    command = "printf ran > %s; cat" % shlex.quote(str(marker))
    _git(
        repo,
        env,
        "config",
        "filter.probe.clean",
        "printf ran > %s; cat" % shlex.quote(str(baseline_marker)),
    )
    _git(repo, env, "config", "filter.probe.smudge", command)
    _git(repo, env, "config", "filter.probe.required", "true")
    (repo / ".git" / "info" / "attributes").write_text(
        "docs/*.md filter=probe\n", encoding="utf-8"
    )
    _git(repo, env, "--no-optional-locks", "status", "--porcelain=v1", "-z")
    assert baseline_marker.read_bytes() == b"ran", (
        "the unprotected status must run the filter"
    )
    _git(repo, env, "config", "filter.probe.clean", command)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    index = repo / ".git" / "index"
    before = index.read_bytes(), index.stat().st_mtime_ns
    calls = []
    run = subprocess.run

    def recorded(argv, **kwargs):
        calls.append(argv)
        result = run(argv, **kwargs)
        assert not (repo / ".git" / "index.lock").exists()
        return result

    monkeypatch.setattr(subprocess, "run", recorded)
    assert review_docs.collect(str(repo))
    assert not marker.exists()
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before
    for argv in calls:
        if "status" in argv or "log" in argv:
            assert "--no-optional-locks" in argv
            for option in ("clean=", "smudge=", "process=", "required=false"):
                assert "filter.probe." + option in argv


@pytest.mark.parametrize("stamp", ["2026-09-02", "2026-09-01"])
def test_a_cherry_picked_document_is_judged_by_when_its_text_was_written(
    tmp_path, stamp
):
    """A later committer date preserves freshness, but an old stamp stays stale."""
    work = tmp_path / "work"
    work.mkdir()
    git = hermetic_git.git_env(work)
    written = "2026-09-02"
    landed = "2026-09-03"
    git.update(
        GIT_AUTHOR_DATE=written + "T12:00:00+0000",
        GIT_COMMITTER_DATE=written + "T12:00:00+0000",
    )
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    for argv in (
        ("init", "-q"),
        ("commit", "-q", "--allow-empty", "-m", "base"),
        ("checkout", "-q", "-b", "landing"),
        ("checkout", "-q", "-b", "written"),
    ):
        _git(repo, git, *argv)
    text = _DOC % stamp
    (repo / "docs" / "note.md").write_text(text, encoding="utf-8")
    _git(repo, git, "add", "docs/note.md")
    _git(repo, git, "commit", "-q", "-m", "write document")
    commit = _git(repo, git, "rev-parse", "HEAD").strip()
    _git(repo, git, "checkout", "-q", "landing")
    _git(
        repo,
        dict(git, GIT_COMMITTER_DATE=landed + "T12:00:00+0000"),
        "cherry-pick",
        commit,
    )
    assert _git(repo, git, "log", "-1", "--format=%as %cs").strip() == (
        written + " " + landed
    )
    assert (repo / "docs" / "note.md").read_text(encoding="utf-8") == text
    env = child_env.build_child_env(extra=hermetic_git.git_env_vars(work))
    judged = _judge(repo, env)
    if stamp == written:
        assert judged.returncode == exit_codes.ExitCode.OK, (
            judged.stdout + judged.stderr
        )
        assert " 0 stale" in judged.stdout, judged.stdout
    else:
        assert judged.returncode == exit_codes.ExitCode.FAILED, (
            judged.stdout + judged.stderr
        )
        assert "STALE docs/note.md" in judged.stdout, judged.stdout
        assert written in judged.stdout and stamp in judged.stdout, judged.stdout


def test_a_tree_the_suite_commits_inside_a_run_begun_yesterday_stays_fresh(
    tmp_path, monkeypatch
):
    """The suite commits the trees it judges: tests/hermetic_git.py
    `clone_including_worktree` commits the working tree, and the copier tests
    commit what they generate. A `make verify` begun before midnight stamped a
    touched document with the run's date and then committed it after midnight,
    so git dated the commit a day past the stamp and the judge called the
    document committed stale (three goals, 17 and 133 documents, measured). The
    suite's git environment dates a commit by the run, so the commit and the
    stamp agree; the run begins on the clock's yesterday, the oldest day
    config/project.json `evidence.run_date.max_age_days` lets it have."""
    assert _RUN_DATE, "config/project.json has no evidence.run_date"
    name = _RUN_DATE["env"]
    assert _RUN_DATE["max_age_days"] >= 1, "a run could not cross midnight at all"
    for _attempt in range(2):
        began = datetime.date.today() - _DAY
        monkeypatch.setenv(name, began.isoformat())
        base = tmp_path / ("try%d" % _attempt)
        work = base / "work"
        work.mkdir(parents=True)
        repo = base / "repo"
        (repo / "docs").mkdir(parents=True)
        (repo / "docs" / "note.md").write_text(
            _DOC % began.isoformat(), encoding="utf-8"
        )
        git = hermetic_git.git_env(work)
        for argv in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "run")):
            _git(repo, git, *argv)
        committed = _git(repo, git, "log", "-1", "--format=%as").strip()
        env = child_env.build_child_env(extra=hermetic_git.git_env_vars(work))
        env.pop("SOURCE_DATE_EPOCH", None)
        judged = _judge(repo, env)
        if datetime.date.today() - _DAY == began:
            break
    assert env.get(name) == began.isoformat(), "the judge did not get the run date"
    assert committed == began.isoformat(), (committed, began)
    assert judged.returncode == exit_codes.ExitCode.OK, judged.stdout + judged.stderr
    assert " 0 stale" in judged.stdout, judged.stdout
