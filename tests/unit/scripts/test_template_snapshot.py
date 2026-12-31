"""
title: Unit — template_snapshot (the working tree, committed in a scratch clone)
kind: tests
layer: n/a
summary: Tests the snapshot of the template that the canary renders from: a scratch clone with the uncommitted edits and new files committed on top. The template's own index and status must stay as they were.

It never copies a path its caller names in `skip`, such as the canary's scratch root,
which would make the copy contain itself. An untracked symlink is not copied but listed
as not checked.

`scratch_env` fixes the dates and keeps copier's settings, cache and temporary files in
the scratch folder, so two snapshots of one tree commit the same sha. A child that fails
raises SnapshotError naming the step. Excluded from generated projects with the module.
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import template_snapshot as ts  # noqa: E402

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("rel", ["d/e/f", "d/e/f/g"])
@pytest.mark.parametrize("replacement", ["file", "missing", "symlink"])
def test_children_below_any_nondirectory_ancestor_count_as_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rel: str, replacement: str
) -> None:
    repo, scratch = tmp_path / "source", tmp_path / "scratch"
    snap = scratch / "template"
    repo.mkdir()
    snap.mkdir(parents=True)
    if replacement == "file":
        (repo / "d").write_text("replacement")
        (snap / "d").write_text("replacement")
    elif replacement == "symlink":
        (repo / "d").symlink_to("missing")
        (snap / "d").symlink_to("missing")
    monkeypatch.setattr(ts, "_child", lambda *args: "")
    monkeypatch.setattr(ts.review_docs, "modified_paths", lambda root: {rel})
    monkeypatch.setattr(ts, "_untracked", lambda *_: set())
    monkeypatch.setattr(ts, "_index", lambda *_: [])
    monkeypatch.setattr(os, "remove", lambda path: pytest.fail("unexpected deletion"))
    monkeypatch.setattr(
        shutil, "rmtree", lambda path: pytest.fail("unexpected removal")
    )
    before = sorted(path.name for path in snap.iterdir())
    ts.snapshot_working_tree(str(repo), str(scratch), {})
    assert sorted(path.name for path in snap.iterdir()) == before
    assert (snap / "d").is_symlink() == (replacement == "symlink")


@pytest.mark.parametrize("target", ["target", "../../victim"])
def test_tracked_children_under_a_replacement_link_are_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    repo = tmp_path / "source" / "template"
    scratch = tmp_path / "output" / "run"
    snap = scratch / "template"
    repo.mkdir(parents=True)
    snap.mkdir(parents=True)
    (repo / "d").symlink_to(target, target_is_directory=True)
    source_target = (repo / target).resolve()
    snapshot_target = (snap / target).resolve()
    for path, text in [(source_target, "source"), (snapshot_target, "victim")]:
        path.mkdir(parents=True, exist_ok=True)
        (path / "a").write_text(text)
    monkeypatch.setattr(ts, "_child", lambda *args: "")
    monkeypatch.setattr(ts.review_docs, "modified_paths", lambda root: {"d", "d/a"})
    monkeypatch.setattr(ts, "_untracked", lambda *_: set())
    monkeypatch.setattr(ts, "_index", lambda *_: [])
    monkeypatch.setattr(os, "remove", lambda path: pytest.fail("unexpected deletion"))
    monkeypatch.setattr(
        shutil, "rmtree", lambda path: pytest.fail("unexpected removal")
    )
    ts.snapshot_working_tree(str(repo), str(scratch), {})
    assert (snap / "d").is_symlink()
    assert (snapshot_target / "a").read_text() == "victim"


@pytest.mark.parametrize("target", ["actual", "../../victim"])
def test_destination_parents_are_rechecked_before_each_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    repo, scratch = tmp_path / "source", tmp_path / "scratch"
    snap = scratch / "template"
    (repo / "d").mkdir(parents=True)
    snap.mkdir(parents=True)
    (repo / "a").write_text("first")
    (repo / "d" / "b").write_text("second")
    monkeypatch.setattr(ts, "_child", lambda *args: "")
    monkeypatch.setattr(ts.review_docs, "modified_paths", lambda root: {"a", "d/b"})
    monkeypatch.setattr(ts, "_untracked", lambda *_: set())
    monkeypatch.setattr(ts, "_index", lambda *_: [])

    def copy(src: str, dst: str) -> None:
        assert Path(dst) == snap / "a", "write through a symlinked parent"
        (snap / "d").symlink_to(target, target_is_directory=True)

    monkeypatch.setattr(shutil, "copy2", copy)
    with pytest.raises(ts.SnapshotError):
        ts.snapshot_working_tree(str(repo), str(scratch), {})


_DAY = datetime.date(2026, 10, 17)


def _git(cwd: str | Path, *args: str) -> str:
    # The hermetic config goes beside the repository, never into it, where it
    # would be one more untracked file of the tree under test.
    work = Path(cwd).parent / ".gitenv"
    work.mkdir(exist_ok=True)
    done = subprocess.run(
        ["git"] + list(args),
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        env=hermetic_git.git_env(work),
    )
    assert done.returncode == 0, done.stdout
    return done.stdout


@pytest.fixture
def template(tmp_path, monkeypatch):
    """A committed repository with one edit, one untracked file, an untracked
    file under the scratch root and an untracked symlink in its working tree."""
    for name, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(name, value)
    repo = tmp_path / "template"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs" / "kept.md").write_text("committed\n", encoding="utf-8")
    (repo / "edited.txt").write_text("before\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "edited.txt").write_text("after\n", encoding="utf-8")
    (repo / "new.txt").write_text("untracked\n", encoding="utf-8")
    (repo / ".canary").mkdir()
    (repo / ".canary" / "x").write_text("a run's own output\n", encoding="utf-8")
    os.symlink(str(tmp_path), str(repo / "sibling"))
    return repo


def test_snapshot_skips_the_scratch_root_and_untracked_symlinks(template, tmp_path):
    status_before = _git(template, "status", "--porcelain=v1", "-uall")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    extra = ts.scratch_env(str(scratch), _DAY)
    snap, not_checked = ts.snapshot_working_tree(
        str(template), str(scratch), extra, skip=(".canary",)
    )
    snap = Path(snap)
    assert snap.parent == scratch
    listed = _git(snap, "ls-files").split()
    assert sorted(listed) == ["docs/kept.md", "edited.txt", "new.txt"], listed
    assert (snap / "edited.txt").read_text(encoding="utf-8") == "after\n"
    assert not (snap / ".canary").exists()
    assert not os.path.lexists(str(snap / "sibling"))
    assert [entry["item"] for entry in not_checked] == ["sibling"], not_checked
    assert "symlink" in not_checked[0]["reason"]
    assert _git(snap, "status", "--porcelain=v1", "-uall") == ""
    # The template is only read: its index and status are what they were.
    assert _git(template, "status", "--porcelain=v1", "-uall") == status_before


def test_without_a_skip_the_scratch_root_is_copied_so_the_skip_is_what_keeps_it_out(
    template, tmp_path
):
    """The control for the test above: the same tree with no skip copies the
    file, so its absence there is the skip's doing, not git's."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    snap, _ = ts.snapshot_working_tree(
        str(template), str(scratch), ts.scratch_env(str(scratch), _DAY)
    )
    assert (Path(snap) / ".canary" / "x").is_file()


def test_two_snapshots_of_one_tree_commit_the_same_sha(template, tmp_path):
    heads = []
    for name in ("one", "two"):
        scratch = tmp_path / name
        scratch.mkdir()
        snap, _ = ts.snapshot_working_tree(
            str(template),
            str(scratch),
            ts.scratch_env(str(scratch), _DAY),
            skip=(".canary",),
        )
        heads.append(_git(snap, "rev-parse", "HEAD").strip())
    assert heads[0] == heads[1], heads


def test_a_clean_tree_is_its_head_with_no_commit_on_top(tmp_path, monkeypatch):
    for name, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(name, value)
    repo = tmp_path / "clean"
    repo.mkdir()
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    snap, not_checked = ts.snapshot_working_tree(
        str(repo), str(scratch), ts.scratch_env(str(scratch), _DAY)
    )
    assert not_checked == []
    assert _git(snap, "rev-parse", "HEAD") == _git(repo, "rev-parse", "HEAD")


def test_scratch_env_pins_the_day_and_keeps_tool_state_in_the_scratch(tmp_path):
    extra = ts.scratch_env(str(tmp_path), _DAY)
    epoch = int(
        datetime.datetime(2026, 10, 17, tzinfo=datetime.timezone.utc).timestamp()
    )
    assert extra["SOURCE_DATE_EPOCH"] == str(epoch)
    assert (
        extra["GIT_AUTHOR_DATE"] == extra["GIT_COMMITTER_DATE"] == "@%d +0000" % epoch
    )
    for name in (
        "GIT_CONFIG_GLOBAL",
        "COPIER_SETTINGS_PATH",
        "XDG_CACHE_HOME",
        "TMPDIR",
    ):
        assert extra[name].startswith(str(tmp_path) + os.sep), (name, extra[name])
    assert Path(extra["TMPDIR"]).is_dir()
    config = Path(extra["GIT_CONFIG_GLOBAL"]).read_text(encoding="utf-8")
    assert "hooksPath = %s" % os.devnull in config


def test_a_failed_clone_raises_naming_the_step(tmp_path):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    with pytest.raises(ts.SnapshotError) as caught:
        ts.snapshot_working_tree(
            str(tmp_path / "absent"), str(scratch), ts.scratch_env(str(scratch), _DAY)
        )
    assert "git clone" in str(caught.value)


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_failed_clone_redacts_source_in_child_output(tmp_path, monkeypatch, stream):
    source = "https://user:sample-token@example.invalid/template.git"
    output = {"stdout": "", "stderr": ""}
    output[stream] = "fatal: cannot clone " + source
    monkeypatch.setattr(
        ts.resource_limits,
        "run_bounded",
        lambda argv, *args, **kwargs: subprocess.CompletedProcess(argv, 128, **output),
    )
    with pytest.raises(ts.SnapshotError) as caught:
        ts.snapshot_working_tree(source, str(tmp_path), {})
    message = str(caught.value)
    assert "sample-token" not in message
    assert "<hidden: it holds an @>" in message
    assert "git clone" in message


def test_a_failed_child_hides_only_the_lines_that_hold_an_at_sign(monkeypatch):
    output = "error: disk is full\nfatal: https://user:sample-token@example.invalid\n"
    monkeypatch.setattr(
        ts.resource_limits,
        "run_bounded",
        lambda argv, *args, **kwargs: subprocess.CompletedProcess(
            argv, 128, "", output
        ),
    )
    with pytest.raises(ts.SnapshotError) as caught:
        ts._child(["git"], None, None, "git clone")
    assert str(caught.value) == (
        "git clone failed (exit 128): error: disk is full | <hidden: it holds an @>"
    )


@pytest.mark.parametrize("name", ["gitconfig", "copier-settings.yml", "tmp"])
def test_external_output_preserved(tmp_path, name):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    witness = outside / "sentinel"
    witness.write_bytes(b"sentinel")
    target = outside if name == "tmp" else witness
    (scratch / name).symlink_to(target, target_is_directory=name == "tmp")
    caught = None
    try:
        ts.scratch_env(str(scratch), _DAY)
    except (ts.SnapshotError, OSError) as exc:
        caught = exc
    assert witness.read_bytes() == b"sentinel"
    assert isinstance(caught, ts.SnapshotError)
    if name != "gitconfig":
        assert not (scratch / "gitconfig").exists()


def test_escape_aborts_run_before_any_write(template, tmp_path, monkeypatch):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    snap = scratch / "template"
    snap.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    witness = outside / "kept.md"
    witness.write_bytes(b"sentinel")
    (snap / "docs").symlink_to(outside, target_is_directory=True)
    earlier = snap / "a.txt"
    earlier.write_bytes(b"before")
    (template / "a.txt").write_bytes(b"after")
    monkeypatch.setattr(ts, "_child", lambda *args: "")
    monkeypatch.setattr(
        ts.review_docs, "modified_paths", lambda _: {"a.txt", "docs/kept.md"}
    )
    monkeypatch.setattr(ts, "_untracked", lambda *_: set())
    monkeypatch.setattr(ts, "_index", lambda *_: [])
    caught = None
    try:
        ts.snapshot_working_tree(str(template), str(scratch), {})
    except ts.SnapshotError as exc:
        caught = exc
    assert witness.read_bytes() == b"sentinel"
    assert earlier.read_bytes() == b"before"
    assert caught is not None


@pytest.mark.parametrize("linked", [False, True])
def test_internal_parent_link_and_missing_target(
    template, tmp_path, monkeypatch, linked
):
    scratch = tmp_path / "scratch"
    snap = scratch / "template"
    snap.mkdir(parents=True)
    if linked:
        (snap / "actual").mkdir()
        (snap / "docs").symlink_to("actual", target_is_directory=True)
    monkeypatch.setattr(ts, "_child", lambda *args: "")
    monkeypatch.setattr(ts.review_docs, "modified_paths", lambda _: {"docs/kept.md"})
    monkeypatch.setattr(ts, "_untracked", lambda *_: set())
    monkeypatch.setattr(ts, "_index", lambda *_: [])
    if linked:
        with pytest.raises(ts.SnapshotError, match="symlinked parent"):
            ts.snapshot_working_tree(str(template), str(scratch), {})
        assert not (snap / "actual" / "kept.md").exists()
        return
    result, skipped = ts.snapshot_working_tree(str(template), str(scratch), {})
    assert Path(result) == snap and not skipped
    assert (snap / "docs/kept.md").read_bytes() == b"committed\n"


def test_a_template_git_cannot_read_is_a_snapshot_error_not_a_clean_tree(
    template, tmp_path, monkeypatch
):
    def unreadable(_root):
        raise ts.git_tree.GitFailedError(128, "index file corrupt")

    monkeypatch.setattr(ts, "_child", lambda *args: "")
    monkeypatch.setattr(ts.review_docs, "modified_paths", unreadable)
    with pytest.raises(ts.SnapshotError, match="could not list"):
        ts.snapshot_working_tree(str(template), str(tmp_path / "scratch"), {})


def test_a_bare_template_preserves_the_git_failure_as_its_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(name, value)
    repo, scratch = tmp_path / "bare", tmp_path / "scratch"
    repo.mkdir()
    scratch.mkdir()
    _git(repo, "init", "--bare", "-q")
    with pytest.raises(ts.SnapshotError, match="could not list") as caught:
        ts.snapshot_working_tree(
            str(repo), str(scratch), ts.scratch_env(str(scratch), _DAY)
        )
    assert isinstance(caught.value.__cause__, ts.git_tree.GitFailedError)


def test_a_tracked_link_replaced_by_a_file_replaces_the_link_not_its_target(
    tmp_path, monkeypatch
):
    for name, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(name, value)
    repo = tmp_path / "linked"
    repo.mkdir()
    (repo / "target.txt").write_text("target\n", encoding="utf-8")
    os.symlink("target.txt", str(repo / "alias"))
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "alias").unlink()
    (repo / "alias").write_text("now a file\n", encoding="utf-8")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    snap, _ = ts.snapshot_working_tree(
        str(repo), str(scratch), ts.scratch_env(str(scratch), _DAY)
    )
    snap = Path(snap)
    assert (snap / "target.txt").read_text(encoding="utf-8") == "target\n"
    assert not (snap / "alias").is_symlink()
    assert (snap / "alias").read_text(encoding="utf-8") == "now a file\n"
    assert _git(snap, "status", "--porcelain=v1", "-uall") == ""


@pytest.mark.parametrize("replacement", ["file", "symlink"])
def test_a_directory_is_removed_before_copying_its_replacement(
    template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replacement: str
) -> None:
    scratch = tmp_path / "scratch"
    snap = scratch / "template"
    (snap / "replaced").mkdir(parents=True)
    source = template / "replaced"
    if replacement == "file":
        source.write_bytes(b"replacement")
    else:
        source.symlink_to("edited.txt")
    removed: list[str] = []
    copied: list[tuple[str, ...]] = []

    def copy(*args: str) -> None:
        assert removed == [str(snap / "replaced")]
        copied.append(args)

    monkeypatch.setattr(ts, "_child", lambda *args: "")
    monkeypatch.setattr(ts.review_docs, "modified_paths", lambda _: {"replaced"})
    monkeypatch.setattr(ts, "_untracked", lambda *_: set())
    monkeypatch.setattr(ts, "_index", lambda *_: [])
    monkeypatch.setattr(shutil, "rmtree", lambda path: removed.append(path))
    monkeypatch.setattr(shutil, "copy2", copy)
    monkeypatch.setattr(os, "symlink", copy)
    ts.snapshot_working_tree(str(template), str(scratch), {})
    assert len(copied) == 1


@pytest.mark.parametrize(
    ("replacement", "staged"), [("file", False), ("file", True), ("symlink", True)]
)
@pytest.mark.parametrize("child", ["e/f", "e/f/g"])
def test_directory_replacements_have_the_working_tree_shape_and_a_fixed_point(
    template: Path, tmp_path: Path, replacement: str, child: str, *, staged: bool
) -> None:
    """Container-only: the snapshot removes the clone's replaced directory."""
    leaf = template / "docs" / child
    leaf.parent.mkdir(parents=True)
    leaf.write_bytes(b"tracked descendant\n")
    _git(template, "add", "docs")
    _git(template, "commit", "-q", "-m", "nested tracked descendant")
    (template / "docs").rename(tmp_path / "former-docs")
    if replacement == "file":
        (template / "docs").write_bytes(b"directory replacement\n")
    else:
        (template / "docs").symlink_to("edited.txt")
    if staged:
        _git(template, "add", "-A")
    before = _git(template, "status", "--porcelain=v1", "-uall")
    commits = []
    for name in ("first", "second"):
        scratch = tmp_path / name
        scratch.mkdir()
        snap, _ = ts.snapshot_working_tree(
            str(template), str(scratch), ts.scratch_env(str(scratch), _DAY)
        )
        entry = Path(snap) / "docs"
        assert not entry.is_dir()
        if replacement == "file":
            assert not entry.is_symlink()
            assert entry.read_bytes() == b"directory replacement\n"
        else:
            assert entry.is_symlink()
            assert os.readlink(entry) == "edited.txt"
        assert _git(snap, "status", "--porcelain=v1", "-uall") == ""
        commits.append(_git(snap, "rev-parse", "HEAD"))
    assert commits[0] == commits[1]
    assert _git(template, "status", "--porcelain=v1", "-uall") == before


@pytest.mark.parametrize("outside_snapshot", [False, True])
def test_staged_directory_link_preserves_the_victim_in_a_real_snapshot(
    template: Path, tmp_path: Path, *, outside_snapshot: bool
) -> None:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    victim = (tmp_path if outside_snapshot else scratch) / "victim"
    victim.mkdir()
    witness = victim / "kept.md"
    witness.write_bytes(b"victim\n")
    target = str(victim) if outside_snapshot else "../victim"
    if not outside_snapshot:
        source = tmp_path / "victim"
        source.mkdir()
        (source / "kept.md").write_bytes(b"source\n")
    (template / "docs").rename(tmp_path / "former-docs")
    (template / "docs").symlink_to(target, target_is_directory=True)
    _git(template, "add", "-A")
    before = _git(template, "status", "--porcelain=v1", "-uall")
    snap, _ = ts.snapshot_working_tree(
        str(template), str(scratch), ts.scratch_env(str(scratch), _DAY)
    )
    assert witness.read_bytes() == b"victim\n"
    assert (Path(snap) / "docs").is_symlink()
    assert os.readlink(Path(snap) / "docs") == target
    assert _git(template, "status", "--porcelain=v1", "-uall") == before


@pytest.mark.parametrize(
    "limits,code,refusal",
    [
        ((1, 1000), "import time; time.sleep(5)", "did not finish within 1 seconds"),
        ((30, 100), "print('x' * 1000)", "wrote more than 100 bytes"),
    ],
    ids=["time", "output"],
)
def test_a_snapshot_child_past_a_limit_is_a_snapshot_error(
    tmp_path, monkeypatch, limits, code, refusal
):
    monkeypatch.setattr(ts, "_limits", lambda: limits, raising=False)
    argv = [sys.executable, "-c", code]
    with pytest.raises(ts.SnapshotError, match=refusal):
        ts._child(argv, str(tmp_path), None, "git clone of the template checkout")


def test_the_child_limits_are_the_configured_ones():
    rows = [("audit", "child_timeout_seconds"), ("agents", "tool_max_output_bytes")]
    values = ts.config_loader.resolve(
        ts.config_loader.read(ts._ROOT),
        ts.config_loader.rows(*rows),
        ts.config_loader.CONFIG_FILE,
    )
    assert ts._limits() == tuple(values[row] for row in rows)


@pytest.mark.parametrize("value", [0, True, "900"])
def test_a_child_time_limit_that_is_no_positive_integer_is_refused_by_key(
    tmp_path, monkeypatch, value
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"audit": {"child_timeout_seconds": value}}), encoding="utf-8"
    )
    monkeypatch.setattr(ts, "_ROOT", str(tmp_path))
    with pytest.raises(ts.config_loader.WrongValue):
        ts._limits()


def test_the_supervisors_environment_refusal_is_the_one_entries_report(
    tmp_path, monkeypatch
):
    refused = sys.modules["scripts.child_env"].ChildEnvError
    refusal = refused("refused input")

    def refuse(*args, **kwargs):
        raise refusal

    monkeypatch.setattr(ts.resource_limits, "run_bounded", refuse)
    with pytest.raises(sys.modules["child_env"].ChildEnvError) as caught:
        ts._child(["git"], str(tmp_path), None, "git clone of the template checkout")
    assert caught.value is refusal


def _committed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository holding a.txt and d/k.txt, both committed."""
    for name, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(name, value)
    repo = tmp_path / "plain"
    (repo / "d").mkdir(parents=True)
    for rel in ("a.txt", "d/k.txt"):
        (repo / rel).write_text("head\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _snapshot(repo: Path, tmp_path: Path) -> tuple[Path, dict[str, str]]:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    snap, not_checked = ts.snapshot_working_tree(
        str(repo), str(scratch), ts.scratch_env(str(scratch), _DAY), skip=(".canary",)
    )
    return Path(snap), {row["item"]: row["reason"] for row in not_checked}


def _change(path: Path, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("changed\n", encoding="utf-8")
    if mode is not None:
        path.chmod(mode)


def _pipe(repo: Path) -> None:
    (repo / "a.txt").unlink()
    os.mkfifo(repo / "a.txt")


def _closed(folder: str, mode: int, *, staged: bool = False):
    def mutate(repo: Path) -> None:
        _change(repo / folder / "k.txt")
        if staged:
            _git(repo, "add", "-A")
        (repo / folder).chmod(mode)

    return mutate


def _closed_for_a_file(repo: Path) -> None:
    (repo / "a.txt").unlink()
    _closed("a.txt", 0)(repo)


_NEEDS_USER = pytest.mark.skipif(
    os.geteuid() == 0, reason="permission bits do not stop root"
)


@pytest.mark.parametrize(
    ("mutate", "named"),
    [
        pytest.param(_pipe, "a.txt", id="pipe"),
        pytest.param(
            lambda repo: _change(repo / "a.txt", 0),
            "a.txt",
            id="unreadable-file",
            marks=_NEEDS_USER,
        ),
        pytest.param(_closed("d", 0, staged=True), "d", id="staged", marks=_NEEDS_USER),
        # git itself reports no change here.
        pytest.param(_closed("d", 0o400), "d/k.txt", id="unsearch", marks=_NEEDS_USER),
        pytest.param(_closed("d", 0o100), "d", id="unlistable", marks=_NEEDS_USER),
        pytest.param(_closed("n", 0), "n", id="untracked-000", marks=_NEEDS_USER),
        pytest.param(
            _closed("n", 0o400), "n/k.txt", id="untracked-400", marks=_NEEDS_USER
        ),
        pytest.param(_closed_for_a_file, "a.txt", id="for-file", marks=_NEEDS_USER),
        pytest.param(_closed("a\nb", 0), "a\\nb", id="newline", marks=_NEEDS_USER),
    ],
)
def test_a_change_the_snapshot_cannot_include_is_refused_by_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutate, named: str
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    mutate(repo)
    try:
        with pytest.raises(ts.SnapshotError) as caught:
            _snapshot(repo, tmp_path)
    finally:
        for path in (repo / "d", repo / "n", repo / "a.txt", repo / "a\nb"):
            if path.exists():
                path.chmod(0o700)
    assert str(caught.value).startswith(named + ": "), caught.value
    assert "then rerun" in str(caught.value)
    assert _git(repo, "show", "HEAD:a.txt") == "head\n"


@pytest.mark.parametrize("held", ["file", "link"])
def test_a_tracked_entry_replaced_by_a_folder_is_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: str
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    if held == "link":
        (repo / "a.txt").unlink()
        os.symlink(str(tmp_path), str(repo / "a.txt"))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "link")
    (repo / "a.txt").unlink()
    (repo / "a.txt" / "deep").mkdir(parents=True)
    (repo / "a.txt" / "deep" / "x").write_text("new\n", encoding="utf-8")
    snap, left_out = _snapshot(repo, tmp_path)
    assert (snap / "a.txt" / "deep" / "x").read_text(encoding="utf-8") == "new\n"
    assert not (snap / "a.txt").is_symlink()
    assert left_out == {}
    assert not (tmp_path / "deep").exists()


@_NEEDS_USER
def test_a_closed_folder_named_like_the_scratch_root_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """git quotes the folder in its warning, so a name may hold the quote."""
    repo = _committed(tmp_path, monkeypatch)
    folder = repo / ".canary': rest"
    _change(folder / "k.txt")
    folder.chmod(0)
    (tmp_path / "scratch").mkdir()
    try:
        with pytest.raises(ts.SnapshotError, match="could not open this folder"):
            ts.snapshot_working_tree(
                str(repo),
                str(tmp_path / "scratch"),
                hermetic_git.git_env_vars(tmp_path),
                skip=(".canary",),
            )
    finally:
        folder.chmod(0o700)


@pytest.mark.parametrize("error", [PermissionError, FileNotFoundError])
def test_a_copy_that_fails_is_a_snapshot_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: type[OSError]
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    _change(repo / "a.txt")

    def fail(*args: str) -> None:
        raise error(13, "no copy")

    monkeypatch.setattr(shutil, "copy2", fail)
    with pytest.raises(ts.SnapshotError, match="a.txt: .*no copy"):
        _snapshot(repo, tmp_path)


@pytest.mark.parametrize("shape", ["empty", "repository"])
def test_what_is_left_out_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    head = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "update-index", "--add", "--cacheinfo", "160000,%s,sub" % head)
    (repo / "sub").mkdir()
    _git(repo, "commit", "-q", "-m", "submodule")
    (repo / "a.txt").unlink()
    (repo / "a.txt").mkdir()
    nested = [repo / "n"] + ([repo / "a.txt"] if shape == "repository" else [])
    for folder in nested:
        folder.mkdir(exist_ok=True)
        _git(folder, "init", "-q")
        _change(folder / "x")
    (repo / ".canary").mkdir(mode=0)
    child, listings = ts._child, []

    def count(argv: list[str], *args: object) -> str:
        listings.extend(arg for arg in argv if arg == "ls-files" and "-s" in argv)
        return child(argv, *args)

    monkeypatch.setattr(ts, "_child", count)
    try:
        snap, left_out = _snapshot(repo, tmp_path)
    finally:
        (repo / ".canary").chmod(0o700)
    assert left_out == {
        "a.txt": ts._EMPTIED_REASON,
        "n": ts._NESTED_REASON,
        "sub": ts._SUBMODULE_REASON,
    }
    assert not (snap / "a.txt").exists()
    assert not (snap / "n").exists()
    assert len(listings) == 1


def test_a_removed_submodule_is_still_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    head = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "update-index", "--add", "--cacheinfo", "160000,%s,sub" % head)
    _git(repo, "commit", "-q", "-m", "submodule")
    _git(repo, "update-index", "--force-remove", "sub")
    assert _snapshot(repo, tmp_path)[1] == {"sub": ts._SUBMODULE_REASON}


@pytest.mark.parametrize("held", ["empty", "ignored"])
def test_a_staged_new_file_replaced_by_a_folder_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: str
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    _change(repo / "new")
    _git(repo, "add", "new")
    (repo / "new").unlink()
    (repo / "new").mkdir()
    if held == "ignored":
        (repo / ".git" / "info" / "exclude").write_text("*.log\n", encoding="utf-8")
        _change(repo / "new" / "x.log")
    snap, left_out = _snapshot(repo, tmp_path)
    assert left_out == {"new": ts._EMPTIED_REASON}
    assert not (snap / "new").exists()


def _flag(*flags: str, then=None):
    def mutate(repo: Path) -> None:
        for flag in flags:
            _git(repo, "update-index", flag, "a.txt")
        if then:
            then(repo / "a.txt")

    return mutate


def _remade(make):
    def mutate(path: Path) -> None:
        path.unlink()
        make(path)

    return mutate


_ASSUME, _SKIP_TREE = "--assume-unchanged", "--skip-worktree"


@pytest.mark.parametrize(
    ("mutate", "rel"),
    [
        pytest.param(_flag(_ASSUME, then=_change), "a.txt", id="assume"),
        pytest.param(_flag(_SKIP_TREE, then=_change), "a.txt", id="skip"),
        pytest.param(_flag(_ASSUME, _SKIP_TREE, then=_change), "a.txt", id="both"),
        pytest.param(_flag(_SKIP_TREE, then=Path.unlink), "a.txt", id="absent"),
        pytest.param(
            _flag(_ASSUME, then=lambda path: path.chmod(0o755)), "a.txt", id="mode"
        ),
        pytest.param(_flag(_ASSUME, then=_remade(os.mkfifo)), "a.txt", id="pipe"),
        pytest.param(
            _flag(_ASSUME, then=_remade(lambda path: path.symlink_to("d/k.txt"))),
            "a.txt",
            id="link",
        ),
        pytest.param(
            _flag(_ASSUME, then=lambda path: path.chmod(0)),
            "a.txt",
            id="unreadable",
            marks=_NEEDS_USER,
        ),
        pytest.param(
            lambda repo: _git(repo, "sparse-checkout", "set", "--cone", "none"),
            "d/k.txt",
            id="sparse",
        ),
    ],
)
def test_a_flagged_path_that_differs_is_named_and_not_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutate, rel: str
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    mutate(repo)
    snap, left_out = _snapshot(repo, tmp_path)
    assert left_out == {rel: ts._FLAGGED_REASON}
    assert (snap / rel).read_bytes() == b"head\n"
    assert not (snap / rel).is_symlink()


@pytest.mark.parametrize("flag", [_ASSUME, _SKIP_TREE])
def test_an_unchanged_flagged_path_is_not_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    _flag(flag)(repo)
    assert _snapshot(repo, tmp_path)[1] == {}


def _staged_then_flagged(repo: Path) -> None:
    _change(repo / "a.txt")
    _git(repo, "add", "a.txt")
    _flag(_ASSUME)(repo)


def test_a_flagged_path_with_a_staged_change_is_named_and_not_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    _staged_then_flagged(repo)
    snap, left_out = _snapshot(repo, tmp_path)
    assert left_out == {"a.txt": ts._FLAGGED_REASON}
    assert (snap / "a.txt").read_bytes() == b"head\n"


def test_what_is_listed_below_a_flagged_path_is_named_not_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _committed(tmp_path, monkeypatch)
    _flag(_ASSUME, then=_remade(Path.mkdir))(repo)
    _change(repo / "a.txt" / "deep" / "x")
    snap, left_out = _snapshot(repo, tmp_path)
    assert left_out == {
        "a.txt": ts._FLAGGED_REASON,
        "a.txt/deep/x": ts._BELOW_FLAGGED_REASON,
    }
    assert (snap / "a.txt").read_bytes() == b"head\n"
