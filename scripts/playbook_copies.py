"""
title: Copy published playbook files and verify their locked bytes
kind: script
layer: n/a
summary: Syncs sharing a project root hold an exclusive advisory lock on its stable directory inode from preflight through lock publication, so an overlapping sync is refused at once and loses no entry. Where the file system has no lock for a directory (NFS), the sync says so on stderr and goes on without it. Preflight a pinned vault playbook before copying its bytes and atomically replacing a canonical lock; report every copy discrepancy without accessing a vault; inventory the copies directory so that no file or link, whatever its name or suffix, is neither recorded in the lock nor one of the folder's own files; an empty directory is not reported, because git cannot carry one.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/unit/scripts/test_playbook_copies.py

Paths are checked at call time, like confined_path; concurrent path replacement
is outside this interface's guarantee. Preflight refusals write nothing; an I/O
failure during application can leave a partial sync and is reported loudly; each
copied file and the lock are published through scripts/atomic_write.py with
exclusively created sibling temporary files, so a failed write leaves the earlier
file whole and never opens a fixed temporary name.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import check_structure
import config_loader
import playbook_lock
from atomic_write import lock_folder, write_if_changed
from exit_codes import ExitCode, finish, report

__all__ = [
    "CopyRefused",
    "CheckResult",
    "Inventory",
    "sync",
    "check",
    "inventory",
    "main",
]

_LOCK_SCHEMA = playbook_lock.LOCK_SCHEMA
_PART = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
_HEX = re.compile(r"[0-9a-f]{64}")
_HELP_WORDS = ("--help", "-h")
# The copies directory's own files besides the lock: check_B requires a README.md
# and a CLAUDE.md in a directory, and check_I an AGENTS.md beside the CLAUDE.md.
# A fixed fact of the template, not a project choice, so it is no config key.
# A CLAUDE.md that is a link is not a label file: it falls to the link branch.
_LABEL_FILES = ("README.md", "AGENTS.md", "CLAUDE.md")


class CopyRefused(ValueError):
    """A sync or input was refused, with the affected playbook, path and reason."""


@dataclass(frozen=True)
class CheckResult:
    """Every finding and the number of existing plain copies actually compared."""

    problems: tuple[str, ...]
    files_compared: int
    playbooks_compared: int

    @property
    def summary(self) -> str:
        """Describe how many files and playbooks the check compared."""
        return f"Compared {self.files_compared} files of {self.playbooks_compared} playbooks."


@dataclass(frozen=True)
class Inventory:
    """Every finding of the copies directory's inventory and the number of
    entries it inspected, so a pass over zero entries can be told from a pass."""

    problems: tuple[str, ...]
    inspected: int


@dataclass
class _Entry:
    digest: str
    files: dict[str, str | None]


def _message(playbook: object, path: object, reason: str) -> str:
    return f"Playbook {playbook!r}, path {path!r}: {reason}."


def _refuse(playbook: object, path: object, reason: str) -> NoReturn:
    raise CopyRefused(_message(playbook, path, reason))


def _relative(
    value: object, playbook: object, *, plain: bool = False, label: str = "path"
) -> str:
    reason = f"{label} must be a plain relative path inside root"
    # The one predicate the lock reader also applies, so the two cannot drift.
    if not playbook_lock.plain_relative(value):
        if isinstance(value, str) and "\x00" in value:
            _refuse(playbook, value, "expected a relative path inside root without NUL")
        _refuse(playbook, value, reason)
    assert isinstance(value, str)
    if plain and any(_PART.fullmatch(part) is None for part in value.split("/")):
        _refuse(playbook, value, reason)
    return value


def _identifier(value: object) -> str:
    name = _relative(value, "<id>", plain=True)
    if "/" in name:
        _refuse("<id>", value, "expected a single relative path part for the id")
    return name


def _hash(value: object) -> bool:
    return isinstance(value, str) and _HEX.fullmatch(value) is not None


def _boundary(root: Path, playbook: str, *, allow_link: bool = False) -> Path:
    try:
        if not allow_link and root.is_symlink():
            _refuse(playbook, str(root), "root is a symlink")
        if not root.is_dir():
            _refuse(playbook, str(root), "root is not a real directory")
    except OSError as exc:
        # strerror: an OSError's own text would carry the path a second time.
        raise CopyRefused(
            _message(playbook, str(root), f"root cannot be inspected ({exc.strerror})")
        ) from exc
    try:
        return root.resolve()
    except (OSError, RuntimeError) as exc:
        raise CopyRefused(
            _message(playbook, str(root), f"root cannot be resolved ({exc})")
        ) from exc


def _path(root: Path, relative: str, playbook: str, *, kind: str = "file") -> Path:
    """Refuse all links below root, including links whose targets stay inside it."""
    _relative(relative, playbook)
    current = root
    parts = relative.split("/")
    for index, part in enumerate(parts):
        current = current / part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:  # noqa: DROP001 -- an absent suffix is allowed during preflight; readers require existence separately
            return root / relative
        except OSError as exc:
            raise CopyRefused(
                _message(
                    playbook, relative, f"path cannot be inspected ({exc.strerror})"
                )
            ) from exc
        if stat.S_ISLNK(mode):
            _refuse(
                playbook,
                relative,
                f"symlink at {current.relative_to(root).as_posix()!r} is refused",
            )
        is_last = index == len(parts) - 1
        if not is_last or kind == "directory":
            if not stat.S_ISDIR(mode):
                _refuse(playbook, relative, f"{part!r} is not a real directory")
        elif not stat.S_ISREG(mode):
            _refuse(playbook, relative, "expected a plain file or an absent file")
    return current


def _single_name(path: Path, playbook: str, relative: str) -> None:
    """Refuse a file a sync writes into when it has a second name (a hard link)."""
    # Two names are one set of bytes, and the other name can be anywhere on the
    # file system: writing the copy would change a file that was never a copy.
    if path.exists() and path.stat().st_nlink > 1:
        _refuse(
            playbook,
            relative,
            "file has another name (a hard link), so writing it would change"
            " that file too; remove this path and sync again",
        )


def _read(path: Path, playbook: str, shown: str) -> bytes:
    try:
        # Judged before it is opened: opening a fifo blocks, so the run would
        # hang instead of refusing.
        if not stat.S_ISREG(path.stat().st_mode):
            _refuse(playbook, shown, "expected a regular file")
        return path.read_bytes()
    except OSError as exc:
        raise CopyRefused(
            _message(playbook, shown, f"file is missing or unreadable ({exc.strerror})")
        ) from exc


def _json(path: Path, playbook: str, shown: str) -> Any:
    try:
        return playbook_lock.decode(_read(path, playbook, shown), shown)
    except playbook_lock.LockUnreadable as exc:
        raise CopyRefused(_message(playbook, shown, str(exc))) from exc


def _pin(playbook: str, digest: object, files: object) -> tuple[str, list[str]]:
    if not _hash(digest):
        _refuse(playbook, "<pin>", "pin digest must be a 64-hex sha256 in lowercase")
    if not isinstance(files, (list, tuple)) or not files:
        _refuse(
            playbook,
            "<pin>",
            "pin files must be a non-empty list; an empty sync is refused",
        )
    names = [_relative(name, playbook, plain=True, label="pin file") for name in files]
    assert isinstance(digest, str)
    return digest, sorted(set(names))


def _vault_files(
    vault: Path, playbook: str, pin: str, names: list[str]
) -> dict[str, bytes]:
    boundary = _boundary(vault, playbook, allow_link=True)
    relative = f"Playbooks/{playbook}"
    folder = _path(boundary, relative, playbook, kind="directory")
    if not folder.is_dir():
        _refuse(playbook, relative, "playbook folder is not a real directory")
    card_path = _path(boundary, f"{relative}/card.json", playbook)
    card = _json(card_path, playbook, "card.json")
    if (
        not isinstance(card, dict)
        or card.get("status") != "published"
        or not isinstance(card.get("reveal"), list)
    ):
        _refuse(
            playbook, "card.json", "expected a published card object with a reveal list"
        )
    for name in names:
        if name not in card["reveal"]:
            _refuse(playbook, name, "pinned file is not in card.json reveal")

    manifest_path = _path(boundary, f"{relative}/playbook.json", playbook)
    manifest = _json(manifest_path, playbook, "playbook.json")
    if not isinstance(manifest, dict):
        _refuse(playbook, "playbook.json", "manifest shape must be an object")
    required = {"schema", "id", "commit", "files", "digest", "rules"}
    if not required.issubset(manifest):
        _refuse(playbook, "playbook.json", "manifest shape lacks required fields")
    for key, valid in (
        ("schema", manifest["schema"] == "playbook/1"),
        ("id", manifest["id"] == playbook),
        ("commit", isinstance(manifest["commit"], str)),
        ("files", isinstance(manifest["files"], dict)),
        ("rules", isinstance(manifest["rules"], dict)),
    ):
        if not valid:
            _refuse(
                playbook,
                "playbook.json",
                f"manifest {key} has the wrong shape or value",
            )
    if not _hash(manifest["digest"]):
        _refuse(
            playbook,
            "playbook.json",
            "manifest digest must be lowercase hex (64 characters); rebuild it at the source",
        )
    table = manifest["files"]
    for name, row in table.items():
        try:
            _relative(name, playbook)
        except CopyRefused as exc:
            raise CopyRefused(
                _message(
                    playbook,
                    "playbook.json",
                    f"files table contains invalid path {name!r}",
                )
            ) from exc
        if (
            not isinstance(row, dict)
            or set(row) != {"mode", "sha256"}
            or not isinstance(row["mode"], str)
            or not _hash(row["sha256"])
        ):
            _refuse(
                playbook,
                "playbook.json",
                f"files table entry {name!r} needs a mode string and 64-hex sha256 in lowercase;"
                " rebuild the manifest at the source",
            )
    if manifest["digest"] != pin:
        _refuse(playbook, "playbook.json", "manifest digest differs from the pin")
    text = "".join(
        f"{name}\t{row['mode']}\t{row['sha256']}\n"
        for name, row in sorted(table.items())
    )
    try:
        table_digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    except UnicodeError as exc:
        raise CopyRefused(
            _message(
                playbook, "playbook.json", "files table cannot be encoded as UTF-8"
            )
        ) from exc
    if table_digest != manifest["digest"]:
        _refuse(
            playbook,
            "playbook.json",
            "manifest digest differs from its files table digest",
        )
    payloads = {}
    for name in names:
        if name not in table:
            _refuse(
                playbook, "playbook.json", f"files table lacks pinned file {name!r}"
            )
        source = _path(boundary, f"{relative}/{name}", playbook)
        data = _read(source, playbook, name)
        if hashlib.sha256(data).hexdigest() != table[name]["sha256"]:
            _refuse(playbook, name, "file sha256 differs from playbook.json")
        payloads[name] = data
    return payloads


def _entries(value: object, lock: str) -> tuple[dict[str, _Entry], list[str]]:
    """Keep readable entries so a damaged row does not hide independent findings."""
    problems: list[str] = []
    entries: dict[str, _Entry] = {}
    if not isinstance(value, dict):
        return {}, [_message("<lock>", lock, "lock is not the expected shape")]
    if (
        set(value) != {"schema", "playbooks"}
        or value.get("schema") != _LOCK_SCHEMA
        or not isinstance(value.get("playbooks"), dict)
    ):
        problems.append(_message("<lock>", lock, "lock is not the expected shape"))
    rows = value.get("playbooks")
    if not isinstance(rows, dict):
        return entries, problems
    for playbook, row in sorted(rows.items()):
        try:
            _identifier(playbook)
        except CopyRefused as exc:
            problems.append(
                _message(playbook, lock, f"lock id is not the expected shape ({exc})")
            )
        if not isinstance(row, dict):
            problems.append(
                _message(
                    playbook,
                    lock,
                    "lock playbook is not the expected shape: digest and files are required",
                )
            )
            continue
        if set(row) != {"digest", "files"} or not isinstance(row.get("files"), dict):
            problems.append(
                _message(
                    playbook,
                    lock,
                    "lock playbook is not the expected shape: digest and files are required",
                )
            )
        if not _hash(row.get("digest")):
            problems.append(
                _message(
                    playbook,
                    lock,
                    "lock playbook is not the expected shape: digest must be lowercase hex"
                    " (64 characters); run sync again after correcting or removing the entry",
                )
            )
        rows_files = row.get("files")
        if not isinstance(rows_files, dict):
            rows_files = {}
        files = {}
        for name, expected_hash in sorted(rows_files.items()):
            try:
                _relative(name, playbook)
            except CopyRefused:
                problems.append(
                    _message(
                        playbook,
                        name,
                        f"lock {lock!r} is not the expected shape: entry must be a path inside root",
                    )
                )
                continue
            if not _hash(expected_hash):
                problems.append(
                    _message(
                        playbook,
                        name,
                        f"lock {lock!r} is not the expected shape: entry needs a 64-hex hash in lowercase;"
                        " run sync again after correcting or removing the entry",
                    )
                )
                expected_hash = None
            files[name] = expected_hash
        digest = row.get("digest")
        entries[playbook] = _Entry(digest if isinstance(digest, str) else "", files)
    owners: dict[str, str] = {}
    for playbook, entry in entries.items():
        for name in entry.files:
            if name in owners:
                problems.append(
                    _message(
                        playbook,
                        name,
                        f"path is recorded by two playbooks: {owners[name]!r} and {playbook!r}",
                    )
                )
            owners[name] = playbook
    return entries, problems


def _overlaps(first: str, second: str) -> bool:
    return (
        first == second
        or first.startswith(second + "/")
        or second.startswith(first + "/")
    )


def _check_cache(boundary: Path, directory: str, playbook: str) -> None:
    try:
        manifest = config_loader.read(str(boundary))
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a tree with no manifest has no cache setting, so the key's default is used
        # Explicit arguments also work in a tree with no project manifest.
        manifest = {}
    cache_key = ("tests", "cache_dir")
    values = config_loader.resolve(
        manifest, config_loader.rows(cache_key), config_loader.CONFIG_FILE
    )
    cache = values[cache_key]
    if not playbook_lock.plain_relative(cache):
        raise config_loader.WrongValue(
            config_loader.CONFIG_FILE,
            [
                "config/project.json: tests.cache_dir must be a plain relative path inside root"
            ],
        )
    # Walks skip the cache by its real path, including a configured alias.
    if _overlaps(str(boundary / directory), os.path.realpath(boundary / cache)):
        _refuse(playbook, directory, "copies directory overlaps tests.cache_dir")


def _sync(
    vault: Path,
    playbook_id: str,
    pinned_digest: str,
    pinned_files: Sequence[str],
    root: Path,
    copies_dir: str,
    lock_path: str,
) -> None:
    playbook = _identifier(playbook_id)
    pin, names = _pin(playbook, pinned_digest, pinned_files)
    boundary = _boundary(root, playbook)
    directory = _relative(copies_dir, playbook)
    _check_cache(boundary, directory, playbook)
    lock_name = _relative(lock_path, playbook)
    lock = _path(boundary, lock_name, playbook)
    payloads = _vault_files(vault, playbook, pin, names)
    entries: dict[str, _Entry] = {}
    if lock.exists():
        entries, problems = _entries(_json(lock, playbook, lock_name), lock_name)
        if problems:
            raise CopyRefused(" ".join(problems))
    # The lock is what a sync deletes by, and it arrives through review like any
    # other file: a recorded path outside its playbook's own folder would make
    # this sync remove a file that was never a copy. Holding every entry to its
    # folder also means two playbooks cannot record overlapping paths.
    for recorded_by, entry in sorted(entries.items()):
        folder = f"{directory}/{recorded_by}/"
        for name in sorted(entry.files):
            if not name.startswith(folder):
                _refuse(
                    recorded_by,
                    name,
                    f"lock path is recorded by playbook {recorded_by!r} outside its"
                    f" copy folder {folder!r}",
                )

    destinations = {
        f"{directory}/{playbook}/{name}": data for name, data in payloads.items()
    }
    for name in sorted(destinations):
        left_out = _left_out_folder(name)
        if left_out is not None:
            _refuse(playbook, name, _left_out_reason(left_out))
    previous = entries.get(playbook, _Entry(pin, {})).files
    stale = set(previous) - set(destinations)
    affected = set(destinations) | stale
    for name in sorted(affected):
        if _overlaps(name, lock_name):
            _refuse(playbook, name, f"copy and lock path {lock_name!r} overlap")
        _path(boundary, name, playbook)
    for name in sorted(destinations):
        _single_name(boundary / name, playbook, name)
    if lock_name.startswith(directory + "/"):
        suffix = lock_name[len(directory) + 1 :]
        if "/" in suffix:
            _refuse(
                playbook,
                lock_name,
                "lock must stay outside every copy folder, which holds copies only",
            )
    # A lock nested under another playbook's copy would overwrite an owned path.
    for other, entry in entries.items():
        for name in entry.files:
            if _overlaps(name, lock_name):
                _refuse(
                    playbook,
                    name,
                    f"lock path overlaps a path recorded by {other!r}",
                )
    entries[playbook] = _Entry(
        pin,
        {name: hashlib.sha256(data).hexdigest() for name, data in destinations.items()},
    )
    value = {
        "schema": _LOCK_SCHEMA,
        "playbooks": {
            name: {"digest": entry.digest, "files": entry.files}
            for name, entry in entries.items()
        },
    }
    encoded = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")

    writes = []
    for name, data in sorted(destinations.items()):
        target = boundary / name
        if not target.exists() or _read(target, playbook, name) != data:
            writes.append((target, data))
    lock_changed = not lock.exists() or _read(lock, playbook, lock_name) != encoded

    # All validation and reads precede mkdir/unlink/write, including stale paths.
    for target, data in writes:
        write_if_changed(str(target), data)
    for name in sorted(stale):
        target = boundary / name
        if target.exists():
            target.unlink()
    if lock_changed:
        write_if_changed(str(lock), encoded)


def sync(
    *,
    vault: Path,
    playbook_id: str,
    pinned_digest: str,
    pinned_files: Sequence[str],
    root: Path,
    copies_dir: str,
    lock_path: str,
) -> None:
    """Preflight all inputs, copy pinned bytes, remove stale owned files and lock.

    A validation refusal leaves every tree byte unchanged. Filesystem faults
    during writes are reported as CopyRefused; this is not a rollback journal.
    A sync refuses at once, with nothing changed, while another one holds the
    project root, so two of them can never lose each other's lock entry; on a
    file system with no lock for a folder, such as NFS, it says so and goes on.
    """
    try:
        # Atomic publication replaces the lock file's inode. Lock the stable
        # root directory instead, without creating an untracked sidecar file.
        descriptor = os.open(_boundary(root, playbook_id), os.O_RDONLY)
        try:
            try:
                unlocked = lock_folder(descriptor, wait=False)
            except BlockingIOError:
                # Waiting could last for ever: a stuck sync, or a wrapper that
                # holds the same folder, would never let go.
                _refuse(
                    playbook_id,
                    ".",
                    "another program holds the project root; nothing was "
                    "changed, sync again when it has ended",
                )
            if unlocked:
                sys.stderr.write("playbook_copies: %s\n" % unlocked)
            _sync(
                vault,
                playbook_id,
                pinned_digest,
                pinned_files,
                root,
                copies_dir,
                lock_path,
            )
        finally:
            os.close(descriptor)
    except OSError as exc:
        raise CopyRefused(
            _message(
                playbook_id,
                exc.filename,
                f"filesystem operation refused ({exc.strerror})",
            )
        ) from exc


def _left_out_folder(name: str) -> str | None:
    """The folder on *name*'s path (the copies directory included) that keeps
    check_X's walk from reaching the file, or None. A file recorded there would
    be skipped by the lock and also unjudged by the child-environment gate."""
    return check_structure.spawn_left_out_folder(name)


def _left_out_reason(folder: str) -> str:
    return (
        f"path lies under the folder {folder!r}, which check_X's walk leaves out"
        " (check_structure.spawn_left_out_folder), so the child-environment gate"
        " would never judge the copy"
    )


def _unrecorded(
    root: Path, folder: str, playbook: str, recorded: set[str]
) -> tuple[list[str], int]:
    """The findings under one playbook folder and the entries looked at. The
    walk enters every folder, including the ones check_X's walk leaves out,
    so a stray file cannot hide in one."""
    problems = []
    inspected = 0
    try:
        path = _path(root, folder, playbook, kind="directory")
        if not path.exists():
            return [], 0
        pending = [path]
        while pending:
            current = pending.pop()
            for child in sorted(current.iterdir()):
                inspected += 1
                name = child.relative_to(root).as_posix()
                if child.is_symlink():
                    if name not in recorded:
                        problems.append(
                            _message(
                                playbook, name, "symlink is not recorded in the lock"
                            )
                        )
                elif child.is_dir():
                    pending.append(child)
                elif name not in recorded:
                    problems.append(
                        _message(playbook, name, "file is not recorded in the lock")
                    )
    except (CopyRefused, OSError) as exc:
        # strerror, not the exception: an OSError's text names the checkout.
        reason = exc.strerror if isinstance(exc, OSError) else str(exc)
        problems.append(
            _message(playbook, folder, f"copy folder could not be inspected ({reason})")
        )
    return problems, inspected


def _walk_copies(
    boundary: Path, directory: str, lock_name: str, recorded: set[str]
) -> tuple[list[str], int]:
    """The one walk of the copies directory: every direct entry is the lock, a
    label file or a playbook folder whose files the lock
    records, and a recorded path under a left-out folder is a finding."""
    problems: list[str] = []
    inspected = 0
    for name in sorted(recorded):
        left_out = _left_out_folder(name)
        if left_out is not None:
            problems.append(
                _message(_owner(name, directory), name, _left_out_reason(left_out))
            )
    try:
        copies_path = _path(boundary, directory, "<copies>", kind="directory")
        if not copies_path.exists():
            return problems, inspected
        children = sorted(copies_path.iterdir())
    except (CopyRefused, OSError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else str(exc)
        problems.append(
            _message(
                "<copies>", directory, f"copy folders could not be inspected ({reason})"
            )
        )
        return problems, inspected
    for child in children:
        inspected += 1
        name = child.relative_to(boundary).as_posix()
        try:
            found, seen = _classify(boundary, child, name, lock_name, recorded)
        except OSError as exc:
            # The root-relative name and strerror, never the exception's own
            # text, which names the checkout.
            found, seen = (
                [
                    _message(
                        "<copies>",
                        name,
                        f"entry could not be inspected ({exc.strerror})",
                    )
                ],
                0,
            )
        problems.extend(found)
        inspected += seen
    return problems, inspected


def _classify(
    boundary: Path, child: Path, name: str, lock_name: str, recorded: set[str]
) -> tuple[list[str], int]:
    """The findings for one direct entry of the copies directory and the
    entries looked at below it. Raises OSError for a file system call that
    fails, which the caller turns into a finding."""
    mode = child.lstat().st_mode
    if stat.S_ISLNK(mode) or stat.S_ISDIR(mode):
        return _unrecorded(boundary, name, child.name, recorded)
    if stat.S_ISREG(mode) and (name == lock_name or child.name in _LABEL_FILES):
        return [], 0
    return [
        _message(
            "<copies>",
            name,
            "entry is not a playbook folder, the lock or a label file,"
            " and the lock records it nowhere",
        )
    ], 0


def _owner(name: str, directory: str) -> str:
    rest = name[len(directory) + 1 :] if name.startswith(directory + "/") else ""
    return rest.split("/")[0] or "<lock>"


def inventory(*, root: Path, copies_dir: str, lock_path: str) -> Inventory:
    """Hold every file and link under *copies_dir* to the lock, with no pin needed.

    A file or link is a finding unless the lock records it, it is the lock, it is a
    README.md, AGENTS.md or CLAUDE.md regular file; any name or suffix
    is judged the same. A recorded path under a folder check_X's walk leaves
    out (check_structure.spawn_left_out_folder) is a finding, and so is a lock that cannot be read. A tree with
    no lock records nothing, so only its own files pass.
    """
    try:
        boundary = _boundary(root, "<root>")
        directory = _relative(copies_dir, "<copies>")
        lock_name = _relative(lock_path, "<lock>")
    except CopyRefused as exc:
        return Inventory((str(exc),), 0)
    problems: list[str] = []
    recorded: set[str] = set()
    unreadable = _unreadable(boundary, directory, lock_name)
    try:
        lock = _path(boundary, lock_name, "<lock>")
        if _present(lock, lock_name):
            entries, lock_problems = _entries(
                _json(lock, "<lock>", lock_name), lock_name
            )
            problems.extend(lock_problems)
            recorded = {name for entry in entries.values() for name in entry.files}
    except CopyRefused as exc:
        # The reader's finding is the same fact told once, in its own words.
        if unreadable is None:
            problems.append(str(exc))
    if unreadable is not None:
        problems.insert(0, unreadable)
    found, inspected = _walk_copies(boundary, directory, lock_name, recorded)
    return Inventory((*problems, *found), inspected)


def _unreadable(boundary: Path, directory: str, lock_name: str) -> str | None:
    """The finding for a lock the one reader (playbook_lock.read_lock) refuses,
    or None. The reader judges the lock and every path it records by one rule on
    disk, so this tool and the gates that skip a recorded copy cannot disagree
    on what a lock is; what the reader does not return, the hashes, is read
    here."""
    try:
        playbook_lock.read_lock(str(boundary), directory, lock_name)
    except playbook_lock.LockUnreadable as exc:
        return _message("<lock>", lock_name, str(exc))
    return None


def _present(path: Path, shown: str) -> bool:
    """True when *path* exists. Only "does not exist" is False: any other
    error, such as a folder that cannot be searched, is a refusal and never
    "no lock"."""
    try:
        path.lstat()
    except FileNotFoundError:  # noqa: DROP001 -- an absent lock records nothing; every other error is raised below
        return False
    except OSError as exc:
        raise CopyRefused(
            _message("<lock>", shown, f"cannot be inspected ({exc.strerror})")
        ) from exc
    return True


def _check_pin(
    playbook: str, pin: object, problems: list[str]
) -> tuple[str, list[str]] | None:
    try:
        _identifier(playbook)
        if not isinstance(pin, dict) or set(pin) != {"digest", "files"}:
            _refuse(playbook, "<pin>", "pin must contain digest and files")
        return _pin(playbook, pin["digest"], pin["files"])
    except CopyRefused as exc:
        problems.append(str(exc))
        return None


def _compare_copy(
    root: Path, playbook: str, name: str, expected_hash: str | None, problems: list[str]
) -> int:
    try:
        target = _path(root, name, playbook)
        data = _read(target, playbook, name)
    except CopyRefused as exc:
        problems.append(str(exc))
        return 0
    if expected_hash is None:
        return 0
    if hashlib.sha256(data).hexdigest() != expected_hash:
        problems.append(
            _message(playbook, name, "copy bytes changed from locked sha256")
        )
    return 1


def check(
    *,
    root: Path,
    copies_dir: str,
    lock_path: str,
    pins: Mapping[str, object],
) -> CheckResult:
    """Compare all pins, locked files and copy-folder contents without a vault.

    Findings are sentences naming a playbook and path. Invalid input is a
    finding, so it does not suppress other safely discoverable problems.
    """
    problems: list[str] = []
    valid_pins: dict[str, tuple[str, list[str]]] = {}
    if not pins:
        problems.append(_message("<pins>", "<pins>", "no pin given"))
    if not isinstance(pins, Mapping):
        problems.append(_message("<pins>", "<pins>", "pins must be a mapping"))
        pins = {}
    for playbook, pin in pins.items():
        parsed = _check_pin(playbook, pin, problems)
        if parsed is not None:
            valid_pins[playbook] = parsed
    try:
        boundary = _boundary(root, "<root>")
        directory = _relative(copies_dir, "<copies>")
    except CopyRefused as exc:
        return CheckResult((*problems, str(exc)), 0, 0)
    try:
        _check_cache(boundary, directory, "<copies>")
    except CopyRefused as exc:
        problems.append(str(exc))
    entries: dict[str, _Entry] = {}
    lock_name = lock_path
    unreadable: str | None = None
    try:
        lock_name = _relative(lock_path, "<lock>")
        unreadable = _unreadable(boundary, directory, lock_name)
        lock = _path(boundary, lock_name, "<lock>")
        value = _json(lock, "<lock>", lock_name)
        entries, lock_problems = _entries(value, lock_name)
        problems.extend(lock_problems)
        if isinstance(value, dict) and value.get("playbooks") == {}:
            problems.append(_message("<lock>", lock_name, "lock records no playbook"))
    except CopyRefused as exc:
        # The reader's finding is the same fact told once, in its own words.
        if unreadable is None:
            problems.append(str(exc))
    if unreadable is not None:
        problems.append(unreadable)
    files_compared = 0
    compared_playbooks: set[str] = set()
    for playbook in sorted(set(valid_pins) | set(entries)):
        entry = entries.get(playbook)
        pin = valid_pins.get(playbook)
        if entry is None:
            problems.append(
                _message(playbook, lock_path, "pinned playbook is missing from lock")
            )
        if playbook not in pins:
            problems.append(
                _message(playbook, lock_path, "recorded playbook has no pin")
            )
        recorded = {} if entry is None else entry.files
        if pin is not None and entry is not None:
            expected_digest, names = pin
            if entry.digest != expected_digest:
                problems.append(
                    _message(playbook, lock_path, "lock digest differs from pin")
                )
            expected = {f"{directory}/{playbook}/{name}" for name in names}
            problems.extend(
                _message(
                    playbook, name, "recorded file set differs from pinned file set"
                )
                for name in sorted(expected ^ set(recorded))
            )
        for name, expected_hash in sorted(recorded.items()):
            compared = _compare_copy(boundary, playbook, name, expected_hash, problems)
            files_compared += compared
            if compared:
                compared_playbooks.add(playbook)

    recorded_names = {name for entry in entries.values() for name in entry.files}
    found, _inspected = _walk_copies(boundary, directory, lock_name, recorded_names)
    problems.extend(found)
    return CheckResult(tuple(problems), files_compared, len(compared_playbooks))


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CopyRefused(_message("<arguments>", "<command>", message))


@dataclass(frozen=True)
class _Settings:
    copies_dir: str
    lock: str
    pins: Mapping[str, object]
    digest: str = ""
    files: Sequence[str] = ()


_EXPLICIT = {
    "sync": ("copies_dir", "lock", "digest", "file"),
    "check": ("copies_dir", "lock", "pins"),
}


def _flag(name: str) -> str:
    return "--" + name.replace("_", "-")


def _settings(opts: argparse.Namespace) -> _Settings:
    """The paths, the pins and, for a sync, its one pin: from --config's block,
    or from the explicit flags, never from both."""
    names = _EXPLICIT[opts.command]
    given = [name for name in names if getattr(opts, name) is not None]
    if not opts.config:
        missing = [_flag(name) for name in names if name not in given]
        if missing:
            raise CopyRefused(
                _message(
                    "<arguments>",
                    "<command>",
                    f"the following arguments are required: {', '.join(missing)}"
                    " (or --config, which reads them from config/project.json)",
                )
            )
        pins = (
            _json(opts.pins, "<pins>", str(opts.pins))
            if opts.command == "check"
            else {}
        )
        return _Settings(
            opts.copies_dir,
            opts.lock,
            pins,
            getattr(opts, "digest", None) or "",
            getattr(opts, "file", None) or (),
        )
    if given:
        raise CopyRefused(
            _message(
                "<arguments>",
                "<command>",
                f"{', '.join(_flag(name) for name in given)} cannot be given"
                " with --config, which reads them from config/project.json",
            )
        )
    copies_dir, lock, pins = playbook_lock.configured(str(opts.root))
    if opts.command == "check":
        return _Settings(copies_dir, lock, pins)
    pin = pins.get(opts.id)
    if not isinstance(pin, dict) or set(pin) != {"digest", "files"}:
        _refuse(
            opts.id,
            "<pin>",
            "config/project.json playbook_copies.pins has no pin with digest and files for this id",
        )
    return _Settings(copies_dir, lock, pins, pin["digest"], pin["files"])


def main(argv: Sequence[str] | None = None) -> ExitCode:
    """Run sync or check using only explicitly supplied paths and pins."""
    parser = _Parser(
        description="Copy pinned playbooks or check locked copies", add_help=False
    )
    parser.add_argument("--help", "-h", action="store_true")
    commands = parser.add_subparsers(dest="command")
    for command in ("sync", "check"):
        subparser = commands.add_parser(command, add_help=False)
        subparser.add_argument("--help", "-h", action="store_true")
        subparser.add_argument("--root", type=Path, required=True)
        # These are required unless --config reads them; main() says which,
        # because argparse cannot make a requirement depend on another flag.
        subparser.add_argument("--copies-dir")
        subparser.add_argument("--lock")
        subparser.add_argument(
            "--config",
            action="store_true",
            help="read the copies directory, the lock and the pins from the "
            "playbook_copies block of config/project.json under --root",
        )
        if command == "sync":
            subparser.add_argument("--vault", type=Path, required=True)
            subparser.add_argument("--id", required=True)
            subparser.add_argument("--digest")
            subparser.add_argument("--file", action="append")
        else:
            subparser.add_argument(
                "--pins", type=Path, help="JSON mapping ids to digest and files"
            )
    # argparse's built-in help ends the process; only the entry block may do so.
    arguments = list(argv) if argv is not None else None
    if arguments is None:
        import sys

        arguments = sys.argv[1:]
    # Help is read by position, never by searching the list: "-h" is a legal
    # file name, and a help word found among the values would end a check with
    # success having compared nothing. The first two words can only be the
    # command and an option, so help there needs no other argument.
    if arguments[:1] and arguments[0] in _HELP_WORDS:
        parser.print_help()
        return ExitCode.OK
    if (
        arguments[:1]
        and arguments[0] in commands.choices
        and arguments[1:2]
        and arguments[1] in _HELP_WORDS
    ):
        commands.choices[arguments[0]].print_help()
        return ExitCode.OK
    try:
        opts = parser.parse_args(arguments)
        if opts.command is None:
            raise CopyRefused(
                _message(
                    "<arguments>", "<command>", "a sync or check subcommand is required"
                )
            )
        if opts.help:
            commands.choices[opts.command].print_help()
            return ExitCode.OK
        if not opts.root.is_dir():
            return report(
                ExitCode.USAGE,
                "playbook copies: --root is not a directory",
                config_loader.checkout_name(str(opts.root)),
                "name the project's directory",
            )
        settings = _settings(opts)
        if opts.command == "sync":
            sync(
                vault=opts.vault,
                playbook_id=opts.id,
                pinned_digest=settings.digest,
                pinned_files=settings.files,
                root=opts.root,
                copies_dir=settings.copies_dir,
                lock_path=settings.lock,
            )
            print(f"Synced {len(set(settings.files))} files of playbook {opts.id!r}.")
            return ExitCode.OK
        result = check(
            root=opts.root,
            copies_dir=settings.copies_dir,
            lock_path=settings.lock,
            pins=settings.pins,
        )
        if result.problems:
            return report(
                ExitCode.FAILED,
                "playbook copies check failed",
                " ".join(result.problems),
                "correct the pins or restore the locked copies, then check again",
            )
        print(result.summary)
        return ExitCode.OK
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "playbook copies: the manifest cannot be used",
            "; ".join(exc.lines),
            "repair config/project.json, resolving any hunk, then rerun",
        )
    except CopyRefused as exc:
        return report(
            ExitCode.USAGE,
            "playbook operation refused",
            str(exc),
            "correct the named input and run again",
        )
    except OSError as exc:
        # A call outside every finding above, such as the root's own parent:
        # strerror only, because the exception's text names the checkout.
        return report(
            ExitCode.USAGE,
            "playbook operation refused",
            f"a file system call failed ({exc.strerror})",
            "give --root a directory this account can search, then run again",
        )


if __name__ == "__main__":
    finish(main())
