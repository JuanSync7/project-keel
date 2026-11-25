"""
title: The paths a playbook lock records, read for the gates that skip them
kind: tests
layer: n/a
summary: Invented lock files on tmp_path prove the one reader returns what the configured lock records, nothing for an absent lock, and refuses an unreadable lock or an entry outside the copies directory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import config_loader
import playbook_lock

pytestmark = pytest.mark.unit

HASH = "a" * 64


def write_config(root, block):
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "project.json").write_text(
        json.dumps({"playbook_copies": block}), encoding="utf-8"
    )


def write_lock(root, value, name="playbooks/playbooks.lock.json"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def lock_of(**playbooks):
    return {
        "schema": "keel-playbook-copies/1",
        "playbooks": {
            name: {"digest": HASH, "files": dict.fromkeys(paths, HASH)}
            for name, paths in playbooks.items()
        },
    }


@pytest.fixture
def root(tmp_path):
    write_config(tmp_path, {})
    return tmp_path


def test_a_project_with_no_lock_file_records_nothing(root):
    assert playbook_lock.recorded_paths(str(root)) == frozenset()


def test_the_recorded_paths_are_the_roots_relative_paths_of_every_playbook(root):
    write_lock(
        root,
        lock_of(
            alpha=["playbooks/alpha/a.md", "playbooks/alpha/x/b.py"],
            beta=["playbooks/beta/c.md"],
        ),
    )
    assert playbook_lock.recorded_paths(str(root)) == {
        "playbooks/alpha/a.md",
        "playbooks/alpha/x/b.py",
        "playbooks/beta/c.md",
    }


def test_the_reader_follows_the_configured_directory_and_lock(tmp_path):
    write_config(tmp_path, {"copies_dir": "vendor/pb", "lock": "state/pb.lock.json"})
    write_lock(tmp_path, lock_of(alpha=["vendor/pb/alpha/a.md"]), "state/pb.lock.json")
    assert playbook_lock.recorded_paths(str(tmp_path)) == {"vendor/pb/alpha/a.md"}


def test_the_configured_values_are_the_block_and_its_defaults(tmp_path):
    write_config(tmp_path, {})
    copies_dir, lock, pins = playbook_lock.configured(str(tmp_path))
    assert (copies_dir, lock, pins) == (
        "playbooks",
        "playbooks/playbooks.lock.json",
        {},
    )
    pin = {"alpha": {"digest": HASH, "files": ["a.md"]}}
    write_config(tmp_path, {"pins": pin})
    assert playbook_lock.configured(str(tmp_path))[2] == pin


def test_a_config_the_loader_refuses_is_not_read_as_an_empty_set(tmp_path):
    write_config(tmp_path, {"copies_dir": "/absolute"})
    with pytest.raises(config_loader.ConfigError):
        playbook_lock.recorded_paths(str(tmp_path))


@pytest.mark.parametrize(
    "text", ["", "not json", "[]", '{"schema": "keel-playbook-copies/1"}'], ids=str
)
def test_a_lock_that_cannot_be_parsed_raises(root, text):
    path = root / "playbooks" / "playbooks.lock.json"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_lock_of_another_schema_raises(root):
    value = lock_of(alpha=["playbooks/alpha/a.md"])
    value["schema"] = "other/1"
    write_lock(root, value)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_lock_that_is_a_directory_raises(root):
    (root / "playbooks" / "playbooks.lock.json").mkdir(parents=True)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_lock_that_is_a_link_raises(root, tmp_path_factory):
    real = tmp_path_factory.mktemp("elsewhere") / "lock.json"
    real.write_text(json.dumps(lock_of(alpha=["playbooks/alpha/a.md"])))
    link = root / "playbooks" / "playbooks.lock.json"
    link.parent.mkdir()
    link.symlink_to(real)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


@pytest.mark.parametrize(
    "path",
    [
        "src/app.py",
        "playbooksX/alpha/a.md",
        "playbooks/../src/app.py",
        "playbooks//a.md",
        "playbooks/./a.md",
        "/playbooks/a.md",
        "playbooks\\a.md",
        "playbooks",
        "playbooks/",
    ],
)
def test_a_recorded_path_outside_the_copies_directory_raises(root, path):
    write_lock(root, lock_of(alpha=["playbooks/alpha/a.md", path]))
    with pytest.raises(playbook_lock.LockUnreadable) as caught:
        playbook_lock.recorded_paths(str(root))
    assert repr(path) in str(caught.value)


def test_a_file_table_that_is_not_a_table_raises(root):
    value = lock_of(alpha=["playbooks/alpha/a.md"])
    value["playbooks"]["alpha"]["files"] = ["playbooks/alpha/a.md"]
    write_lock(root, value)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))
