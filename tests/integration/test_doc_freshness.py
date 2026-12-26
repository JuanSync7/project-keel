"""
title: Integration — every governed document is stamped no earlier than its last commit's author date
kind: tests
layer: n/a
summary: Fails a document whose `updated:` date is older than its last commit, or not today's when the file has uncommitted changes. The author date counts, so a commit that is only cherry-picked later does not make a document stale.

The rule lives in scripts/jobs/review_docs.py. It is no check_* letter, because
check_structure.py never calls git (ADR K-0009). With no git or no repository it skips
and says so.

test_doc_freshness_proof.py plants each fault and stays in the template.
"""

import datetime
import json
import os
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
import review_docs  # noqa: E402

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.integration


def test_requirement_coverage_has_no_hand_register():
    findings = []
    if (_ROOT / "test-docs" / "coverage" / "register.md").exists():
        findings.append(
            "test-docs/coverage/register.md:1: hand coverage register duplicates generated coverage"
            " — remove it; make trace derives .evidence/traceability/matrix.json"
        )
    red = expiring_tier.apply("hand-coverage-register", findings, str(_ROOT))
    assert not red, "\n".join(red)


def test_every_governed_document_is_fresh():
    """A stale `updated:` is a document lying about itself to every reader and
    to the corpus that ranks by recency (CONVENTIONS §1). The remedy is one
    line: set `updated:` to today in the change that touches the file, which
    `make restamp-docs` (scripts/jobs/restamp_docs.py) does for every finding."""
    records = review_docs.collect(str(_ROOT))
    if records is None:
        pytest.skip("no git repository -- freshness cannot be compared")
    # The judge's own clock, so this gate and `make check-docs` (and the writer,
    # `make restamp-docs`) agree on what today is under a pinned build too.
    today = review_docs.resolve_today(None, os.environ).isoformat()
    stale = review_docs.stale_findings(records, today)
    assert not stale, "%d stale document(s):\n%s" % (
        len(stale),
        "\n".join("  %s: %s" % (f["path"], f["reason"]) for f in stale),
    )


# --- one date for a whole gate run --------------------------------------------

_JUDGE = _ROOT / "scripts" / "jobs" / "review_docs.py"


_RUN_DATE = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))[
    "evidence"
].get("run_date", {})


_DAY = datetime.timedelta(days=1)


_DOC = "---\ntitle: t\nupdated: %s\n---\n\n# t\n"


def _git(repo, env, *argv):
    out = subprocess.run(
        ["git"] + list(argv),
        cwd=str(repo),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )
    assert out.returncode == 0, out.stdout
    return out.stdout


def _touched_yesterday(tmp_path, stamp):
    """A repository with one governed document, committed long ago, changed in
    the working tree and stamped *stamp*: the tree a gate run that began on
    *stamp* is still judging after midnight. (repo, the child's environment
    with neither a run date nor a pinned build date)."""
    work = tmp_path / "work"
    work.mkdir(parents=True)
    git = hermetic_git.git_env(work)
    old = "2020-01-01T12:00:00+0000"
    git.update(GIT_AUTHOR_DATE=old, GIT_COMMITTER_DATE=old)
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs" / "note.md").write_text(_DOC % "2020-01-01", encoding="utf-8")
    for argv in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "one")):
        _git(repo, git, *argv)
    (repo / "docs" / "note.md").write_text(
        _DOC % stamp.isoformat() + "\nA new paragraph.\n", encoding="utf-8"
    )
    env = child_env.build_child_env(extra=hermetic_git.git_env_vars(work))
    for name in ("SOURCE_DATE_EPOCH", _RUN_DATE.get("env")):
        env.pop(name, None)
    return repo, env


def _judge(repo, env, **extra):
    return subprocess.run(
        [sys.executable, "-B", str(_JUDGE), "--root", str(repo), "--strict"],
        cwd=str(repo),
        env=dict(env, **extra),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )


def test_a_doc_stamped_on_the_run_date_stays_fresh_after_the_clock_passes_midnight(
    tmp_path,
):
    """The gate's two late readers of the freshness rule (this file's test above
    and `make check-docs`) each read the clock when they started, so a `make
    verify` begun before midnight on a tree with a touched document turned red
    after it. Here the clock is already a day past the stamp: with the run's
    date handed down the document is fresh, and without it it is stale, which
    is the rule "`updated:` means touched" still standing."""
    assert _RUN_DATE, "config/project.json has no evidence.run_date"
    name = _RUN_DATE["env"]
    assert _RUN_DATE["max_age_days"] >= 1, "a run could not cross midnight at all"
    for _attempt in range(2):
        began = datetime.date.today() - _DAY
        repo, env = _touched_yesterday(tmp_path / ("try%d" % _attempt), began)
        runs = {
            "run-date": _judge(repo, env, **{name: began.isoformat()}),
            "clock": _judge(repo, env),
            "too-old": _judge(
                repo,
                env,
                **{name: (began - _DAY * _RUN_DATE["max_age_days"]).isoformat()},
            ),
            "tomorrow": _judge(repo, env, **{name: (began + 2 * _DAY).isoformat()}),
            "not-a-date": _judge(repo, env, **{name: "yesterday"}),
            # A pinned build date outranks the run's date, as it outranks the
            # clock: it is the caller's explicit pin (ADR K-0010).
            "pinned": _judge(
                repo, env, SOURCE_DATE_EPOCH="4102444800", **{name: began.isoformat()}
            ),
        }
        if datetime.date.today() - _DAY == began:
            break
    codes = {key: (run.returncode, run.stderr) for key, run in runs.items()}
    assert runs["run-date"].returncode == exit_codes.ExitCode.OK, codes
    assert " 0 stale" in runs["run-date"].stdout, runs["run-date"].stdout
    assert runs["clock"].returncode == exit_codes.ExitCode.FAILED, codes
    assert "STALE docs/note.md" in runs["clock"].stdout, runs["clock"].stdout
    for refused in ("too-old", "tomorrow", "not-a-date"):
        assert runs[refused].returncode == exit_codes.ExitCode.USAGE, (refused, codes)
        assert name in runs[refused].stderr, (refused, codes)
        assert "STALE" not in runs[refused].stdout, refused
    assert runs["pinned"].returncode == exit_codes.ExitCode.FAILED, codes
