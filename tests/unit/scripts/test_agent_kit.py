"""
title: Unit — agent_kit (the pinned agent-kit pages, copied by agent-kit's own tool)
kind: tests
layer: n/a
summary: Tests the command that copies a page from agent-kit and the gate that fails when a copy was edited. The gate must work with no network. It starts no program but git. The source is a local repository.

It also holds keel's own pins: every page `AGENTS.md` sends a reader to is one of them.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import agent_kit
import changed_cache
import git_tree
from child_env import build_child_env
from exit_codes import ExitCode

import hermetic_git
import script_copy
import source_tree

pytestmark = pytest.mark.unit

_LOCK = ".agent-kit-lock.json"
_TOOL = ".agents/agent-kit-sync"
_PAGE = agent_kit.SKILLS + "/probe/SKILL.md"


def _git(repo: Path, *args: str) -> None:
    env = hermetic_git.git_env(repo.parent)
    subprocess.run(["git", *args], cwd=repo, env=env, check=True)


def _release(source: Path, version: str, text: str) -> None:
    """Commit and tag item `probe` at *version* in the agent-kit fixture."""
    page = source / "playbooks" / "probe" / "SKILL.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    item = {
        "id": "probe",
        "kind": "playbook",
        "path": "playbooks/probe",
        "tag_prefix": "playbooks/probe/v",
        "version": version,
    }
    (source / "agent-kit.json").write_text(
        json.dumps({"schema": "agent-kit/2", "items": [item]}), encoding="utf-8"
    )
    _git(source, "add", "-A")
    _git(source, "commit", "-qm", version)
    _git(source, "tag", item["tag_prefix"] + version)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    repo = tmp_path / "kit"
    repo.mkdir()
    _git(repo, "init", "-q")
    _release(repo, "1.0.0", "one\n")
    return repo


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    script_copy.copy_with_imports(root, _ROOT, [_TOOL])
    _git(root, "init", "-q")
    return root


@pytest.fixture
def pinned(project: Path, source: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The project after `probe` was copied from the local source."""
    tool = (project / agent_kit.TOOL).read_text(encoding="utf-8")
    line = 'DEFAULT_SOURCE = "https://github.com/JuanSync7/agent-kit.git"'
    assert tool.count(line) == 1
    local = tool.replace(line, "DEFAULT_SOURCE = %r" % str(source))
    (project / agent_kit.TOOL).write_text(local, encoding="utf-8")
    monkeypatch.setattr(
        agent_kit, "TOOL_SHA256", agent_kit.hashlib.sha256(local.encode()).hexdigest()
    )
    assert agent_kit.main(["probe@1.0.0"], root=project) == 0
    assert (project / _PAGE).read_text(encoding="utf-8") == "one\n"
    return project


def test_the_kept_tool_is_the_released_one() -> None:
    assert agent_kit._tool_fault(_ROOT) == ""


def test_a_project_with_no_pinned_item_passes(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert agent_kit.main(["--check"], root=project) == ExitCode.OK
    assert "0 pinned item(s)" in capsys.readouterr().out


def test_a_second_copy_changes_nothing_and_a_newer_one_replaces_it(
    pinned: Path, source: Path
) -> None:
    before = (pinned / _LOCK).read_bytes()
    assert agent_kit.main(["probe@1.0.0"], root=pinned) == 0
    assert (pinned / _LOCK).read_bytes() == before
    _release(source, "1.1.0", "two\n")
    assert agent_kit.main([], root=pinned) == 4
    assert agent_kit.main(["probe@1.1.0"], root=pinned) == 0
    assert (pinned / _PAGE).read_text(encoding="utf-8") == "two\n"
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert agent_kit.main([], root=pinned) == 0


def _edit(root: Path) -> None:
    (root / _PAGE).write_text("mine\n", encoding="utf-8")


def _remove(root: Path) -> None:
    (root / _PAGE).unlink()


def _add(root: Path) -> None:
    (root / _PAGE).with_name("extra.py").write_text("", encoding="utf-8")


def _drop_lock(root: Path) -> None:
    (root / _LOCK).unlink()


@pytest.mark.parametrize(
    "damage, said",
    [
        (_edit, "SKILL.md was edited"),
        (_remove, "SKILL.md is missing"),
        (_add, "extra.py was added"),
        (_drop_lock, "does not list"),
    ],
)
def test_the_gate_fails_on_a_copy_that_is_not_the_released_one(
    pinned: Path,
    capsys: pytest.CaptureFixture[str],
    damage: Callable[[Path], object],
    said: str,
) -> None:
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    damage(pinned)
    capsys.readouterr()
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.FAILED
    assert said in capsys.readouterr().err


def _left_out(root: Path) -> Any:
    return changed_cache.left_out_trees(str(root)).dirs


def test_every_walk_leaves_out_a_copy_only_while_it_is_the_recorded_one(
    pinned: Path,
) -> None:
    folder = str(pinned / _PAGE.rsplit("/", 1)[0])
    assert _left_out(pinned) == (folder,)
    assert source_tree.python_files(pinned) == []
    _bytecode(pinned)
    assert _left_out(pinned) == (folder,)
    _add(pinned)
    assert _left_out(pinned) == ()
    assert source_tree.python_files(pinned) == [agent_kit.SKILLS + "/probe/extra.py"]


def _bytecode(root: Path) -> Path:
    folder: Path = root / agent_kit.SKILLS / "probe" / "__pycache__"
    folder.mkdir(exist_ok=True)
    (folder / "a.cpython-313.pyc").write_bytes(b"")
    return folder


def test_bytecode_of_a_page_is_no_finding_and_only_it_is_cleared(pinned: Path) -> None:
    folder = _bytecode(pinned)
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert folder.is_dir(), "the check writes nothing"
    assert agent_kit.main(["probe@1.0.0"], root=pinned) == 0
    assert not folder.exists()
    _bytecode(pinned)
    (folder / "note.txt").write_text("mine", encoding="utf-8")
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.FAILED
    assert agent_kit.main(["probe@1.0.0"], root=pinned) == ExitCode.FAILED
    assert (folder / "note.txt").is_file()


@pytest.mark.parametrize("where", ["probe/link", "probe/__pycache__", "probe", ""])
def test_a_symbolic_link_at_or_under_a_copy_is_refused(
    pinned: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    path = pinned / agent_kit.SKILLS / where
    away = pinned / "away"
    if path.exists():
        path.rename(away)
    else:
        away.mkdir()
        (away / "a.pyc").write_bytes(b"")
    path.symlink_to(away)
    for argv in (["--check"], ["probe@1.0.0"], []):
        assert agent_kit.main(argv, root=pinned) == ExitCode.FAILED
        assert "is a symbolic link" in capsys.readouterr().err
    assert _left_out(pinned) == ()
    assert list(away.iterdir()), "nothing behind the link was removed"


def _forge(root: Path, **row: Any) -> None:
    """Edit the page and its lock row together."""
    _edit(root)
    lock = json.loads((root / _LOCK).read_text(encoding="utf-8"))
    digest = hashlib.sha256((root / _PAGE).read_bytes()).hexdigest()
    lock["items"][0]["files"]["SKILL.md"]["sha256"] = digest
    lock["items"][0].update(row)
    (root / _LOCK).write_text(json.dumps(lock), encoding="utf-8")


def test_only_the_comparison_with_the_source_finds_an_edited_lock(
    pinned: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _forge(pinned)
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert agent_kit.main([], root=pinned) == ExitCode.FAILED
    assert "probe@1.0.0" in capsys.readouterr().err


def test_a_source_that_never_answers_is_an_unknown_not_a_failure(
    pinned: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    slow = folder / "git"
    slow.write_text(
        "#!%s\nimport sys, time\nif 'clone' in sys.argv: time.sleep(60)\nsys.exit(1)\n"
        % sys.executable,
        encoding="utf-8",
    )
    slow.chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (folder, os.environ["PATH"]))
    monkeypatch.setattr(agent_kit, "FETCH_SECONDS", 1)
    assert agent_kit.main([], root=pinned) == 5
    assert "no answer in 1 seconds" in capfd.readouterr().out


def test_nothing_pinned_is_nothing_to_compare(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert agent_kit.main([], root=project) == ExitCode.OK
    assert "no pinned item" in capsys.readouterr().out


@pytest.mark.parametrize("name", [_LOCK, agent_kit.TOOL])
def test_no_folder_is_left_out_when_the_lock_or_the_tool_is_damaged(
    pinned: Path, name: str
) -> None:
    (pinned / name).write_text("{", encoding="utf-8")
    assert _left_out(pinned) == ()


def test_the_gate_needs_no_source_and_starts_only_git(
    pinned: Path,
    source: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    shutil.rmtree(source)
    assert agent_kit.main([], root=pinned) == 5
    said = capfd.readouterr().out
    assert "%s cannot be reached" % source in said, "it names the address, not a copy"
    run = subprocess.run

    def only_git(
        argv: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[Any]:
        assert argv[0] == "git" and "ls-files" in argv
        return run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", only_git)
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK


def _rows(root: Path, change: Callable[[list[dict[str, Any]]], object]) -> None:
    """Rewrite the lock's rows with *change*."""
    lock = json.loads((root / _LOCK).read_text(encoding="utf-8"))
    change(lock["items"])
    (root / _LOCK).write_text(json.dumps(lock), encoding="utf-8")


def _invent(root: Path) -> None:
    """A page agent-kit never released, with the lock row that vouches for it."""
    tool = agent_kit._load(root)
    text = b"invented\n"

    def add(items: list[dict[str, Any]]) -> None:
        row = dict(items[0], id="ghost", version="1.0.0", tag="playbooks/ghost/v1.0.0")
        row.update(tag_prefix="playbooks/ghost/v", into=agent_kit.SKILLS + "/ghost")
        digest = hashlib.sha256(text).hexdigest()
        row["files"] = {"SKILL.md": {"sha256": digest, "mode": "100644"}}
        folder = root / row["into"]
        folder.mkdir()
        (folder / "SKILL.md").write_bytes(text)
        (folder / tool["STAMP"]).write_text(tool["stamp_text"](row), encoding="utf-8")
        items.insert(0, row)

    _rows(root, add)


def test_an_invented_item_is_a_failure_not_an_unreachable_source(
    pinned: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _invent(pinned)
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert agent_kit.main([], root=pinned) == ExitCode.FAILED
    said = capsys.readouterr().err
    assert "ghost@1.0.0" in said and "probe@1.0.0" not in said


def test_an_invented_item_does_not_hide_an_edited_one(
    pinned: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _forge(pinned)
    _invent(pinned)
    assert agent_kit.main([], root=pinned) == ExitCode.FAILED
    said = capsys.readouterr().err
    assert "ghost@1.0.0" in said and "probe@1.0.0" in said


@pytest.mark.parametrize("on_disk", [True, False])
def test_bytecode_git_tracks_is_refused_and_never_cleared(
    pinned: Path, capsys: pytest.CaptureFixture[str], on_disk: object
) -> None:
    file = _bytecode(pinned) / "a.cpython-313.pyc"
    _git(pinned, "add", "-f", str(file))
    if not on_disk:
        file.unlink()
    for argv in (["--check"], [], ["probe@1.0.0"]):
        assert agent_kit.main(argv, root=pinned) == ExitCode.FAILED, argv
        assert "a.cpython-313.pyc" in capsys.readouterr().err
    assert file.exists() is on_disk
    assert _left_out(pinned) == () or not on_disk


def test_bytecode_where_git_cannot_answer_is_refused(
    pinned: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.rmtree(pinned / ".git")
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert "git did not answer" in capsys.readouterr().out
    file = _bytecode(pinned) / "a.cpython-313.pyc"
    for argv in (["--check"], [], ["probe@1.0.0"]):
        assert agent_kit.main(argv, root=pinned) == ExitCode.FAILED, argv
        assert "remove it" in capsys.readouterr().err
    assert file.is_file()
    assert _left_out(pinned) == ()


def test_a_folder_named_as_bytecode_is_no_crash(pinned: Path) -> None:
    folder = _bytecode(pinned) / "x.pyc"
    folder.mkdir()
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert agent_kit.main([], root=pinned) == 0
    assert folder.is_dir()


def test_a_row_through_a_link_deletes_nothing_outside(
    pinned: Path, tmp_path: Path
) -> None:
    away = tmp_path / "away"
    shutil.move(str(pinned / agent_kit.SKILLS / "probe"), str(away / "probe"))
    (away / "probe/__pycache__").mkdir()
    mine = away / "probe/__pycache__/mine.pyc"
    mine.write_bytes(b"")
    (pinned / "linked").symlink_to(away)
    _rows(pinned, lambda items: items[0].update(into="linked/probe"))
    for argv in (["--check"], [], ["probe@1.0.0"]):
        assert agent_kit.main(argv, root=pinned) == ExitCode.USAGE, argv
    assert mine.is_file()


@pytest.mark.parametrize(
    "row",
    [
        {"id": "/tmp/agent-kit-outside"},
        {"id": ".."},
        {"id": "a/b"},
        {"id": "-x"},
        {"id": "prob\u0435"},
        {"version": "1" * 5000, "tag": "playbooks/probe/v" + "1" * 5000},
        {"into": 5},
        {"into": "src/probe"},
        {"into": agent_kit.SKILLS},
        {"into": agent_kit.SKILLS + "/other"},
        {"commit": "\ud800"},
        {"files": {"__pycache__/a.pyc": {"sha256": "", "mode": "100644"}}},
        {"files": {"\ud800": {"sha256": "", "mode": "100644"}}},
        None,
    ],
)
def test_a_lock_row_of_the_wrong_shape_is_refused_everywhere(
    pinned: Path, capsys: pytest.CaptureFixture[str], row: dict[str, Any] | None
) -> None:
    """`None` is the same row twice."""
    _rows(
        pinned,
        lambda items: items[0].update(row) if row else items.append(dict(items[0])),
    )
    for argv in (["--check"], [], ["probe@1.0.0"]):
        assert agent_kit.main(argv, root=pinned) == ExitCode.USAGE, argv
        assert _LOCK in capsys.readouterr().err
    assert _left_out(pinned) == ()


def test_a_lock_that_is_a_link_is_refused(
    pinned: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (pinned / _LOCK).rename(pinned / "lock")
    (pinned / _LOCK).symlink_to("lock")
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.USAGE
    assert "symbolic link" in capsys.readouterr().err
    assert _left_out(pinned) == ()


@pytest.mark.parametrize("item", ["probe", "/tmp/x@1.0.0", "../x@1", "probe@one"])
def test_an_item_that_is_no_id_and_version_is_refused(
    pinned: Path, capsys: pytest.CaptureFixture[str], item: str
) -> None:
    assert agent_kit.main([item], root=pinned) == ExitCode.USAGE
    assert "<id>@<version>" in capsys.readouterr().err


def test_git_missing_is_said_not_a_traceback(
    pinned: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "none"))
    assert agent_kit.main([], root=pinned) == ExitCode.USAGE
    assert "git" in capsys.readouterr().err


def test_the_check_takes_no_item(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert agent_kit.main(["--check", "probe@1.0.0"], root=project) == ExitCode.USAGE
    assert "takes no item" in capsys.readouterr().err


def test_a_lock_that_cannot_be_read_is_no_pass(
    pinned: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (pinned / _LOCK).write_text("{", encoding="utf-8")
    for argv in (["--check"], ["probe@1.0.0"]):
        assert agent_kit.main(argv, root=pinned) == ExitCode.USAGE
        assert _LOCK in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--check"], [], ["probe@1.0.0"]])
def test_an_edited_tool_never_runs(
    project: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    tool = project / agent_kit.TOOL
    tool.write_text("open('ran', 'w')\n", encoding="utf-8")
    assert agent_kit.main(argv, root=project) == ExitCode.FAILED
    assert agent_kit.TOOL_COMMIT in capsys.readouterr().err
    tool.unlink()
    assert agent_kit.main(argv, root=project) == ExitCode.FAILED


def test_the_licence_notices_are_beside_the_tool() -> None:
    for name, words in (("LICENSE", "MIT License"), ("LICENSE-docs", "CC BY 4.0")):
        text = (_ROOT / ".agents" / name).read_text(encoding="utf-8")
        assert words in text and "Copyright (c)" in text, name


def test_ruff_leaves_every_pinned_file_alone() -> None:
    """The commit hook hands ruff each changed file by name, this tool among them, and
    its formatter would rewrite it. `--force-exclude` is how that hook calls ruff."""
    files = sorted(git_tree.tracked_files(str(_ROOT), [".agents"]))
    shown = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--show-files",
            "--force-exclude",
            *files,
        ],
        cwd=_ROOT,
        env=build_child_env(root=str(_ROOT)),
        capture_output=True,
        text=True,
        check=True,
    )
    assert _TOOL in files and not shown.stdout.strip(), shown.stdout


def test_every_page_the_agent_rules_name_is_a_pinned_one() -> None:
    """The rules open with the condition, so a project that pins none skips the rows."""
    text = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    rules = text.partition("## Open the pinned page")[2].partition("\n## ")[0]
    condition, _sep, rest = rules.partition("|---|---|---|\n")
    assert "This applies when `%s` exists" % _LOCK in condition
    rows = [line.split("|")[2:4] for line in rest.partition("\n\n")[0].splitlines()]
    named = {name.strip(" `"): page.strip(" `") for name, page in rows}
    assert set(named) == {"coding", "review"}
    assert text.count(agent_kit.SKILLS + "/") == len(named), "a path outside the table"
    assert (_ROOT / _LOCK).is_file(), "keel lost %s: restore it with git" % _LOCK
    items = json.loads((_ROOT / _LOCK).read_text(encoding="utf-8"))["items"]
    pages = {
        item["id"]: {"%s/%s" % (item["into"], name) for name in item["files"]}
        for item in items
    }
    # Both of those open pages of `agent`, so it needs no row but must be here.
    assert {*named, "agent"} <= set(pages), sorted(pages)
    for name, page in named.items():
        assert page.endswith("/SKILL.md") and page in pages[name], page
