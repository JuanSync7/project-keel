"""
title: Unit — the printed way to remove unused lint waivers keeps the used ones
kind: tests
layer: n/a
summary: Runs every `ruff check --fix` command the documents and change entries print, under this project's own lint config, on a file with one waiver in use and one unused. Only the unused one may go, and lint then passes.
"""

import shlex
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

from child_env import build_child_env

pytestmark = pytest.mark.unit

_COMMAND = ".venv/bin/ruff check --fix"
_BEFORE = (
    "import sys\n\n"
    'sys.path.insert(0, "lib")\n\n'
    "import json  # noqa: E402\n\n\n"
    "def read(text):\n"
    "    try:\n"
    "        return json.loads(text)\n"
    "    except Exception:  # noqa: BLE001 -- the caller reports any fault\n"
    "        return None\n"
)


def printed(root: Path) -> dict[str, str]:
    """{command: a file that prints it} for each `ruff check --fix ...` in code
    marks in the documents and change entries below *root*."""
    found = {}
    for folder in ("docs", "changelog.d"):
        for path in sorted((root / folder).rglob("*")):
            if path.suffix not in {".md", ".part", ".jinja"}:
                continue
            spans = path.read_text(encoding="utf-8").split("`")[1::2]
            found.update(
                {
                    " ".join(s.split()): path.name
                    for s in spans
                    if s.startswith(_COMMAND)
                }
            )
    return found


def _ruff(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ruff", *args],
        cwd=folder,
        env=build_child_env(),
        capture_output=True,
        text=True,
    )


def test_the_printed_remedy_removes_only_the_unused_waiver(tmp_path: Path) -> None:
    commands = printed(_ROOT)
    assert commands, "no document prints the remedy, so nothing was judged"
    for number, (command, where) in enumerate(sorted(commands.items())):
        folder = tmp_path / str(number)
        (folder / "tests").mkdir(parents=True)
        (folder / "pyproject.toml").write_bytes((_ROOT / "pyproject.toml").read_bytes())
        code = folder / "tests" / "test_reading.py"
        code.write_text(_BEFORE, encoding="utf-8")
        assert "RUF100" in _ruff(folder, "check", ".").stdout
        _ruff(folder, *shlex.split(command)[1:])
        after = code.read_text(encoding="utf-8")
        assert after == _BEFORE.replace("  # noqa: E402", ""), (where, command)
        left = _ruff(folder, "check", ".")
        assert left.returncode == 0, (where, command, left.stdout)
