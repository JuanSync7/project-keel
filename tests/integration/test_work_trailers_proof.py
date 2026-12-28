"""
title: Integration — the work-trailer and commit-subject gates catches each planted fault
kind: tests
layer: n/a
summary: Proves that the gates on commit subjects and `Slice:` trailers catch each planted fault, on throwaway repositories, and that the commit hook's own command line works.

The gate itself, test_work_trailers.py, ships to projects; its proof stays in the
template (ADR K-0033).
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, cast

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
import child_env  # noqa: E402
import commit_subject  # noqa: E402
from test_work_trailers import (  # noqa: E402
    TrailerGateError,
    _subject_failure,
    _trailer_failure,
    subject_findings,
    trailer_findings,
)

from hermetic_git import git_env  # noqa: E402

pytestmark = pytest.mark.integration


# --- the rule, pinned on throwaway repositories -------------------------------

_PLAN = (
    "---\ntitle: t\nkind: design\nid: x-plan\n---\n\n# Plan\n\n"
    "## CMP-1 — first\n\n| Slice | Subject |\n|---|---|\n| CMP-1.S1 | a |\n"
    "| CMP-1.S2 | b |\n"
)


def _run(repo, env, *argv):
    r = subprocess.run(
        ("git",) + argv,
        cwd=str(repo),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert r.returncode == 0, "git %s: %s" % (" ".join(argv), r.stderr)
    return r.stdout.strip()


@pytest.fixture
def toy(tmp_path):
    """A repository with the default block, a plan of CMP-1.S1..S2 and one
    trailer-free commit; returns (root, env, commit)."""
    if shutil.which("git") is None:
        pytest.skip("no git on PATH")
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    (root / "docs" / "design").mkdir(parents=True)
    with open(str(_ROOT / "config" / "project.json"), encoding="utf-8") as fh:
        manifest = json.load(fh)
    data = {
        "name": "demo",
        "work_naming": manifest["work_naming"],
        "tests": manifest["tests"],
    }
    (root / "config" / "project.json").write_text(json.dumps(data), encoding="utf-8")
    (root / "docs" / "design" / "plan.md").write_text(_PLAN, encoding="utf-8")
    env = git_env(tmp_path)
    _run(root, env, "init", "-q")
    _run(root, env, "add", "-A")
    _run(root, env, "commit", "-q", "-m", "init")

    def commit(message):
        _run(root, env, "commit", "-q", "--allow-empty", "-m", message)
        return _run(root, env, "rev-parse", "HEAD")

    return root, env, commit


def _set_boundary(root, boundary):
    path = root / "config" / "project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["work_naming"]["adoption_boundary"] = boundary
    path.write_text(json.dumps(data), encoding="utf-8")


def test_a_well_formed_trailer_block_is_clean(toy):
    root, env, commit = toy
    commit(
        "feat: x\n\nWhy.\n\nSlice: CMP-1.S2\nBacklog: KEEL-12\n"
        "Co-Authored-By: A <a@example.invalid>"
    )
    result = trailer_findings(root, env)
    assert result == {"skip": None, "commits": 2, "trailers": 2, "findings": []}


@pytest.mark.parametrize(
    "message, says",
    [
        ("x\n\nSlice: CMP-1.S1\nSlice: CMP-1.S2", "more than one"),
        ("x\n\nSlice: jarvis:CMP-1.S1", "repository prefix"),
        ("x\n\nSlice: demo:CMP-1.S1", "repository prefix"),
        ("x\n\nSlice: CMP-1-S1", "is not a"),
        ("x\n\nSlice: C2-4", "is not a"),
        ("x\n\nSlice: CMP-1.S9", "names no slice"),
        ("x\n\nSlice: CMP-1.S1\nBacklog: keel-12", "backlog_id"),
        ("x\n\nslice: CMP-1.S1", "is spelled 'Slice'"),
        ("x\n\nSlice: CMP-1.S1\n\nMore prose after it.", "outside the trailer block"),
    ],
    ids=[
        "two",
        "foreign-prefix",
        "own-prefix",
        "hyphen",
        "retired",
        "undeclared",
        "backlog",
        "case",
        "misplaced",
    ],
)
def test_a_bad_trailer_is_a_finding(toy, message, says):
    root, env, commit = toy
    sha = commit(message)
    result = trailer_findings(root, env)
    assert result["skip"] is None, result
    assert len(result["findings"]) == 1, result
    assert result["findings"][0].startswith(sha[:12] + ": "), result
    assert says in result["findings"][0], result


def test_a_campaign_heading_with_the_own_prefix_declares_its_slices(toy):
    """check_Z reads `## demo:CMP-1` as this repository's campaign; the
    trailer gate reads the same plan the same way, so the two agree."""
    root, env, commit = toy
    plan = root / "docs" / "design" / "plan.md"
    plan.write_text(_PLAN.replace("## CMP-1", "## demo:CMP-1"), encoding="utf-8")
    commit("x\n\nSlice: CMP-1.S1")
    result = trailer_findings(root, env)
    assert result == {"skip": None, "commits": 2, "trailers": 1, "findings": []}


@pytest.mark.parametrize(
    "message",
    [
        "slice: split the parser into two passes",
        "x\n\nBacklog: nothing left after the sweep, see notes.\n\nMore.",
        "x\n\nSlice: the second half waits.\n\nMore.",
    ],
    ids=["subject", "backlog-prose", "slice-prose"],
)
def test_prose_that_opens_with_a_trailer_key_is_not_a_trailer(toy, message):
    """A history written before adoption may start a line with `slice:` or
    `Backlog:` in prose. Only a line whose value is shaped like the id the
    key carries is a misplaced trailer; anything else is prose and the
    trailer-free history stays a stated skip."""
    root, env, commit = toy
    commit(message)
    result = trailer_findings(root, env)
    assert result["findings"] == [], result
    assert result["skip"] == "no Slice: or Backlog: trailer in 2 commit(s)", result


@pytest.mark.parametrize(
    "message, key",
    [
        ("x\n\nSlice: CMP-1.S1\n\nMore prose after it.", "Slice"),
        ("x\n\nBacklog: KEEL-12\n\nMore prose after it.", "Backlog"),
        ("Slice: CMP-1.S1", "Slice"),
    ],
    ids=["slice", "backlog", "as-subject"],
)
def test_an_id_shaped_line_outside_the_trailer_block_is_a_finding(toy, message, key):
    root, env, commit = toy
    sha = commit(message)
    result = trailer_findings(root, env)
    assert result["findings"] == [
        sha[:12] + ": 1 %s: line(s) outside the trailer block; git reads a "
        "trailer only in the message's last paragraph" % key
    ], result


def test_commits_before_the_adoption_boundary_are_not_judged(toy):
    root, env, commit = toy
    boundary = commit("old\n\nSlice: CMP-9.S9")
    commit("new\n\nSlice: CMP-1.S1")
    _set_boundary(root, boundary)
    result = trailer_findings(root, env)
    assert result == {"skip": None, "commits": 1, "trailers": 1, "findings": []}
    _set_boundary(root, None)
    assert len(trailer_findings(root, env)["findings"]) == 1


def test_a_boundary_off_the_history_fails_closed(toy):
    root, env, commit = toy
    _set_boundary(root, "no-such-ref")
    with pytest.raises(TrailerGateError, match="does not resolve"):
        trailer_findings(root, env)
    orphan = _run(root, env, "commit-tree", "HEAD^{tree}", "-m", "orphan")
    _set_boundary(root, orphan)
    with pytest.raises(TrailerGateError, match="not an ancestor"):
        trailer_findings(root, env)


def test_a_missing_block_fails_closed_and_says_only_what_is_known(toy):
    """With no grammar there is nothing to judge a trailer against, so the gate
    refuses; and a project without a plan doc is not told it has one."""
    root, env, _commit = toy
    (root / "docs" / "design" / "plan.md").unlink()
    (root / "config" / "project.json").write_text('{"name": "demo"}', encoding="utf-8")
    with pytest.raises(TrailerGateError) as caught:
        trailer_findings(root, env)
    message = str(caught.value)
    assert "work_naming is missing" in message
    assert "plan doc" not in message


def test_nothing_to_judge_is_a_stated_skip_with_its_count(toy):
    root, env, commit = toy
    commit("plain\n\nCo-Authored-By: A <a@example.invalid>")
    result = trailer_findings(root, env)
    assert result["skip"] == "no Slice: or Backlog: trailer in 2 commit(s)", result
    _set_boundary(root, "HEAD")
    result = trailer_findings(root, env)
    assert result["commits"] == 0 and result["skip"].startswith("no commit after"), (
        result
    )


def test_the_gate_is_a_fixed_point(toy):
    """Reading twice gives one answer: the judge writes nothing."""
    root, env, commit = toy
    commit("x\n\nSlice: CMP-1.S9")
    assert trailer_findings(root, env) == trailer_findings(root, env)


@pytest.mark.parametrize("in_block", [True, False], ids=["trailer", "body"])
def test_backtracking_backlog_pattern_is_refused(toy: Any, *, in_block: bool) -> None:
    root, env, commit = toy
    pattern, value = "^(a+)+$", "a" * 100 + "!"
    path = root / "config" / "project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["work_naming"]["backlog_id"] = pattern
    data["tests"] = {"child_timeout_seconds": 2}
    path.write_text(json.dumps(data), encoding="utf-8")
    commit("x\n\nBacklog: " + value + ("" if in_block else "\n\nMore prose."))
    judge = cast(Callable[..., Any], trailer_findings)
    with pytest.raises(AssertionError) as caught:
        judge(root, env)
    message = str(caught.value)
    assert "work_naming.backlog_id" in message
    assert "tests.child_timeout_seconds" in message
    assert "timeout" in message and "repair" in message
    assert pattern not in message and value not in message


# Subject checks have their own boundary: trailer adoption does not waive them.
def _subject_boundary(root, boundary):
    path = root / "config" / "project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    # One vocabulary: the toy takes keel's own policy and moves only the boundary.
    shipped = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    data["commit_subject"] = dict(shipped["commit_subject"], adoption_boundary=boundary)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("subject", ["wip", "Update file"])
def test_subject_unstructured_after_valid_commit(toy, subject):
    root, env, commit = toy
    boundary = commit("old bad subject")
    commit("feat: valid")
    sha = commit(subject)
    _subject_boundary(root, boundary)
    result = subject_findings(root, env)
    assert result["commits"] == 2 and result["skip"] is None
    assert len(result["findings"]) == 1
    assert sha[:12] in result["findings"][0]
    assert subject in result["findings"][0]


def test_subject_bad_with_valid_slice(toy):
    root, env, commit = toy
    boundary = _run(root, env, "rev-parse", "HEAD")
    sha = commit("stuff\n\nSlice: CMP-1.S1")
    _subject_boundary(root, boundary)
    result = subject_findings(root, env)
    assert len(result["findings"]) == 1
    assert sha[:12] in result["findings"][0] and "stuff" in result["findings"][0]
    assert not trailer_findings(root, env)["findings"]


def test_subject_trailer_free_range_is_judged(toy):
    root, env, commit = toy
    boundary = _run(root, env, "rev-parse", "HEAD")
    commit("docs: valid without trailers")
    _subject_boundary(root, boundary)
    result = subject_findings(root, env)
    assert result["skip"] is None and result["commits"] == 1
    assert not result["findings"]


def test_subject_zero_range_is_refused(toy):
    root, env, _commit = toy
    _subject_boundary(root, "HEAD")
    result = subject_findings(root, env)
    assert result["commits"] == 0
    assert (
        result["refusal"]
        == "no commit after commit_subject.adoption_boundary HEAD; 0 commit(s) judged"
    )


def test_subject_boundary_fails_closed(toy):
    root, env, _commit = toy
    _subject_boundary(root, "no-such-ref")
    with pytest.raises(
        TrailerGateError, match="commit_subject.adoption_boundary.*does not resolve"
    ):
        subject_findings(root, env)
    orphan = _run(root, env, "commit-tree", "HEAD^{tree}", "-m", "orphan")
    _subject_boundary(root, orphan)
    with pytest.raises(
        TrailerGateError, match="commit_subject.adoption_boundary.*not an ancestor"
    ):
        subject_findings(root, env)


def test_subject_failure_names_its_boundary_key(toy):
    root, env, _commit = toy
    _subject_boundary(root, None)
    message = _subject_failure(subject_findings(root, env))
    assert "init" in message
    assert "config/project.json commit_subject.adoption_boundary" in message
    assert "work_naming" not in message
    assert "reachable from it are not judged. null sets no boundary." in message


def test_trailer_failure_names_its_boundary_key(toy):
    root, env, commit = toy
    commit("feat: bad trailer\n\nSlice: CMP-9.S9")
    result = trailer_findings(root, env)
    assert result["findings"], result
    message = _trailer_failure(result)
    assert "CMP-9.S9" in message
    assert "config/project.json work_naming.adoption_boundary" in message
    assert "commit_subject" not in message
    assert "reachable from it are not judged. null sets no boundary." in message


def test_subject_null_boundary_judges_initial_commit(toy):
    root, env, _commit = toy
    _subject_boundary(root, None)
    result = subject_findings(root, env)
    assert result["commits"] == 1 and "init" in result["findings"][0]


def test_subject_merge_is_counted_without_judging(toy):
    root, env, commit = toy
    boundary = _run(root, env, "rev-parse", "HEAD")
    other = commit("feat: side")
    _run(root, env, "checkout", "--detach", boundary)
    commit("fix: main")
    _run(root, env, "merge", "--no-ff", other, "-m", "tool merge subject")
    _subject_boundary(root, boundary)
    result = subject_findings(root, env)
    assert result["commits"] == 2 and result["merges"] == 1
    assert not result["findings"] and result["refusal"] is None


@pytest.mark.parametrize("interpreter", [sys.executable, "/usr/bin/python3"])
@pytest.mark.parametrize(
    "message, expected",
    [
        ("\n# comment\n\nfeat(Core/a,b)!: valid\n\nbody", 0),
        ("wip\n\nSlice: CMP-1.S1", 1),
        (None, 2),
    ],
)
def test_subject_cli(toy, interpreter, message, expected):
    root, _env, _commit = toy
    _subject_boundary(root, None)
    path = root / "message"
    if message is not None:
        path.write_text(message, encoding="utf-8")
    proc = subprocess.run(
        [
            interpreter,
            "-B",
            str(_ROOT / "scripts" / "commit_subject.py"),
            "--message-file",
            str(path),
        ],
        cwd=root,
        env=child_env.build_child_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == expected, proc.stderr
    if expected == 1:
        assert "commit_subject" in proc.stderr and "wip" in proc.stderr
        # The words to choose from, so nobody has to open the manifest.
        types = json.loads((root / "config/project.json").read_text())
        assert ", ".join(types["commit_subject"]["types"]) in proc.stderr
    if expected == 2:
        assert "cannot read message" in proc.stderr


@pytest.mark.parametrize("interpreter", [sys.executable, "/usr/bin/python3"])
@pytest.mark.parametrize(
    "key, value",
    [
        ("types", []),
        ("types", ["feat", "feat"]),
        ("types", ["Feat"]),
        ("types", ["2fix"]),
        ("types", "feat"),
        ("scope_chars", ""),
        ("scope_chars", "a(b"),
        ("scope_chars", "a b"),
        ("adoption_boundary", 7),
    ],
)
def test_subject_cli_malformed_policy(toy, interpreter, key, value):
    root, _env, _commit = toy
    _subject_boundary(root, None)
    path = root / "config" / "project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["commit_subject"][key] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    message = root / "message"
    message.write_text("feat: valid", encoding="utf-8")
    proc = subprocess.run(
        [
            interpreter,
            "-B",
            str(_ROOT / "scripts" / "commit_subject.py"),
            "--message-file",
            str(message),
        ],
        cwd=root,
        env=child_env.build_child_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 14, proc.stderr
    assert "commit_subject." + key in proc.stderr


@pytest.mark.parametrize(
    "subject",
    [
        "feat: x",
        "fix(core): x",
        "docs!: x",
        "refactor(Core/a_b.c,d-e)!: x",
        "test: x",
        "ci: x",
        "chore: x",
        "style: x",
        "perf: x",
        "release: x",
    ],
)
def test_subject_matcher_accepts_declared_shapes(toy, subject):
    import commit_subject

    root, _env, _commit = toy
    _subject_boundary(root, None)
    assert (
        commit_subject.subject_findings(subject, commit_subject.load_policy(str(root)))
        == []
    )


@pytest.mark.parametrize(
    "subject",
    [
        "",
        "wip",
        "feature: x",
        "feat(): x",
        "feat(bad scope): x",
        "feat: ",
        "feat:  x",
        "feat: x ",
        "feat:x",
        "feat(core)!!: x",
        "feat: x\ny",
        " feat: x",
    ],
)
def test_subject_matcher_refuses_invalid_shapes(toy, subject):
    import commit_subject

    root, _env, _commit = toy
    _subject_boundary(root, None)
    assert commit_subject.subject_findings(
        subject, commit_subject.load_policy(str(root))
    )


@pytest.mark.parametrize("block", [None, {}, {"types": ["feat"]}])
def test_subject_missing_policy_fails_closed(toy, block):
    root, env, _commit = toy
    path = root / "config" / "project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["commit_subject"] = block
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TrailerGateError, match="commit_subject"):
        subject_findings(root, env)


def test_subject_matcher_obeys_loaded_vocabulary_and_scope(toy):
    root, _env, _commit = toy
    _subject_boundary(root, None)
    policy = commit_subject.load_policy(str(root))
    policy["types"] = ["feat"]
    policy["scope_chars"] = "abc"
    before = json.dumps(policy)
    assert commit_subject.subject_findings("feat(abc): valid", policy) == []
    assert commit_subject.subject_findings("feat(Z): invalid", policy)
    assert commit_subject.subject_findings("fix: invalid", policy)
    assert json.dumps(policy) == before


def test_subject_types_come_from_config_alone(toy):
    """A project's own type list is the whole vocabulary: an added type
    passes, and a type the list leaves out is refused."""
    root, env, commit = toy
    boundary = _run(root, env, "rev-parse", "HEAD")
    commit("build(deps): pin the toolchain")
    sha = commit("feat: not in this project's list")
    _subject_boundary(root, boundary)
    path = root / "config" / "project.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["commit_subject"]["types"] = ["build", "fix"]
    path.write_text(json.dumps(data), encoding="utf-8")
    result = subject_findings(root, env)
    assert result["commits"] == 2
    assert len(result["findings"]) == 1 and sha[:12] in result["findings"][0]


@pytest.mark.parametrize("prefix", ["fixup! ", "squash! ", "amend! "])
def test_subject_hook_autosquash_is_still_judged_in_history(toy, prefix):
    from child_read import child_timeout

    root, env, commit = toy
    boundary = _run(root, env, "rev-parse", "HEAD")
    _subject_boundary(root, boundary)
    message = prefix + "feat: original"
    commit(message)
    path = root / "message"
    path.write_text(message, encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(_ROOT / "scripts/commit_subject.py"),
            "--message-file",
            str(path),
        ],
        cwd=root,
        env=child_env.build_child_env(),
        capture_output=True,
        text=True,
        timeout=child_timeout(),
    )
    assert proc.returncode == 0, proc.stderr
    assert message in subject_findings(root, env)["findings"][0]


@pytest.mark.parametrize("merging, expected", [(True, 0), (False, 1)])
def test_subject_hook_merge_marker_is_beside_message(toy, merging, expected):
    from child_read import child_timeout

    root, _env, _commit = toy
    _subject_boundary(root, None)
    gitdir = root / ".git"
    # A different git directory models a linked worktree without consulting git.
    message_dir = root / "worktree-gitdir"
    message_dir.mkdir()
    (gitdir / "MERGE_HEAD").write_text("unrelated", encoding="utf-8")
    if merging:
        (message_dir / "MERGE_HEAD").write_text("side", encoding="utf-8")
    message = message_dir / "COMMIT_EDITMSG"
    message.write_text('Revert "feat: original"', encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(_ROOT / "scripts/commit_subject.py"),
            "--message-file",
            str(message),
        ],
        cwd=root,
        env=child_env.build_child_env(),
        capture_output=True,
        text=True,
        timeout=child_timeout(),
    )
    assert proc.returncode == expected, proc.stderr
    if expected:
        assert "commit_subject" in proc.stderr and "Revert" in proc.stderr
