"""
title: Unit — agent_kit (the pinned agent-kit pages, copied by agent-kit's own tool)
kind: tests
layer: n/a
summary: Tests the command that copies a page from agent-kit and the gate that fails when a copy was edited. The gate must work with no network and no git. The source is a local repository.

It also holds keel's own pins: every page `AGENTS.md` sends a reader to is one of them.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import agent_kit  # noqa: E402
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


def test_a_style_gate_leaves_out_only_what_the_lock_records(pinned):
    recorded = frozenset([_PAGE])
    assert agent_kit.pinned_files(pinned) == recorded
    _add(pinned)
    assert agent_kit.pinned_files(pinned) == recorded
    assert source_tree.own_python_files(pinned) == [
        agent_kit.SKILLS + "/probe/extra.py"
    ]
    lock = json.loads((pinned / _LOCK).read_text(encoding="utf-8"))
    lock["items"][0]["into"] = "src/probe"
    (pinned / _LOCK).write_text(json.dumps(lock), encoding="utf-8")
    assert agent_kit.pinned_files(pinned) == frozenset()


@pytest.mark.parametrize("name", [_LOCK, agent_kit.TOOL])
def test_no_file_is_left_out_when_the_lock_or_the_tool_is_damaged(pinned, name):
    (pinned / name).write_text("{", encoding="utf-8")
    assert agent_kit.pinned_files(pinned) == frozenset()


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


def test_every_page_the_agent_rules_name_is_a_pinned_one():
    spans = (_ROOT / "AGENTS.md").read_text(encoding="utf-8").split("`")[1::2]
    named = {span for span in spans if span.startswith(agent_kit.SKILLS + "/")}
    assert named, "AGENTS.md names no pinned page -- zero items"
    items = json.loads((_ROOT / _LOCK).read_text(encoding="utf-8"))["items"]
    pages = {"%s/%s" % (item["into"], name) for item in items for name in item["files"]}
    assert named <= pages, sorted(named - pages)
