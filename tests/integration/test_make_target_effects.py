"""
title: Integration — every [local] make target leaves the tree as it found it
kind: tests
layer: n/a
summary: Runs every make target labelled [local] in a clone and fails one that errors, changes the tree or writes to its home directory. The label is a claim, and only running the target can test it. This is the runtime half of check_W.

In a generated project it runs only the targets that differ from what keel shipped
(config/shipped-targets.json), and the few whose effect a config file decides.

Each target is a case of its own with its own clone, so parallel workers and machines
share them; a project's few are one case. Each gets its own empty HOME outside the tree, so the verdict cannot depend on
the dotfiles of whoever runs it. `make_targets.effect_proof_kept_dirs` names the XDG
directories that are kept, so tool caches survive between targets. Writes under those
are not seen.

`make_targets.effect_proof_timeouts` sets a target's time limit.
`make_targets.effect_proof_skip` names a target that cannot run unattended, with a
reason. A sweep that ran nothing fails. The HOME snapshot records a FIFO or socket by
type without opening it, so neither can hang the sweep.

A file git does not know yet is in the clone too. A warning names it, and a target
that writes it fails.
"""

import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import pytest

import hermetic_git

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs
import config_loader
import record_shipped_targets as shipped
import run_make_target as rmt

# The module make's environment is built by, so the cross-check and every patch
# reach that build.
child_env = rmt.child_env

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("make") is None, reason="make not installed"),
]

_BOUND_KEY = ("make_targets", "effect_proof_timeout_seconds")
_BOUNDS_KEY = ("make_targets", "effect_proof_timeouts")
_LOCAL = ("local",)


def _policy(root):
    with open(
        os.path.join(str(root), "config", "project.json"), encoding="utf-8"
    ) as fh:
        policy, errs = cs.make_targets_policy(json.load(fh))
    assert errs == [], errs
    return policy


def _local_targets(root):
    effects, diagnostics = cs.target_effects(str(root))
    assert diagnostics == [], diagnostics
    return sorted(t for t, (labels, _) in effects.items() if labels == _LOCAL)


def _home_snapshot(home):
    """relpath -> ('f', bytes) | ('l', link target) | ('d',) | ('o', mode
    type) for everything under *home*, byte for byte. A link is recorded, never
    followed, so a target that plants one pointing outside HOME is still seen.
    Only a regular file is opened: a FIFO, socket or device is recorded by its
    type, because opening a FIFO blocks with no timeout and a socket cannot be
    opened. An entry it cannot read raises: an unreadable file would otherwise
    compare equal to nothing."""

    def _raise(exc):
        raise exc

    snap = {}
    for dirpath, dirnames, filenames in os.walk(home, onerror=_raise):
        for name in sorted(dirnames + filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, home)
            mode = os.lstat(path).st_mode
            if stat.S_ISLNK(mode):
                snap[rel] = ("l", os.readlink(path))
            elif stat.S_ISDIR(mode):
                snap[rel] = ("d",)
            elif stat.S_ISREG(mode):
                with open(path, "rb") as fh:
                    snap[rel] = ("f", fh.read())
            else:
                snap[rel] = ("o", stat.S_IFMT(mode))
    return snap


def _home_changes(before, after):
    return sorted(
        rel for rel in set(before) | set(after) if before.get(rel) != after.get(rel)
    )


def _kept_dirs(kept):
    """The value each kept variable takes beside the sandbox HOME.

    -> {name: (value or None, source)}: the caller's own value when it is a
    non-empty absolute path, else HOME/<path> under the caller's HOME, else
    None (the variable is unset, and a tool falls back to the sandbox HOME)."""
    caller_home = os.environ.get("HOME", "")
    out = {}
    for name in sorted(kept):
        own = os.environ.get(name, "")
        if own and os.path.isabs(own):
            out[name] = (own, "caller")
        elif caller_home and os.path.isabs(caller_home):
            out[name] = (os.path.join(caller_home, *kept[name].split("/")), "derived")
        else:
            out[name] = (None, "unset")
    return out


def _child_carries(home, kept):
    """Raise unless scripts/child_env.py hands make the sandbox HOME and each
    kept value: the sandbox is evidence only if the child runs under it."""
    if "HOME" not in child_env.load_policy().names:
        raise AssertionError(
            "config/project.json child_env.names lacks HOME, so make would run "
            "without the sandbox HOME the effect proof sets"
        )
    env = child_env.build_child_env()
    if env.get("HOME") != home:
        raise AssertionError("the child's HOME is not the sandbox HOME %s" % home)
    for name, (value, _source) in sorted(kept.items()):
        if env.get(name) != value:
            raise AssertionError(
                "make_targets.effect_proof_kept_dirs keeps %s, but the child "
                "receives %r for it, not %r -- name it in child_env"
                % (name, env.get(name), value)
            )


def _as_shipped(root):
    """(the targets of *root* the sweep need not run, {target: why it runs or
    None}). keel ran each on every version, and what decides its effect is as
    keel shipped it. Empty in the template, and in a project with no record it
    can use."""
    makefiles = cs.walk_makefiles(str(root), pytest.fail)
    structure = config_loader.read(str(root))["structure"]
    reasons = shipped.changed_targets(
        str(root),
        [text for _, text in makefiles],
        structure.get("project_checks"),
        child_env.build_child_env(),
    )
    settled = {name for name, why in reasons.items() if why is None}
    return settled - shipped.ALWAYS, reasons


def _plain_python(py, base):
    """*py*, or a path to it under *base* when it holds a space or another character
    the gate runner refuses in `PY`: a link to its environment, so a venv's own
    packages still load."""
    if shlex.quote(py) == py:
        return py
    link = os.path.join(base, "python-env")
    if not os.path.islink(link):
        os.symlink(os.path.dirname(os.path.dirname(py)), link)
    return os.path.join(link, "bin", os.path.basename(py))


def _stamps(root, paths):
    """{path: what changes when a file is written, the same bytes included}, or
    None for a path that is gone."""
    found = {}
    for rel in paths:
        path = os.path.join(root, rel)
        st = os.lstat(path) if os.path.lexists(path) else None
        found[rel] = st and (st.st_ino, st.st_ctime_ns)
    return found


def _sweep(root, py, sandbox_base, settled=frozenset(), carried=()):
    """Run every [local] target not skipped and not in *settled* through the gate
    runner, each under a fresh empty HOME made in *sandbox_base*.

    -> (ran, failures, skipped). A failure is red, refused, changed the tree,
    changed its HOME or wrote a *carried* file, one untracked in the source: the
    target may have left it there, and then writes the same bytes again, which git
    does not show. A target that compares first and writes nothing is not seen. Each carries what a reader needs to act on it."""
    root, sandbox_base = (
        os.path.realpath(str(root)),
        os.path.realpath(str(sandbox_base)),
    )
    if os.path.commonpath([root, sandbox_base]) == root:
        raise AssertionError(
            "the sandbox base %s lies inside the swept tree %s" % (sandbox_base, root)
        )
    if not os.path.isdir(sandbox_base):
        os.makedirs(sandbox_base)
    py = _plain_python(py, sandbox_base)
    policy = _policy(root)
    bounds = config_loader.resolve(
        config_loader.read(root),
        config_loader.rows(_BOUND_KEY, _BOUNDS_KEY),
        config_loader.CONFIG_FILE,
    )
    skip = policy["effect_proof_skip"]
    kept = _kept_dirs(policy["effect_proof_kept_dirs"])
    # stdout, not a logger: shown under -s and on a failure, beside the skips.
    sys.stdout.write(
        "effect proof runs each target under a fresh empty HOME; kept: %s\n"
        % ", ".join(
            "%s (%s)" % (name, source) for name, (_, source) in sorted(kept.items())
        )
    )
    ran, failures, skipped = [], [], []
    for target in _local_targets(root):
        if target in skip:
            skipped.append((target, skip[target]))
            continue
        if target in settled:
            continue
        home = tempfile.mkdtemp(prefix="home-", dir=sandbox_base)
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("HOME", home)
            for name, (value, _source) in kept.items():
                if value is None:
                    mp.delenv(name, raising=False)
                else:
                    mp.setenv(name, value)
            _child_carries(home, kept)
            before = _home_snapshot(home)
            stamps = _stamps(root, carried)
            res = rmt.run_target(
                target,
                cwd=root,
                timeout=bounds[_BOUNDS_KEY].get(target, bounds[_BOUND_KEY]),
                extra=["PY=" + py],
            )
            home_changed = _home_changes(before, _home_snapshot(home))
            after = _stamps(root, carried)
            rewrote = sorted(rel for rel in stamps if stamps[rel] != after[rel])
        ran.append(target)
        if not res["ok"] or home_changed or rewrote:
            failures.append(
                {
                    "target": target,
                    "returncode": res["returncode"],
                    "refused": res["refused"],
                    "changed": res["changed"],
                    "home_changed": home_changed,
                    "rewrote": rewrote,
                    "output": str(res["output"])[-1500:],
                }
            )
    return ran, failures, skipped


def _in_git(root):
    probe = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return probe.returncode == 0 and probe.stdout.strip() == "true"


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """This case's own copy of the tree, so no target's verdict rests on what
    another one left in it, whichever worker or machine ran that one."""
    if shutil.which("git") is None or not _in_git(_ROOT):
        pytest.skip("cannot prove a read-only run without git")
    repo = tmp_path / "repo"
    hermetic_git.clone_including_worktree(_ROOT, repo, tmp_path)
    return repo


def _cases(root: Path) -> list[str | None]:
    """One case for each [local] target not skipped, by name, so that workers and
    machines share them. None, a project's one case, is every target its record does
    not settle: a few short ones, and reading which would slow each collection."""
    if os.path.exists(os.path.join(str(root), shipped.RECORD)):
        return [None]
    skip = _policy(root)["effect_proof_skip"]
    return [target for target in _local_targets(root) if target not in skip]


def _others(root: Path, target: str | None, settled: set[str]) -> set[str]:
    """What the case of *target* leaves out of the sweep of *root*."""
    if target is None:
        return settled
    return set(_local_targets(root)) - {target}


@pytest.mark.parametrize("target", _cases(_ROOT), ids=lambda t: t or "changed-targets")
def test_every_local_target_leaves_the_tree_as_it_found_it(
    clone: Path, tmp_path: Path, target: str | None
) -> None:
    settled, reasons = _as_shipped(clone)
    carried = [f for f in hermetic_git.untracked_files(_ROOT) if f[-1] != "/"]
    ran, failures, _skipped = _sweep(
        clone,
        sys.executable,
        tmp_path / "homes",
        _others(clone, target, settled),
        carried,
    )
    if carried:
        warnings.warn(
            "the effect proof judged %d file(s) git does not know as part of the "
            "tree; delete one a target left behind: %s"
            % (len(carried), ", ".join(map(repr, carried[:10]))),
            stacklevel=1,
        )
    # stdout, not a logger: pytest shows it under -s and on a failure, which is
    # where a reader needs to see what the proof did not cover.
    for name in ran:
        why = reasons[name] or "a config file decides what it writes or runs"
        sys.stdout.write("effect proof ran `make %s`: %s\n" % (name, why))
    left = settled & set(_local_targets(clone))
    if left:
        sys.stdout.write(
            "effect proof left out %d target(s) that are as keel shipped them; remove "
            "%s to run every one\n" % (len(left), shipped.RECORD)
        )
    assert ran, "the sweep ran no target -- a pass over nothing proves nothing"
    assert target is None or ran == [target]
    assert failures == [], json.dumps(failures, indent=2)


def test_every_local_target_is_a_case_or_a_named_skip() -> None:
    """Read from the sweep's own parameters, so a list that lost a target, or an
    empty one, which pytest would report as a skip, is red."""
    (mark,) = [
        mark
        for mark in test_every_local_target_leaves_the_tree_as_it_found_it.pytestmark
        if mark.name == "parametrize"
    ]
    cases, skip = mark.args[1], _policy(_ROOT)["effect_proof_skip"]
    for target, reason in sorted(skip.items()):
        sys.stdout.write("effect proof skips `make %s`: %s\n" % (target, reason))
    if cases == [None]:
        assert os.path.exists(os.path.join(str(_ROOT), shipped.RECORD))
        return
    assert cases
    assert sorted(cases) == sorted(set(_local_targets(_ROOT)) - set(skip))


def test_every_skip_names_a_local_target():
    """A skip outlives its reason silently: the target is renamed, relabelled or
    removed and the entry keeps a [local] claim out of the proof for nothing."""
    skip = _policy(_ROOT)["effect_proof_skip"]
    stale = sorted(set(skip) - set(_local_targets(_ROOT)))
    assert stale == [], "effect_proof_skip names no [local] target: %s" % stale
