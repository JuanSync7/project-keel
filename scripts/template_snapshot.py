"""
title: template_snapshot — the template's working tree, committed in a scratch clone
kind: script
layer: n/a
summary: The one way a keel doer renders from the checkout as it stands, uncommitted edits and untracked files included, without copier's own handling of a dirty local template, which runs a plain `git status` in the checkout and rewrites its index. `snapshot_working_tree(template, scratch, extra)` clones *template* into `<scratch>/template` (`git clone --no-hardlinks`), copies each modified and untracked path over the clone, and commits them there with `git add -A` and one commit; it returns the clone's path and a not-checked list naming what it left out: an untracked symlink (a local convenience, such as the link keel's own root carries to a sibling tree) and nothing else. A path under *skip*, root-relative, is never copied: the canary passes its scratch root, which a snapshot that copied it would copy into itself. The template is only read: the clone, scripts/jobs/review_docs.py `modified_paths` (`git --no-optional-locks status`) and `ls-files`. `scratch_env(scratch, today)` is what every child of such a run gets on top of the allowlist: a git config of its own (no user or system config, no hooks, no excludes file, no fsmonitor, no background gc), commit dates and SOURCE_DATE_EPOCH pinned to *today* at midnight UTC, so two snapshots of one tree on one day commit the same sha, and copier's settings, cache and temporary files inside *scratch*. Every child runs with the allowlisted environment plus that through scripts/resource_limits.py `run_bounded` (`run_child`), ended past config/project.json `audit.child_timeout_seconds` or `agents.tool_max_output_bytes`; the `git status` of `modified_paths` is not under those limits. A child that fails or passes a limit raises SnapshotError naming the step and the tail of its output; nothing here ends the process. Imported by scripts/audit_project.py and scripts/canary.py; keel-only, excluded from generated projects with both.
Scratch outputs and copied destinations are confined to their scratch and snapshot roots before writes; a copied destination is the entry itself and not what a link there reaches, so a path HEAD tracks as a link that the working tree holds as a file replaces the link and leaves the link's old target alone. Checks judge paths at call time; a link swapped before the write is not caught.
A directory replaced by a file or tracked symlink is removed in the scratch
clone before copying, so the snapshot keeps the working tree's entry shape.
A tracked child under any absent, file or symlink ancestor is deleted at every
depth, whether staged or unstaged. Every destination is
rechecked before mutation; a symlinked parent, inside or outside, is refused.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/unit/scripts/test_template_snapshot.py
"""

from __future__ import annotations

import calendar
import os
import shutil
import sys

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_SCRIPTS)
for _dir in (_ROOT, _SCRIPTS, os.path.join(_SCRIPTS, "jobs")):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)

import child_env  # noqa: E402
import config_loader  # noqa: E402
import git_tree  # noqa: E402
import review_docs  # noqa: E402
from git_tree import PathEscape, confined_entry, confined_path  # noqa: E402

# The process supervisor imports scripts.child_env, a second module object
# beside the bare `child_env` above, so its ChildEnvError is a second class.
from scripts import child_env as spawn_env  # noqa: E402
from scripts import resource_limits  # noqa: E402

__all__ = [
    "GITCONFIG",
    "SnapshotError",
    "run_child",
    "scratch_env",
    "snapshot_working_tree",
]

_TIMEOUT = ("audit", "child_timeout_seconds")
_OUTPUT = ("agents", "tool_max_output_bytes")

# The git every child in a scratch tree runs under: no user or system config
# of the machine, no hook (a commit in a copy must run nothing of the
# project's or the user's), no excludes file, no fsmonitor, no background gc.
GITCONFIG = (
    "[user]\n\tname = keel audit\n\temail = keel-audit@example.invalid\n"
    "[init]\n\tdefaultBranch = main\n"
    "[commit]\n\tgpgsign = false\n"
    "[tag]\n\tgpgSign = false\n"
    "[core]\n\thooksPath = %s\n\texcludesFile = %s\n\tfsmonitor = false\n"
    "[gc]\n\tauto = 0\n"
) % (os.devnull, os.devnull)

# The lines of a failed child's output a SnapshotError carries.
_TAIL = 8

_SYMLINK_REASON = (
    "an untracked symlink in the template checkout: not in the snapshot the "
    "update renders from (`git add` it to include it)"
)


class SnapshotError(Exception):
    """A child of the snapshot failed, or git would not list the checkout."""


def scratch_env(scratch, today):
    """The variables every child of a run under *scratch* gets on top of the
    allowlist (`extra=` of `child_env.build_child_env`), writing the git config
    and copier settings they name and creating `<scratch>/tmp`."""
    try:
        gitconfig, settings, tmp = [
            confined_path(scratch, name)
            for name in ("gitconfig", "copier-settings.yml", "tmp")
        ]
    except PathEscape as exc:
        raise SnapshotError(str(exc)) from exc
    os.mkdir(tmp)
    with open(gitconfig, "w", encoding="utf-8") as fh:
        fh.write(GITCONFIG)
    with open(settings, "w", encoding="utf-8") as fh:
        fh.write("{}\n")
    epoch = calendar.timegm(today.timetuple())
    date = "@%d +0000" % epoch
    return {
        "GIT_CONFIG_GLOBAL": gitconfig,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
        "SOURCE_DATE_EPOCH": str(epoch),
        "COPIER_SETTINGS_PATH": settings,
        "XDG_CACHE_HOME": os.path.join(scratch, "cache"),
        "TMPDIR": tmp,
        "TMP": tmp,
        "TEMP": tmp,
    }


def _limits():
    """(seconds, bytes) one child of a scratch run may take and write."""
    values = config_loader.resolve(
        config_loader.read(_ROOT),
        config_loader.rows(_TIMEOUT, _OUTPUT),
        config_loader.CONFIG_FILE,
    )
    return values[_TIMEOUT], values[_OUTPUT]


def run_child(argv, cwd, extra, what, errors="replace"):
    """The finished *argv*, run at *cwd* under the allowlist plus *extra*, its
    streams decoded as UTF-8 with *errors* and no newline translated.
    SnapshotError naming *what* when it passes a limit of _limits or its status
    is lost; its session is then ended."""
    timeout, cap = _limits()
    try:
        return resource_limits.run_bounded(
            argv,
            timeout,
            cap,
            cwd=cwd,
            timeout_source=".".join(_TIMEOUT),
            output_source=".".join(_OUTPUT),
            extra=extra,
            decode_errors=errors,
        )
    except spawn_env.ChildEnvError as exc:
        raise child_env.ChildEnvError(str(exc)) from exc
    except (
        resource_limits.ChildTimedOut,
        resource_limits.ChildOutputTooLarge,
        resource_limits.ChildReaped,
        resource_limits.ChildSignalIgnored,
    ) as exc:
        raise SnapshotError(
            "%s failed: %s; run it by hand to see where it stops" % (what, exc)
        ) from exc


def _child(argv, cwd, extra, what, errors="replace"):
    proc = run_child(argv, cwd, extra, what, errors)
    if proc.returncode != 0:
        lines = [ln for ln in (proc.stderr or proc.stdout).splitlines() if ln.strip()]
        raise SnapshotError(
            "%s failed (exit %d): %s"
            % (
                what,
                proc.returncode,
                config_loader.shown(" | ".join(lines[-_TAIL:]), bare=True)
                if lines
                else "no output",
            )
        )
    return proc.stdout


def _untracked(template):
    """The checkout's untracked, not-ignored files, read the judge's way: no
    index write-back and no command the checkout's git config names."""
    try:
        argv = review_docs.git_argv(
            template, "ls-files", "--others", "--exclude-standard", "-z"
        )
    except review_docs.GitConfigError as exc:
        raise SnapshotError(
            "cannot list the template's filter drivers: %s"
            % config_loader.shown(str(exc), bare=True)
        ) from exc
    out = _child(
        argv,
        template,
        None,
        "listing the template's untracked files",
        # A file name must round-trip to the file system.
        "surrogateescape",
    )
    return {p for p in out.split("\0") if p and not p.endswith("/")}


def _skipped(rel, skip):
    parts = rel.split("/")
    for root in skip:
        head = [p for p in root.replace(os.sep, "/").split("/") if p not in ("", ".")]
        if head and parts[: len(head)] == head:
            return True
    return False


def _deleted_parent(root, rel):
    """Whether any ancestor of *rel* is absent, a file or a symlink."""
    parent = os.path.dirname(rel)
    ancestors = []
    while parent:
        ancestors.append(parent)
        parent = os.path.dirname(parent)
    return any(
        os.path.islink(os.path.join(root, ancestor))
        or not os.path.isdir(os.path.join(root, ancestor))
        for ancestor in reversed(ancestors)
    )


def snapshot_working_tree(template, scratch, extra, skip=(), label="snapshot"):
    """(path, not_checked): a clone of *template* at `<scratch>/template` with
    its uncommitted state committed on top under the message
    `<label>: checkout state`, and what it left out. *extra* is scratch_env's
    result; a root-relative path in *skip* is never copied."""
    try:
        snap = confined_path(scratch, "template")
    except PathEscape as exc:
        raise SnapshotError(str(exc)) from exc
    not_checked = []
    _child(
        ["git", "clone", "-q", "--no-hardlinks", template, snap],
        scratch,
        extra,
        "git clone of the template checkout",
    )
    try:
        dirty = review_docs.modified_paths(template)
    except git_tree.GitFailedError as exc:
        raise SnapshotError(
            "git could not list the template checkout's changes: %s"
            % config_loader.shown(str(exc), bare=True)
        ) from exc
    if dirty is None:
        raise SnapshotError("git refused to list the template checkout's changes")
    untracked = _untracked(template)
    try:
        for rel in sorted(dirty | untracked):
            if _skipped(rel, skip):
                continue
            if rel in untracked and os.path.islink(os.path.join(template, rel)):
                continue
            if _deleted_parent(template, rel) and _deleted_parent(snap, rel):
                continue
            # The entry the copy replaces, not what a link there reaches: a
            # path HEAD tracks as a link and the working tree holds as a file
            # must replace the link, never overwrite the link's target.
            confined_entry(snap, rel)
    except PathEscape as exc:
        raise SnapshotError(str(exc)) from exc
    for rel in sorted(dirty | untracked):
        if _skipped(rel, skip):
            continue
        src = os.path.join(template, rel)
        if rel in untracked and os.path.islink(src):
            not_checked.append({"item": rel, "reason": _SYMLINK_REASON})
            continue
        deleted = _deleted_parent(template, rel)
        # A replaced ancestor deletes every tracked descendant. Once copied,
        # the replacement in the snapshot also has no child entry to remove.
        if deleted and _deleted_parent(snap, rel):
            continue
        try:
            if git_tree.through_symlink(snap, [os.path.dirname(rel)]):
                raise PathEscape(
                    "snapshot destination has a symlinked parent: %s" % rel
                )
            dst = confined_entry(snap, rel)
        except PathEscape as exc:
            raise SnapshotError(str(exc)) from exc
        if os.path.islink(dst) or (os.path.lexists(dst) and not os.path.isdir(dst)):
            os.remove(dst)
        elif os.path.isdir(dst) and (os.path.islink(src) or os.path.isfile(src)):
            # copy2 treats a directory destination as a container; the snapshot
            # must instead preserve the replacement entry's working-tree shape.
            shutil.rmtree(dst)
        if deleted:
            continue
        if os.path.islink(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.symlink(os.readlink(src), dst)
        elif os.path.isfile(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    if dirty or untracked:
        _child(["git", "add", "-A"], snap, extra, "git add in the snapshot")
        _child(
            [
                "git",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "%s: checkout state" % label,
            ],
            snap,
            extra,
            "git commit in the snapshot",
        )
    return snap, not_checked
