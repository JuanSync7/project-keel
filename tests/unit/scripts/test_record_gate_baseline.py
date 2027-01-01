"""
title: Unit — the gate baseline is recorded from what the checks see, and grows only when the update moved
kind: tests
layer: n/a
summary: Tests the command behind `make gate-baseline`, which records the findings a project already has so that new gates only warn about them for a while. The record may grow only after a template update; otherwise it can only shrink.
@covers scripts/record_gate_baseline.py

The pytest run is replaced by one that writes a chosen record. A second process holds
the lock in one case, so a waiting writer must read again and refuse to grow. Waits are
bounded and nothing sleeps for a fixed time.

The template repository, a missing answers file, or a baseline git still holds but the
tree lacks is USAGE. A check the run never judged is NOTHING_JUDGED. Refused growth is
FAILED and leaves the file alone.
"""

import concurrent.futures
import datetime
import errno
import fcntl
import json
import os
import select
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import expiring_tier
import expiring_tier_data
import git_tree
import record_gate_baseline as rgb
from child_env import build_child_env
from exit_codes import ExitCode

import hermetic_git
import process_state

pytestmark = pytest.mark.unit

_BASELINE = "config/gate-baseline.json"
_CHECKS = sorted(expiring_tier_data.CHECKS)
_CHECK = _CHECKS[0]
_DAY_BEFORE_CEILING = datetime.date.fromisoformat(
    expiring_tier_data.CEILING
) - datetime.timedelta(days=1)
_A = "src/a.py:3: opens config/project.json directly — read it through the loader"
_A2 = "src/a.py:8: opens config/project.json directly — read it through the loader"
_A_ID = "src/a.py: opens config/project.json directly — read it through the loader"
_B = "src/b.py:7: reads the declared variable X directly — read it through env"
_B_ID = "src/b.py: reads the declared variable X directly — read it through env"


def _record(lines=(), check=_CHECK):
    record = {c: [] for c in _CHECKS}
    record[check] = sorted(lines)
    return record


def _project(tmp_path, commit="v0.2.0", *, template=False, expires=None):
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    block = {"baseline": _BASELINE, "expires": expires or expiring_tier_data.CEILING}
    (root / "config" / "project.json").write_text(
        json.dumps({"expiring_tier": block}), encoding="utf-8"
    )
    if commit is not None:
        (root / ".copier-answers.yml").write_text(
            "# Changes here will be overwritten by Copier\n_commit: %s\n"
            "_src_path: gh:keel\n" % commit,
            encoding="utf-8",
        )
    if template:
        (root / "copier.yml").write_text("_subdirectory: .\n", encoding="utf-8")
    return root


def _runner(record, status=1):
    def run(root, record_path):
        Path(record_path).write_text(json.dumps(record), encoding="utf-8")
        return status

    return run


def _never_tracked(_root, _rel):
    return False


@pytest.mark.parametrize(
    "baseline",
    [
        "./config/gate-baseline.json",
        "config//gate-baseline.json",
        "config/./gate-baseline.json",
    ],
)
def test_missing_baseline_uses_the_same_normalized_path_for_git(
    tmp_path, capsys, baseline
):
    root = _project(tmp_path)
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = baseline
    config.write_text(json.dumps(doc))
    seen = []

    def known(_root, rel):
        seen.append(rel)
        return rel == _BASELINE

    assert _main(root, _runner(_record([_A])), known=known) == ExitCode.FAILED
    assert seen == [_BASELINE]
    assert "git checkout -- %s" % _BASELINE in capsys.readouterr().err
    assert not (root / _BASELINE).exists()


def _main(root, runner, known=_never_tracked):
    return rgb.main([], root=str(root), runner=runner, known=known)


def test_answers_commit_reads_the_one_commit_line(tmp_path):
    root = tmp_path
    answers = root / ".copier-answers.yml"
    for text, want in (
        ("_commit: v0.1.0\n", "v0.1.0"),
        ("_commit: 'v0.1.0-3-gabc'\n", "v0.1.0-3-gabc"),
        ('a: 1\n_commit: "abc123"\n', "abc123"),
    ):
        answers.write_text(text, encoding="utf-8")
        assert rgb.answers_commit(str(root)) == want
    for text in ("a: 1\n", "_commit: a\n_commit: b\n", "_commit:\n", "_commit: ''\n"):
        answers.write_text(text, encoding="utf-8")
        with pytest.raises(rgb.BaselineError, match="_commit"):
            rgb.answers_commit(str(root))
    answers.unlink()
    with pytest.raises(rgb.BaselineError, match=".copier-answers.yml"):
        rgb.answers_commit(str(root))


def test_a_first_baseline_records_every_identity_of_every_check():
    doc, refused = rgb.next_baseline(None, "v1", _record([_B, _A, _A2, "no grammar"]))
    assert refused == []
    assert doc["commit"] == "v1"
    assert sorted(doc["checks"]) == _CHECKS
    assert doc["checks"][_CHECK] == [_A_ID, _A_ID, _B_ID]
    assert all(doc["checks"][c] == [] for c in _CHECKS if c != _CHECK)


def test_the_same_commit_may_shrink_and_never_grow():
    old = {"checks": {_CHECK: [_A_ID]}, "commit": "v1"}
    doc, refused = rgb.next_baseline(old, "v1", _record([]))
    assert refused == [] and doc["checks"][_CHECK] == []
    doc, refused = rgb.next_baseline(old, "v1", _record([_A, _A2, _B]))
    assert doc is None
    assert len(refused) == 2, refused
    assert any(_B_ID in r for r in refused) and any(_A_ID in r for r in refused)
    assert all("_commit" in r and _CHECK in r for r in refused)


def test_a_moved_commit_may_grow_and_a_retired_check_is_dropped():
    old = {"checks": {_CHECK: [_A_ID], "retired": ["x.py: y"]}, "commit": "v1"}
    doc, refused = rgb.next_baseline(old, "v2", _record([_A, _B]))
    assert refused == []
    assert doc == {
        "checks": _record([_A_ID, _B_ID]),
        "commit": "v2",
    }


def test_render_is_canonical():
    doc, _ = rgb.next_baseline(None, "v1", _record([_B, _A]))
    text = rgb.render(doc)
    assert text.endswith("\n")
    assert json.loads(text) == doc
    assert text == rgb.render(json.loads(text))
    assert text.index('"checks"') < text.index('"commit"')


def test_main_writes_the_baseline_and_a_second_run_writes_the_same_bytes(tmp_path):
    root = _project(tmp_path)
    runner = _runner(_record([_A]))
    assert _main(root, runner) == ExitCode.OK
    first = (root / _BASELINE).read_bytes()
    assert json.loads(first)["checks"][_CHECK] == [_A_ID]
    assert json.loads(first)["commit"] == "v0.2.0"
    assert _main(root, runner) == ExitCode.OK
    assert (root / _BASELINE).read_bytes() == first


def _leaves_a_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, hangs: bool
) -> Path:
    """A project whose one gate test starts a child and, when it *hangs*, waits."""
    root = _project(tmp_path)
    config = root / "config/project.json"
    settings = json.loads(config.read_text())
    settings["tests"] = {"child_timeout_seconds": 60}
    settings["child_env"] = rgb.config_loader.read(str(_ROOT))["child_env"]
    config.write_text(json.dumps(settings))
    (root / "conftest.py").write_text(
        "def pytest_addoption(parser):\n"
        "    parser.addoption('--expiring-tier-record')\n"
    )
    (root / "test_leaves_a_child.py").write_text(
        "import os, subprocess, sys, time\n"
        "sys.path.insert(0, %r)\n"
        "from child_env import build_child_env\n"
        "def test_leaves_a_child():\n"
        "    child = subprocess.Popen(\n"
        "        [sys.executable, '-c', 'import time; time.sleep(40)'],\n"
        "        env=build_child_env(root=%r))\n"
        "    print('left', child.pid, flush=True)\n"
        "    open(%r, 'w').close()\n"
        "    if %r:\n"
        "        time.sleep(40)\n"
        % (str(_ROOT / "scripts"), str(_ROOT), str(tmp_path / "ready"), hangs)
    )
    monkeypatch.setattr(
        rgb.expiring_tier_data, "CHECKS", {"fixture": "test_leaves_a_child.py"}
    )
    # -s makes the grandchild inherit the run's stdout, not pytest's capture file.
    (root / "pytest.ini").write_text("[pytest]\naddopts = -s\n")
    return root


def _left(record: Path) -> int:
    """The pid the gate test said it left, from the run's own log."""
    return int(Path(str(record) + ".log").read_text().split("left ", 1)[1].split()[0])


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="needs /proc to list members")
def test_a_process_that_cannot_be_ended_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Where Python has no os.waitid, reading the run's status reaps it, and a
    reaped leader's id may be another's: what it left is named, not signalled."""
    monkeypatch.delattr(os, "waitid", raising=False)
    root = _leaves_a_child(tmp_path, monkeypatch, hangs=False)
    record = tmp_path / "record.json"
    assert rgb.run_checks(str(root), str(record)) == 0
    left = _left(record)
    try:
        assert process_state.alive(left)
        said = capsys.readouterr().err
        assert "left %d (%s) running" % (left, os.path.basename(sys.executable)) in said
        assert "not ended" in said
    finally:
        os.kill(left, signal.SIGKILL)


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="needs /proc to list members")
@pytest.mark.parametrize("hangs", [True, False])
def test_run_checks_leaves_no_process_of_its_session(
    tmp_path, monkeypatch, capsys, hangs
):
    root = _leaves_a_child(tmp_path, monkeypatch, hangs=hangs)
    record = tmp_path / "record.json"
    ready = []
    wait_exit = rgb.resource_limits.ChildSession.wait_exit

    def once_ready(session, deadline):
        # The time limit of a run that hangs passes once its test has left the
        # child, however long that run took to start.
        if not ready:
            while not (tmp_path / "ready").exists() and time.monotonic() < deadline:
                assert session.exit_status() is None or (tmp_path / "ready").exists()
                time.sleep(0.05)
            assert (tmp_path / "ready").exists(), "the run never reached its test"
            ready.append(time.monotonic())
            if hangs:
                return None
        return wait_exit(session, deadline)

    monkeypatch.setattr(rgb.resource_limits.ChildSession, "wait_exit", once_ready)
    if hangs:
        with pytest.raises(subprocess.TimeoutExpired):
            rgb.run_checks(str(root), str(record))
    else:
        assert rgb.run_checks(str(root), str(record)) == 0
    assert time.monotonic() - ready[0] < 30
    assert "not ended" not in capsys.readouterr().err
    left = _left(record)
    # A killed orphan is a zombie until its new parent reaps it.
    end = time.monotonic() + 5
    while process_state.alive(left) and time.monotonic() < end:
        time.sleep(0.05)
    assert not process_state.alive(left)


def test_run_checks_returns_the_status_of_a_run_without_proc(tmp_path, monkeypatch):
    root = _project(tmp_path)
    _with_timeout(root)
    _pytest_that(monkeypatch, tmp_path, 0, _record())
    monkeypatch.setattr(rgb.resource_limits, "session_members", lambda _sid: None)

    assert rgb.run_checks(str(root), str(tmp_path / "record.json")) == 0


def test_a_start_up_past_the_time_limit_is_a_run_past_it(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path)
    _with_timeout(root)
    deadlines = []

    def start_child(*_args, **kwargs):
        deadlines.append(kwargs.get("deadline"))
        raise rgb.resource_limits.ChildTimedOut("start-up passed the deadline")

    monkeypatch.setattr(rgb.resource_limits, "start_child", start_child)
    before = time.monotonic()

    status = rgb.main([], root=str(root), known=lambda *_a: False)

    assert status == ExitCode.FAILED
    assert "ran past 60 seconds" in capsys.readouterr().err
    assert len(deadlines) == 1
    assert before + 60 <= deadlines[0] <= time.monotonic() + 60
    assert not (root / _BASELINE).exists()


def test_a_run_left_by_an_exception_finishes_its_reader_first(tmp_path, monkeypatch):
    root = _project(tmp_path)
    _with_timeout(root)
    _pytest_that(monkeypatch, tmp_path, 0, _record())
    closed_at_finish = []

    class Reader(rgb.resource_limits.PipeReader):
        def finish(self, wait):
            closed_at_finish.append(self.stream.closed)
            return super().finish(wait)

    def interrupted(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(rgb.resource_limits, "PipeReader", Reader)
    monkeypatch.setattr(rgb.resource_limits.ChildSession, "wait_exit", interrupted)

    with pytest.raises(KeyboardInterrupt):
        rgb.run_checks(str(root), str(tmp_path / "record.json"))

    assert closed_at_finish == [False]


def test_main_refuses_growth_at_the_same_commit_and_leaves_the_file(tmp_path):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A]))) == 0
    before = (root / _BASELINE).read_bytes()
    code = _main(root, _runner(_record([_A, _B])))
    assert code == ExitCode.FAILED
    assert (root / _BASELINE).read_bytes() == before


def test_main_refuses_the_template_and_a_project_with_no_answers(tmp_path):
    template = _project(tmp_path / "t", template=True)
    assert _main(template, _runner(_record())) == ExitCode.USAGE
    bare = _project(tmp_path / "b", commit=None)
    assert _main(bare, _runner(_record())) == ExitCode.USAGE
    assert not (template / _BASELINE).exists()
    assert not (bare / _BASELINE).exists()


def test_main_refuses_a_bad_tier_config(tmp_path):
    root = _project(tmp_path, expires="2999-01-01")
    assert _main(root, _runner(_record())) == ExitCode.CONFIG


def test_a_check_the_run_never_judged_writes_nothing(tmp_path):
    root = _project(tmp_path)
    record = _record([_A])
    del record[_CHECKS[-1]]
    code = _main(root, _runner(record))
    assert code == ExitCode.NOTHING_JUDGED
    assert not (root / _BASELINE).exists()


def test_a_run_that_wrote_no_record_writes_nothing(tmp_path):
    root = _project(tmp_path)
    code = _main(root, lambda _root, _path: 0)
    assert code == ExitCode.NOTHING_JUDGED
    assert not (root / _BASELINE).exists()


@pytest.mark.parametrize("status", [2, 4, 130])
def test_a_pytest_status_other_than_pass_or_fail_is_handed_through(tmp_path, status):
    root = _project(tmp_path)
    code = _main(root, _runner(_record([_A]), status))
    assert int(code) == status
    assert not (root / _BASELINE).exists()


def _pytest_that(monkeypatch, tmp_path, status, record):
    """Make run_checks' child print a failure, write *record* and end *status*."""
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "pytest.py").write_text(
        "import json, sys\n"
        "print('1 failed in 0.1s')\n"
        "record = json.loads(%r)\n"
        "path = sys.argv[sys.argv.index('--expiring-tier-record') + 1]\n"
        "if record is not None:\n"
        "    open(path, 'w').write(json.dumps(record))\n"
        "sys.exit(%d)\n" % (json.dumps(record), status),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        rgb.resource_limits,
        "build_child_env",
        lambda **_kw: {"PYTHONPATH": str(fake), "PATH": os.environ["PATH"]},
    )


@pytest.mark.parametrize("lines", [[_A, _B], []], ids=["findings", "none"])
def test_a_recording_that_worked_never_prints_the_failure_it_recorded(
    tmp_path, monkeypatch, capfd, lines
):
    root = _project(tmp_path)
    _with_timeout(root)
    _pytest_that(monkeypatch, tmp_path, 1 if lines else 0, _record(lines))

    status = rgb.main([], root=str(root), known=lambda *_a: False)

    out, err = capfd.readouterr()
    assert status == ExitCode.OK and err == "", err
    assert "failed" not in out, out
    assert ("2 finding(s) recorded" if lines else "no finding to record") in out


@pytest.mark.parametrize("status, record", [(3, None), (1, {}), (0, None)])
def test_a_recording_that_did_not_work_shows_what_pytest_said(
    tmp_path, monkeypatch, capfd, status, record
):
    root = _project(tmp_path)
    _with_timeout(root)
    _pytest_that(monkeypatch, tmp_path, status, record)

    assert rgb.main([], root=str(root), known=lambda *_a: False) != ExitCode.OK
    assert "1 failed in 0.1s" in capfd.readouterr().err


def _with_timeout(root):
    path = root / "config" / "project.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["tests"] = {"child_timeout_seconds": 60}
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_two_identical_findings_are_both_recorded_and_then_warn(tmp_path):
    """Two byte-identical finding lines (two calls on one line) are two
    entries, so the gate that saw them both warns rather than staying red."""
    root = _project(tmp_path)
    today = _DAY_BEFORE_CEILING
    expiring_tier.start_recording()
    try:
        assert expiring_tier.judge(_CHECK, [_A, _A], str(root), today).red
        record = expiring_tier.recorded()
    finally:
        expiring_tier.stop_recording()
    record = {c: (record or {}).get(c, []) for c in _CHECKS}
    assert _main(root, _runner(record)) == ExitCode.OK
    assert json.loads((root / _BASELINE).read_text("utf-8"))["checks"][_CHECK] == [
        _A_ID,
        _A_ID,
    ]
    verdict = expiring_tier.judge(_CHECK, [_A, _A], str(root), today)
    assert verdict.red == [] and verdict.warned == [_A, _A], verdict


def test_a_baseline_git_knows_but_the_tree_lacks_is_refused(tmp_path, capsys):
    """Deleting the file must not reopen growth at an unchanged `_commit`."""
    root = _project(tmp_path)
    code = _main(root, _runner(_record([_A])), known=lambda _r, _p: True)
    assert code == ExitCode.FAILED
    assert "git checkout -- %s" % _BASELINE in capsys.readouterr().err
    assert not (root / _BASELINE).exists()


def test_with_no_git_to_ask_a_first_write_is_refused(tmp_path, capsys):
    """Fail closed: with no git the writer cannot tell a first baseline from
    a deleted one, so it writes nothing."""
    root = _project(tmp_path)

    def no_git(_root, _rel):
        raise git_tree.NoGitError("no repository")

    assert _main(root, _runner(_record([_A])), known=no_git) == ExitCode.USAGE
    assert "no repository" in capsys.readouterr().err
    assert not (root / _BASELINE).exists()


def test_a_deleted_committed_baseline_is_refused_by_the_real_git_check(
    tmp_path, monkeypatch
):
    """The default check asks git: a committed baseline removed with `rm`, or
    with `git rm`, is refused; a project that never had one may write it."""
    work = tmp_path / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    root = _project(tmp_path)

    def git(*argv):
        subprocess.run(
            ["git", *argv], cwd=str(root), env=env, check=True, capture_output=True
        )

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "generated")
    runner = _runner(_record([_A]))
    assert rgb.main([], root=str(root), runner=runner) == ExitCode.OK
    git("add", "-A")
    git("commit", "-q", "-m", "baseline")
    (root / _BASELINE).unlink()
    assert rgb.main([], root=str(root), runner=runner) == ExitCode.FAILED
    git("rm", "-q", "--cached", _BASELINE)
    assert rgb.main([], root=str(root), runner=runner) == ExitCode.FAILED
    assert not (root / _BASELINE).exists()


def test_a_baseline_committed_under_a_folder_now_a_link_is_still_known(tmp_path):
    """The link resolves the configured name to one git never held."""
    root = _project(tmp_path)
    (root / "moved").mkdir()
    (root / "gates").symlink_to("moved", target_is_directory=True)
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = "gates/b.json"
    config.write_text(json.dumps(doc))
    for committed in ("gates/b.json", "moved/b.json"):
        code = _main(
            root,
            _runner(_record([_A])),
            known=lambda _root, rel, held=committed: rel == held,
        )
        assert code == ExitCode.FAILED, committed
    assert not (root / "moved/b.json").exists()


def test_external_output_preserved(tmp_path):
    root = _project(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    witness = outside / "baseline.json"
    witness.write_text(rgb.render({"checks": _record(), "commit": "old"}))
    before = witness.read_bytes()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = "linked/baseline.json"
    config.write_text(json.dumps(doc))
    calls = []

    def run(*args):
        calls.append(args)
        return _runner(_record([_A]))(*args)

    code = _main(root, run)
    assert witness.read_bytes() == before
    assert code == ExitCode.CONFIG
    assert calls == []


def test_internal_parent_link(tmp_path):
    root = _project(tmp_path)
    (root / "actual").mkdir()
    (root / "config/linked").symlink_to("../actual", target_is_directory=True)
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = "config/linked/baseline.json"
    config.write_text(json.dumps(doc))
    assert _main(root, _runner(_record([_A]))) == ExitCode.OK
    assert (root / "actual/baseline.json").is_file()


def test_absolute_configured_baseline_is_refused(tmp_path):
    root = _project(tmp_path)
    out = tmp_path / "operator.json"
    out.write_bytes(b"sentinel")
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = str(out)
    config.write_text(json.dumps(doc))
    assert _main(root, _runner(_record([_A]))) == ExitCode.CONFIG
    assert out.read_bytes() == b"sentinel"


def test_a_write_that_fails_leaves_the_earlier_baseline_whole(tmp_path, monkeypatch):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A, _B]))) == ExitCode.OK
    before = (root / _BASELINE).read_bytes()
    monkeypatch.setattr(os, "fsync", _full)
    with pytest.raises(OSError, match="No space left on device"):
        _main(root, _runner(_record([_A])))
    assert (root / _BASELINE).read_bytes() == before
    assert sorted(p.name for p in (root / "config").iterdir()) == [
        "gate-baseline.json",
        "project.json",
    ]


def _full(_fd):
    raise OSError(28, "No space left on device")


def test_a_baseline_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path,
):
    root = _project(tmp_path)
    kept = root / "kept.json"
    kept.write_text(rgb.render({"checks": _record(), "commit": "old"}))
    before = kept.read_bytes()
    (root / _BASELINE).symlink_to("../kept.json")
    calls = []

    def run(*args):
        calls.append(args)
        return _runner(_record([_A]))(*args)

    code = _main(root, run)
    assert kept.read_bytes() == before
    assert code == ExitCode.CONFIG
    assert calls == []


def test_overlapping_runner_cannot_restore_removed_findings(tmp_path):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A, _B]))) == ExitCode.OK

    def overlapping(project, record_path):
        assert _main(root, _runner(_record([_A]))) == ExitCode.OK
        return _runner(_record([_A, _B]))(project, record_path)

    assert _main(root, overlapping) == ExitCode.FAILED
    kept = json.loads((root / _BASELINE).read_text())
    assert kept["checks"][_CHECK] == [_A_ID]


@pytest.mark.parametrize("number", [errno.ENOLCK, errno.EBADF])
def test_a_file_system_that_cannot_lock_a_folder_still_records(
    tmp_path, monkeypatch, capsys, number
):
    def refuse(_fd, _operation):
        raise OSError(number, os.strerror(number))

    root = _project(tmp_path)
    monkeypatch.setattr(fcntl, "flock", refuse)
    assert _main(root, _runner(_record([_A]))) == ExitCode.OK
    kept = json.loads((root / _BASELINE).read_text())
    assert kept["checks"][_CHECK] == [_A_ID]
    said = [n for n in capsys.readouterr().err.split("\n") if "without the lock" in n]
    assert len(said) == 1 and os.strerror(number) in said[0], said


_LOCK_HOLDER = """
import fcntl, os, select, sys
sys.path.insert(0, sys.argv[1])
from atomic_write import write_if_changed
root, baseline, shrunk, timeout = sys.argv[2:]
fd = os.open(root, os.O_RDONLY)
try:
    fcntl.flock(fd, fcntl.LOCK_EX)
    print("locked", flush=True)
    if not select.select([sys.stdin], [], [], float(timeout))[0]:
        raise RuntimeError("lock holder received no release request")
    if sys.stdin.readline() != "release\\n":
        raise RuntimeError("lock holder received an invalid release request")
    write_if_changed(os.path.join(root, baseline), shrunk)
finally:
    os.close(fd)
"""


def test_a_second_process_holds_the_lock_until_its_shrink_is_published(
    tmp_path, monkeypatch
):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A, _B]))) == ExitCode.OK
    timeout = rgb.config_loader.resolve(
        rgb.config_loader.read(str(_ROOT)),
        rgb.config_loader.rows(("tests", "child_timeout_seconds")),
        rgb.config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    shrunk = rgb.render({"checks": _record([_A_ID]), "commit": "v0.2.0"})
    waiting = threading.Event()
    flock = fcntl.flock

    def contended(fd, operation):
        # A nonblocking probe proves another process owns the lock before
        # the writer enters its real blocking acquisition.
        with pytest.raises(BlockingIOError):
            flock(fd, operation | fcntl.LOCK_NB)
        waiting.set()
        flock(fd, operation)

    holder = subprocess.Popen(
        [
            sys.executable,
            "-B",
            "-c",
            _LOCK_HOLDER,
            str(_ROOT / "scripts"),
            str(root),
            _BASELINE,
            shrunk,
            str(timeout),
        ],
        env=build_child_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert select.select([holder.stdout], [], [], timeout)[0], "holder not ready"
        assert holder.stdout.readline() == "locked\n"
        monkeypatch.setattr(fcntl, "flock", contended)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(_main, root, _runner(_record([_A, _B])))
            try:
                assert waiting.wait(timeout), "writer never contended for the lock"
                assert not pending.done()
            finally:
                holder.stdin.write("release\n")
                holder.stdin.flush()
            assert pending.result(timeout=timeout) == ExitCode.FAILED
    finally:
        holder.stdin.close()
        holder.wait(timeout=timeout)
        error = holder.stderr.read()
        holder.stdout.close()
        holder.stderr.close()
    assert holder.returncode == 0, error
    assert (root / _BASELINE).read_text() == shrunk
