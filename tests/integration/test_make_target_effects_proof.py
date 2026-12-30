"""
title: Integration — the effect sweep fails each target whose label is false
kind: tests
layer: n/a
summary: Proves that the sweep of [local] make targets fails a target that writes to the tree or to its home directory, and that it refuses to run when the target would not get the empty home directory.

The gate itself, test_make_target_effects.py, ships to projects; its proof stays in
the template (ADR K-0033).
"""

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

from test_make_target_effects import _home_snapshot, _sweep, child_env  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("make") is None, reason="make not installed"),
]


def _git(root, *argv):
    r = subprocess.run(
        ("git",) + argv,
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )
    assert r.returncode == 0, r.stdout


def _fixture_repo(tmp_path, makefile, kept=None):
    """A git repo at tmp_path/repo with keel's config (no skips, *kept* as
    effect_proof_kept_dirs when given), a tracked file and *makefile*."""
    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    data = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    data["make_targets"]["effect_proof_skip"] = {}
    if kept is not None:
        data["make_targets"]["effect_proof_kept_dirs"] = kept
    (repo / "config" / "project.json").write_text(json.dumps(data), "utf-8")
    (repo / "tracked.txt").write_text("before\n", encoding="utf-8")
    (repo / "Makefile").write_text(makefile, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "fixture")
    return repo


def test_a_poisoned_local_target_fails_the_sweep(tmp_path, monkeypatch):
    """Fault injection: the sweep above is only evidence if it can go red --
    on the tree, and on the HOME a target runs under, where a link is recorded
    rather than followed (this one leads nowhere). The caller's own HOME is
    never the one written."""
    repo = _fixture_repo(
        tmp_path,
        "clean-check: ## [local] Reads only\n\t@cat tracked.txt >/dev/null\n"
        "poison: ## [local] Claims local, writes a file\n\t@echo x > poisoned.txt\n"
        "edits: ## [local] Claims local, edits a tracked file\n"
        "\t@echo after > tracked.txt\n"
        "home-writer: ## [local] Claims local, writes its HOME\n"
        '\t@echo x > "$$HOME/written.txt"\n'
        "link-planter: ## [local] Claims local, links in its HOME to nothing\n"
        '\t@ln -s does-not-exist "$$HOME/dangling"\n',
    )
    caller_home = tmp_path / "caller-home"
    (caller_home / ".config").mkdir(parents=True)
    (caller_home / "marker").write_text("mine\n", encoding="utf-8")
    (caller_home / ".config" / "marker").write_text("mine\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(caller_home))
    caller_before = _home_snapshot(str(caller_home))
    ran, failures, _ = _sweep(repo, sys.executable, tmp_path / "homes-base")
    assert ran == ["clean-check", "edits", "home-writer", "link-planter", "poison"]
    assert [(f["target"], f["changed"], f["home_changed"]) for f in failures] == [
        ("edits", ["tracked.txt"], []),
        ("home-writer", [], ["written.txt"]),
        ("link-planter", [], ["dangling"]),
        ("poison", ["poisoned.txt"], []),
    ]
    assert _home_snapshot(str(caller_home)) == caller_before


def test_a_target_that_writes_its_own_leftover_again_fails(tmp_path):
    """git sees no change when the bytes are the same; only the file's own stamp
    says it was written."""
    repo = _fixture_repo(
        tmp_path,
        "writer: ## [local] Writes a file\n\t@echo same > left.txt\n"
        "reader: ## [local] Reads it\n\t@cat left.txt\n",
    )
    (repo / "left.txt").write_text("same\n", encoding="utf-8")
    _git(repo, "add", "left.txt")
    _git(repo, "commit", "-qm", "the clone's copy of an untracked leftover")
    ran, failures, _ = _sweep(
        repo, sys.executable, tmp_path / "homes-base", carried=["left.txt"]
    )
    assert ran == ["reader", "writer"]
    assert [(f["target"], f["rewrote"]) for f in failures] == [("writer", ["left.txt"])]


def test_a_fifo_or_socket_left_in_home_fails_the_target_and_never_hangs(tmp_path):
    """The snapshot reads only regular files: opening a FIFO blocks until a
    writer comes and a socket cannot be opened at all, so either would stall or
    crash the sweep instead of failing the target that left it. The sweep runs
    in a thread so a regression is a red test, not a hung suite."""
    repo = _fixture_repo(
        tmp_path,
        "fifo-maker: ## [local] Claims local, leaves a FIFO in its HOME\n"
        '\t@mkfifo "$$HOME/pipe"\n'
        "socket-maker: ## [local] Claims local, leaves a socket in its HOME\n"
        '\t@cd "$$HOME" && $(PY) -c "import socket; '
        "socket.socket(socket.AF_UNIX).bind('sock')\"\n",
    )
    base = tmp_path / "homes-base"
    result = {}

    def run():
        try:
            result["out"] = _sweep(repo, sys.executable, base)
        except (AssertionError, OSError) as exc:  # asserted on below
            result["err"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(120)
    hung = worker.is_alive()
    if hung:
        # Free the blocked reader so the thread ends with the test.
        for fifo in base.glob("home-*/pipe"):
            os.close(os.open(str(fifo), os.O_WRONLY | os.O_NONBLOCK))
        worker.join(30)
    assert not hung, "the HOME snapshot blocked on a FIFO a target left"
    assert "err" not in result, repr(result.get("err"))
    ran, failures, _ = result["out"]
    assert ran == ["fifo-maker", "socket-maker"]
    assert [(f["target"], f["returncode"], f["home_changed"]) for f in failures] == [
        ("fifo-maker", 0, ["pipe"]),
        ("socket-maker", 0, ["sock"]),
    ]


def test_each_target_runs_under_a_fresh_empty_home(tmp_path):
    """A HOME shared between targets would let one target's leftovers decide
    the next one's verdict, so each is red unless its HOME starts empty."""
    log = tmp_path / "homes.log"
    recipe = (
        '\t@test -z "$$(ls -A "$$HOME")"\n'
        '\t@echo "$$HOME" >> %s\n'
        '\t@echo x > "$$HOME/left.txt"\n' % log
    )
    repo = _fixture_repo(
        tmp_path,
        "home-a: ## [local] Needs an empty HOME\n"
        + recipe
        + "home-b: ## [local] Needs an empty HOME\n"
        + recipe,
    )
    base = tmp_path / "homes-base"
    base.mkdir()
    ran, failures, _ = _sweep(repo, sys.executable, base)
    assert ran == ["home-a", "home-b"]
    assert [(f["target"], f["returncode"], f["home_changed"]) for f in failures] == [
        ("home-a", 0, ["left.txt"]),
        ("home-b", 0, ["left.txt"]),
    ]
    homes = log.read_text("utf-8").split()
    assert len(set(homes)) == 2, homes
    for home in homes:
        assert os.path.dirname(home) == os.path.realpath(str(base)), home


@pytest.mark.parametrize("source", ["derived", "explicit", "unset"])
def test_the_sweep_keeps_the_callers_xdg_dirs(tmp_path, monkeypatch, source):
    """A kept dir is the caller's own value, else its path under the caller's
    HOME, else unset; a target writing under it is not failed for that."""
    log = tmp_path / "xdg.log"
    repo = _fixture_repo(
        tmp_path,
        "cache-user: ## [local] Writes a tool cache under a kept dir\n"
        '\t@echo "[$${KEEL_TEST_KEPT_HOME-unset}]" > %s\n'
        '\t@if [ -n "$${KEEL_TEST_KEPT_HOME-}" ]; then mkdir -p "$$KEEL_TEST_KEPT_HOME" '
        '&& echo x > "$$KEEL_TEST_KEPT_HOME/cache.txt"; fi\n' % log,
        kept={"KEEL_TEST_KEPT_HOME": "kept/dir"},
    )
    caller_home = tmp_path / "caller-home"
    caller_home.mkdir()
    monkeypatch.setenv("HOME", str(caller_home))
    monkeypatch.delenv("KEEL_TEST_KEPT_HOME", raising=False)
    expected = {
        "derived": str(caller_home / "kept" / "dir"),
        "explicit": str(tmp_path / "explicit"),
        "unset": None,
    }[source]
    if source == "explicit":
        monkeypatch.setenv("KEEL_TEST_KEPT_HOME", expected)
    if source == "unset":
        monkeypatch.delenv("HOME")
    real = child_env.load_policy()
    monkeypatch.setattr(
        child_env,
        "load_policy",
        lambda root=None: real._replace(
            names=tuple(real.names) + ("KEEL_TEST_KEPT_HOME",)
        ),
    )
    ran, failures, _ = _sweep(repo, sys.executable, tmp_path / "homes-base")
    assert ran == ["cache-user"]
    assert failures == [], json.dumps(failures, indent=2)
    assert log.read_text("utf-8") == "[%s]\n" % (
        "unset" if expected is None else expected
    )
    if expected is not None:
        assert (Path(expected) / "cache.txt").read_text("utf-8") == "x\n"


@pytest.mark.parametrize("dropped", ["HOME", "kept"])
def test_the_sweep_refuses_a_sandbox_the_child_never_sees(
    tmp_path, monkeypatch, dropped
):
    """The cross-check fails closed: an allowlist that does not carry HOME, or
    a kept variable, to make would run every target under the caller's own
    dirs and prove nothing about them."""
    log = tmp_path / "ran.log"
    repo = _fixture_repo(
        tmp_path,
        "any: ## [local] Records that it ran\n\t@echo ran > %s\n" % log,
        kept={"KEEL_TEST_KEPT_HOME": "kept/dir"},
    )
    monkeypatch.setenv("HOME", str(tmp_path / "caller-home"))
    real = child_env.load_policy()
    names = tuple(n for n in real.names if n != "HOME")
    if dropped == "kept":
        names = tuple(real.names)
    monkeypatch.setattr(
        child_env, "load_policy", lambda root=None: real._replace(names=names)
    )
    match = "lacks HOME" if dropped == "HOME" else "keeps KEEL_TEST_KEPT_HOME"
    with pytest.raises(AssertionError, match=match):
        _sweep(repo, sys.executable, tmp_path / "homes-base")
    assert not log.exists(), "a target ran before the sandbox was checked"
