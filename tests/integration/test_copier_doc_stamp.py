"""
title: Integration — a document stamped by the template updates into a project that edited it
kind: tests
layer: n/a
summary: The placement claim behind the frontmatter `schema:` stamp, measured against the REAL template. A toy is generated from a clone of keel whose root AGENTS.md carries no stamp (the clone is stripped first, so the test keeps measuring the transition from an unstamped template after the template itself is stamped), the project edits that document's body and commits it on a later day than it was generated, and the template then adds `schema: keel-doc/1` as the first frontmatter key and moves `updated:`. A real `copier update --trust --defaults --vcs-ref HEAD` must exit 0, leave nothing unmerged and no conflict marker, keep the project's body edit, and put the stamp on line 2. A project that also edited the document's first key meets the stamp inserted directly above it: that is one hunk the resolver does not take, so the update exits 0, names the document on stderr, leaves it unmerged with the project's key and the stamp on the two sides of the markers, and merges no stamp. Both conflict placements keep the complete merge bytes and all three index stage records, including blob ids, derived from independent pre-update snapshots. The document is the shipped one whose `updated:` sits nearest the top of its frontmatter (key order is not fixed), because a stamp inserted near that line is the case most likely to merge its hunk with the stamp-line hunk and leave the file conflicted for scripts/jobs/resolve_stamp_conflicts.py, which resolves only a one-line hunk. Excluded from generated projects with the other `test_copier_*.py` meta-tests.
"""

import datetime
import os
import subprocess
import sys
from pathlib import Path

import pytest
from scripts import config_loader
from scripts.child_env import build_child_env

import doc_stamps
import hermetic_git
import optional_deps

copier = optional_deps.importorskip("copier", extra="template")
optional_deps.importorskip("copier.errors", extra="template")
# copier runs `_tasks` and `_migrations` through plumbum, whose `local.env` is a
# snapshot taken at import (test_copier_update.py says why).
plumbum = optional_deps.importorskip("plumbum", extra="template")

_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (_ROOT / ".git").exists(),
        reason="update needs a git checkout of the template, not a tarball",
    ),
    pytest.mark.skipif(
        not (_ROOT / "copier.yml").is_file(),
        reason="not a copier template — this is a generated project",
    ),
]

_STAMP = "schema: keel-doc/1"
# Spelled as repetitions so this file holds no marker text: the leftover-marker
# tree scans read it too.
_OPEN = "<" * 7
# The shipped document whose `updated:` is nearest the top of its frontmatter
# (line 10 of 187 documents measured), so the inserted line and the moved stamp
# sit as close together as any shipped document puts them.
_DOC = "AGENTS.md"


def _git(cwd: Path, *argv: str) -> str:
    r = subprocess.run(("git",) + argv, cwd=str(cwd), capture_output=True, text=True)
    assert r.returncode == 0, "git %s failed:\n%s%s" % (
        " ".join(argv),
        r.stdout,
        r.stderr,
    )
    return r.stdout


def _updated_line(text: str) -> str:
    return next(ln for ln in text.splitlines() if ln.startswith("updated:"))


def _set_updated(text: str, day: object) -> str:
    return text.replace(_updated_line(text), "updated: %s" % day, 1)


def _first_line_after_fence(text):
    return text.splitlines()[1]


def _stamp_first(lines):
    lines.insert(1, _STAMP + "\n")


def _stamp_beside_updated(lines):
    at = next(i for i, ln in enumerate(lines) if ln.startswith("updated:"))
    lines.insert(at + 1, _STAMP + "\n")


_PROJECT_TITLE = "title: My project rules"


def _merge_expectation(
    work: Path, project: Path, base: str, ours: str, theirs: str
) -> tuple[int, bytes, str]:
    """The complete merge bytes and index stages from independent input snapshots.

    Copier re-renders both template revisions on the update day, so *base*
    carries that day's stamp rather than the original generation day's.
    """
    sides = work / "merge-sides"
    sides.mkdir()
    paths = []
    stages = []
    mode = _git(project, "ls-files", "--stage", "--", _DOC).split()[0]
    for stage, name, text in (
        (1, "base", base),
        (2, "ours", ours),
        (3, "theirs", theirs),
    ):
        path = sides / name
        path.write_bytes(text.encode("utf-8"))
        paths.append(path)
        sha = _git(project, "hash-object", "--", str(path)).strip()
        stages.append("%s %s %d\t%s\n" % (mode, sha, stage, _DOC))
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    merged = subprocess.run(
        [
            "git",
            "merge-file",
            "-p",
            "-L",
            "before updating",
            "-L",
            "last update",
            "-L",
            "after updating",
            "--",
            str(paths[1]),
            str(paths[0]),
            str(paths[2]),
        ],
        cwd=str(project),
        env=build_child_env(),
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    assert merged.returncode in (0, 1), merged.stderr
    assert merged.stderr == b""
    return merged.returncode, merged.stdout, "".join(stages)


def _update_a_stamped_template(
    tmp_path, monkeypatch, project_day_offset, insert, *, edit_title=False
):
    """(update's CompletedProcess, project, expected merge) after a
    template that adds the stamp with *insert* meets a project that edited it,
    its first key (`title:`) too when *edit_title*."""
    work = tmp_path / "work"
    work.mkdir()
    for var, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(var, value)
    monkeypatch.setenv("COPIER_CACHE_DIR", str(work / "copier-cache"))
    template = hermetic_git.clone_including_worktree(_ROOT, work / "template", work)

    # The old template: this document carries no stamp.
    path = template / _DOC
    text = path.read_text(encoding="utf-8")
    path.write_text(
        "".join(ln for ln in text.splitlines(keepends=True) if ln.strip() != _STAMP),
        encoding="utf-8",
    )
    _git(template, "commit", "--quiet", "--allow-empty", "-am", "an unstamped template")

    newest = doc_stamps.newest_stamp(template)
    day = lambda n: newest + datetime.timedelta(days=n)  # noqa: E731
    generated_epoch = doc_stamps.epoch_of(day(1))
    project_epoch = doc_stamps.epoch_of(day(1 + project_day_offset))
    update_epoch = doc_stamps.epoch_of(day(3))

    project = work / "toy"
    with doc_stamps.pinned_day(generated_epoch):
        copier.run_copy(
            str(template),
            str(project),
            data={"project_name": "toy", "frontend_stack": "none"},
            defaults=True,
            vcs_ref="HEAD",
            unsafe=True,
            quiet=True,
        )
        _git(project, "init", "--quiet", "-b", "main")
        _git(project, "add", "-A")
        _git(project, "commit", "--quiet", "-m", "generated")

    # The project edits the document and restamps it on its own day.
    mine = project / _DOC
    body = mine.read_text(encoding="utf-8")
    assert _STAMP not in body
    edited = _set_updated(body, day(1 + project_day_offset)) + "\nA project rule.\n"
    if edit_title:
        old = next(ln for ln in edited.splitlines() if ln.startswith("title:"))
        edited = edited.replace(old, _PROJECT_TITLE, 1)
    mine.write_text(edited, encoding="utf-8")
    with doc_stamps.pinned_day(project_epoch):
        _git(project, "commit", "--quiet", "-am", "the project edits %s" % _DOC)

    # The template stamps the document and moves its stamp, as the stamp commit does.
    update_day = day(3)
    with doc_stamps.pinned_day(update_epoch):
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        insert(lines)
        stamped = _set_updated("".join(lines), update_day)
        path.write_text(stamped, encoding="utf-8")
        _git(template, "commit", "--quiet", "-am", "the template stamps %s" % _DOC)

    expected = _merge_expectation(
        work, project, _set_updated(body, update_day), edited, stamped
    )

    proc = subprocess.run(
        [sys.executable, "-m", "copier", "update", "--trust", "--defaults"]
        + ["--vcs-ref", "HEAD", "--quiet"],
        cwd=str(project),
        capture_output=True,
        text=True,
        env=dict(os.environ, **doc_stamps.day_env(update_epoch)),
    )

    return proc, project, expected


@pytest.mark.parametrize("project_day_offset", [0, 1], ids=["same-day", "later-day"])
def test_stamped_template_updates_into_an_edited_document(
    tmp_path, monkeypatch, project_day_offset
):
    proc, project, _expected = _update_a_stamped_template(
        tmp_path, monkeypatch, project_day_offset, _stamp_first
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _git(project, "ls-files", "-u") == "", proc.stderr
    result = (project / _DOC).read_text(encoding="utf-8")
    assert _OPEN not in result
    assert _first_line_after_fence(result) == _STAMP
    assert result.endswith("A project rule.\n")


@pytest.mark.parametrize("project_day_offset", [0, 1], ids=["same-day", "later-day"])
def test_a_stamp_inserted_above_an_edited_first_key_is_resolved_by_the_update(
    tmp_path, monkeypatch, project_day_offset
):
    """The template inserts the stamp directly above the line the project
    edited, so git leaves one hunk. The update's resolver settles that shape:
    the document is the project's own plus the stamp, dated the update day,
    and nothing stays unmerged."""
    proc, project, expected = _update_a_stamped_template(
        tmp_path, monkeypatch, project_day_offset, _stamp_first, edit_title=True
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert expected[0] == 1, "the independent merge must conflict"
    assert "left %s: " % _DOC not in proc.stderr, proc.stderr
    assert _git(project, "ls-files", "-u") == ""
    update_day = doc_stamps.newest_stamp(_ROOT) + datetime.timedelta(days=3)
    lines = _git(project, "show", "HEAD:" + _DOC).splitlines(keepends=True)
    _stamp_first(lines)
    merged = (project / _DOC).read_text(encoding="utf-8")
    assert merged == _set_updated("".join(lines), update_day)
    assert _PROJECT_TITLE in merged.splitlines()


def test_a_stamp_beside_updated_is_a_conflict_left_for_the_merge(tmp_path, monkeypatch):
    """The placement that does leave one: put the line next to `updated:`
    and the two moves are one hunk, which no job resolves."""
    proc, project, expected = _update_a_stamped_template(
        tmp_path, monkeypatch, 1, _stamp_beside_updated
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    status, merged, stages = expected
    assert status == 1, "the independent merge must conflict"
    assert (project / _DOC).read_bytes() == merged
    assert _git(project, "ls-files", "-u") == stages
