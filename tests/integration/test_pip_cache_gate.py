"""
title: Integration — every Python workflow caches downloads by its pip inputs
kind: tests
layer: n/a
summary: Fails a CI workflow that sets up Python without caching pip downloads, or whose cache key misses a file that decides what gets installed. An install must also follow every setup, not only when the cache is empty.

Finding no workflow or no setup step fails.

test_pip_cache_gate_proof.py plants each fault and stays in the template.
"""

from pathlib import Path
from typing import List, Optional, Set

import pytest
from test_install_sources_gate import _commands, _install_kind
from test_toolchain_gate import _jobs, _workflows

import ci_adapters

_ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


def _input_path(root: Path, directory: Path, value: str) -> str:
    """Return an install input as a root-relative path, asserting it exists."""
    path = directory / value
    relative = path.resolve().relative_to(root.resolve())
    assert path.is_file(), "install input does not exist: %s" % relative
    return relative.as_posix()


def _requirements(root, directory, value, seen, install_directory):
    """Add a requirements or constraints file and every input it reads to seen."""
    relative = _input_path(root, directory, value)
    if relative in seen:
        return
    seen.add(relative)
    path = root / relative
    for words in _commands(path.read_text("utf-8")):
        _file_options(root, path.parent, words, seen, install_directory)
        seen.update(_project_inputs(root, install_directory, words))


def _file_options(root, directory, words, seen, install_directory=None):
    """Follow each -r and -c option in one pip command into seen."""
    if install_directory is None:
        install_directory = directory
    index = 0
    while index < len(words):
        word = words[index]
        if word in ("-r", "--requirement", "-c", "--constraint"):
            index += 1
            assert index < len(words), "missing file after %s" % word
            _requirements(root, directory, words[index], seen, install_directory)
        elif word.startswith(("--requirement=", "--constraint=")):
            _requirements(
                root, directory, word.split("=", 1)[1], seen, install_directory
            )
        elif word.startswith(("-r", "-c")) and len(word) > 2:
            _requirements(root, directory, word[2:], seen, install_directory)
        index += 1


def _project_inputs(root: Path, directory: Path, words: List[str]) -> Set[str]:
    """Return the pyproject.toml of each local project a pip command installs."""
    inputs = set()
    for word in words:
        local = word.split("[", 1)[0]
        if local.startswith("--editable="):
            local = local.split("=", 1)[1]
        elif local.startswith("-e") and not local.startswith("--"):
            local = local[2:]
        if (local == "." or local.startswith(("./", "../"))) and (
            directory / local
        ).is_dir():
            inputs.add(_input_path(root, directory, local + "/pyproject.toml"))
    return inputs


def _install_inputs(
    root: Path, directory: Path, words: List[str]
) -> Optional[Set[str]]:
    """Every local file a command that installs Python packages reads, or None when
    it installs none. `make setup` installs the project itself, in editable form; with
    any argument but PY it may run nothing, as `-n` does, so it is not counted."""
    if words[:2] == ["make", "setup"] and all(w.startswith("PY=") for w in words[2:]):
        return _project_inputs(root, directory, ["."])
    if _install_kind(words) != "pip":
        return None
    inputs = _project_inputs(root, directory, words)
    _file_options(root, directory, words, inputs)
    return inputs


def cache_faults(root, workflows):
    """Return the setup count and faults for cache keys and unconditional installs."""
    judged, faults = 0, []
    for name, job_id, job in _jobs(workflows):
        steps = job.get("steps") or []
        defaults = workflows[name].get("defaults", {}).get("run", {})
        defaults = {**defaults, **job.get("defaults", {}).get("run", {})}
        for index, setup in enumerate(steps):
            if str(setup.get("uses", "")).split("@", 1)[0] != "actions/setup-python":
                continue
            judged += 1
            label = "%s job %s step %d" % (name, job_id, index)
            settings = setup.get("with") or {}
            if settings.get("cache") != "pip":
                faults.append("%s: cache must be pip" % label)
            given = settings.get("cache-dependency-path")
            paths = given.splitlines() if isinstance(given, str) else []
            paths = {path.strip() for path in paths if path.strip()}
            expected, installs = set(), 0
            for step in steps[index + 1 :]:
                if str(step.get("uses", "")).split("@", 1)[0] == "actions/setup-python":
                    break
                directory = root / step.get(
                    "working-directory", defaults.get("working-directory", ".")
                )
                for words in _commands(step.get("run", "")):
                    inputs = _install_inputs(root, directory, words)
                    if inputs is None:
                        continue
                    installs += 1
                    if (
                        "if" in step
                        or step.get("continue-on-error")
                        or "cache-hit" in step.get("run", "")
                    ):
                        faults.append(
                            "%s: pip install must run unconditionally" % label
                        )
                    expected.update(inputs)
            if not installs:
                faults.append("%s: no pip install after setup-python" % label)
            if not expected:
                faults.append(
                    "%s: no local dependency file read by pip install" % label
                )
            faults.extend(
                "%s: cache input does not exist: %s" % (label, path)
                for path in sorted(paths)
                if not (root / path).is_file()
            )
            if paths != expected:
                faults.append(
                    "%s: cache-dependency-path %s differs from install inputs %s"
                    % (label, sorted(paths), sorted(expected))
                )
    if not judged:
        faults.append("no setup-python steps found: nothing was judged")
    return judged, faults


def test_every_setup_python_caches_pip_downloads_by_install_inputs():
    judged, faults = cache_faults(_ROOT, _workflows())
    if not judged and ci_adapters.ships_no_github_workflow(_ROOT):
        assert faults == ["no setup-python steps found: nothing was judged"]
        return
    assert faults == [], "\n".join(faults)
