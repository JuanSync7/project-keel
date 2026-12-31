"""
title: Unit — hermetic Git settings isolate developer configuration
summary: Generated Git settings pin the attributes fallback and child environments, the test session's own included, omit parent Git overrides and unrelated variables.
"""

import configparser
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from child_env import build_child_env

pytestmark = pytest.mark.unit


def test_attributes_fallback_is_disabled(tmp_path):
    env = hermetic_git.git_env_vars(tmp_path)
    config = configparser.ConfigParser()
    config.read(env["GIT_CONFIG_GLOBAL"])
    assert config.get("core", "attributesFile", fallback=None) == os.devnull


@pytest.mark.parametrize(
    "name",
    [
        "GIT_TEMPLATE_DIR",
        "GIT_EXEC_PATH",
        "GIT_ATTR_SOURCE",
        "GIT_EXTERNAL_DIFF",
        "GIT_AUTHOR_NAME",
        "GIT_COMMITTER_NAME",
        "KEEL_UNRELATED_PARENT_VALUE",
    ],
)
def test_parent_git_overrides_are_not_inherited(tmp_path, monkeypatch, name):
    monkeypatch.setenv(name, "parent-setting")
    assert name not in hermetic_git.git_env(tmp_path)


def test_parent_git_overrides_are_dropped_from_a_mapping():
    env = dict.fromkeys(hermetic_git.PARENT_OVERRIDES, "parent-setting")
    env["GIT_AUTHOR_DATE"] = "kept"
    hermetic_git.drop_parent_overrides(env)
    assert env == {"GIT_AUTHOR_DATE": "kept"}


def test_the_session_carries_no_parent_git_override():
    """A library's git reads os.environ, which tests/conftest.py strips at
    import. A child whose parent set every override imports it, because this
    session may have had none to strip."""
    tests_dir = Path(hermetic_git.__file__).resolve().parent
    code = (
        "import json, os, sys; sys.path.insert(0, sys.argv[1]); "
        "import conftest; print(json.dumps(sorted(os.environ)))"
    )
    env = build_child_env(
        extra=dict.fromkeys(hermetic_git.PARENT_OVERRIDES, "parent-setting")
    )
    ran = subprocess.run(
        [sys.executable, "-c", code, str(tests_dir)],
        cwd=str(tests_dir.parent),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert ran.returncode == 0, ran.stderr
    left = json.loads(ran.stdout.splitlines()[-1])
    assert hermetic_git.PARENT_OVERRIDES
    assert "PATH" in left
    assert not set(hermetic_git.PARENT_OVERRIDES) & set(left)
