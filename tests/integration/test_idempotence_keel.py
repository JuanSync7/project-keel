"""
title: Integration — keel's own writers reach the fixed point their headers claim
kind: tests
layer: n/a
summary: Proves that each of keel's own scripts that write files is safe to run twice: the second run changes nothing. Every script whose header names this file as its proof must have a case here.

It also proves that apply_refactor recovers from being killed at any step, and that the
search index does not depend on its output path or on the hash seed. Template only: a
project's suite proves the project's writers, in tests/integration/test_idempotence.py.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402
from test_idempotence import (  # noqa: E402
    _assert_second_run_changes_nothing,
    _covered_here,
    _modules_proved_here,
    _run,
)

from child_read import read_child  # noqa: E402

pytestmark = pytest.mark.integration

# This file, as a `rerun_proof:` names it.
_THIS_PROOF = "template-test:tests/integration/test_idempotence_keel.py"


def test_the_writers_that_name_this_file_are_the_ones_its_cases_re_run():
    """Both directions of the guard test_idempotence.py holds a project to."""
    claimed = _modules_proved_here(_THIS_PROOF)
    assert claimed, "no module names this file as its proof -- zero items"
    assert claimed == _covered_here(__file__)


@pytest.mark.parametrize(
    "body, covered",
    [
        ("pass", {"scripts/x.py"}),
        ("pytest.skip('off')", set()),
        ("if not ready: pytest.skip('off')", set()),
        ("require()", set()),
    ],
    ids=["runs", "skip", "skip-if-absent", "skip-in-helper"],
)
def test_a_case_that_may_be_skipped_re_runs_nothing(tmp_path, body, covered):
    case = tmp_path / "test_planted.py"
    case.write_text(
        "import pytest\ndef require(): pytest.skip('absent')\n"
        'def test_x():\n    """@covers scripts/x.py"""\n    %s\n' % body,
        encoding="utf-8",
    )
    assert _covered_here(str(case)) == covered


# --- a corpus to render from, built once ----------------------------------------


@pytest.fixture(scope="module")
def rendered_root(tmp_path_factory) -> Path:
    """A minimal repo root the read-model writers can render from: this repo's
    real `config/project.json` plus a corpus built from this repo's real tree.
    Built ONCE and never written to by the cases, so each case's two runs differ
    in nothing but the fact that one came second."""
    root = tmp_path_factory.mktemp("rendered_root")
    (root / "config").mkdir()
    shutil.copy2(_ROOT / "config" / "project.json", root / "config" / "project.json")
    (root / "wiki").mkdir()
    corpus = root / "wiki" / "corpus.json"
    _run(
        "scripts/jobs/build_corpus.py",
        "--root",
        str(_ROOT),
        "--out",
        str(corpus),
        env={"PYTHONHASHSEED": "0"},
    )
    _run(
        "scripts/jobs/link_corpus.py",
        "--corpus",
        str(corpus),
        env={"PYTHONHASHSEED": "0"},
    )
    assert json.loads(corpus.read_text(encoding="utf-8"))["nodes"], "empty corpus"
    return root


# --- the cases ------------------------------------------------------------------


def test_build_llms_txt_is_a_fixed_point(rendered_root, tmp_path):
    """@covers scripts/jobs/build_llms_txt.py"""
    out = tmp_path / "llms"
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/build_llms_txt.py",
            "--root",
            str(rendered_root),
            "--out-dir",
            str(out),
        ),
    )


def test_export_showcase_static_is_a_fixed_point(rendered_root, tmp_path):
    """@covers scripts/jobs/export_showcase_static.py"""
    out = tmp_path / "static"
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/export_showcase_static.py",
            "--root",
            str(rendered_root),
            "--out-dir",
            str(out),
        ),
    )


def test_restamp_docs_is_a_fixed_point(tmp_path):
    """@covers scripts/jobs/restamp_docs.py

    Over a copy of this repo's real documents, with no git, so the walk sees all
    of them and the first run has stamps to move. A stamp is never moved
    backwards and today is pinned, so the second run finds nothing to do.
    """
    out = tmp_path / "docs"
    shutil.copytree(str(_ROOT / "docs"), str(out), symlinks=True)
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/restamp_docs.py",
            "--root",
            str(out),
            "--today",
            "2999-01-01",
            "--quiet",
        ),
    )
    stamped = [
        p for p in out.rglob("*.md") if "updated: 2999-01-01" in p.read_text("utf-8")
    ]
    assert stamped, "the first run restamped nothing -- the case proves nothing"


def test_stamp_docs_is_a_fixed_point(tmp_path):
    """@covers scripts/jobs/stamp_docs.py

    Over a copy of this repo's real documents, with no git. The copy's stamp lines
    are removed first, so the first run has stamps to write whether or not the
    repo's own documents carry them yet; the second run must find none.
    """
    out = tmp_path / "project"
    shutil.copytree(str(_ROOT / "docs"), str(out / "docs"), symlinks=True)
    line = "schema: keel-doc/1\n"
    for page in (out / "docs").rglob("*.md"):
        if page.is_symlink():
            continue
        text = page.read_text(encoding="utf-8")
        page.write_text(text.replace("---\n" + line, "---\n", 1), encoding="utf-8")
    _assert_second_run_changes_nothing(
        out, lambda: _run("scripts/jobs/stamp_docs.py", "--root", str(out), "--quiet")
    )
    stamped = [p for p in (out / "docs").rglob("*.md") if line in p.read_text("utf-8")]
    assert stamped, "the first run stamped nothing -- the case proves nothing"


def test_apply_refactor_leaves_the_tree_alone_on_a_second_apply(
    tmp_path, monkeypatch, capsys
):
    """@covers scripts/apply_refactor.py

    The doer applies a proposal by unique search/replace, so the anchor is gone
    once the edit lands. A second identical apply must therefore REFUSE — before
    writing — rather than find some other occurrence and edit it. Re-running is
    safe here because the refusal is loud, not because the edit is repeatable.
    The scratch root is a git work tree tracking mod.py, under the hermetic git
    config, because the doer edits only a file git tracks.
    """
    import apply_refactor

    sys.path.insert(0, str(_ROOT / "tests"))
    import hermetic_git

    work = tmp_path / "git-home"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    root = tmp_path / "repo"
    root.mkdir()

    # The edit policy the doer refuses to plan without: keel's own `agents`
    # block. config/project.json is protected; mod.py is not.
    keel = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    policy = root / "config" / "project.json"
    policy.parent.mkdir()
    policy.write_text(
        json.dumps(
            {
                "agents": keel["agents"],
                "refactor": {"journal_path": ".evidence/refactor-journal.json"},
            }
        ),
        encoding="utf-8",
    )
    (root / ".gitignore").write_text(".evidence/\n")
    target = root / "mod.py"
    target.write_text("x = old_name(1)\n", encoding="utf-8")
    for argv in (["init", "-q"], ["add", "--", "mod.py"]):
        subprocess.run(["git", *argv], cwd=str(root), check=True, env=os.environ)
    spec = {
        "practice": "t",
        "edits": [{"file": "mod.py", "find": "old_name", "replace": "new_name"}],
    }

    class Crash(BaseException):
        pass

    def cut(name):
        if name == "target:0":
            raise Crash

    monkeypatch.setattr(apply_refactor, "_checkpoint", cut, raising=False)
    with pytest.raises(Crash):
        apply_refactor.apply_and_gate(spec, str(root), gate="none")
    monkeypatch.setattr(apply_refactor, "_checkpoint", lambda name: None)
    first = apply_refactor.apply_and_gate(spec, str(root), gate="none")
    assert first["recovered"] == ["mod.py"]
    assert first["applied"], first
    after_first = target.read_bytes()
    # A spec that changes nothing is refused, through the CLI's exit and report.
    same = tmp_path / "same.json"
    same.write_text(
        json.dumps(
            {"edits": [{"file": "mod.py", "content": after_first.decode("utf-8")}]}
        ),
        encoding="utf-8",
    )

    def tree():
        return {
            path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_mode)
            for path in root.rglob("*")
            if path.is_file() and path.relative_to(root).parts[0] != ".git"
        }

    before = tree()
    capsys.readouterr()
    argv = ["--spec", str(same), "--root", str(root), "--gate", "none", "--json"]
    assert apply_refactor.main(argv) == apply_refactor.ExitCode.USAGE
    refusal = json.loads(capsys.readouterr().out)
    assert refusal["applied"] is False and refusal["recovered"] == []
    assert "spec changes nothing" in refusal["error"]
    assert tree() == before
    assert not (root / ".evidence/refactor-journal.json").exists()

    # Refused because the anchor is gone, not for any other reason.
    with pytest.raises(apply_refactor.RefactorError, match="find text not present"):
        apply_refactor.apply_and_gate(spec, str(root), gate="none")
    assert target.read_bytes() == after_first, "the refused second apply still wrote"


@pytest.mark.parametrize(
    "seam",
    [
        "before_prepared",
        "prepared",
        "target:0",
        "target:1",
        "targets",
        "gate",
        "during_gate",
        "green",
        "committed",
    ],
)
def test_apply_refactor_kill_matrix(tmp_path, monkeypatch, seam):
    """SIGKILL at every transaction cut, then recover twice without closing stdin."""
    sys.path.insert(0, str(_ROOT / "tests"))
    import hermetic_git

    assert tmp_path.is_relative_to(Path("/dev/shm")), "kill scratch must be in memory"
    work = tmp_path / "git-home"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    env = build_child_env(root=str(_ROOT))
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    root = tmp_path / "repo"
    root.mkdir()
    (root / "config").mkdir()
    keel = json.loads((_ROOT / "config/project.json").read_bytes())
    (root / "config/project.json").write_text(
        json.dumps(
            {
                "agents": keel["agents"],
                "refactor": {"journal_path": ".evidence/refactor-journal.json"},
            }
        )
    )
    (root / ".gitignore").write_text(".evidence/\n")
    targets = [root / "a.py", root / "b.py"]
    originals = [b"a = 1\r\n", b"b = 1\n"]
    intended = [b"a = 2\r\n", b"b = 2\n"]
    for target, raw in zip(targets, originals, strict=True):
        target.write_bytes(raw)
        target.chmod(0o751)
    for argv in (["init", "-q"], ["add", "a.py", "b.py"]):
        subprocess.run(
            ["git", *argv],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            timeout=timeout,
        )
    spec = root / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "edits": [
                    {"file": target.name, "find": "= 1", "replace": "= 2"}
                    for target in targets
                ]
            }
        )
    )
    driver = """
import signal, sys
sys.path.insert(0, sys.argv[1])
import apply_refactor as ar
def checkpoint(name):
    if name == sys.argv[2]:
        print(name, flush=True)
        signal.pause()
def gate(*args):
    checkpoint('during_gate')
    return True, 'green'
ar._checkpoint = checkpoint
ar._read_only_gate = gate
ar.finish(ar.main(sys.argv[3:]))
"""
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            driver,
            str(_ROOT / "scripts"),
            seam,
            "--root",
            str(root),
            "--spec",
            str(spec),
            "--gate",
            "test",
            "--json",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as child:
        try:
            assert child.stdout is not None
            assert read_child(child.stdout, timeout, line=True).decode().strip() == seam
            child.kill()
            assert child.wait(timeout=timeout) == -signal.SIGKILL
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=timeout)
    journal = root / ".evidence/refactor-journal.json"
    expected = intended if seam == "committed" else originals
    snapshots = []
    for attempt in range(2):
        # Keeping the pipe open proves --recover needs neither a spec nor EOF.
        with subprocess.Popen(
            [
                sys.executable,
                str(_ROOT / "scripts/apply_refactor.py"),
                "--root",
                str(root),
                "--recover",
                "--json",
            ],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as recovery:
            try:
                code = recovery.wait(timeout=timeout)
                output, error = recovery.communicate(timeout=timeout)
            except BaseException:
                recovery.kill()
                recovery.wait(timeout=timeout)
                raise
        assert code == 0, error.decode()
        result = json.loads(output)
        restored = [target.name for target in targets]
        assert result["recovered"] == (
            restored
            if attempt == 0 and seam not in ("before_prepared", "committed")
            else []
        )
        assert [target.read_bytes() for target in targets] == expected
        assert all(target.stat().st_mode & 0o7777 == 0o751 for target in targets)
        assert not journal.exists()
        assert not list(root.rglob(".refactor-tmp-*"))
        snapshots.append(
            [
                (target.read_bytes(), target.stat().st_mode & 0o7777)
                for target in targets
            ]
        )
    assert snapshots[0] == snapshots[1], "second recovery changed targets"


def test_launch_records_a_fixed_point(tmp_path, monkeypatch):
    """@covers scripts/launch.py

    In process, over a scratch repository holding keel's config and .gitignore,
    with the clock, the command and the priority change injected: the run's
    seconds come from the clock, so two launches of the same command write the
    same durations bytes, one entry per key, and a second key adds one entry.
    """
    import launch

    sys.path.insert(0, str(_ROOT / "tests"))
    import hermetic_git

    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    shutil.copy(str(_ROOT / "config" / "project.json"), str(repo / "config"))
    shutil.copy(str(_ROOT / ".gitignore"), str(repo / ".gitignore"))
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(
        ["git", "init", "-q"], cwd=str(repo), env=hermetic_git.git_env(work), check=True
    )
    manifest = json.loads((repo / "config" / "project.json").read_text("utf-8"))
    for adapter in manifest["launcher"]["farm"]["adapters"].values():
        for name in adapter.get("inside_env", []):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(str(repo))
    out = repo / os.path.dirname(manifest["launcher"]["durations_file"])

    def run():
        ticks = iter([100.0, 107.5])
        rc = launch.main(
            ["--root", str(repo), "--", "make", "lint"],
            runner=lambda argv, cwd, env: types.SimpleNamespace(returncode=0),
            clock=lambda: next(ticks),
            nicer=lambda n: None,
        )
        assert int(rc) == 0, rc

    _assert_second_run_changes_nothing(out, run)
    records = json.loads(
        (repo / manifest["launcher"]["durations_file"]).read_text("utf-8")
    )
    assert records == {
        "make lint": {
            "outcome": "succeeded",
            "seconds": 8,
            "status": 0,
            "where": "shared-host",
        }
    }, records


# --- the same property, one level up: generation itself -------------------------


def test_the_corpus_build_is_a_fixed_point(rendered_root, tmp_path):
    """Not a `rerun_proof:` target — `make check-corpus` owns build_corpus and
    link_corpus. This asserts the two things that check cannot, because its two
    builds run in ONE process against ONE path:

    - the output does not depend on WHERE it lands (a different `--out`), and
    - it does not depend on the process, specifically on string-hash order.
      `PYTHONHASHSEED` is pinned nowhere in this repo, so set iteration order
      genuinely differs run to run; this fixes two different seeds and requires
      the bytes to match anyway, which a same-process double build cannot see.
    """
    elsewhere = tmp_path / "somewhere" / "corpus.json"
    _run(
        "scripts/jobs/build_corpus.py",
        "--root",
        str(_ROOT),
        "--out",
        str(elsewhere),
        env={"PYTHONHASHSEED": "12345"},
    )
    _run(
        "scripts/jobs/link_corpus.py",
        "--corpus",
        str(elsewhere),
        env={"PYTHONHASHSEED": "12345"},
    )
    assert (
        elsewhere.read_bytes() == (rendered_root / "wiki" / "corpus.json").read_bytes()
    )
