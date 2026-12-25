"""
title: Unit — hermetic Git settings isolate developer configuration
summary: Generated Git settings pin the attributes fallback and child environments omit parent Git overrides and unrelated variables.
"""

import configparser
import os

import pytest

import hermetic_git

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
