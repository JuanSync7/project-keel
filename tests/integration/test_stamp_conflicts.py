"""
title: Integration — resolve_stamp_conflicts settles a stamp-only conflict and leaves the rest
kind: tests
layer: n/a
summary: scripts/jobs/resolve_stamp_conflicts.py run as copier's `after` migration runs it (cwd the project, its own interpreter), over a git repository left exactly as copier 9.x's inline update leaves a conflict -- `git merge-file -L "before updating" -L "last update" -L "after updating"` writes the markers (default and diff3 styles), and `update-index --index-info` records stage 2 as the project's blob and stages 1 and 3 as the base and template blobs. A document whose one hunk is the frontmatter `updated:` line ends merged: no marker, the later date, stage 0 at stage 2's sha, ` M` in status. A document with a content hunk too, a non-Markdown file, a stamp that is not a date, a path deleted on one side, a symlink and an absent path keep their bytes and their stages and are named on stderr with a reason; an unconflicted file keeps its bytes and mtime. A conflict with two top-level `updated:` keys in any text the resolver reads a date from, a date that is not four digits, two and two and a real calendar date, a work tree whose `updated:` value is neither stage 2's nor stage 3's, and a stage 2 with no closed block or a `schema:` key are each left with their own reason, the file and the index untouched; a year below 1000 keeps its zero padding, and a template that left `updated:` alone still resolves. A second run changes no byte of the tree or .git/index (the fixed point check_V's rerun_proof names), a clean repository is a silent exit 0, and a directory git refuses is exit 2 with nothing written. Needs no copier, so it ships into every generated project.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_JOB = _ROOT / "scripts" / "jobs" / "resolve_stamp_conflicts.py"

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
    lines = ["0 %s\t%s" % ("0" * 40, rel), "%s %s 2\t%s" % (mode, sha, rel)]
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


def _repo(tmp_path, conflicts, style="merge"):
    """(project, env): a committed project, then *conflicts* applied as copier's
    inline update leaves them."""
    work = tmp_path / "gitwork"
    work.mkdir()
    env = hermetic_git.git_env(work)
    project = tmp_path / "project"
    project.mkdir()
    sides = tmp_path / "sides"
    sides.mkdir()
    _git(project, env, "init", "-q", "-b", "main")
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


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
def test_a_stamp_only_conflict_ends_merged_and_a_content_conflict_keeps_its_markers(
    tmp_path, style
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

    r = _job(project, env)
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
    assert stage0[1:3] == [a_stage2[0], "0"], stage0

    assert (project / "docs/b.md").read_bytes() == b_before
    assert _stages(project, env, "docs/b.md") == b_stages
    assert (project / "scripts/tool.py").read_bytes() == tool_before
    assert (keep.read_bytes(), keep.stat().st_mtime_ns) == keep_before

    assert "resolved 1 stamp-only conflict(s)" in r.stderr, r.stderr
    assert "left docs/b.md: more than one hunk\n" in r.stderr, r.stderr
    assert "left scripts/tool.py: not a Markdown document\n" in r.stderr, r.stderr
    assert "docs/a.md" not in r.stderr, r.stderr
    assert r.stdout == ""

    # Last: `git status` refreshes .git/index.
    status = _git(project, env, "status", "--porcelain").decode().splitlines()
    assert " M docs/a.md" in status, status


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
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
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
    assert r.stderr.startswith("resolve_stamp_conflicts: "), r.stderr
    assert _state(nowhere) == tree


# The stamp-insert rule: the template inserts `schema:` as the first key and the
# project edited that key, so git puts the two in one hunk.
_INS_TAIL = "---\n\n# t\n\nbody line\n"


def _ins(first, updated, *, stamp=False, between=""):
    """A document whose first key is *first*; *between* sits between it and
    `updated:`; the template's copy carries the stamp as its first key."""
    head = "---\n" + ("schema: keel-doc/1\n" if stamp else "")
    return head + first + between + "updated: " + updated + "\n" + _INS_TAIL


def _insert_case(project_first, between="", project_updated="2026-02-02"):
    return {
        "docs/i.md": (
            _ins("title: t\n", "2026-01-01", between=between),
            _ins(project_first, project_updated, between=between),
            _ins("title: t\n", "2026-03-03", stamp=True, between=between),
        )
    }


def test_a_stamp_insert_beside_an_edited_first_key_ends_as_stage_two_plus_the_stamp(
    tmp_path,
):
    project, env = _repo(tmp_path, _insert_case("title: mine\n"))
    assert "docs/i.md" in _unmerged(project, env)
    r = _job(project, env, "--quiet")
    assert r.returncode == 0, r.stderr
    assert _unmerged(project, env) == []
    assert (project / "docs/i.md").read_text(encoding="utf-8") == _ins(
        "title: mine\n", "2026-03-03", stamp=True
    )


@pytest.mark.parametrize("spelling", ['"schema"', "'schema'"])
def test_a_quoted_schema_key_on_the_project_side_is_left_and_named(tmp_path, spelling):
    """YAML reads the quoted key as the stamp, so adding a bare one makes two."""
    project, env = _repo(tmp_path, _insert_case(spelling + ": keel-doc/1\ntitle: t\n"))
    before = (project / "docs/i.md").read_bytes()
    stages = _stages(project, env, "docs/i.md")
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert "left docs/i.md: the project side has a quoted schema: key\n" in r.stderr, (
        r.stderr
    )
    assert (project / "docs/i.md").read_bytes() == before
    assert _stages(project, env, "docs/i.md") == stages


def test_a_work_tree_edited_since_copier_wrote_it_is_left_and_named(tmp_path):
    """The index's project side is what the resolver would write; a hand edit
    of the markers' project side would be dropped silently."""
    project, env = _repo(tmp_path, _insert_case("title: mine\n"))
    path = project / "docs/i.md"
    edited = path.read_bytes().replace(b"title: mine", b"title: by hand")
    assert edited != path.read_bytes()
    path.write_bytes(edited)
    stages = _stages(project, env, "docs/i.md")
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert "left docs/i.md: the work tree's project side is not the index's\n" in (
        r.stderr
    ), r.stderr
    assert path.read_bytes() == edited
    assert _stages(project, env, "docs/i.md") == stages


def test_a_project_with_no_updated_field_is_left_and_named(tmp_path):
    case = _insert_case("title: mine\n")
    base, ours, theirs = case["docs/i.md"]
    ours = ours.replace("updated: 2026-02-02\n", "")
    project, env = _repo(tmp_path, {"docs/i.md": (base, ours, theirs)})
    before = (project / "docs/i.md").read_bytes()
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert "left docs/i.md: no updated: field\n" in r.stderr, r.stderr
    assert (project / "docs/i.md").read_bytes() == before


def test_known_limit_two_hunks_are_left(tmp_path):
    """The stamp hunk and a far-away `updated:` hunk are two hunks; the
    resolver does not take them, and says so."""
    between = "".join("k%d: v\n" % n for n in range(6))
    project, env = _repo(tmp_path, _insert_case("title: mine\n", between=between))
    before = (project / "docs/i.md").read_bytes()
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert "left docs/i.md: more than one hunk\n" in r.stderr, r.stderr
    assert (project / "docs/i.md").read_bytes() == before


def test_known_limit_a_template_twin_is_left(tmp_path):
    case = _insert_case("title: mine\n")
    project, env = _repo(tmp_path, {"docs/i.md.jinja": case["docs/i.md"]})
    before = (project / "docs/i.md.jinja").read_bytes()
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert "left docs/i.md.jinja: not a Markdown document\n" in r.stderr, r.stderr
    assert (project / "docs/i.md.jinja").read_bytes() == before


# A project that edits the first key and leaves `updated:` alone: git leaves one
# hunk at the first key, and the template's later `updated:` merges clean far
# below it, so the work tree's project side carries the template's date while
# stage 2 carries the project's.
_WIDE_TAIL = "kind: adr\nowner: me\nsummary: S\nupdated: %s\nvisibility: x\n---\n# T\n"


def _wide(first, updated, *, stamp=False):
    head = "---\n" + ("schema: keel-doc/1\n" if stamp else "")
    return head + first + _WIDE_TAIL % updated


def _wide_case(edit, *, eol="\n", final_newline=True):
    """*edit* turns the project's committed text from the base's into its own."""
    base = _wide("title: T\n", "2026-01-01")
    sides = (
        base,
        edit(base),
        _wide("title: T\n", "2026-03-03", stamp=True),
    )
    out = []
    for text in sides:
        text = text.replace("\n", eol)
        out.append(text if final_newline else text[: -len(eol)])
    return {"docs/w.md": tuple(out)}


def _retitle(text):
    return text.replace("title: T", "title: mine")


def _drop_title(text):
    return text.replace("title: T\n", "")


def _move_title(text):
    return text.replace("title: T\n", "").replace(
        "owner: me\n", "owner: me\ntitle: mine\n"
    )


@pytest.mark.parametrize(
    ("edit", "eol", "final_newline"),
    [
        pytest.param(_retitle, "\n", True, id="title"),
        pytest.param(_drop_title, "\n", True, id="deleted-title"),
        pytest.param(_move_title, "\n", True, id="reordered"),
        pytest.param(_retitle, "\r\n", True, id="crlf"),
        pytest.param(_retitle, "\n", False, id="no-final-newline"),
    ],
)
def test_an_unchanged_updated_beside_an_edited_first_key_still_ends_as_stage_two_plus_the_stamp(
    tmp_path, edit, eol, final_newline
):
    project, env = _repo(
        tmp_path, _wide_case(edit, eol=eol, final_newline=final_newline)
    )
    path = project / "docs/w.md"
    assert any(line.startswith(_MARKERS) for line in path.read_bytes().splitlines())
    stage_two = _git(project, env, "show", ":2:docs/w.md")
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert _unmerged(project, env) == [], r.stderr
    fence = ("---" + eol).encode()
    expected = stage_two.replace(b"updated: 2026-01-01", b"updated: 2026-03-03")
    expected = expected.replace(fence, fence + ("schema: keel-doc/1" + eol).encode(), 1)
    assert path.read_bytes() == expected
    assert path.read_bytes().endswith(b"\n") == final_newline


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param(b"# T\n", b"# by hand\n", id="body"),
        pytest.param(b"owner: me", b"owner: by hand", id="other-key"),
        pytest.param(b"title: mine", b"title: by hand", id="first-key"),
    ],
)
def test_a_hand_edit_of_the_work_tree_beside_an_unchanged_updated_is_still_left(
    tmp_path, old, new
):
    project, env = _repo(tmp_path, _wide_case(_retitle))
    path = project / "docs/w.md"
    edited = path.read_bytes().replace(old, new, 1)
    assert edited != path.read_bytes()
    path.write_bytes(edited)
    stages = _stages(project, env, "docs/w.md")
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert "left docs/w.md: the work tree's project side is not the index's\n" in (
        r.stderr
    ), r.stderr
    assert path.read_bytes() == edited
    assert _stages(project, env, "docs/w.md") == stages


def _assert_left(project, env, rel, reason):
    """The job names *rel* with *reason* and changes no byte of the file or of
    the index stages; a second run says the same and changes nothing either."""
    path = project / rel
    index = project / ".git" / "index"

    def snapshot():
        return (path.read_bytes(), index.read_bytes(), _stages(project, env, rel))

    before = snapshot()
    assert any(line.startswith(_MARKERS) for line in before[0].splitlines())
    first = _job(project, env)
    assert first.returncode == 0, first.stderr
    assert "left %s: %s\n" % (rel, reason) in first.stderr, first.stderr
    assert snapshot() == before, "a refusal changed the file or the index"
    again = _job(project, env)
    assert again.stderr == first.stderr
    assert snapshot() == before, "a second run changed the file or the index"
    assert rel in _unmerged(project, env)


_TWO_UPDATED = "more than one updated: key"
_DUP = "updated: 2020-01-01\n"


@pytest.mark.parametrize("where", ["before", "after"])
def test_a_stamp_only_conflict_with_a_second_updated_key_is_left_and_named(
    tmp_path, where
):
    """A second top-level updated: key outside the hunk is on both sides; which
    one is the document's date cannot be known, so the first rule refuses."""

    def with_dup(text):
        if where == "before":
            return text.replace("owner: TBD\n", _DUP + "owner: TBD\n")
        return text.replace("\n---\n\n# t", "\nreviewed: x\n" + _DUP + "---\n\n# t")

    sides = tuple(
        with_dup(text)
        for text in (_doc("2026-01-01"), _doc("2026-02-02"), _doc("2026-03-03"))
    )
    assert all(_DUP in text for text in sides)
    project, env = _repo(tmp_path, {"docs/a.md": sides})
    _assert_left(project, env, "docs/a.md", _TWO_UPDATED)


@pytest.mark.parametrize("side", ["project", "template", "both"])
def test_a_stamp_insert_with_a_second_updated_key_in_any_text_is_left_and_named(
    tmp_path, side
):
    base, ours, theirs = _insert_case("title: mine\n")["docs/i.md"]
    close = "\n---\n"
    second = "\n" + _DUP + "---\n"
    if side in ("template", "both"):
        base = base.replace(close, second, 1)
        theirs = theirs.replace(close, second, 1)
    if side in ("project", "both"):
        ours = ours.replace(close, second, 1)
    project, env = _repo(tmp_path, {"docs/i.md": (base, ours, theirs)})
    _assert_left(project, env, "docs/i.md", _TWO_UPDATED)


def test_a_work_tree_with_a_second_updated_key_is_left_and_named(tmp_path):
    """A hand edit that adds an updated: key to the work tree only: stage 2, the
    base and the template each have one, the work tree two."""
    project, env = _repo(tmp_path, _wide_case(_retitle))
    path = project / "docs/w.md"
    path.write_bytes(
        path.read_bytes().replace(b"owner: me\n", b"owner: me\nupdated: 2020-01-01\n")
    )
    _assert_left(project, env, "docs/w.md", _TWO_UPDATED)


def test_an_early_iso_year_keeps_its_zero_padding_in_a_stamp_only_conflict(tmp_path):
    sides = (_doc("0001-01-01"), _doc("0002-02-02"), _doc("0003-03-03"))
    project, env = _repo(tmp_path, {"docs/a.md": sides})
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert _unmerged(project, env) == []
    assert (project / "docs/a.md").read_bytes() == _doc("0003-03-03").encode()


def test_an_early_iso_year_keeps_its_zero_padding_in_a_stamp_insert(tmp_path):
    base, ours, theirs = _insert_case("title: mine\n")["docs/i.md"]
    sides = tuple(
        text.replace("2026-01-01", "0001-01-01")
        .replace("2026-02-02", "0002-02-02")
        .replace("2026-03-03", "0003-03-03")
        for text in (base, ours, theirs)
    )
    project, env = _repo(tmp_path, {"docs/i.md": sides})
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert (project / "docs/i.md").read_bytes() == _ins(
        "title: mine\n", "0003-03-03", stamp=True
    ).encode()


@pytest.mark.parametrize("bad", ["2026-3-3", "2026-02-30", "0000-01-01"])
@pytest.mark.parametrize("side", ["project", "template"])
def test_a_value_that_is_not_a_four_two_two_calendar_date_is_left_in_both_rules(
    tmp_path, bad, side
):
    only = ("docs/a.md", "unparsable date")
    insert = ("docs/i.md", "unparsable date")

    def swap(text, good):
        return text.replace(good, bad)

    base, ours, theirs = (_doc("2026-01-01"), _doc("2026-02-02"), _doc("2026-03-03"))
    if side == "project":
        ours = swap(ours, "2026-02-02")
    else:
        theirs = swap(theirs, "2026-03-03")
    (tmp_path / "one").mkdir()
    project, env = _repo(tmp_path / "one", {only[0]: (base, ours, theirs)})
    _assert_left(project, env, *only)

    base, ours, theirs = _insert_case("title: mine\n")["docs/i.md"]
    if side == "project":
        ours = swap(ours, "2026-02-02")
    else:
        theirs = swap(theirs, "2026-03-03")
    (tmp_path / "two").mkdir()
    project, env = _repo(tmp_path / "two", {insert[0]: (base, ours, theirs)})
    _assert_left(project, env, *insert)


def test_a_template_that_left_updated_alone_still_resolves_to_stage_two_plus_the_stamp(
    tmp_path,
):
    """The template is the base plus the stamp line; its updated: value may or
    may not differ from the base's, and the result is the same shape."""
    base, ours, theirs = _insert_case("title: mine\n")["docs/i.md"]
    theirs = theirs.replace("2026-03-03", "2026-01-01")
    project, env = _repo(tmp_path, {"docs/i.md": (base, ours, theirs)})
    r = _job(project, env, "--quiet")
    assert r.returncode == 0, r.stderr
    assert _unmerged(project, env) == []
    assert (project / "docs/i.md").read_bytes() == _ins(
        "title: mine\n", "2026-02-02", stamp=True
    ).encode()


@pytest.mark.parametrize(
    "value", ["2028-04-04", "2025-12-12", "TBD", '"2026-03-03"', "2026-3-3"]
)
def test_a_hand_edited_updated_value_in_the_work_tree_is_left_and_named(
    tmp_path, value
):
    """Git leaves stage 2's token or stage 3's token on that line; any other
    value is the operator's edit, which the result would drop."""
    project, env = _repo(tmp_path, _wide_case(_retitle))
    path = project / "docs/w.md"
    edited = path.read_bytes().replace(
        b"updated: 2026-03-03", ("updated: " + value).encode()
    )
    assert edited != path.read_bytes()
    path.write_bytes(edited)
    _assert_left(
        project, env, "docs/w.md", "the work tree's project side is not the index's"
    )


@pytest.mark.parametrize("token", ["2026-01-01", "2026-03-03"])
def test_either_token_git_can_leave_in_the_work_tree_resolves(tmp_path, token):
    project, env = _repo(tmp_path, _wide_case(_retitle))
    path = project / "docs/w.md"
    path.write_bytes(
        path.read_bytes().replace(
            b"updated: 2026-03-03", ("updated: " + token).encode()
        )
    )
    stage_two = _git(project, env, "show", ":2:docs/w.md")
    r = _job(project, env)
    assert r.returncode == 0, r.stderr
    assert _unmerged(project, env) == []
    expected = stage_two.replace(b"updated: 2026-01-01", b"updated: 2026-03-03")
    expected = expected.replace(b"---\n", b"---\nschema: keel-doc/1\n", 1)
    assert path.read_bytes() == expected


def _no_opening(text):
    return text.replace("---\n", "", 1).replace("title: T", "title: mine")


def test_a_project_with_no_closed_block_names_that_not_the_missing_field(tmp_path):
    project, env = _repo(tmp_path, _wide_case(_no_opening))
    _assert_left(
        project, env, "docs/w.md", "the project side has no closed frontmatter block"
    )


@pytest.mark.parametrize(
    ("first", "reason"),
    [
        pytest.param(
            "schema: other/9\ntitle: mine\n",
            "the project side already has a schema: key",
            id="bare",
        ),
        pytest.param(
            '"schema": keel-doc/1\ntitle: mine\n',
            "the project side has a quoted schema: key",
            id="quoted",
        ),
    ],
)
def test_a_stage_two_that_is_wrong_is_named_before_the_work_tree_is_compared_with_it(
    tmp_path, first, reason
):
    project, env = _repo(tmp_path, _insert_case(first))
    path = project / "docs/i.md"
    path.write_bytes(path.read_bytes().replace(b"body line", b"by hand"))
    _assert_left(project, env, "docs/i.md", reason)


def test_a_stage_two_with_no_closed_block_is_named_before_a_hand_edit(tmp_path):
    project, env = _repo(tmp_path, _wide_case(_no_opening))
    path = project / "docs/w.md"
    path.write_bytes(path.read_bytes().replace(b"# T\n", b"# by hand\n"))
    _assert_left(
        project, env, "docs/w.md", "the project side has no closed frontmatter block"
    )
