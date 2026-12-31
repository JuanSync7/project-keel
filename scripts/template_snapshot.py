"""
title: template_snapshot — the template's working tree, committed in a scratch clone
kind: script
layer: n/a
summary: Copies the template checkout as it stands, uncommitted edits included, into a scratch clone and commits it there, so `make canary` and `make audit-project` can generate from it without touching the checkout.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/unit/scripts/test_template_snapshot.py

copier's own handling of a dirty local template runs a plain `git status` in the
checkout, which rewrites its index; this reads it with `--no-optional-locks`. A
path in *skip* is never copied or judged: the canary passes its scratch root,
which would otherwise be copied into itself.

A change git lists is copied, deleted, named in not_checked or refused. It is
deleted only when it is truly absent: `lstat` raised FileNotFoundError or
NotADirectoryError, or a file or a link stands where one of its folders was.
Refused, as a SnapshotError naming the path: any other `lstat` error, on a listed
path or on a tracked one that carries no flag, because git reports no change
under a folder it cannot search; a folder git's untracked listing warns it could
not open; a pipe, socket or device at such a path, which is never opened; and a
copy that fails, a file that goes away between the check and the copy included.
Named in not_checked: an untracked symlink; an untracked nested repository; a
folder at a listed path when git lists nothing in it (the snapshot holds nothing
there); every submodule, changed or not, because the listing of changes ignores
submodules; and a flagged path and what is listed below it, as follows.

git reports no change in the working tree of a path marked assume-unchanged or
skip-worktree, which includes what a sparse checkout leaves out. Each is compared
with the clone instead and never copied. It is named when its kind, link target,
executable bit or bytes differ, or cannot be read, so a sparse checkout gets one
row per path it leaves out. A listed path below a flagged one, where a folder
replaced the flagged file, is named and not copied.

Two things are left out and not named. git does not list an untracked pipe,
socket or device. With core.ignorecase set, it does not list the new name of a
rename that changes only letter case, so the snapshot does not hold that name.

`scratch_env` gives every child a git config of its own and pins the dates to one
day, so two snapshots of one tree on one day commit the same sha. Keel-only.

A child past `audit.child_timeout_seconds` or `agents.tool_max_output_bytes` is
ended, and it raises SnapshotError like a failed one. The `git status` that lists
the modified paths is not under those limits.

Scratch outputs and copied destinations are confined to their scratch and snapshot roots before writes; a copied destination is the entry itself and not what a link there reaches, so a path HEAD tracks as a link that the working tree holds as a file replaces the link and leaves the link's old target alone. Checks judge paths at call time; a link swapped before the write is not caught.
A directory replaced by a file or tracked symlink is removed in the scratch
clone before copying, so the snapshot keeps the working tree's entry shape.
A tracked child under any absent, file or symlink ancestor is deleted at every
depth, whether staged or unstaged. Every destination is
rechecked before mutation; a symlinked parent, inside or outside, is refused.
"""

from __future__ import annotations

import calendar
import filecmp
import os
import shutil
import stat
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
_NESTED_REASON = "an untracked nested git repository: not copied"
_BELOW_FLAGGED_REASON = (
    "below a path marked assume-unchanged or skip-worktree, which stays as the "
    "snapshot holds it: not copied"
)
_EMPTIED_REASON = (
    "a folder stands at a listed path and git lists nothing in it (empty, ignored "
    "or a nested repository): the snapshot holds nothing at that path"
)
_FLAGGED_REASON = (
    "marked assume-unchanged or skip-worktree, so it is not copied: the working "
    "tree does not hold what the snapshot holds, or the two cannot be compared"
)
_SUBMODULE_REASON = (
    "a submodule, which is not read: a change to the commit it records, or inside "
    "it, is not in the snapshot"
)
# The mode git's index gives a submodule entry.
_GITLINK = "160000"
# How git, under the C locale, warns of a folder a listing did not enter. It
# exits 0 and has no other form for this.
_UNOPENED = "warning: could not open directory '"


class SnapshotError(Exception):
    """A child of the snapshot failed, git would not list the checkout, or a
    path there cannot be included."""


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


def _refused(rel, why):
    return SnapshotError(
        "%s: the snapshot cannot include it (%s); make it a readable file, link "
        "or folder, or restore it, then rerun"
        % (config_loader.shown(rel, bare=True), why)
    )


def _child(argv, cwd, extra, what, errors="replace", skip=None):
    """The stdout of *argv*, SnapshotError when it fails. With *skip* given, also
    when git warns of a folder outside it that it could not open."""
    proc = run_child(argv, cwd, extra, what, errors)
    if proc.returncode != 0:
        lines = [ln for ln in (proc.stderr or proc.stdout).splitlines() if ln.strip()]
        raise SnapshotError(
            "%s failed (exit %d): %s"
            % (
                what,
                proc.returncode,
                " | ".join(config_loader.shown(ln, bare=True) for ln in lines[-_TAIL:])
                if lines
                else "no output",
            )
        )
    # Cut at each warning, not at each line: a folder name may hold a newline.
    warned = ("\n" + proc.stderr).split("\n" + _UNOPENED)[1:]
    for rest in warned if skip is not None else ():
        # git's reason holds no quote, a folder name may.
        folder = rest.rsplit("': ", 1)[0].rstrip("/")
        if not _skipped(folder, skip):
            raise _refused(folder, "git could not open this folder")
    return proc.stdout


def _argv(root, *args):
    """A git call at *root* read the judge's way: no index write-back and no
    command the git config there names."""
    try:
        return review_docs.git_argv(root, *args)
    except review_docs.GitConfigError as exc:
        raise SnapshotError(
            "cannot list the template's filter drivers: %s"
            % config_loader.shown(str(exc), bare=True)
        ) from exc


def _untracked(template, skip):
    """The checkout's untracked, not-ignored entries: files, links, and a nested
    repository as its folder with a trailing slash."""
    out = _child(
        _argv(template, "ls-files", "--others", "--exclude-standard", "-z"),
        template,
        # The warning is matched in git's untranslated words.
        {"LC_ALL": "C"},
        "listing the template's untracked files",
        # A file name must round-trip to the file system.
        "surrogateescape",
        skip,
    )
    return {p for p in out.split("\0") if p}


def _index(root):
    """(tag, mode, path) of each entry in the index of *root*. The tag is lower
    case for assume-unchanged, and `S` or `s` for skip-worktree."""
    out = _child(
        _argv(root, "ls-files", "-v", "-s", "-z"),
        root,
        None,
        "listing the tracked files",
        "surrogateescape",
    )
    records = (record.partition("\t") for record in out.split("\0") if record)
    return [(*meta.split(" ")[:2], path) for meta, _, path in records]


def _head_gitlinks(snap):
    """The submodule entries of HEAD, read from the fresh clone *snap*: git
    makes an empty folder there for each, and for nothing else."""

    def stop(exc):
        raise _refused(os.path.relpath(exc.filename, snap), exc.strerror)

    found = set()
    for folder, names, files in os.walk(snap, onerror=stop):
        if folder == snap:
            names[:] = [name for name in names if name != ".git"]
        elif not names and not files:
            found.add(os.path.relpath(folder, snap).replace(os.sep, "/"))
    return found


def _state(root, rel, folders=None):
    """The lstat result of *rel* under *root*, or None when it is truly absent: no
    such entry, or no folder where one of its ancestors was. SnapshotError when
    that cannot be told, and for a pipe, socket or device. *folders* holds the
    ancestors already seen to be folders, for calls that share them."""
    parts = rel.split("/")
    path = root
    for depth, part in enumerate(parts, 1):
        path = os.path.join(path, part)
        if folders is not None and depth < len(parts) and path in folders:
            continue
        try:
            found = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):  # noqa: DROP001 -- absent is the answer; every other error refuses below
            return None
        except OSError as exc:
            raise _refused(rel, exc.strerror) from exc
        if depth < len(parts):
            if not stat.S_ISDIR(found.st_mode):
                return None
            if folders is not None:
                folders.add(path)
    kinds = (stat.S_ISREG, stat.S_ISDIR, stat.S_ISLNK)
    if not any(is_kind(found.st_mode) for is_kind in kinds):
        raise _refused(rel, "it is a pipe, socket or device")
    return found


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


def _below(rel, paths):
    """Whether a folder above *rel* is one of *paths*."""
    parts = rel.rstrip("/").split("/")
    return any("/".join(parts[:depth]) in paths for depth in range(1, len(parts)))


def _differs(template, snap, rel):
    """Whether the working tree's entry at *rel* is not the one *snap* holds:
    kind, link target, executable bit or bytes. True also when either cannot be
    read."""
    src, dst = os.path.join(template, rel), os.path.join(snap, rel)
    try:
        there, held = _state(template, rel), _state(snap, rel)
        if there is None or held is None:
            return there is not held
        if stat.S_IFMT(there.st_mode) != stat.S_IFMT(held.st_mode):
            return True
        if stat.S_ISLNK(there.st_mode):
            return os.readlink(src) != os.readlink(dst)
        if (there.st_mode ^ held.st_mode) & stat.S_IXUSR:
            return True
        return not filecmp.cmp(src, dst, shallow=False)
    except (OSError, SnapshotError):  # noqa: DROP001 -- the caller names the path
        return True


def _copy(template, snap, rel, untracked, listed):
    """Make *snap* hold the changed *rel* as the working tree does: copy it, or
    delete it. Returns why it was left out, or None."""
    if rel.endswith("/"):
        return _NESTED_REASON
    src = os.path.join(template, rel)
    entry = _state(template, rel)
    if rel in untracked and entry and stat.S_ISLNK(entry.st_mode):
        return _SYMLINK_REASON
    # A replaced ancestor deletes every tracked descendant. Once copied,
    # the replacement in the snapshot also has no child entry to remove.
    if entry is None and _deleted_parent(snap, rel):
        return None
    try:
        if git_tree.through_symlink(snap, [os.path.dirname(rel)]):
            raise PathEscape("snapshot destination has a symlinked parent: %s" % rel)
        dst = confined_entry(snap, rel)
    except PathEscape as exc:
        raise SnapshotError(str(exc)) from exc
    folder = entry is not None and stat.S_ISDIR(entry.st_mode)
    try:
        if os.path.islink(dst) or (os.path.lexists(dst) and not os.path.isdir(dst)):
            os.remove(dst)
        elif os.path.isdir(dst) and entry is not None and not folder:
            # copy2 treats a directory destination as a container; the
            # snapshot must instead keep the replacement entry's shape.
            shutil.rmtree(dst)
        if entry is not None and not folder:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if stat.S_ISLNK(entry.st_mode):
                os.symlink(os.readlink(src), dst)
            else:
                shutil.copy2(src, dst)
    except OSError as exc:
        raise _refused(rel, exc.strerror or str(exc)) from exc
    if folder and not any(path.startswith(rel + "/") for path in listed):
        return _EMPTIED_REASON
    return None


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
    untracked = _untracked(template, skip)
    index = _index(template)
    # Both sides of a staged submodule change; the clone is HEAD's until the
    # copies below.
    gitlinks = {rel for _, mode, rel in index if mode == _GITLINK}
    gitlinks |= _head_gitlinks(snap)
    # git reports no change to a flagged path, so it is compared, never copied.
    flagged = {
        rel
        for tag, mode, rel in index
        if mode != _GITLINK and (tag.islower() or tag == "S")
    }
    listed = sorted(
        rel for rel in (dirty | untracked) - flagged if not _skipped(rel, skip)
    )
    below = {rel for rel in listed if _below(rel, flagged)}
    changed = [rel for rel in listed if rel not in below]
    copied = set(changed)
    # Every refusal that `lstat` can give comes before the clone is altered.
    folders = set()
    for _, _, rel in index:
        if rel not in flagged and not _skipped(rel, skip):
            _state(template, rel, folders)
    try:
        for rel in changed:
            # Below an entry that a folder replaces, the clone has the folder
            # only once that entry is dealt with; _copy checks there.
            if rel.endswith("/") or _below(rel, copied):
                continue
            entry = _state(template, rel)
            if rel in untracked and entry and stat.S_ISLNK(entry.st_mode):
                continue
            if entry is None and _deleted_parent(snap, rel):
                continue
            # The entry the copy replaces, not what a link there reaches: a
            # path HEAD tracks as a link and the working tree holds as a file
            # must replace the link, never overwrite the link's target.
            confined_entry(snap, rel)
    except PathEscape as exc:
        raise SnapshotError(str(exc)) from exc
    # Sorted, so a replaced folder is dealt with before what was under it.
    for rel in sorted(copied | below | gitlinks | flagged):
        if _skipped(rel, skip):
            continue
        reason = _BELOW_FLAGGED_REASON if rel in below else None
        if rel in copied:
            reason = _copy(template, snap, rel, untracked, changed)
        if rel in flagged:
            reason = _FLAGGED_REASON if _differs(template, snap, rel) else None
        elif rel in gitlinks:
            # One whose replacement by a file or a link git lists is copied above.
            entry = _state(template, rel) if rel in dirty else None
            if rel not in dirty or (entry and stat.S_ISDIR(entry.st_mode)):
                reason = _SUBMODULE_REASON
        if reason:
            not_checked.append({"item": rel.rstrip("/"), "reason": reason})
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
