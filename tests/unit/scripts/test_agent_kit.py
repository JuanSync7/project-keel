"""
title: Unit — agent_kit (the pinned agent-kit pages, copied by agent-kit's own tool)
kind: tests
layer: n/a
summary: Tests the command that copies a page from agent-kit and the gate that fails when a copy was edited. The gate must work with no network and no git. The source is a local repository.

It also holds keel's own pins: every page `AGENTS.md` sends a reader to is one of them.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import agent_kit  # noqa: E402
import changed_cache  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

import hermetic_git  # noqa: E402
import source_tree  # noqa: E402

pytestmark = pytest.mark.unit

_LOCK = ".agent-kit-lock.json"
_PAGE = agent_kit.SKILLS + "/probe/SKILL.md"


def _git(repo, *args):
    env = hermetic_git.git_env(repo.parent)
    subprocess.run(["git", *args], cwd=repo, env=env, check=True)


def _release(source, version, text):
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
def source(tmp_path):
    repo = tmp_path / "kit"
    repo.mkdir()
    _git(repo, "init", "-q")
    _release(repo, "1.0.0", "one\n")
    return repo


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / ".agents").mkdir(parents=True)
    shutil.copy2(_ROOT / agent_kit.TOOL, root / agent_kit.TOOL)
    return root


@pytest.fixture
def pinned(project, source, monkeypatch):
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


def test_the_kept_tool_is_the_released_one():
    assert agent_kit._tool_fault(_ROOT) == ""


def test_a_project_with_no_pinned_item_passes(project, capsys):
    assert agent_kit.main(["--check"], root=project) == ExitCode.OK
    assert "0 pinned item(s)" in capsys.readouterr().out


def test_a_second_copy_changes_nothing_and_a_newer_one_replaces_it(pinned, source):
    before = (pinned / _LOCK).read_bytes()
    assert agent_kit.main(["probe@1.0.0"], root=pinned) == 0
    assert (pinned / _LOCK).read_bytes() == before
    _release(source, "1.1.0", "two\n")
    assert agent_kit.main([], root=pinned) == 4
    assert agent_kit.main(["probe@1.1.0"], root=pinned) == 0
    assert (pinned / _PAGE).read_text(encoding="utf-8") == "two\n"
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert agent_kit.main([], root=pinned) == 0


def _edit(root):
    (root / _PAGE).write_text("mine\n", encoding="utf-8")


def _remove(root):
    (root / _PAGE).unlink()


def _add(root):
    (root / _PAGE).with_name("extra.py").write_text("", encoding="utf-8")


def _drop_lock(root):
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
    pinned, capsys, damage, said
):
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    damage(pinned)
    capsys.readouterr()
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.FAILED
    assert said in capsys.readouterr().err


def _left_out(root):
    return changed_cache.left_out_trees(str(root)).dirs


def test_every_walk_leaves_out_a_copy_only_while_it_is_the_recorded_one(pinned):
    folder = str(pinned / _PAGE.rsplit("/", 1)[0])
    assert _left_out(pinned) == (folder,)
    assert source_tree.python_files(pinned) == []
    _bytecode(pinned)
    assert _left_out(pinned) == (folder,)
    _add(pinned)
    assert _left_out(pinned) == ()
    assert source_tree.python_files(pinned) == [agent_kit.SKILLS + "/probe/extra.py"]


def test_a_row_outside_the_skills_folder_leaves_nothing_out(pinned):
    (pinned / "src").mkdir()
    shutil.move(str(pinned / agent_kit.SKILLS / "probe"), str(pinned / "src" / "probe"))
    lock = json.loads((pinned / _LOCK).read_text(encoding="utf-8"))
    lock["items"][0]["into"] = "src/probe"
    (pinned / _LOCK).write_text(json.dumps(lock), encoding="utf-8")
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert _left_out(pinned) == ()


def _bytecode(root):
    folder = root / agent_kit.SKILLS / "probe" / "__pycache__"
    folder.mkdir(exist_ok=True)
    (folder / "a.cpython-313.pyc").write_bytes(b"")
    return folder


def test_bytecode_of_a_page_is_no_finding_and_only_it_is_cleared(pinned):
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
def test_a_symbolic_link_at_or_under_a_copy_is_refused(pinned, capsys, where):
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


def _forge(root, **row):
    """Edit the page and its lock row together."""
    _edit(root)
    lock = json.loads((root / _LOCK).read_text(encoding="utf-8"))
    digest = hashlib.sha256((root / _PAGE).read_bytes()).hexdigest()
    lock["items"][0]["files"]["SKILL.md"]["sha256"] = digest
    lock["items"][0].update(row)
    (root / _LOCK).write_text(json.dumps(lock), encoding="utf-8")


def test_only_the_comparison_with_the_source_finds_an_edited_lock(pinned, capsys):
    _forge(pinned)
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK
    assert agent_kit.main([], root=pinned) == ExitCode.FAILED
    assert "probe@1.0.0" in capsys.readouterr().err


def test_a_source_that_never_answers_is_an_unknown_not_a_failure(
    pinned, monkeypatch, tmp_path, capfd
):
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


def test_nothing_pinned_is_nothing_to_compare(project, capsys):
    assert agent_kit.main([], root=project) == ExitCode.OK
    assert "no pinned item" in capsys.readouterr().out


@pytest.mark.parametrize("name", [_LOCK, agent_kit.TOOL])
def test_no_folder_is_left_out_when_the_lock_or_the_tool_is_damaged(pinned, name):
    (pinned / name).write_text("{", encoding="utf-8")
    assert _left_out(pinned) == ()


def test_the_gate_needs_neither_the_source_nor_a_child(pinned, source, monkeypatch):
    shutil.rmtree(source)
    assert agent_kit.main([], root=pinned) == 5

    def refuse(*args, **kwargs):
        raise AssertionError("the gate started a process")

    monkeypatch.setattr(agent_kit.subprocess, "Popen", refuse)
    assert agent_kit.main(["--check"], root=pinned) == ExitCode.OK


def test_the_check_takes_no_item(project, capsys):
    assert agent_kit.main(["--check", "probe@1.0.0"], root=project) == ExitCode.USAGE
    assert "takes no item" in capsys.readouterr().err


def test_a_lock_that_cannot_be_read_is_no_pass(pinned, capsys):
    (pinned / _LOCK).write_text("{", encoding="utf-8")
    for argv in (["--check"], ["probe@1.0.0"]):
        assert agent_kit.main(argv, root=pinned) == ExitCode.USAGE
        assert _LOCK in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--check"], [], ["probe@1.0.0"]])
def test_an_edited_tool_never_runs(project, capsys, argv):
    tool = project / agent_kit.TOOL
    tool.write_text("open('ran', 'w')\n", encoding="utf-8")
    assert agent_kit.main(argv, root=project) == ExitCode.FAILED
    assert agent_kit.TOOL_COMMIT in capsys.readouterr().err
    tool.unlink()
    assert agent_kit.main(argv, root=project) == ExitCode.FAILED


def test_the_licence_notices_are_beside_the_tool():
    for name, words in (("LICENSE", "MIT License"), ("LICENSE-docs", "CC BY 4.0")):
        text = (_ROOT / ".agents" / name).read_text(encoding="utf-8")
        assert words in text and "Copyright (c)" in text, name


def test_every_page_the_agent_rules_name_is_a_pinned_one():
    """The rules name a page by id, so a project that pins none gets no dead path."""
    text = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    rules = text.partition("## Open the pinned page")[2].partition("\n\n")[0]
    spans = rules.split("`")[1::2]
    assert spans[:2] == [_LOCK, agent_kit.SKILLS + "/<id>/SKILL.md"]
    named = set(spans[2:])
    assert named == {"coding", "review"}
    assert (_ROOT / _LOCK).is_file(), "keel lost %s: restore it with git" % _LOCK
    items = json.loads((_ROOT / _LOCK).read_text(encoding="utf-8"))["items"]
    pages = {"%s/%s" % (item["into"], name) for item in items for name in item["files"]}
    wanted = {"%s/%s/SKILL.md" % (agent_kit.SKILLS, name) for name in named}
    assert wanted <= pages, sorted(wanted - pages)
