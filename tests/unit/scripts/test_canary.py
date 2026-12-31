"""
title: Unit — canary (each answer set rendered fresh and as an update, then its own make verify)
kind: tests
layer: n/a
summary: Tests the canary, which generates a project for each answer set, fresh and as an update, and runs that project's own checks. copier, make and the snapshot are replaced, so nothing is really rendered. git and a
small environment probe run, in pytest's tmp_path only.

The update starts from the newest released version before HEAD. A tag on HEAD itself is
skipped, so a release is tested against the one before it. With no such tag the update
path is USAGE.

A passing project is deleted and a failing one is kept and named. Every set runs even
after a red one. Zero sets is NOTHING_JUDGED. The scratch root may not be under the
system temporary directory, nor in the template unless git ignores it. A second run
gives the same verdicts.

The fresh path runs the README Quickstart's commands. A block that needs a shell, or
a command or flag outside the closed list, is CONFIG before any copy.
"""

import datetime
import json
import os
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import canary  # noqa: E402
import run_date  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

import optional_deps  # noqa: E402
import process_state  # noqa: E402

pytestmark = pytest.mark.unit

_CHANGELOG = (
    "# Changelog\n\n"
    "Generated projects record `--vcs-ref v0.3.0` (a mention, not a heading).\n\n"
    "## [Unreleased]\n\n- next\n\n"
    "## [0.3.0] — 2026-10-15\n\n- three\n\n"
    "## [0.2.2] — 2026-10-09\n\n- two two\n\n"
    "## [0.2.1] — 2026-10-09\n\n- two one\n\n"
    "## Template foundations (pre-0.1.0)\n"
)
_TWO_SETS = {"alpha": {}, "beta": {"frontend_stack": "none"}}
_QUESTIONS = ("frontend_stack", "showcase", "transports")


class FakeGit(object):
    """git as a table: *tags* maps a tag to its commit, *head* is HEAD's
    commit, *ancestors* the (older, newer) commit pairs that hold; every call
    is recorded, and `ls-files -u` writes *unmerged* into the log it is given.
    `check-ignore` answers yes only for a path *ignored* names, as git does
    for the repository's own `.gitignore`."""

    def __init__(
        self,
        tags=None,
        head="h",
        ancestors=(),
        unmerged="",
        tracked=(),
        ignored=(".canary/",),
    ):
        self.tags = dict(tags or {})
        self.head = head
        self.ancestors = set(ancestors)
        self.unmerged = unmerged
        self.tracked = set(tracked)
        self.ignored = set(ignored)
        self.calls = []

    def _commit(self, ref):
        return self.head if ref == "HEAD" else self.tags.get(ref)

    def __call__(self, args, cwd, log):
        self.calls.append(list(args))
        if args[:2] == ["rev-parse", "--verify"]:
            ref = args[-1].replace("^{commit}", "")
            return (0 if ref in self.tags else 1), log
        if args[:2] == ["merge-base", "--is-ancestor"]:
            older, newer = self._commit(args[2]), self._commit(args[3])
            return (0 if older == newer or (older, newer) in self.ancestors else 1), log
        if args[:2] == ["ls-files", "--error-unmatch"]:
            return (0 if args[-1] in self.tracked else 1), log
        if args[:2] == ["check-ignore", "-q"]:
            return (0 if args[-1] in self.ignored else 1), log
        if args[:2] == ["ls-files", "-u"]:
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(self.unmerged)
            return 0, log
        return 0, log


class FakeTool(object):
    """copier or make: status 0 unless *red* maps (dest basename, first
    argument) to a status; records each call, with the peak concurrency."""

    def __init__(self, red=None, sleep=0.0, raise_on=None):
        self.red = dict(red or {})
        self.sleep = sleep
        self.raise_on = raise_on
        self.calls = []
        self.running = 0
        self.peak = 0
        self._lock = threading.Lock()

    def __call__(self, args, cwd, log):
        dest = (
            os.path.basename(args[-1])
            if args[0] in ("copy", "update")
            else (os.path.basename(cwd))
        )
        with self._lock:
            self.calls.append((dest, args[0]))
            self.running += 1
            self.peak = max(self.peak, self.running)
        try:
            if self.sleep:
                time.sleep(self.sleep)
            if self.raise_on == (dest, args[0]):
                raise RuntimeError("the fake broke mid-step")
            if args[0] == "copy":
                os.makedirs(args[-1], exist_ok=True)
            return self.red.get((dest, args[0]), 0), log
        finally:
            with self._lock:
                self.running -= 1


_ASKED_QUESTIONS = canary.asked_questions


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A template root holding a changelog, with the system temporary
    directory moved off pytest's tmp_path so a scratch root there is legal,
    and the snapshot faked: a directory, no clone."""
    repo = tmp_path / "template"
    (repo / "config").mkdir(parents=True)
    (repo / "docs/internals").mkdir(parents=True)
    (repo / "docs/internals/CHANGELOG.md").write_text(_CHANGELOG, encoding="utf-8")
    (repo / "README.md").write_text(
        (_ROOT / "README.md").read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.setattr(canary, "ROOT", str(repo))
    monkeypatch.setattr(canary, "_interrupted", threading.Event())
    monkeypatch.delenv("KEEL_CANARY_SCRATCH", raising=False)
    systemp = tmp_path / "systemp"
    systemp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(systemp))

    def fake_snapshot(template, scratch, extra, skip=(), label="snapshot"):
        snap = os.path.join(scratch, "template")
        os.makedirs(snap)
        return snap, []

    monkeypatch.setattr(canary, "snapshot_working_tree", fake_snapshot)
    # copier.yml's questions, without the YAML parser the template extra brings.
    monkeypatch.setattr(canary, "asked_questions", lambda _root: set(_QUESTIONS))
    return repo


def _config(root, **canary_block):
    block = {"answer_sets": _TWO_SETS, "scratch_root": ".canary"}
    block.update(canary_block)
    block = {k: v for k, v in block.items() if v is not None}
    (root / "config" / "project.json").write_text(
        json.dumps({"canary": block}), encoding="utf-8"
    )


def _released_git():
    """HEAD one commit past v0.3.0, every tag an ancestor of the next."""
    return FakeGit(
        tags={"v0.3.0": "c3", "v0.2.2": "c22", "v0.2.1": "c21"},
        head="h",
        ancestors={
            ("c3", "h"),
            ("c22", "h"),
            ("c21", "h"),
            ("c22", "c3"),
            ("c21", "c3"),
        },
    )


def _runner(git=None, copier=None, make=None, removed=None):
    removed = [] if removed is None else removed

    def remove(path):
        removed.append(path)
        import shutil

        shutil.rmtree(path)

    make = make or FakeTool()
    git = git or _released_git()

    def command(args, cwd, log):
        tool = git if args[0] == "git" else make
        return tool(args[1:], cwd, log)

    return canary.Runner(
        copier=copier or FakeTool(),
        git=git,
        make=make,
        remove=remove,
        command=command,
    )


def _lines(out):
    return [line for line in out.splitlines() if line.strip()]


@pytest.mark.parametrize("stage", ["questions", "git", "changelog", "snapshot"])
def test_unreadable_canary_inputs_are_refusals(root, monkeypatch, capsys, stage):
    _config(root)

    def broken(*args, **kwargs):
        if stage == "snapshot":
            raise canary.SnapshotError("snapshot unavailable")
        if stage == "changelog":
            raise PermissionError("changelog unreadable")
        raise canary.CanaryError("input unavailable")

    def no_removal(*args, **kwargs):
        pytest.fail("a refusal must not remove any path")

    monkeypatch.setattr(canary.shutil, "rmtree", no_removal)
    if stage == "snapshot":
        monkeypatch.setattr(canary, "snapshot_working_tree", broken)
        result = canary._run(
            {"answer_sets": _TWO_SETS, "step_timeout_minutes": 1},
            ["alpha"],
            ("update",),
            "v0.3.0",
            _runner(),
            str(root / ".canary"),
            str(root / "new-run"),
            {},
            datetime.date(2026, 12, 25),
        )
    else:
        member = {
            "questions": "asked_questions",
            "git": "_scratch_fault",
            "changelog": "_read_changelog",
        }[stage]
        monkeypatch.setattr(canary, member, broken)
        result = canary.main(["--path", "update"], runner=_runner())
    assert result is ExitCode.USAGE
    error = capsys.readouterr().err
    if stage == "changelog":
        assert (
            "docs/internals/CHANGELOG.md" in error
            and "git could not answer" not in error
        )


def test_each_projects_make_uses_its_own_installed_interpreter(tmp_path, monkeypatch):
    calls = []

    def spawn(argv, cwd, log, extra, timeout):
        calls.append((list(argv), cwd, extra, timeout))
        return 0, log

    monkeypatch.setattr(canary, "_spawn", spawn)
    tools = canary._bound(canary.Runner(), {"LANG": "C"}, 123)
    for name, enabled in (("default", []), ("skeleton", ["grpc"])):
        project = tmp_path / name
        (project / "config").mkdir(parents=True)
        (project / "config" / "project.json").write_text(
            json.dumps(
                {
                    "venv": {"extras": ["dev", "template"]},
                    "transports": {"enabled": enabled, "extras": {"grpc": "grpc"}},
                    "install_sources": {"python_index": None},
                }
            ),
            encoding="utf-8",
        )
        cwd, log = str(project), str(project / "steps.log")
        py = str(project / ".venv" / "bin" / "python")
        if enabled:
            Path(py).parent.mkdir(parents=True)
            Path(py).touch()
        assert tools.make(["fe-install"], cwd, log)[0] == 0
        assert tools.make(["verify"], cwd, log)[0] == 0
        commands = [argv for argv, here, _, _ in calls if here == cwd]
        extras = "dev,template,grpc" if enabled else "dev,template"
        assert commands == [
            [sys.executable, "-m", "venv", str(project / ".venv")],
            [py, "-m", "pip", "install", "-e", ".[%s]" % extras],
            ["make", "PY=%s" % py, "fe-install"],
            ["make", "PY=%s" % py, "verify"],
        ]
    assert all(
        extra == {"LANG": "C"} and timeout == 123 for _, _, extra, timeout in calls
    )


def test_python_install_passes_the_resolved_project_index(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": {"enabled": []}}),
        encoding="utf-8",
    )
    calls = []
    original_resolve = canary.config_loader.resolve

    def resolve(loaded, rows, where):
        values = original_resolve(loaded, rows, where)
        key = ("install_sources", "python_index")
        if key in values:
            values[key] = "project-index"
        return values

    def spawn(argv, cwd, log, extra, timeout):
        calls.append(list(argv))
        return 0, log

    monkeypatch.setattr(canary, "_spawn", spawn)
    monkeypatch.setattr(canary.config_loader, "resolve", resolve)
    tools = canary._bound(canary.Runner(), None, 123)
    assert tools.make(["verify"], str(tmp_path), str(tmp_path / "log"))[0] == 0
    assert calls[1][-2:] == ["--index-url", "project-index"]


@pytest.mark.parametrize("failed_module", ["venv", "pip"])
def test_failed_python_bootstrap_never_runs_make_and_can_retry(
    tmp_path, monkeypatch, failed_module
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": {"enabled": []}}), encoding="utf-8"
    )
    calls = []

    def spawn(argv, cwd, log, extra, timeout):
        calls.append(list(argv))
        return (37 if argv[1:3] == ["-m", failed_module] else 0), log

    monkeypatch.setattr(canary, "_spawn", spawn)
    tools = canary._bound(canary.Runner(), None, 123)
    cwd, log = str(tmp_path), str(tmp_path / "log")
    assert tools.make(["fe-install"], cwd, log) == (37, log)
    assert all(argv[0] != "make" for argv in calls)
    calls.clear()

    def working_spawn(argv, cwd, log, extra, timeout):
        calls.append(list(argv))
        return 0, log

    monkeypatch.setattr(canary, "_spawn", working_spawn)
    assert tools.make(["fe-install"], cwd, log) == (0, log)
    assert calls[0][1:3] == ["-m", "venv"]
    assert calls[-1] == ["make", "PY=%s/.venv/bin/python" % cwd, "fe-install"]


# --- the previous release ----------------------------------------------------


def test_previous_tag_is_the_newest_released_heading_that_is_a_strict_ancestor_of_head():
    past = _released_git()
    assert canary.previous_tag(_CHANGELOG, past, "here") == "v0.3.0"

    at_release = _released_git()
    at_release.head = "c3"
    assert canary.previous_tag(_CHANGELOG, at_release, "here") == "v0.2.2"

    missing = _released_git()
    del missing.tags["v0.3.0"]
    assert canary.previous_tag(_CHANGELOG, missing, "here") == "v0.2.2"

    diverged = _released_git()
    diverged.ancestors.discard(("c3", "h"))
    assert canary.previous_tag(_CHANGELOG, diverged, "here") == "v0.2.2"

    # A heading with no date, a mention in prose and [Unreleased] name no
    # release: with every dated tag gone nothing qualifies.
    none = FakeGit(tags={"vUnreleased": "x", "v0.3.0-rc": "y"}, head="h")
    assert canary.previous_tag(_CHANGELOG, none, "here") is None


@pytest.mark.parametrize("ending", ["", "\n"])
def test_the_release_heading_grammar_takes_only_dated_version_headings(ending):
    text = (
        "## [1.2.3] — 2026-01-02\n"
        "## [1.2.4]\n"
        "## [1.2.5] — not a date\n"
        "### [1.2.6] — 2026-01-02\n"
        " ## [1.2.7] — 2026-01-02\n"
        "## [1.2.8] — 2026-13-40\n"
        "## [Unreleased]\n"
        "## [0.9.0] — 2025-12-31"
    )
    assert canary.released_versions(text + ending) == ["1.2.3", "0.9.0"]


def test_no_qualifying_tag_refuses_with_usage_before_any_render(root, capsys):
    _config(root)
    copier = FakeTool()
    git = FakeGit(tags={}, head="h")
    rc = canary.main([], runner=_runner(git=git, copier=copier))
    err = capsys.readouterr().err
    assert rc == ExitCode.USAGE
    assert "no previous release to update from" in err
    assert "docs/internals/CHANGELOG.md" in err and "git tag --list" in err
    assert copier.calls == []

    copier = FakeTool()
    rc = canary.main(["--path", "fresh"], runner=_runner(git=git, copier=copier))
    assert rc == ExitCode.OK
    assert {call[1] for call in copier.calls} == {"copy"}


# --- the verdict lines -------------------------------------------------------


def test_each_set_and_path_prints_one_line_with_step_and_verdict(root, capsys):
    _config(root)
    rc = canary.main([], runner=_runner())
    lines = _lines(capsys.readouterr().out)
    assert rc == ExitCode.OK
    assert len(lines) == 4, lines
    seen = set()
    for line in lines:
        name, path, step, verdict, log, elapsed = line.split(" ")
        assert (step, verdict) == ("verify", "pass"), line
        assert os.path.isfile(log), line
        assert elapsed.endswith("s") and elapsed[:-1].isdigit(), line
        seen.add((name, path))
    assert seen == {(s, p) for s in _TWO_SETS for p in ("fresh", "update")}

    make = FakeTool(red={("alpha-update", "fe-install"): 2})
    rc = canary.main([], runner=_runner(make=make))
    lines = _lines(capsys.readouterr().out)
    assert rc == ExitCode.FAILED
    red = [ln for ln in lines if ln.startswith("alpha update ")][0]
    assert red.split(" ")[2:4] == ["fe-install", "fail"]
    # The frontend steps run in every project, with or without an app: the
    # Makefile's FE_APPS decides what they install, so the canary keeps no
    # second copy of the app layout.
    beta = [target for dest, target in make.calls if dest == "beta-update"]
    assert beta == ["fe-install", "fe-browsers", "secrets-install", "verify"], beta


def test_a_pass_deletes_the_project_and_a_fail_keeps_and_names_it(root, capsys):
    _config(root)
    removed = []
    make = FakeTool(red={("beta-update", "verify"): 1})
    rc = canary.main([], runner=_runner(make=make, removed=removed))
    err = capsys.readouterr().err
    assert rc == ExitCode.FAILED
    names = sorted(os.path.basename(p) for p in removed)
    assert names == ["alpha-fresh", "alpha-update", "beta-fresh"], names
    kept = list(Path(str(root), ".canary").glob("*/beta-update"))
    assert len(kept) == 1 and kept[0].is_dir()
    assert str(kept[0]) in err

    removed = []
    copier = FakeTool(raise_on=("alpha-fresh", "copy"))
    rc = canary.main(
        ["--set", "alpha", "--path", "fresh"],
        runner=_runner(copier=copier, removed=removed),
    )
    captured = capsys.readouterr()
    assert rc == ExitCode.FAILED
    assert removed == []
    line = _lines(captured.out)[0]
    assert line.split(" ")[:4] == ["alpha", "fresh", "copy", "fail"], line
    log = line.split(" ")[4]
    assert "the fake broke mid-step" in Path(log).read_text(encoding="utf-8")
    assert "alpha-fresh" in captured.err


def test_a_failure_shows_the_end_of_its_log_on_stderr(root, capsys):
    """A scheduled run's kept folder is gone with its machine, so the cause has
    to be in the job's own output."""
    _config(root)

    def make(args, cwd, log):
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("an early line\n" + "noise\n" * 200)
            fh.write("FAILED tests/x.py::test_the_cause\n")
        return (1 if args[-1] == "verify" else 0), log

    rc = canary.main(
        ["--set", "alpha", "--path", "fresh"], runner=_runner(make=make, removed=[])
    )
    err = capsys.readouterr().err
    assert rc == ExitCode.FAILED
    assert "FAILED tests/x.py::test_the_cause" in err
    assert "an early line" not in err


def test_every_set_runs_after_a_red_one_and_the_run_exits_failure(root, capsys):
    _config(root)
    make = FakeTool(red={("alpha-fresh", "verify"): 1, ("alpha-update", "verify"): 1})
    rc = canary.main([], runner=_runner(make=make))
    lines = _lines(capsys.readouterr().out)
    assert rc == ExitCode.FAILED
    assert ("beta-fresh", "verify") in make.calls
    assert ("beta-update", "verify") in make.calls
    # Every pair is reported too, not only the ones before the first red.
    verdicts = sorted(tuple(ln.split(" ")[:4]) for ln in lines)
    assert verdicts == [
        ("alpha", "fresh", "verify", "fail"),
        ("alpha", "update", "verify", "fail"),
        ("beta", "fresh", "verify", "pass"),
        ("beta", "update", "verify", "pass"),
    ], lines


def test_zero_answer_sets_judge_nothing(root, capsys):
    _config(root, answer_sets={})
    assert canary.main([], runner=_runner()) == ExitCode.NOTHING_JUDGED
    _config(root)
    assert canary.main(["--set", "nope"], runner=_runner()) == ExitCode.USAGE
    err = capsys.readouterr().err
    assert "nope" in err and "alpha" in err


def test_an_update_that_leaves_conflicts_fails_at_the_update_step(root, capsys):
    _config(root, answer_sets={"alpha": {}})
    git = _released_git()
    git.unmerged = "100644 abc 1\tMakefile\x00"
    make = FakeTool()
    rc = canary.main([], runner=_runner(git=git, make=make))
    lines = _lines(capsys.readouterr().out)
    assert rc == ExitCode.FAILED
    update = [ln for ln in lines if ln.startswith("alpha update ")][0]
    assert update.split(" ")[2:4] == ["update", "fail"], update
    assert ("alpha-update", "verify") not in make.calls
    assert ("alpha-fresh", "verify") in make.calls


def test_a_conflict_marker_left_in_a_file_fails_at_the_update_step(root, capsys):
    _config(root, answer_sets={"alpha": {}})

    class MarkingCopier(FakeTool):
        def __call__(self, args, cwd, log):
            status, log = FakeTool.__call__(self, args, cwd, log)
            if args[0] == "update":
                hunk = "\n".join(
                    ["<" * 7 + " before", "a", "=" * 7, "b", ">" * 7 + " after"]
                )
                with open(os.path.join(args[-1], "Makefile"), "w") as fh:
                    fh.write(hunk + "\n")
            return status, log

    make = FakeTool()
    rc = canary.main(
        ["--path", "update"], runner=_runner(copier=MarkingCopier(), make=make)
    )
    lines = _lines(capsys.readouterr().out)
    assert rc == ExitCode.FAILED
    assert lines[0].split(" ")[:4] == ["alpha", "update", "update", "fail"], lines
    assert make.calls == []


# 12.05s call in the coordinator's serial unit run, 2026-11-09.
@pytest.mark.slow
def test_the_pool_never_runs_more_children_than_canary_workers(root, capsys):
    for workers in (1, 2):
        _config(root, workers=workers)
        make = FakeTool(sleep=0.3)
        assert canary.main([], runner=_runner(make=make)) == ExitCode.OK
        assert make.peak == workers, (workers, make.peak)
    _config(root, workers=None)
    make = FakeTool(sleep=0.3)
    assert canary.main([], runner=_runner(make=make)) == ExitCode.OK
    assert make.peak == 1
    capsys.readouterr()


def test_a_scratch_root_in_system_temp_or_a_tracked_or_unignored_path_is_a_config_fault(
    root, capsys, monkeypatch
):
    _config(root, scratch_root=os.path.join(tempfile.gettempdir(), "canary"))
    copier = FakeTool()
    assert canary.main([], runner=_runner(copier=copier)) == ExitCode.CONFIG
    assert "canary.scratch_root" in capsys.readouterr().err

    _config(root, scratch_root="docs")
    git = _released_git()
    git.tracked = {"docs"}
    assert canary.main([], runner=_runner(git=git, copier=copier)) == ExitCode.CONFIG
    assert "canary.scratch_root" in capsys.readouterr().err

    # Untracked but not ignored: the projects would be files git offers to commit.
    _config(root, scratch_root="docs/x")
    assert canary.main([], runner=_runner(copier=copier)) == ExitCode.CONFIG
    err = capsys.readouterr().err
    assert "git does not ignore it" in err and "canary.scratch_root" in err
    # The same root once git ignores it is accepted: the refusal above is the
    # ignore rule, not the path.
    git = _released_git()
    git.ignored = {"docs/x/"}
    assert canary.main(["--path", "fresh"], runner=_runner(git=git)) == ExitCode.OK
    capsys.readouterr()

    # The variable is the same key: a farm job's value is judged the same way.
    _config(root)
    monkeypatch.setenv("KEEL_CANARY_SCRATCH", os.path.join(tempfile.gettempdir(), "x"))
    assert canary.main([], runner=_runner(copier=copier)) == ExitCode.CONFIG
    assert "KEEL_CANARY_SCRATCH" in capsys.readouterr().err
    assert copier.calls == []


def test_a_rerun_replaces_its_own_run_directory_and_prints_the_same_verdicts(
    root, capsys
):
    _config(root)
    make = FakeTool(red={("beta-fresh", "verify"): 1})

    def verdicts():
        rc = canary.main([], runner=_runner(make=make))
        lines = _lines(capsys.readouterr().out)
        tree = sorted(
            str(p.relative_to(root / ".canary"))
            for p in (root / ".canary").rglob("*")
            if p.parent.name != "tmp"
        )
        return rc, [ln.rsplit(" ", 1)[0] for ln in lines], tree

    first, second = verdicts(), verdicts()
    assert first[0] == ExitCode.FAILED
    assert first[1] == second[1]
    assert first[2] == second[2]


def test_an_active_run_id_is_refused_without_replacing_its_tree(root, capsys):
    _config(root, answer_sets={"alpha": {}})
    paused, resume = threading.Event(), threading.Event()
    results = []

    class PausedCopier(FakeTool):
        def __call__(self, args, cwd, log):
            marker = Path(cwd) / "first-run"
            marker.write_text("still running", encoding="utf-8")
            paused.set()
            assert resume.wait(5), "the test did not release its paused render"
            return super().__call__(args, cwd, log)

    def first():
        results.append(
            canary.main(["--path", "fresh"], runner=_runner(copier=PausedCopier()))
        )

    worker = threading.Thread(target=first)
    worker.start()
    try:
        assert paused.wait(5), "the first render did not reach copier"
        copier = FakeTool()
        rc = canary.main(["--path", "fresh"], runner=_runner(copier=copier))
        assert rc == ExitCode.CONFIG
        assert copier.calls == []
        assert (root / ".canary" / "all-fresh" / "first-run").read_text(
            encoding="utf-8"
        ) == "still running"
        assert "already active" in capsys.readouterr().err
        assert (
            canary.main(["--set", "alpha", "--path", "fresh"], runner=_runner())
            == ExitCode.OK
        )
    finally:
        resume.set()
        worker.join(timeout=5)
    assert not worker.is_alive()
    assert results == [ExitCode.OK]
    # Closing the lock also permits a later sequential rerun of the same id.
    assert canary.main(["--path", "fresh"], runner=_runner()) == ExitCode.OK


class RecordingCopier(FakeTool):
    """copier that also keeps each call's whole argument list."""

    def __init__(self):
        FakeTool.__init__(self)
        self.argv = []

    def __call__(self, args, cwd, log):
        self.argv.append(list(args))
        return FakeTool.__call__(self, args, cwd, log)


def test_an_answer_naming_no_copier_question_is_refused_before_any_render(root, capsys):
    # copier ignores a data key that is not a question and renders the
    # default, so a typo would verify a project the set never asked for.
    _config(root, answer_sets={"alpha": {}, "beta": {"frontend_stak": "none"}})
    copier = RecordingCopier()
    assert canary.main([], runner=_runner(copier=copier)) == ExitCode.CONFIG
    err = capsys.readouterr().err
    assert "beta.frontend_stak" in err and "copier.yml" in err, err
    assert copier.argv == []
    # The same set spelled right renders.
    _config(root, answer_sets={"beta": {"frontend_stack": "none"}})
    assert canary.main([], runner=_runner(copier=copier)) == ExitCode.OK
    capsys.readouterr()


def test_the_update_step_carries_the_sets_answers(root, capsys):
    # A question added after the previous tag is ignored by the copy from that
    # tag; only answers handed to the update reach the project it verifies.
    answers = {"frontend_stack": "none", "showcase": False}
    _config(root, answer_sets={"alpha": answers})
    copier = RecordingCopier()
    assert canary.main(["--path", "update"], runner=_runner(copier=copier)) == (
        ExitCode.OK
    )
    capsys.readouterr()
    updates = [argv for argv in copier.argv if argv[0] == "update"]
    assert len(updates) == 1, copier.argv
    given = updates[0][updates[0].index("--data-file") + 1]
    with open(given, encoding="utf-8") as fh:
        assert json.load(fh) == answers


_AT = "tok-SENTINEL@h.invalid"
_HIDDEN = "<hidden: it holds an @>"


@pytest.mark.parametrize(
    "block, neighbour",
    [
        ({"answer_sets": {_AT: {}, "bad name!": {}}}, "bad name!"),
        ({"answer_sets": {"alpha": {_AT: 1, "nope": 1}}}, "alpha.nope"),
        ({"scratch_root": "docs/" + _AT}, "git does not ignore it"),
        ({"scratch_root": "docs/" + _AT, "tracked": True}, "holds files git tracks"),
        ({"scratch_root": "systemp/" + _AT}, "system temporary directory"),
    ],
    ids=["set name", "unasked key", "unignored root", "tracked root", "temp root"],
)
def test_a_refusal_hides_configured_text_holding_an_at(root, capsys, block, neighbour):
    """The sentinel never shows, the line says it is hidden, and its harmless
    neighbour on the same line still shows (scripts/config_loader.py `shown`)."""
    git = _released_git()
    if block.pop("tracked", False):
        git.tracked = {"docs/" + _AT}
    if block.get("scratch_root", "").startswith("systemp/"):
        block["scratch_root"] = os.path.join(tempfile.gettempdir(), _AT)
    _config(root, **block)
    assert canary.main([], runner=_runner(git=git)) == ExitCode.CONFIG
    err = capsys.readouterr().err
    assert "SENTINEL" not in err and _HIDDEN in err and neighbour in err, err


def test_an_answer_set_name_ending_in_a_newline_is_refused(root, capsys):
    """`_SET_NAME` anchors at the end of the text, not of its last line."""
    _config(root, answer_sets={"alpha\n": {}})
    assert canary.main([], runner=_runner()) == ExitCode.CONFIG
    assert "not a plain name" in capsys.readouterr().err


def test_git_error_text_naming_the_scratch_root_is_hidden(root, capsys, monkeypatch):
    """git's own error text may quote the configured root: hidden whole."""

    def failing(scratch, git):
        raise canary.CanaryError("git ls-files failed on " + scratch)

    monkeypatch.setattr(canary, "_scratch_fault", failing)
    _config(root, scratch_root="docs/" + _AT)
    assert canary.main([], runner=_runner()) == ExitCode.USAGE
    err = capsys.readouterr().err
    assert "SENTINEL" not in err and _HIDDEN in err and "git could not answer" in err


@pytest.mark.parametrize(
    "entry", ["run", "alpha.yml", "alpha-fresh.log", "alpha-fresh", "cache"]
)
def test_external_output_preserved(root, tmp_path, entry):
    _config(root)
    scratch = root / ".canary"
    run = scratch / "all-fresh"
    run.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    witness = outside / "sentinel"
    witness.write_bytes(b"sentinel")
    if entry == "run":
        run.rmdir()
        run.symlink_to(outside, target_is_directory=True)
    else:
        target = outside if entry == "alpha-fresh" else witness
        (run / entry).symlink_to(target, target_is_directory=entry == "alpha-fresh")
    caught = None
    code = None
    try:
        code = canary.main(["--path", "fresh"], runner=_runner())
    except OSError as exc:
        caught = exc
    assert witness.read_bytes() == b"sentinel"
    assert code == ExitCode.CONFIG, caught
    link = run / entry if entry != "run" else run
    assert link.is_symlink()


def test_internal_scratch_parent_link_and_missing_run(root):
    (root / "actual").mkdir()
    (root / ".canary").symlink_to("actual", target_is_directory=True)
    _config(root)
    runner = _runner(git=FakeGit(ignored=("actual/",)))
    assert canary.main(["--path", "fresh"], runner=runner) == ExitCode.OK
    assert (root / "actual/all-fresh/alpha.yml").is_file()


def test_cleanup_external_output_preserved(root, tmp_path, monkeypatch):
    _config(root)
    outside = tmp_path / "outside"
    outside.mkdir()
    witness = outside / "sentinel"
    witness.write_bytes(b"sentinel")
    original = canary.snapshot_working_tree

    def snapshot(template, scratch, extra, **kwargs):
        result = original(template, scratch, extra, **kwargs)
        (Path(scratch) / "cache").symlink_to(outside, target_is_directory=True)
        return result

    monkeypatch.setattr(canary, "snapshot_working_tree", snapshot)
    code = None
    caught = None
    try:
        code = canary.main(["--path", "fresh"], runner=_runner())
    except OSError as exc:
        caught = exc
    assert witness.read_bytes() == b"sentinel"
    assert code == ExitCode.CONFIG, caught


def test_a_run_name_that_is_a_link_to_the_scratch_root_is_refused_not_removed(
    root, tmp_path
):
    _config(root)
    scratch = root / ".canary"
    (scratch / "kept-project").mkdir(parents=True)
    kept = scratch / "kept-project" / "x"
    kept.write_bytes(b"a failed project kept for reading")
    (scratch / "all-fresh").symlink_to(".", target_is_directory=True)
    code = canary.main(["--path", "fresh"], runner=_runner())
    assert kept.read_bytes() == b"a failed project kept for reading"
    assert (scratch / "all-fresh").is_symlink()
    assert code == ExitCode.CONFIG


@pytest.mark.parametrize("target", ["..", "../sibling"])
def test_a_cleanup_entry_that_is_a_link_inside_the_scratch_root_is_refused_not_followed(
    root, monkeypatch, target
):
    _config(root)
    scratch = root / ".canary"
    (scratch / "sibling").mkdir(parents=True)
    kept = scratch / "sibling" / "x"
    kept.write_bytes(b"a failed project kept for reading")
    original = canary.snapshot_working_tree

    def snapshot(template, scratch_dir, extra, **kwargs):
        result = original(template, scratch_dir, extra, **kwargs)
        (Path(scratch_dir) / "cache").symlink_to(target, target_is_directory=True)
        return result

    monkeypatch.setattr(canary, "snapshot_working_tree", snapshot)
    code = canary.main(["--path", "fresh"], runner=_runner())
    assert kept.read_bytes() == b"a failed project kept for reading"
    assert code == ExitCode.CONFIG


def test_an_answers_output_that_is_a_link_to_a_sibling_project_is_refused_not_truncated(
    root, capsys
):
    """The old run directory is removed before the answers file is written, so a
    destination saved as the link's resolved target would be opened for writing
    after the link is gone: it must be the entry the run owns, and a link there
    is refused."""
    _config(root)
    scratch = root / ".canary"
    (scratch / "all-fresh").mkdir(parents=True)
    (scratch / "kept-project").mkdir()
    kept = scratch / "kept-project" / "answers.yml"
    kept.write_bytes(b"a failed project kept for reading")
    (scratch / "all-fresh" / "alpha.yml").symlink_to("../kept-project/answers.yml")
    code = canary.main(["--path", "fresh"], runner=_runner())
    err = capsys.readouterr().err
    assert kept.read_bytes() == b"a failed project kept for reading"
    assert code == ExitCode.CONFIG
    assert "alpha.yml" in err


def _plant_during_snapshot(monkeypatch, entry, target, directory):
    """A link at *entry* of the run directory that appears after the run
    directory was recreated, as the snapshot step could leave one."""
    original = canary.snapshot_working_tree

    def snapshot(template, scratch, extra, **kwargs):
        result = original(template, scratch, extra, **kwargs)
        (Path(scratch) / entry).symlink_to(target, target_is_directory=directory)
        return result

    monkeypatch.setattr(canary, "snapshot_working_tree", snapshot)


@pytest.mark.parametrize("entry", ["alpha-fresh", "alpha-fresh.log"])
def test_a_project_or_log_entry_that_is_a_link_to_a_sibling_is_refused_not_acted_on(
    root, monkeypatch, capsys, entry
):
    """The project of a passing run is removed whole and its log is appended
    to: both must be the entry the run owns, not what a link there reaches."""
    _config(root)
    scratch = root / ".canary"
    (scratch / "kept-project").mkdir(parents=True)
    kept = scratch / "kept-project" / "x"
    kept.write_bytes(b"a failed project kept for reading")
    directory = entry == "alpha-fresh"
    _plant_during_snapshot(
        monkeypatch,
        entry,
        "../kept-project" if directory else "../kept-project/x",
        directory,
    )
    code = canary.main(["--path", "fresh"], runner=_runner())
    err = capsys.readouterr().err
    assert kept.read_bytes() == b"a failed project kept for reading"
    assert (scratch / "kept-project").is_dir()
    assert code == ExitCode.CONFIG
    assert entry in err


def test_the_unmerged_listing_that_is_a_link_to_a_sibling_is_not_truncated(
    root, capsys
):
    _config(root)
    scratch = root / ".canary"
    (scratch / "kept-project").mkdir(parents=True)
    kept = scratch / "kept-project" / "x"
    kept.write_bytes(b"a failed project kept for reading")

    class Planting(FakeTool):
        def __call__(self, args, cwd, log):
            status, where = FakeTool.__call__(self, args, cwd, log)
            if args[0] == "copy" and os.path.basename(args[-1]) == "alpha-update":
                (scratch / "all-update" / "alpha-update.unmerged").symlink_to(
                    "../kept-project/x"
                )
            return status, where

    code = canary.main(["--path", "update"], runner=_runner(copier=Planting()))
    caught = capsys.readouterr()
    assert kept.read_bytes() == b"a failed project kept for reading"
    assert code == ExitCode.CONFIG, caught
    assert "canary" in caught.err and "unmerged" in caught.err
    assert "Traceback" not in caught.err


@pytest.mark.parametrize("config", [True, False], ids=["config", "supplied"])
def test_a_refused_run_date_reports_the_remedy_for_its_own_cause(
    root, monkeypatch, capsys, config
):
    """A config fault carries the edit that clears it; a refused supplied date
    points at the variable instead."""
    fault = (
        run_date.RunDateConfigError("the key at fault", "edit that key")
        if config
        else run_date.RunDateError("the date at fault")
    )

    def refuse(**_kwargs):
        raise fault

    monkeypatch.setattr(run_date, "today", refuse)
    _config(root)
    code = canary.main(["--path", "fresh"], runner=_runner())
    said = capsys.readouterr().err
    assert code == ExitCode.CONFIG, said
    assert str(fault) in said
    assert ("edit that key" in said) is config
    assert ("evidence.run_date.env" in said) is not config


@pytest.mark.parametrize("name", ["docs/internals/CHANGELOG.md", "copier.yml"])
def test_an_input_that_is_not_utf8_is_refused_by_name(root, monkeypatch, capsys, name):
    _config(root)
    if name == "copier.yml":
        optional_deps.importorskip("yaml", "template")
        monkeypatch.setattr(canary, "asked_questions", _ASKED_QUESTIONS)
    (root / name).write_bytes(b"\xff\xfe not text\n")

    assert canary.main(["--path", "update"], runner=_runner()) is ExitCode.USAGE

    assert name in capsys.readouterr().err


def test_a_bad_snapshot_child_limit_is_a_config_refusal(
    root, tmp_path, monkeypatch, capsys
):
    def refused(*args, **kwargs):
        raise canary.config_loader.ConfigError(
            None, ["config/project.json: audit.child_timeout_seconds is 0"]
        )

    monkeypatch.setattr(canary, "snapshot_working_tree", refused)
    _config(root)
    result = canary._run(
        {"answer_sets": _TWO_SETS, "step_timeout_minutes": 1},
        ["alpha"],
        ("update",),
        "v0.3.0",
        _runner(),
        str(root / ".canary"),
        str(root / "new-run"),
        {},
        datetime.date(2026, 12, 25),
    )
    assert result is ExitCode.CONFIG
    assert "audit.child_timeout_seconds" in capsys.readouterr().err


# --- the fresh path runs the README Quickstart -------------------------------


def _quickstart(*project_lines):
    return "## Quickstart\n```bash\ncopier copy source dest\ncd dest\n%s\n```\n" % (
        "\n".join(project_lines)
    )


@pytest.mark.parametrize("name", ["README.md", "README.md.jinja"])
def test_the_checked_in_quickstart_is_a_workflow_the_canary_accepts(name):
    commands = canary.quickstart_commands((_ROOT / name).read_text(encoding="utf-8"))
    copy = next(args for args in commands if args[:2] == ["copier", "copy"])
    assert copy[copy.index("--vcs-ref") + 1] == "HEAD"
    assert ["make", "setup"] in commands
    assert commands[-1] == ["make", "verify"]


@pytest.mark.parametrize(
    "body",
    [
        "",
        "## Quickstart\n",
        "## Quickstart\n```bash\n```\n",
        "## Quickstart\n```text\ncopier copy source dest\n```\n",
        "## Quickstart\n```bash\nmake verify\n```\n",
        "## Quickstart\n```bash\ncopier copy source dest\ncd dest\n```\n",
        "## Quickstart\n```bash\ncopier copy source dest\ncd dest\nmake verify\n",
        "## Quickstart\n```bash\ncopier copy source dest\ncd other\nmake verify\n```\n",
        _quickstart("make 'verify"),
        _quickstart("# note \\", "make verify"),
        _quickstart("make verify \\"),
        _quickstart("make verify &&"),
    ],
)
def test_a_quickstart_that_cannot_be_run_faithfully_is_refused(body):
    with pytest.raises(canary.CanaryError, match="Quickstart"):
        canary.quickstart_commands(body)


def test_quickstart_continuations_comments_and_quoted_arguments():
    text = (
        "## Quickstart\n```sh\n"
        'copier copy --trust \\\n --vcs-ref=v1 source "project space" # it\'s here\n'
        'cd "project space"\n'
        'git commit -q -m "first # commit" && make verify\n```\n'
    )
    assert canary.quickstart_commands(text) == [
        ["copier", "copy", "--trust", "--vcs-ref=v1", "source", "project space"],
        ["cd", "project space"],
        ["git", "commit", "-q", "-m", "first # commit"],
        ["make", "verify"],
    ]


@pytest.mark.parametrize(
    "line",
    [
        "python helper.py",
        "NAME=value make setup",
        "export NAME=value",
        "cd ..",
        "make",
        "make publish",
        "make setup verify",
        "make setup#ignored",
        "make setup > log",
        "make setup | cat",
        "make setup; git init",
        "make -C child",
        "make SHELL=sh",
        "git push",
        "git clone elsewhere",
        "git init elsewhere",
        "git -c alias.x='!id' x",
        "git config --global alias.y '!id'",
        "git add ../outside",
        "git commit",
        "git commit -m one --file=child",
        "git commit -m one -q",
        "git\xa0add -A",
    ],
)
def test_only_the_closed_list_of_commands_runs_in_the_copy(line):
    with pytest.raises(canary.CanaryError, match="Quickstart"):
        canary.quickstart_commands(_quickstart(line, "make verify"))


@pytest.mark.parametrize("flags", ["--answers-file x", "--data key=value", "--vcs-ref"])
def test_copier_copy_takes_only_the_trust_and_version_flags(flags):
    text = _quickstart("make verify").replace("copy source", "copy %s source" % flags)
    with pytest.raises(canary.CanaryError, match="Quickstart"):
        canary.quickstart_commands(text)


@pytest.mark.parametrize("flags", [[], ["--vcs-ref", "v1.2.3"], ["--vcs-ref=HEAD"]])
def test_fresh_runs_readme_commands_and_preserves_its_version(root, capsys, flags):
    (root / "README.md").write_text(
        "## Quickstart\n```bash\n"
        "pipx install copier\n"
        "copier copy --trust %s source generated\n"
        "cd generated\n"
        'git init && git add -A && git commit -m "first # commit"\n'
        "make setup # install\n"
        "make verify\n```\n" % " ".join(flags),
        encoding="utf-8",
    )
    _config(root, answer_sets={"alpha": {}})
    calls = []
    copier = RecordingCopier()

    def command(args, cwd, log):
        calls.append((list(args), Path(cwd).name))
        return 0, log

    runner = _runner(copier=copier)._replace(command=command)
    assert canary.main(["--path", "fresh"], runner=runner) == ExitCode.OK
    copied = copier.argv[0]
    assert copied[: 2 + len(flags)] == ["copy", "--trust"] + flags
    assert ("--vcs-ref" in copied) == ("--vcs-ref" in flags)
    assert calls == [
        (["git", "init"], "alpha-fresh"),
        (["git", "add", "-A"], "alpha-fresh"),
        (["git", "commit", "-m", "first # commit"], "alpha-fresh"),
        (["make", "setup"], "alpha-fresh"),
        (["make", "verify"], "alpha-fresh"),
    ]
    captured = capsys.readouterr()
    assert "verify pass" in captured.out
    assert "pipx install copier: not run" in captured.err


def test_a_red_readme_command_stops_the_ones_after_it(root, capsys):
    _config(root, answer_sets={"alpha": {}})
    calls = []

    def command(args, cwd, log):
        calls.append(list(args))
        return (7 if args == ["make", "setup"] else 0), log

    runner = _runner()._replace(command=command)
    assert canary.main(["--path", "fresh"], runner=runner) == ExitCode.FAILED
    assert calls[-1] == ["make", "setup"]
    assert "setup fail" in capsys.readouterr().out


def test_a_refused_readme_stops_the_run_before_any_copy(root, capsys):
    _config(root)
    (root / "README.md").write_text(_quickstart("make publish"), encoding="utf-8")
    copier = RecordingCopier()
    rc = canary.main(["--path", "fresh"], runner=_runner(copier=copier))
    assert rc == ExitCode.CONFIG
    assert copier.argv == []
    assert "Quickstart" in capsys.readouterr().err
    assert not (root / ".canary").exists()


def _child_timeout():
    key = ("tests", "child_timeout_seconds")
    return canary.config_loader.resolve(
        canary.config_loader.read(str(_ROOT)),
        canary.config_loader.rows(key),
        canary.config_loader.CONFIG_FILE,
    )[key]


def test_a_readme_command_gets_scratch_git_identity_and_repository_hooks(tmp_path):
    extra = canary.scratch_env(str(tmp_path), datetime.date(2026, 1, 2))
    tools = canary._bound(canary.Runner(), extra, _child_timeout())
    repo = tmp_path / "project"
    repo.mkdir()

    def git(*args):
        log = tmp_path / ("git-%d.log" % len(list(tmp_path.glob("git-*.log"))))
        status, _ = tools.command(["git"] + list(args), str(repo), str(log))
        return status, log.read_text(encoding="utf-8").strip()

    assert git("init", "-q")[0] == 0
    assert git("config", "user.name")[0] == 0
    assert git("config", "core.excludesFile") == (0, os.devnull)
    assert git("config", "core.hooksPath") == (1, "")


def test_a_readme_command_sees_no_caller_interpreter_or_make_override(
    tmp_path, monkeypatch
):
    names = ("PY", "MAKEFLAGS", "MAKEOVERRIDES")
    for name in names:
        monkeypatch.setenv(name, "caller-override")
    tools = canary._bound(canary.Runner(), None, _child_timeout())
    log = tmp_path / "environment.log"
    code = "import os; print(sorted(set(%r) & set(os.environ)))" % (names,)
    status, _ = tools.command([sys.executable, "-c", code], str(tmp_path), str(log))
    assert status == 0
    assert log.read_text(encoding="utf-8").strip() == "[]"


def test_fresh_readme_commit_uses_scratch_identity_with_an_empty_home(
    root, monkeypatch
):
    home = root.parent / "empty-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    for role in ("AUTHOR", "COMMITTER"):
        for field in ("NAME", "EMAIL"):
            monkeypatch.delenv("GIT_%s_%s" % (role, field), raising=False)
    _config(root, answer_sets={"alpha": {}}, scratch_root=str(root.parent / "canary"))
    commits = []
    real_spawn = canary._spawn

    def spawn(argv, cwd, log, extra, timeout):
        if "make" in argv:
            return 0, log
        status, log = real_spawn(argv, cwd, log, extra, timeout)
        if "commit" in argv:
            commits.append(status)
        return status, log

    def copy(args, cwd, log):
        dest = Path(args[-1])
        dest.mkdir()
        (dest / "generated.txt").write_text("generated\n", encoding="utf-8")
        return 0, log

    monkeypatch.setattr(canary, "_spawn", spawn)
    runner = _runner(copier=copy)._replace(
        git=None, command=None, remove=lambda path: None
    )
    rc = canary.main(["--path", "fresh"], runner=runner)
    assert rc == ExitCode.OK
    assert commits == [0]
    assert list(home.iterdir()) == []


# A step whose make starts its goal in a group of its own, as a gate does.
_LASTING = (
    "import os, subprocess, sys, time\n"
    "goal = subprocess.Popen(['sleep', '60'], preexec_fn=os.setpgrp)\n"
    "open(sys.argv[1], 'w').write('%d %d' % (os.getpid(), goal.pid))\n"
    "time.sleep(60)\n"
)


def _lasting(started, timeout):
    """A make whose every step runs until it is ended, and leaves its ids."""

    def make(args, cwd, log):
        note = started / os.path.basename(cwd)
        argv = [sys.executable, "-c", _LASTING, str(note)]
        return canary._spawn(argv, cwd, log, {}, timeout)

    return make


def _still_running(started):
    ids = [int(i) for note in started.iterdir() for i in note.read_text().split()]
    assert ids
    return [i for i in ids if process_state.alive(i)]


def test_an_interrupt_ends_the_running_projects_and_starts_no_other(root, tmp_path):
    _config(root, answer_sets={"a": {}, "b": {}, "c": {}, "d": {}}, workers=2)
    started = tmp_path / "started"
    started.mkdir()

    def interrupt():
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            notes = [n for n in started.iterdir() if n.read_text()]
            if len(notes) == 2:
                break
            time.sleep(0.05)
        os.kill(os.getpid(), signal.SIGINT)

    threading.Thread(target=interrupt).start()
    began = time.monotonic()
    rc = canary.main(["--path", "fresh"], runner=_runner(make=_lasting(started, 60)))
    assert rc == ExitCode.INTERRUPTED
    assert time.monotonic() - began < 45
    assert len(list(started.iterdir())) == 2
    assert _still_running(started) == []


def test_a_step_past_its_timeout_ends_with_all_it_started(root, tmp_path):
    started = tmp_path / "started"
    started.mkdir()
    log = str(tmp_path / "log")
    status, _ = _lasting(started, 2)([], str(tmp_path), log)
    assert status < 0
    assert "killed after 2 s" in Path(log).read_text("utf-8")
    assert _still_running(started) == []
