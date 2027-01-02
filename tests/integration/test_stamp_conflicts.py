"""
title: Integration — stamp conflicts bind to git blobs and preserve project content
kind: tests
layer: n/a
summary: Runs the job that settles merge conflicts in a document's `updated:` and `schema:` lines on real git conflicts. It may settle only those lines and must never lose a word of the project's text; anything else is left for a person.

Two dates become the later one. A file edited after the merge, a missing base version, a
second conflict, a bad date or a line ending git converted is refused, with the file and
git's merge data untouched.

A settled file keeps its mode, and a second run changes nothing. A git failure exits 2.
It needs no copier and ships to generated projects.
"""

import json
import os
import random
import subprocess
import sys
from pathlib import Path
from typing import List

import pytest

import exit_line
import hermetic_git
import script_copy

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_JOB_REL = "scripts/jobs/resolve_stamp_conflicts.py"
_JOB = _ROOT / _JOB_REL

# copier 9.x's labels for `git merge-file -L` (copier/_main.py, _apply_update).
_LABELS = ("before updating", "last update", "after updating")
# Spelled as repetitions so this file holds no marker text, which a tree scan
# for leftover conflicts would read as one.
_MARKERS = tuple(ch * 7 for ch in (b"<", b"|", b"=", b">"))


def _doc(date, body="body line"):
    """A governed document whose stamp and body line sit far enough apart that
    `git merge-file` keeps them as two hunks when both change."""
    return (
        "---\ntitle: t\nowner: TBD\nupdated: %s\n---\n\n# t\n\n"
        "First paragraph.\n\nSecond paragraph.\n\nThird paragraph.\n\n"
        "%s\n" % (date, body)
    )


# path: (base, ours, theirs). Ours is what the project committed; base is the
# template at the project's `_commit`; theirs is the template being applied.
_STAMP_ONLY = {
    "docs/a.md": (_doc("2026-01-01"), _doc("2026-02-02"), _doc("2026-03-03")),
}
_CONTENT = {
    "docs/b.md": (
        _doc("2026-01-01"),
        _doc("2026-02-02", "body line, the project's way"),
        _doc("2026-03-03", "body line, the template's way"),
    ),
    "scripts/tool.py": ("x = 1\n", "x = 2\n", "x = 3\n"),
}
_UNPARSABLE = {
    "docs/c.md": (_doc("2026-01-01"), _doc("2026-02-02"), _doc("TBD")),
}
_CLEAN = {"docs/keep.md": _doc("2026-01-01", "never conflicted")}


def _git(cwd, env, *argv, **kw):
    r = subprocess.run(
        ["git"] + list(argv),
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **kw,
    )
    assert r.returncode == 0, "git %s: %s" % (" ".join(argv), r.stderr)
    return r.stdout


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _conflict(project, sides_dir, env, rel, base, theirs, style):
    """Merge *base* -> *theirs* into the committed file at *rel* the way copier
    does, then record the conflict stages the way copier does."""
    stem = rel.replace("/", "__")
    base_path = sides_dir / (stem + ".base")
    theirs_path = sides_dir / (stem + ".theirs")
    base_path.write_bytes(base.encode("utf-8"))
    theirs_path.write_bytes(theirs.encode("utf-8"))
    argv = ["git", "merge-file"]
    if style != "merge":
        argv.append("--" + style)
    for label in _LABELS:
        argv += ["-L", label]
    argv += [rel, str(base_path), str(theirs_path)]
    r = subprocess.run(argv, cwd=str(project), env=env, stderr=subprocess.PIPE)
    assert r.returncode > 0, "no conflict for %s: %r" % (rel, r.stderr)
    staged = _git(project, env, "ls-files", "--stage", "--", rel).decode()
    mode, sha, _ = staged.split("\t")[0].split()
    lines = ["0 %s\t%s" % ("0" * len(sha), rel), "%s %s 2\t%s" % (mode, sha, rel)]
    for stage, path in ((1, base_path), (3, theirs_path)):
        blob = _git(project, env, "hash-object", "-w", str(path)).decode().strip()
        lines.append("%s %s %d\t%s" % (mode, blob, stage, rel))
    _git(
        project,
        env,
        "update-index",
        "--index-info",
        input=("\n".join(lines) + "\n").encode(),
    )


def _repo(tmp_path, conflicts, style="merge", object_format="sha1"):
    """(project, env): a committed project, then *conflicts* applied as copier's
    inline update leaves them."""
    work = tmp_path / "gitwork"
    work.mkdir()
    env = hermetic_git.git_env(work)
    project = tmp_path / "project"
    project.mkdir()
    sides = tmp_path / "sides"
    sides.mkdir()
    _git(
        project,
        env,
        "init",
        "-q",
        "-b",
        "main",
        "--object-format=" + object_format,
    )
    for rel, text in _CLEAN.items():
        _write(project, rel, text)
    for rel, (_, ours, _) in sorted(conflicts.items()):
        _write(project, rel, ours)
    _git(project, env, "add", "-A")
    _git(project, env, "commit", "-qm", "the project as it stands")
    for rel, (base, _, theirs) in sorted(conflicts.items()):
        _conflict(project, sides, env, rel, base, theirs, style)
    return project, env


def _job(project, env, *argv):
    return subprocess.run(
        [sys.executable, str(_JOB)] + list(argv),
        cwd=str(project),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )


def _unmerged(project, env):
    out = _git(project, env, "ls-files", "-u", "-z").decode()
    return sorted({e.split("\t", 1)[1] for e in out.split("\0") if "\t" in e})


def test_a_stamp_conflict_is_resolved_in_a_sha256_repository(tmp_path):
    texts = (_doc("2026-01-01"), _doc("2026-02-02"), _doc("2026-03-03"))
    project, env = _repo(tmp_path, {"docs/a.md": texts}, object_format="sha256")
    result = _job(project, env)
    assert result.returncode == 0, result.stderr
    assert _unmerged(project, env) == [], result.stderr
    assert (project / "docs/a.md").read_text("utf-8") == texts[2]


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
@pytest.mark.parametrize("changed_side", ["project", "template"])
@pytest.mark.parametrize("schema", [False, True], ids=["date", "schema"])
def test_a_stamp_conflict_keeps_clean_body_changes_byte_for_byte(
    tmp_path, style, changed_side, schema
):
    base = _doc("2026-01-01")
    if schema:
        ours = base.replace("title: t", "title: project")
        theirs = base.replace("---\n", "---\nschema: keel-doc/1\n", 1)
    else:
        ours = _doc("2026-02-02")
        theirs = _doc("2026-03-03")
    body = "body line, clean change from %s\n" % changed_side
    if changed_side == "project":
        ours = ours.replace("body line\n", body)
    else:
        theirs = theirs.replace("body line\n", body)
    project, env = _repo(tmp_path, {"docs/a.md": (base, ours, theirs)}, style)
    path = project / "docs/a.md"
    merged_body = path.read_bytes().split(b"\n# t\n", 1)[1]
    expected = (
        (
            ours.replace("---\n", "---\nschema: keel-doc/1\n", 1)
            if schema
            else _doc("2026-03-03")
        )
        .replace("body line\n", body)
        .encode()
    )

    result = _job(project, env)

    assert result.returncode == 0, result.stderr
    assert _unmerged(project, env) == [], result.stderr
    assert path.read_bytes() == expected
    assert path.read_bytes().split(b"\n# t\n", 1)[1] == merged_body
    tree = _state(project)
    index = (project / ".git" / "index").read_bytes()
    again = _job(project, env)
    assert (again.returncode, exit_line.read(again.stderr).before) == (0, "")
    assert _state(project) == tree
    assert (project / ".git" / "index").read_bytes() == index


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
@pytest.mark.parametrize("schema", [False, True], ids=["date", "schema"])
def test_an_edit_after_the_merge_is_refused(tmp_path, style, schema):
    base = _doc("2026-01-01")
    ours = base.replace("title: t", "title: mine") if schema else _doc("2026-02-02")
    theirs = (
        base.replace("---\n", "---\nschema: keel-doc/1\n", 1)
        if schema
        else _doc("2026-03-03")
    )
    project, env = _repo(tmp_path, {"docs/a.md": (base, ours, theirs)}, style)
    path = project / "docs/a.md"
    path.write_bytes(path.read_bytes() + b"edited after merging\n")
    before = path.read_bytes()
    stages = _stages(project, env, "docs/a.md")

    result = _job(project, env)

    assert result.returncode == 0, result.stderr
    assert "left docs/a.md: rebuilt sides differ from git stages" in result.stderr
    assert path.read_bytes() == before
    assert _stages(project, env, "docs/a.md") == stages


def _stages(project, env, rel):
    return _git(project, env, "ls-files", "--stage", "--", rel).decode()


def _has_markers(data):
    return any(line.startswith(_MARKERS) for line in data.splitlines())


def _state(root):
    """Every path under *root* but .git, with its mode and bytes or link target."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for name in sorted(dirnames + filenames):
            full = os.path.join(dirpath, name)
            st = os.lstat(full)
            if os.path.islink(full):
                body = os.readlink(full)
            elif os.path.isfile(full):
                with open(full, "rb") as fh:
                    body = fh.read()
            else:
                body = None
            out[os.path.relpath(full, str(root))] = (st.st_mode, body)
    return out


@pytest.mark.parametrize("migration", [False, True], ids=["by-hand", "migration"])
@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
def test_a_stamp_only_conflict_ends_merged_and_a_content_conflict_keeps_its_markers(
    tmp_path, style, migration
):
    conflicts = dict(_STAMP_ONLY, **_CONTENT)
    project, env = _repo(tmp_path, conflicts, style)
    a_stage2 = [
        ln for ln in _stages(project, env, "docs/a.md").splitlines() if "\t" in ln
    ]
    a_stage2 = [ln.split()[1] for ln in a_stage2 if ln.split()[2] == "2"]
    assert len(a_stage2) == 1
    a_before = (project / "docs/a.md").read_bytes()
    assert _has_markers(a_before), "the fixture must start conflicted"
    # 0o664, not the 0o644 a checkout leaves nor the 0o600 a bare mkstemp
    # writes, so a mode the job dropped shows; git ignores group-write.
    os.chmod(str(project / "docs/a.md"), 0o100664)
    a_mode = (project / "docs/a.md").stat().st_mode
    assert a_mode == 0o100664, oct(a_mode)
    b_before = (project / "docs/b.md").read_bytes()
    assert b_before.count(_MARKERS[0] + b" before updating") == 2, "two hunks"
    b_stages = _stages(project, env, "docs/b.md")
    tool_before = (project / "scripts/tool.py").read_bytes()
    keep = project / "docs/keep.md"
    keep_before = (keep.read_bytes(), keep.stat().st_mtime_ns)

    flags = ["--finish-with", sys.executable] if migration else []
    r = _job(project, env, *flags)
    assert r.returncode == 0, r.stdout + r.stderr

    a_after = (project / "docs/a.md").read_bytes()
    assert not _has_markers(a_after), a_after
    assert a_after == _doc("2026-03-03").encode("utf-8")
    a_mode_after = (project / "docs/a.md").stat().st_mode
    assert a_mode_after == a_mode, "the resolved file lost its mode: " + oct(
        a_mode_after
    )
    assert _unmerged(project, env) == ["docs/b.md", "scripts/tool.py"]
    stage0 = _stages(project, env, "docs/a.md").split()
    resolved = _git(project, env, "hash-object", "docs/a.md").decode().strip()
    assert stage0[1:3] == [a_stage2[0] if migration else resolved, "0"], stage0

    assert (project / "docs/b.md").read_bytes() == b_before
    assert _stages(project, env, "docs/b.md") == b_stages
    assert (project / "scripts/tool.py").read_bytes() == tool_before
    assert (keep.read_bytes(), keep.stat().st_mtime_ns) == keep_before

    assert "resolved 1 stamp-only conflict(s)" in r.stderr, r.stderr
    assert "left docs/b.md: more than one hunk\n" in r.stderr, r.stderr
    assert "left scripts/tool.py: not a Markdown document\n" in r.stderr, r.stderr
    assert "2 file(s) still hold a conflict" in r.stderr, r.stderr
    assert "docs/a.md" not in r.stderr, r.stderr
    assert r.stdout == ""

    # Last: `git status` refreshes .git/index.
    status = _git(project, env, "status", "--porcelain").decode().splitlines()
    assert (" M" if migration else "M ") + " docs/a.md" in status, status


@pytest.mark.parametrize("squash", [False, True], ids=["merge", "squash"])
def test_a_plain_commit_after_the_job_holds_both_peoples_edits(tmp_path, squash):
    """Two people edited distant parts of one document on different days, one
    path with a pathspec character in its name; the merging one also keeps an
    edit out of the merge, which stays out of it."""
    body = "\n".join("line %d" % n for n in range(20)) + "\n"
    project, env = _repo(tmp_path, {})
    path = project / "docs/plain[1].md"

    def commit(day, before, after):
        text = _doc("2026-01-01") + body
        path.write_text(
            text.replace("2026-01-01", day).replace(before, after), encoding="utf-8"
        )
        _git(project, env, "add", "-A")
        _git(project, env, "commit", "-qm", "docs: " + day)

    commit("2026-01-01", "", "")
    _git(project, env, "checkout", "-qb", "mine")
    commit("2026-01-05", "line 3\n", "mine\n")
    _git(project, env, "checkout", "-qb", "yours", "HEAD~1")
    commit("2026-01-07", "line 18\n", "yours\n")
    merge = subprocess.run(
        ["git", "merge", "-q", *(["--squash"] if squash else []), "mine"],
        cwd=str(project),
        env=env,
        capture_output=True,
    )
    assert merge.returncode == 1, merge.stderr
    _write(project, "docs/keep.md", "not for this commit\n")
    result = _job(project, env)
    assert result.returncode == 0, result.stderr
    _git(project, env, "commit", "-qm", "merge")
    text = _git(project, env, "show", "HEAD:docs/plain[1].md").decode()
    assert text == path.read_text(encoding="utf-8")
    status = _git(project, env, "status", "--porcelain").decode()
    assert status == " M docs/keep.md\n"
    assert "updated: 2026-01-07" in text
    assert "mine\n" in text and "yours\n" in text and "<<<<<<<" not in text


def test_a_second_run_is_a_fixed_point(tmp_path):
    project, env = _repo(tmp_path, dict(_STAMP_ONLY, **_CONTENT))
    first = _job(project, env, "--quiet")
    assert first.returncode == 0, first.stderr
    # The fixed point below is over a run that did resolve something.
    assert "docs/a.md" not in _unmerged(project, env)
    assert "resolved" not in first.stderr, "--quiet drops only the count"
    assert "left docs/b.md: more than one hunk" in first.stderr, first.stderr

    index = project / ".git" / "index"
    tree = _state(project)
    index_before = (index.read_bytes(), index.stat().st_mtime_ns)
    again = _job(project, env, "--quiet")
    assert again.returncode == 0, again.stderr
    assert again.stderr == first.stderr, "the left paths are re-reported identically"
    assert _state(project) == tree, "a second run changed the tree"
    assert (index.read_bytes(), index.stat().st_mtime_ns) == index_before


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
def test_text_beside_the_date_keeps_the_file_and_index_on_every_run(tmp_path, style):
    conflict = tuple(
        _doc(date + " # keep for a person")
        for date in ("2026-01-01", "2026-02-02", "2026-03-03")
    )
    project, env = _repo(tmp_path, {"docs/extra.md": conflict}, style)
    index = project / ".git" / "index"
    tree = _state(project)
    index_before = (index.read_bytes(), index.stat().st_mtime_ns)
    for _ in range(2):
        result = _job(project, env, "--quiet")
        assert result.returncode == 0, result.stderr
        assert "left docs/extra.md: " in result.stderr
        assert _state(project) == tree
        assert (index.read_bytes(), index.stat().st_mtime_ns) == index_before


def test_an_unparsable_stamp_is_left_and_named(tmp_path):
    project, env = _repo(tmp_path, _UNPARSABLE)
    before = (project / "docs/c.md").read_bytes()
    stages = _stages(project, env, "docs/c.md")
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert "left docs/c.md: unparsable date\n" in r.stderr, r.stderr
    assert "resolved 0 stamp-only conflict(s)" in r.stderr, r.stderr
    assert (project / "docs/c.md").read_bytes() == before
    assert _stages(project, env, "docs/c.md") == stages


def test_a_path_the_job_cannot_read_is_left_with_a_reason(tmp_path):
    """A path deleted on one side has no stage to restore from; a symlink or an
    absent path is never read. Each keeps its stages and is named."""
    conflicts = {
        "docs/gone.md": _STAMP_ONLY["docs/a.md"],
        "docs/link.md": _STAMP_ONLY["docs/a.md"],
        "docs/ours-deleted.md": _STAMP_ONLY["docs/a.md"],
        "docs/theirs-deleted.md": _STAMP_ONLY["docs/a.md"],
    }
    project, env = _repo(tmp_path, conflicts)
    os.unlink(str(project / "docs/gone.md"))
    os.unlink(str(project / "docs/link.md"))
    os.symlink("keep.md", str(project / "docs/link.md"))
    for rel, drop in (("docs/ours-deleted.md", "2"), ("docs/theirs-deleted.md", "3")):
        kept = [
            ln
            for ln in _stages(project, env, rel).splitlines()
            if ln.split()[2] != drop
        ]
        info = ["0 %s\t%s" % ("0" * 40, rel)] + kept
        _git(
            project,
            env,
            "update-index",
            "--index-info",
            input=("\n".join(info) + "\n").encode(),
        )
    before = {rel: _stages(project, env, rel) for rel in conflicts}
    tree = _state(project)

    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    for line in (
        "left docs/gone.md: absent from the work tree",
        "left docs/link.md: a symlink",
        "left docs/ours-deleted.md: no project side",
        "left docs/theirs-deleted.md: no template side",
    ):
        assert line + "\n" in r.stderr, r.stderr
    assert {rel: _stages(project, env, rel) for rel in conflicts} == before
    assert _state(project) == tree


def test_a_repository_with_nothing_unmerged_is_a_silent_no_op(tmp_path):
    project, env = _repo(tmp_path, {})
    index = project / ".git" / "index"
    index_before = (index.read_bytes(), index.stat().st_mtime_ns)
    r = _job(project, env)
    assert (r.returncode, r.stdout, exit_line.read(r.stderr).before) == (0, "", "")
    assert (index.read_bytes(), index.stat().st_mtime_ns) == index_before


def test_a_git_failure_exits_2(tmp_path):
    work = tmp_path / "gitwork"
    work.mkdir()
    env = hermetic_git.git_env(work)
    env["GIT_CEILING_DIRECTORIES"] = str(tmp_path)
    nowhere = tmp_path / "not-a-repo"
    nowhere.mkdir()
    (nowhere / "a.md").write_text(_doc("2026-01-01"))
    tree = _state(nowhere)
    r = _job(nowhere, env, "--root", str(nowhere))
    assert r.returncode == 2, r.stdout + r.stderr
    assert exit_line.read(r.stderr).meaning.startswith("resolve_stamp_conflicts: "), (
        r.stderr
    )
    assert _state(nowhere) == tree


@pytest.mark.parametrize("outside", [False, True])
def test_a_base_marker_in_project_content_never_loses_text(tmp_path, outside):
    marker = _MARKERS[1].decode() + " x\nowner: kept-by-project\n"
    base, ours, theirs = (
        _doc(date) for date in ("2026-01-01", "2026-02-02", "2026-03-03")
    )
    if outside:
        base, ours, theirs = (text + marker for text in (base, ours, theirs))
    else:
        ours = ours.replace("updated: 2026-02-02\n", "updated: 2026-02-02\n" + marker)
    project, env = _repo(tmp_path, {"docs/marker.md": (base, ours, theirs)})
    path = project / "docs/marker.md"
    before = path.read_bytes()
    stages = _stages(project, env, "docs/marker.md")
    result = _job(project, env)
    assert result.returncode == 0, result.stderr
    if outside:
        assert path.read_bytes() == theirs.encode()
        assert _unmerged(project, env) == []
    else:
        assert "left docs/marker.md: " in result.stderr
        assert path.read_bytes() == before
        assert _stages(project, env, "docs/marker.md") == stages


@pytest.mark.parametrize("style", ["merge", "diff3"])
@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_schema_insertion_over_an_edited_first_key_matches_the_project_plus_schema(
    tmp_path, style, eol
):
    """Deterministic fuzz of real merge-file output, with varying hunk lengths,
    key text, BOM and schema ids."""
    rng = random.Random(212)
    conflicts = {}
    expected = {}
    for number in range(32):
        bom = "\ufeff" if number % 2 else ""
        lines = ["title: base-%d\n" % number]
        lines += [
            "key%d: value-%d\n" % (i, rng.randrange(10000))
            for i in range(rng.randrange(1, 8))
        ]
        head = bom + "---\n"
        base = head + "".join(lines) + "updated: 2026-01-01\n" + _FIRST_TAIL
        changed = list(lines)
        for i in range(rng.randrange(1, len(lines) + 1)):
            changed[i] = changed[i].replace(": ", ": project-")
        ours = head + "".join(changed) + "updated: 2026-01-01\n" + _FIRST_TAIL
        schema = "schema: format-%d/%d\n" % (number, rng.randrange(1, 10))
        theirs = head + schema + base[len(head) :]
        rel = "docs/schema%d.md" % number
        conflicts[rel] = tuple(text.replace("\n", eol) for text in (base, ours, theirs))
        expected[rel] = (head + schema + ours[len(head) :]).replace("\n", eol).encode()
    project, env = _repo(tmp_path, conflicts, style)
    result = _job(project, env)
    assert result.returncode == 0, result.stderr
    assert _unmerged(project, env) == [], result.stderr
    for rel, data in expected.items():
        assert (project / rel).read_bytes() == data
    tree = _state(project)
    index = project / ".git" / "index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    again = _job(project, env)
    assert (again.returncode, exit_line.read(again.stderr).before) == (0, "")
    assert _state(project) == tree
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before


@pytest.mark.parametrize("stage", ["2", "3"])
def test_checkout_line_conversion_that_differs_from_a_blob_is_refused(tmp_path, stage):
    sides = tuple(text.replace("\n", "\r\n") for text in _STAMP_ONLY["docs/a.md"])
    project, env = _repo(tmp_path, {"docs/a.md": sides})
    path = project / "docs/a.md"
    entries = _stages(project, env, "docs/a.md").splitlines()
    blob = (
        _git(
            project,
            env,
            "hash-object",
            "-w",
            "--stdin",
            input=sides[int(stage) - 1].replace("\r\n", "\n").encode(),
        )
        .decode()
        .strip()
    )
    entries = [
        line.replace(line.split()[1], blob) if line.split()[2] == stage else line
        for line in entries
    ]
    _git(
        project,
        env,
        "update-index",
        "--index-info",
        input=("\n".join(entries) + "\n").encode(),
    )
    before = path.read_bytes()
    stages = _stages(project, env, "docs/a.md")
    result = _job(project, env)
    assert result.returncode == 0, result.stderr
    assert "left docs/a.md: rebuilt sides differ from git stages" in result.stderr
    assert path.read_bytes() == before
    assert _stages(project, env, "docs/a.md") == stages


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
@pytest.mark.parametrize("schema", [False, True], ids=["date", "schema"])
def test_resolution_without_stage_one_is_refused(tmp_path, style, schema):
    base = "---\ntitle: old\n" + _FIRST_TAIL
    if schema:
        ours = base.replace("title: old", "title: mine")
        theirs = base.replace("---\n", "---\nschema: doc/1\n", 1)
    else:
        base, ours, theirs = _STAMP_ONLY["docs/a.md"]
    project, env = _repo(tmp_path, {"docs/schema.md": (base, ours, theirs)}, style)
    stages = _stages(project, env, "docs/schema.md").splitlines()
    kept = ["0 %s\tdocs/schema.md" % ("0" * 40)]
    kept += [line for line in stages if line.split()[2] != "1"]
    _git(
        project,
        env,
        "update-index",
        "--index-info",
        input=("\n".join(kept) + "\n").encode(),
    )
    path = project / "docs/schema.md"
    before = path.read_bytes()
    index = (project / ".git" / "index").read_bytes()
    result = _job(project, env)
    assert result.returncode == 0, result.stderr
    assert "left docs/schema.md: no base side" in result.stderr
    assert path.read_bytes() == before
    assert (project / ".git" / "index").read_bytes() == index


# An additional template date edit and separators other than LF/CRLF keep
# this outside the schema-insertion accept-list.
_FIRST_TAIL = "---\n\n# t\n\nbody line\n"
_SEPARATORS = [
    pytest.param("\n", id="lf"),
    pytest.param("\r\n", id="crlf"),
    pytest.param("\r", id="cr"),
    pytest.param("\x0b", id="vertical-tab"),
    pytest.param("\x85", id="next-line"),
    pytest.param(chr(0x2028), id="line-separator"),
]


def _first_key(first, updated, *, stamp=False):
    head = "---\n" + ("schema: keel-doc/1\n" if stamp else "")
    return head + first + "updated: " + updated + "\n" + _FIRST_TAIL


@pytest.mark.parametrize(
    ("template_updated", "project_updated"),
    [
        pytest.param("2026-03-03", "2026-02-02", id="template-moves-updated"),
        pytest.param("2026-01-01", "2026-01-01", id="updated-untouched"),
    ],
)
@pytest.mark.parametrize("eol", _SEPARATORS)
def test_schema_beside_an_edited_first_key_resolves_only_the_exact_shape(
    tmp_path, eol, template_updated, project_updated
):
    base = _first_key("title: t\n", "2026-01-01")
    # Git reads through a non-LF separator; the fixture must keep it bare so
    # CR and CRLF exercise distinct byte sequences.
    ours = _first_key("title: mine" + eol, project_updated)
    theirs = _first_key("title: t\n", template_updated, stamp=True)
    project, env = _repo(tmp_path, {"docs/f.md": (base, ours, theirs)})
    path = project / "docs/f.md"
    before = path.read_bytes()
    stages = _stages(project, env, "docs/f.md")
    assert _unmerged(project, env) == ["docs/f.md"]
    assert any(line.startswith(_MARKERS) for line in before.splitlines()), before
    assert stages.count("\n") == 3, stages

    r = _job(project, env)

    assert r.returncode == 0, r.stderr
    if eol in ("\n", "\r\n") and template_updated == project_updated:
        assert (
            path.read_bytes()
            == ours.replace("---\n", "---\nschema: keel-doc/1\n", 1).encode()
        )
        assert _unmerged(project, env) == []
        return
    assert path.read_bytes() == before
    assert _stages(project, env, "docs/f.md") == stages
    assert _unmerged(project, env) == ["docs/f.md"]
    assert "left docs/f.md: " in r.stderr, r.stderr


@pytest.mark.parametrize(
    "word, argv",
    [("add", []), ("update-index", ["--finish-with", sys.executable])],
    ids=["merge", "update"],
)
def test_an_index_write_that_never_ends_names_the_lock_it_leaves(
    tmp_path: Path, word: str, argv: List[str]
) -> None:
    """A killed git keeps its index.lock, and every later `git add` refuses it."""
    project, env = _repo(tmp_path, _STAMP_ONLY)
    script_copy.copy_with_imports(tmp_path / "judge", _ROOT, (_JOB_REL,))
    config = tmp_path / "judge" / "config" / "project.json"
    config.parent.mkdir(exist_ok=True)
    manifest = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    manifest["structure"]["git_timeout_seconds"] = 3
    config.write_text(json.dumps(manifest), encoding="utf-8")
    env["PATH"] = hermetic_git.hanging_git_path(
        tmp_path, word, before=": > .git/index.lock"
    )
    result = subprocess.run(
        [sys.executable, str(tmp_path / "judge" / _JOB_REL), *argv],
        cwd=str(project),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2, result.stderr
    assert "git was still running after 3 seconds and was stopped" in result.stderr
    assert "no git runs there, remove that file, run git add -- docs/a.md" in (
        result.stderr
    )
    # The step it names is enough: the text is settled and the index is the old one.
    (project / ".git" / "index.lock").unlink()
    assert _unmerged(project, env) == ["docs/a.md"]
    _git(project, hermetic_git.git_env(tmp_path), "add", "--", "docs/a.md")
    assert _unmerged(project, env) == []
