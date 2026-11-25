"""
title: Changed-tests cache — path shape and git write refusals
summary: Resolves tests.cache_dir through config_loader. cache_shape checks relative spelling and checkout confinement without git for check_structure; cache_path also refuses tracked or unignored paths before changed_tests writes; walk_leave_out names the declared, valid cache a Markdown walk leaves out, as check_structure's walk does. Stdlib-only and Python 3.6-safe for the evidence writer. Raises without ending a process and writes nothing.
"""

# The evidence writer reaches this module through check_structure even under
# an interpreter older than the project's floor; keep pytest in its caller.
import ntpath
import os

import config_loader
import git_tree

__all__ = ["cache_path", "cache_shape", "walk_leave_out"]

_CACHE_KEY = ("tests", "cache_dir")


def _cache_parts(root, manifest):
    if manifest is None:
        manifest = config_loader.read(root)
    path = config_loader.resolve(
        manifest, config_loader.rows(_CACHE_KEY), config_loader.CONFIG_FILE
    )[_CACHE_KEY]
    if (
        ntpath.isabs(path)
        or ntpath.splitdrive(path)[0]
        or "\\" in path
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise ValueError(
            "tests.cache_dir must be a relative checkout path without empty, . or .. parts"
        )
    return path, git_tree.confined_path(root, path)


def cache_shape(root, manifest=None):
    """Return the confined absolute tests.cache_dir without consulting git.

    The configured name is relative to the checkout, with no empty, . or ..
    component. Existing links must remain inside the checkout.
    """
    return _cache_parts(root, manifest)[1]


def walk_leave_out(root):
    """The confined cache directory a walk of *root* leaves out, or None.

    The rule check_structure's walk applies: only a cache the manifest declares
    (the default names no folder to skip), and only one whose shape is valid,
    since check_H reports an invalid one and a walker must keep it visible. A
    root with no manifest leaves nothing out; a manifest that cannot be read
    raises, as it does for every other reader of it.
    """
    try:
        manifest = config_loader.read(root)
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a root with no manifest declares no cache to leave out
        return None
    tests = manifest.get("tests") if isinstance(manifest, dict) else None
    if not isinstance(tests, dict) or "cache_dir" not in tests:
        return None
    try:
        return cache_shape(root, manifest)
    except (config_loader.ConfigError, ValueError):  # noqa: DROP001 -- check_H reports the refusal; an invalid path stays visible to walkers
        return None


def cache_path(root, manifest=None):
    """Return an absolute, confined, git-ignored tests.cache_dir or raise.

    Git must answer: an unavailable repository cannot prove a local write.
    Both the configured name and its resolved target must be safe to write.
    """
    path, resolved = _cache_parts(root, manifest)
    # Test both names: an internal symlink must not conceal tracked data.
    real_relative = os.path.relpath(resolved, os.path.realpath(root)).replace(
        os.sep, "/"
    )
    names = {path, real_relative}
    if git_tree.tracked(root, names):
        raise ValueError(
            "tests.cache_dir is tracked by git; choose an ignored directory"
        )
    if not all(git_tree.is_ignored(root, name + "/") for name in names):
        raise ValueError(
            "tests.cache_dir must be git-ignored; add it to .gitignore and its copier twin"
        )
    if any(
        candidate.startswith(name + "/")
        for candidate in git_tree.candidate_files(root)
        for name in names
    ):
        raise ValueError(
            "tests.cache_dir contains files git tracks; choose an ignored directory"
        )
    return resolved
