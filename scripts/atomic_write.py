"""
title: Atomic text and bytes publication
kind: script
layer: n/a
summary: Publishes UTF-8 text or bytes through exclusive sibling temporary files, keeping an existing target's mode or applying the creation umask to 0666 for a new target unless a caller supplies a mode. A known mode starts private at 0600 and is applied through the descriptor after flushing all bytes. Fsyncs before os.replace; a publication OSError raises TemporaryLeft naming a leftover with that error as cause when cleanup fails too. Other exceptions propagate unchanged. write_if_changed leaves identical readable contents untouched; a comparison denied by permissions still publishes with the existing mode. Stdlib-only and Python 3.6-safe for Copier jobs.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/unit/scripts/test_atomic_write.py
"""

import os
import stat
import uuid
from typing import TYPE_CHECKING, Optional, Union

if TYPE_CHECKING or __package__:
    from .module_identity import register_module
else:
    from module_identity import register_module

__all__ = ["TemporaryLeft", "write_atomic", "write_if_changed"]


class TemporaryLeft(OSError):
    """Publication and cleanup failed; the message names the leftover temporary.

    The publication error is the cause and opens the message.
    """


def write_atomic(
    path: str, data: Union[str, bytes], *, mode: Optional[int] = None
) -> None:
    """Publish text or bytes in one rename after flushing and fsyncing.

    Keep the target's mode, or create with 0666 filtered by the umask, unless
    *mode* is supplied. Create missing parents. On failure remove the sibling
    temporary; if removal also fails after an OSError, raise TemporaryLeft
    from the write error. Other exceptions propagate unchanged.
    """
    content = data.encode("utf-8") if isinstance(data, str) else data
    if mode is None:
        try:
            mode = stat.S_IMODE(os.stat(path).st_mode)
        except FileNotFoundError:  # noqa: DROP001 -- a missing target uses the creation umask
            mode = None
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    suffix = ".%s.tmp" % uuid.uuid4().hex
    # Keep the document recognizable to Copier's open-trace guard without
    # exceeding a 255-byte directory-entry limit, including multibyte names.
    basename = os.fsencode(os.path.basename(path))[: 255 - 1 - len(suffix)]
    scratch = os.path.join(folder, "." + os.fsdecode(basename) + suffix)

    def create(name: str, flags: int) -> int:
        return os.open(name, flags, 0o600 if mode is not None else 0o666)

    # Exclusive creation honours the umask without changing process-wide state;
    # a collision must fail before cleanup can remove a file we do not own.
    created = False
    try:
        with open(scratch, "xb", opener=create) as stream:
            created = True
            stream.write(content)
            stream.flush()
            if mode is not None:
                # Writes can clear setgid, so apply the mode after the last one.
                os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
        os.replace(scratch, path)
    except BaseException as exc:
        if created:
            try:
                os.unlink(scratch)
            except FileNotFoundError:  # noqa: DROP001 -- an absent temporary leaves no leftover to name
                pass
            except OSError as left:
                if isinstance(exc, OSError):
                    raise TemporaryLeft(
                        "%s; its temporary file %s could not be removed (%s), delete it"
                        % (exc, os.path.basename(scratch), left)
                    ) from exc
                # An interrupt or bug must escape callers' OSError handlers.
        raise


def write_if_changed(path: str, data: Union[str, bytes]) -> bool:
    """Publish UTF-8 text or bytes to path, returning whether contents changed.

    Preserve an existing target's mode, or create with 0666 filtered by the
    current umask. Create missing parents, fsync before atomic replacement,
    and remove the sibling temporary file before propagating an error, or raise
    TemporaryLeft from an OSError when cleanup fails too. Other exceptions
    propagate unchanged.
    """
    content = data.encode("utf-8") if isinstance(data, str) else data
    mode: Optional[int]
    try:
        with open(path, "rb") as fh:
            if fh.read() == content:
                return False
            mode = stat.S_IMODE(os.fstat(fh.fileno()).st_mode)
    except PermissionError:
        # Comparing bytes is optional: an unreadable old green must not prevent
        # a publisher from replacing it with this run's red result.
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except FileNotFoundError:  # noqa: DROP001 -- a missing target is created below
        mode = None
    write_atomic(path, content, mode=mode)
    return True


register_module(__name__, __file__)
