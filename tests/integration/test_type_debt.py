"""
title: Integration — an unchecked code root holds no more mypy errors than recorded
kind: tests
layer: n/a
summary: Counts the strict mypy errors of every code root config/practices.json `rulesets.mypy.ratchet` lists and fails when a root has more than its recorded number, so an unchecked root cannot get worse unseen. With fewer it warns and asks for the lower number.

The count depends on the tree and the mypy version alone: no project config, no
installed package, one Python version (`toolchain.python`) and one platform. The
numbers belong to the version in `rulesets.mypy.measured_with`, and under another one
the test fails with the new counts. An error a root cannot remove itself is left out,
so new code with every type written adds none. mypy keeps its cache in
`.mypy_cache/debt`: about 20 seconds without it, under one with it.
"""

import subprocess
import sys
import warnings
from collections import Counter
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest

import optional_deps

optional_deps.importorskip("mypy", extra="dev")

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402

pytestmark = pytest.mark.integration

_FIXED = (
    "--config-file=",
    "--no-site-packages",
    "--explicit-package-bases",
    "--no-error-summary",
    "--no-pretty",
    "--platform=linux",
    # `make gen` writes these; a checkout has them or not.
    r"--exclude=_pb2(_grpc)?\.py$",
    # What an absent package or an untyped file elsewhere causes.
    "--ignore-missing-imports",
    "--allow-untyped-calls",
    "--allow-untyped-decorators",
    "--allow-subclassing-any",
)


def count(root: Path, roots: list[str], flags: list[str], python: str) -> Counter[str]:
    """The mypy errors below each of *roots*, directories of the checkout *root*."""
    argv = [sys.executable, "-m", "mypy", *_FIXED, "--python-version", python]
    argv += ["--" + flag.replace("_", "-") for flag in flags]
    argv += ["--cache-dir", ".mypy_cache/debt", *roots]
    done = subprocess.run(
        argv,
        cwd=root,
        env=build_child_env(extra={"MYPYPATH": "src"}),
        capture_output=True,
        text=True,
    )
    assert done.returncode in (0, 1) and not done.stderr, (
        "mypy did not finish, so nothing was counted: "
        + done.stdout[-1000:]
        + done.stderr[-1000:]
    )
    errors = [ln for ln in done.stdout.splitlines() if ": error: " in ln]
    return Counter(line.split("/", 1)[0] for line in errors)


def judge(policy: dict[str, Any], found: Counter[str], installed: str) -> list[str]:
    """What is wrong with *found* against *policy*, the `rulesets.mypy` block; a
    root under its number is a warning."""
    recorded = {
        root: entry["errors"]
        for root, entry in policy["ratchet"].items()
        if not root.startswith("_")
    }
    if installed != policy["measured_with"]:
        return [
            "rulesets.mypy.measured_with is %s and mypy %s is installed: record it "
            "with its counts, %s"
            % (
                policy["measured_with"],
                installed,
                {root: found[root] for root in sorted(recorded)},
            )
        ]
    line = "%s has %d mypy errors and rulesets.mypy.ratchet.%s.errors is %d: %s"
    wrong = []
    for root, allowed in sorted(recorded.items()):
        if found[root] > allowed:
            wrong.append(line % (root, found[root], root, allowed, "type the new code"))
        elif found[root] < allowed:
            warnings.warn(
                line % (root, found[root], root, allowed, "record the lower number"),
                stacklevel=2,
            )
    return wrong


def test_no_unchecked_root_holds_more_type_errors_than_recorded() -> None:
    root = str(_ROOT)
    policy = config_loader.read(root, config_loader.PRACTICES_FILE)["rulesets"]["mypy"]
    key = ("toolchain", "python")
    python = config_loader.resolve(
        config_loader.read(root), config_loader.rows(key), config_loader.CONFIG_FILE
    )[key]
    roots = sorted(name for name in policy["ratchet"] if not name.startswith("_"))
    assert roots, "no root is recorded, so nothing was counted"
    found = count(_ROOT, roots, policy["flags"], python)
    assert judge(policy, found, metadata.version("mypy")) == []


def test_only_an_error_the_root_can_remove_is_counted(tmp_path: Path) -> None:
    code = tmp_path / "lib" / "code.py"
    code.parent.mkdir()
    code.write_text(
        "import absent\n\n\n"
        "def one(a):\n    return a\n\n\n"
        'def two() -> int:\n    return "2"\n\n\n'
        "@absent.wrap\ndef three() -> int:\n"
        "    value: int = absent.call(one(1))\n    return value\n",
        encoding="utf-8",
    )
    assert count(tmp_path, ["lib"], ["strict"], "3.11") == {"lib": 2}
    code.write_text("def (:\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="nothing was counted"):
        count(tmp_path, ["lib"], ["strict"], "3.11")


def test_a_root_over_its_number_fails_and_one_under_asks_for_the_lower() -> None:
    policy = {"measured_with": "2", "ratchet": {"_comment": "", "lib": {"errors": 2}}}
    (over,) = judge(policy, Counter(lib=3), "2")
    assert "lib has 3 mypy errors" in over and "type the new code" in over
    assert judge(policy, Counter(lib=2), "2") == []
    with pytest.warns(UserWarning, match="record the lower number"):
        assert judge(policy, Counter(lib=1), "2") == []
    (other,) = judge(policy, Counter(lib=2), "3")
    assert "measured_with" in other and "'lib': 2" in other
