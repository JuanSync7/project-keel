"""
title: Integration — an unchecked code root holds no more mypy errors than recorded
kind: tests
layer: n/a
summary: Counts the strict mypy errors of every code root config/practices.json `rulesets.mypy.ratchet` lists, and the comments that hide such errors, and fails when a root has more of either than its recorded number. With fewer it warns and asks for the lower number.

The count depends on the tree and the mypy version alone: no project config, no
installed package, one Python version (`toolchain.python`) and one platform. The
numbers belong to the version in `rulesets.mypy.measured_with`, and under another one
the test fails with the new counts. An error a root cannot remove itself is left out,
so new code with every type written adds none. What hides errors is counted apart, so
an error cannot be traded for the comment that hides it: a `# type: ignore`, a line
mypy reads as its own setting, and `no_type_check`. mypy keeps its cache in
`.mypy_cache/debt`: about 20 seconds without it, under one with it.
"""

import subprocess
import sys
import tokenize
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
sys.path.insert(0, str(_ROOT / "tests"))

import config_loader
from child_env import build_child_env

import source_tree as st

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


def hiding(root: Path, roots: list[str]) -> Counter[str]:
    """The places below each of *roots* that keep mypy from reporting an error."""
    found: Counter[str] = Counter()
    for relpath in st.python_files(str(root)):
        top = relpath.split("/", 1)[0]
        text = (root / relpath).read_text(encoding="utf-8") if top in roots else ""
        # mypy looks at the start of a line, so one inside a string counts too.
        found[top] += sum(ln.startswith("# mypy: ") for ln in text.split("\n"))
        if "ignore" not in text and "no_type_check" not in text:
            continue
        with tokenize.open(root / relpath) as source:
            for token in tokenize.generate_tokens(source.readline):
                comment = "".join(token.string.split())
                found[top] += (
                    token.type == tokenize.COMMENT
                    and comment.startswith("#type:ignore")
                ) or (token.type == tokenize.NAME and comment == "no_type_check")
    return found


def judge(
    policy: dict[str, Any], found: dict[str, Counter[str]], installed: str
) -> list[str]:
    """What is wrong with *found*, {`errors` or `hidden`: count of each root},
    against *policy*, the `rulesets.mypy` block; a root under its number is a
    warning."""
    recorded = {
        root: entry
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
                {root: found["errors"][root] for root in sorted(recorded)},
            )
        ]
    wrong = []
    for root, entry in sorted(recorded.items()):
        for key, what, advice in (
            ("errors", "mypy errors", "type the new code"),
            ("hidden", "places that hide mypy errors", "type the code they hide"),
        ):
            has = found[key][root]
            line = "%s has %d %s and rulesets.mypy.ratchet.%s.%s is %d: " % (
                root,
                has,
                what,
                root,
                key,
                entry[key],
            )
            if has > entry[key]:
                wrong.append(line + advice)
            elif has < entry[key]:
                warnings.warn(line + "record the lower number", stacklevel=2)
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
    found = {
        "errors": count(_ROOT, roots, policy["flags"], python),
        "hidden": hiding(_ROOT, roots),
    }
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


@pytest.mark.parametrize(
    ("code", "places"),
    [
        ("# mypy: ignore-errors\ndef f(a):\n    return a\n", 1),
        ('"""\n# mypy: ignore-errors\n"""\ndef f(a):\n    return a\n', 1),
        ("def f(a):  # type: ignore\n    return a\n", 1),
        ("def f(a):  #type:ignore[no-untyped-def]  # why\n    return a\n", 1),
        ("import typing\n\n@typing.no_type_check\ndef f(a):\n    return a\n", 1),
    ],
)
def test_an_error_that_is_hidden_is_counted_where_it_is_hidden(
    tmp_path: Path, code: str, places: int
) -> None:
    """mypy reports nothing for each of these, and the place is counted."""
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "code.py").write_text(code, encoding="utf-8")
    assert count(tmp_path, ["lib"], ["strict"], "3.11") == {}
    assert hiding(tmp_path, ["lib"])["lib"] == places


def test_text_that_hides_nothing_is_not_counted(tmp_path: Path) -> None:
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "code.py").write_text(
        'TEXT = "# type: ignore"\n# a note on type: ignore\n'
        "def f(a):  # mypy: ignore-errors\n    return a\n",
        encoding="utf-8",
    )
    assert count(tmp_path, ["lib"], ["strict"], "3.11") == {"lib": 1}
    assert hiding(tmp_path, ["lib"])["lib"] == 0


def test_a_root_over_either_number_fails_and_one_under_asks_for_the_lower() -> None:
    entry = {"errors": 2, "hidden": 1}
    policy = {"measured_with": "2", "ratchet": {"_comment": "", "lib": entry}}

    def judged(errors: int, hidden: int, installed: str = "2") -> list[str]:
        found = {"errors": Counter(lib=errors), "hidden": Counter(lib=hidden)}
        return judge(policy, found, installed)

    (over,) = judged(3, 1)
    assert "lib has 3 mypy errors" in over and "type the new code" in over
    # One error fewer does not pay for the comment that hides it.
    with pytest.warns(UserWarning, match="errors is 2: record the lower number"):
        (hides,) = judged(1, 2)
    assert "lib has 2 places that hide" in hides
    assert judged(2, 1) == []
    with pytest.warns(UserWarning, match="hidden is 1: record the lower number"):
        assert judged(2, 0) == []
    (other,) = judged(2, 1, "3")
    assert "measured_with" in other and "'lib': 2" in other
